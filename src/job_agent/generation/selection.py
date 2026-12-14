"""Role-aware selection. Only profile bullets can supply candidate facts."""
import re
from collections import Counter
from io import BytesIO

from pypdf import PdfReader
from job_agent.nlp.retrieval import skills


def terms(text):
    # React Native alone does not demonstrate React web experience or vice versa.
    text, count = re.subn(r'\breact[ -]native\b', '', text, flags=re.I)
    return skills(text) | ({'react native'} if count else set())


def role_family(title):
    for family,pattern in [('mobile',r'mobile|android|ios|flutter|react native'),
                           ('frontend',r'front[ -]?end|user interface'),
                           ('platform',r'platform|devops|infrastructure|sre')]:
        if re.search(r'\b(?:'+pattern+r')\b',title,re.I):
            return family
    return 'general'


def brief(job, ev, work, focus, ranked):
    ad = job['description']
    family=role_family(job['title'])
    signals={'mobile':r'flutter|mobile|android|ios|push notifications|firebase cloud messaging',
             'frontend':r'web application|react(?! native)|angular|frontend|typescript',
             'platform':r'pipelines?|kubernetes|docker|cloudfront|deployment|infrastructure|ci/cd'}
    required = re.split(r'(?im)^\s*(?:nice to have|bonus|preferred qualifications)\s*:?\s*$',ad)[0]
    needed = terms(job['title']+' '+ad)
    essential = terms(required)
    weights = Counter()
    central = set(terms(job['title']))
    for point in focus:
        primary = point.get('weight') == 'primary'
        if primary:
            central.update(terms(point['quote']) & needed)
        for ref in point['sources']:
            weights[ref] = max(weights[ref], (6 if primary else 3 if point.get('weight')=='core' else 1)
                               * (1 if point.get('direct') else .55))
    priority = {}
    coverage = {}
    for ref, row in ev.items():
        text = row['text']
        if (not row['bullet'] or row['kind'] not in ('work','project')
                or row['context'] in ('theory','aspiration')):
            continue
        bonus=0
        if family in signals and re.search(r'\b(?:'+signals[family]+r')\b',text,re.I):
            bonus=5
            if family=='mobile' and re.search(r'flutter|mobile application|mobile app',text,re.I):
                bonus+=9
        hits = terms(text) & needed
        coverage[ref] = hits
        priority[ref] = (bonus + weights[ref] + 4*len(hits & central) + 2*len((hits-central) & essential) + .5*len(hits-essential-central)
                         + (2/(1+ranked.index(ref)) if ref in ranked else 0))
    order = sorted(priority,key=priority.get,reverse=True)
    recent = [r for r in order if ev[r]['entry'] in work[:2] and priority[r]>0]
    projects = [r for r in order if ev[r]['kind']=='project' and priority[r]>=2 and (weights[r] or coverage[r] & essential)
                and not re.match(r'Studied\b',ev[r]['text'],re.I)]
    lead = (recent or projects or [None])[0]
    if lead and priority[lead]<2 and not weights[lead]:
        lead = None
    if family=='mobile':
        mobile=[r for r in recent if re.search(r'\b(?:mobile|flutter|android|ios)\b',ev[r]['text'],re.I)]
        if mobile:
            lead=mobile[0]
            # A web project needs a second relevant capability to justify mobile space.
            overlap={}
            for r in projects:
                overlap.setdefault(ev[r]['entry'],set()).update(coverage[r] & essential)
            projects=[r for r in projects if re.search(signals[family],ev[r]['text'],re.I)
                      or len(overlap[ev[r]['entry']])>=2]
    if projects and (not lead or priority[projects[0]] > priority[lead]+3):
        lead = projects[0]
    return dict(family=family,lead=lead,project=projects[0] if projects else None,
                priority=priority,core=sorted(central & coverage.get(lead,set())),
                suggested=[r for r in order if priority[r]>0][:14])


def enrich(plan, ev, guide):
    """Rescue omitted, verbatim evidence only. Normal CV validation runs afterwards."""
    bullets = list(plan['bullets'])
    for ref in dict.fromkeys((guide['lead'],guide['project'])):
        if not ref:
            continue
        row = ev[ref]
        text = row['text'].strip()
        core = set(guide['core']) if ref==guide['lead'] else set()
        if any(ref in b['sources'] and core <= terms(b['text']) for b in bullets):
            continue
        if ref!=guide['lead'] and row['kind']=='project' and any(
                any(ev.get(k,{}).get('entry')==row['entry'] for k in b['sources']) for b in bullets):
            continue
        if (len(text.split())<=36 and len(text)<=260 and row['context'] in ('work','academic','personal')
                and not re.search(r'@|https?://|^#|\bL\d+\b|\bI\b',text)):
            bullets.append(dict(text=text,sources=[ref]))
    return dict(plan,bullets=bullets)


def layouts(audit, ev, work, guide):
    """Keep recent employers. Trim the weakest remaining bullet across all entries."""
    scores = guide['priority']
    core = set(guide['core'])
    rows = []
    for item in audit:
        if item['kind']!='bullets':
            continue
        refs = set(item['evidence'])
        owner = ev[next(iter(refs))]['entry']
        text = item['text']
        tokens=set(re.findall(r'\w{3,}',text.casefold()))-{'and','the','for','with','using'}
        score=max(scores.get(r,0) for r in refs)+3*len(core & terms(text))
        rows.append((score,owner,text,refs,tokens))
    kept=[]
    counts=Counter()
    for row in sorted(rows,key=lambda x:x[0],reverse=True):
        score,owner,text,refs,tokens=row
        cap=6 if owner in work[:2] else 2 if ev[owner]['kind']=='project' else 1
        if counts[owner]>=cap:
            continue
        if any(o==owner and (text==t or refs==ids or
               len(tokens & words)/max(1,len(tokens | words))>=.65)
               for _,o,t,ids,words in kept):
            continue
        counts[owner]+=1
        kept.append(row)
    while kept:
        selected={}
        for _,owner,text,_,_ in kept:
            selected.setdefault(owner,[]).append(text)
        yield selected
        # Sacrifice optional detail before losing a second recent work example.
        def protected(i):
            owner=kept[i][1]
            if owner in work[:2]:
                return counts[owner]<=2
            return ev[owner]['kind']=='project' and counts[owner]==1
        for i in sorted(reversed(range(len(kept))),key=protected):
            owner=kept[i][1]
            if owner not in work[:2] or counts[owner]>1:
                counts[owner]-=1
                kept.pop(i)
                break
        else:
            return


def extraction_report(pdf, md, guide):
    pages=PdfReader(BytesIO(pdf)).pages
    text=' '.join(' '.join(p.extract_text() or '' for p in pages).split())
    headings=['Experience','Technical Skills','Education']
    missing=[h for h in headings if h not in text]
    # Check the final PDF against the visible body, including reading order.
    def normalized(value):
        return ''.join(re.findall(r'[a-z0-9]+',value.casefold()))
    if normalized(md) != normalized(text):
        raise ValueError('Estrazione PDF diversa dal CV. Controllare testo e ordine delle sezioni.')
    if len(pages)!=1 or missing:
        raise ValueError('PDF CV non leggibile o sezioni mancanti')
    body=md.split('## Experience\n',1)[1].split('## Technical Skills',1)[0]
    return dict(pages=len(pages), headings=headings, characters=len(text),
                missing_in_experience=sorted(set(guide['core'])-terms(body)),
                missing_in_pdf=sorted(set(guide['core'])-terms(text)))
