import re
from datetime import date,datetime

def category(title, description):
    t=(title or '').casefold()
    s=t+' '+(description or '').casefold()
    if re.search(r'\b(bliv graduate|graduate (program(me)?|scheme|til)|graduate-forløb|graduateforløb|jobkategori graduate)\b',s):
        return 'graduate program'
    if re.search(r'\b(student workers?|student assistants?|working students?|studentermedhjælper\w*|studentermedarbejder\w*|student developer|student job)\b',s):
        return 'student job'
    return 'altro' if description else 'da verificare'


def parse_date(s):
    s=re.sub(r'(?<=\d)(st|nd|rd|th)\b','',s or '',flags=re.I).replace(' of ',' ').replace(',','')
    for regex,fmt in [(r'\d{4}-\d\d-\d\d','%Y-%m-%d'),(r'\d{1,2}[./-]\d{1,2}[./-]\d{4}','%d-%m-%Y'),
                      (r'\d{1,2} [A-Za-z]+ \d{4}','%d %B %Y'),(r'[A-Za-z]+ \d{1,2} \d{4}','%B %d %Y'),
                      (r'[A-Za-z]+ \d{4}','%B %Y')]:
        for m in re.finditer(regex,s):
            try:
                return datetime.strptime(re.sub('[./]','-',m[0]),fmt).date()
            except ValueError:
                continue


def evaluate(v,ad,cv,cat,discarded):
    facts=v['facts']
    low=ad.casefold()
    checklist=[]
    if re.search(r'\bcv\b|résumé|resume\b',low):
        checklist.append('CV')
    if re.search(r'transcript|eksamenskarakterer|grades and courses',low):
        checklist.append('Transcript / voti (o diploma se ammesso)')
    if re.search(r'cover letter|motivational letter|motiveret ansøgning',low):
        checklist.append('Lettera motivazionale')
    if re.search(r'300 words',low):
        checklist.append('Risposta motivazionale, massimo 300 parole')
    rows=[]
    for r in v['requirements']:
        q=r['job_quote']
        if re.search(r'attach|send your application|please submit|application deadline|close for applications|300 words|skal vedhæftes|ansøgningsfrist|submit your application',q,re.I) and not re.search(r'graduate by|must have|must be enrolled',q,re.I):
            if q not in checklist:
                checklist.append(q)
            continue
        if re.search(r'full.time permanent position|hours per week|timer om ugen',q,re.I):
            if r['type']!='logistica':
                r.update(type='logistica',esito='incerto',cv_quote='')
        rows.append(r)
    v.update(checklist=checklist,requirements=rows)
    if not parse_date(facts.get('deadline')):
        found=re.search(r'(?:Ansøgningsfrist|no later than|close for applications on|grade transcript by)\s+((?:[A-Za-z]+ \d{1,2}(?:th|st|nd|rd)?[,]? \d{4})|(?:\d{1,2}[./-]\d{1,2}[./-]\d{4}))',ad,re.I)
        if found:
            facts['deadline']=found[1]
    deadline=parse_date(facts.get('deadline'))
    start=parse_date(facts.get('start'))
    for key in ('schedule','start','deadline'):
        if not facts.get(key):
            continue
        if key=='schedule' and re.search('social gatherings|visits to our headquarters',facts[key],re.I):
            facts[key]=None
    grad=next((d for line in cv.splitlines() if 'expected completion:' in line.lower()
               if (d:=parse_date(line.lower().split('expected completion:')[1]))),None)
    flags=[]
    block=False
    summer='afslutter din kandidatuddannelse til sommer' in low
    if summer:
        year=deadline.year if deadline and deadline.month<=6 else None
        if not year or not grad or grad.year!=year or grad.month>8:
            block=bool(year and grad and (grad.year,grad.month)>(year,8))
            flags.append(f'Laurea prevista {grad:%m/%Y} oltre estate {year}' if block else 'Verifica finestra di laurea estiva')
    if cat=='graduate program' and start and (not grad or (grad.year,grad.month)>=(start.year,start.month)):
        flags.append('Verifica conseguimento MSc prima della data di inizio')
    if flags:
        for r in rows:
            if re.search(r'kandidatuddannelse|graduate with an msc|finishing your studies|master.s degree',r['job_quote'],re.I):
                r.update(esito='incompatibile' if block else 'incerto',assessment=flags[0])
    required=[r for r in rows if r['weight']=='obbligatorio' and r['type']!='logistica']
    if block or any(r['esito']=='incompatibile' for r in required):
        eligibility='incompatibile'
    elif flags or discarded or not required or any(r['esito']=='incerto' for r in required):
        eligibility='da verificare'
    else:
        eligibility='compatibile'
    logistics=[r['esito'] for r in rows if r['type']=='logistica']
    status='incompatibile' if 'incompatibile' in logistics else ('compatibile' if logistics and all(x=='soddisfatto' for x in logistics) else 'da confermare')
    tech=[r for r in rows if r['type']=='tecnico']
    hit=sum(r['esito']=='soddisfatto' for r in tech)
    if eligibility=='incompatibile' or status=='incompatibile' or v['technical_priority']=='bassa':
        priority='bassa'
    elif eligibility!='compatibile' or ('full-time' in low and status!='compatibile') or not rows:
        priority='da verificare'
    elif v['technical_priority']=='alta' or (cat=='student job' and all(r['esito']=='soddisfatto' for r in rows if r['type']!='logistica')):
        priority='alta'
    else:
        priority=v['technical_priority']
    if flags:
        v['summary']=' | '.join(flags)+'. Controllare il requisito accademico prima di candidarsi.'
    v.update(priority=priority,eligibility=eligibility,logistics=status,technical_count=f'{hit}/{len(tech)}' if tech else 'n/d',
             deadline_iso=deadline.isoformat() if deadline else '',flags=flags,version=4)
