"""Non-destructive versioned folders and extractive source reports."""
from pathlib import Path
from datetime import datetime,date
import json,re,shutil
from sklearn.metrics.pairwise import cosine_similarity
from job_agent.nlp.retrieval import model,sentences

def safe(s):
    name=re.sub(r'[\x00-\x1f/\\:*?"<>|]+',' ',str(s))
    return ' '.join(name.split()).strip('. ')[:70] or 'Senza nome'

def folder_for(root,j,when):
    base=root/(safe(j['company'])+' - '+safe(j['title']))
    base.mkdir(exist_ok=True,parents=True,mode=0o700)
    for version in range(1,10000):
        name=when.strftime('%Y-%m-%d alle %H.%M.%S')+(f' ({version})' if version>1 else '')
        out=base/name
        try:
            out.mkdir(mode=0o700)
            return out
        except FileExistsError:
            continue
    raise FileExistsError('Troppe versioni')

def publication(j):
    meta=j.get('source_meta') or {}
    if isinstance(meta,str):
        try:
            meta=json.loads(meta)
        except ValueError:
            meta={}
    for source in [j,meta]:
        if not isinstance(source,dict):
            continue
        for k in ('datePosted','date_posted','published_at','published_date','publication_date'):
            try:
                return date.fromisoformat(str(source.get(k))[:10]).isoformat(),k
            except ValueError:
                pass
    return 'Non disponibile',''

def extracts(j):
    ad=j['description'] or ''
    lines=[x for x in sentences(ad) if 42<len(x)<650 and not re.search(r'cookie|privacy policy|equal opportunity|@|https?://',x,re.I)]
    if not lines:
        return [],[]
    bank=model()
    try:
        vectors=bank.fit_transform(lines)
    except ValueError:
        return [],[]
    def ranked(query,indices,n):
        sims=cosine_similarity(bank.transform([query]),vectors)[0]
        ids=[]
        for i in sorted(indices,key=lambda x:-sims[x]):
            if ids and cosine_similarity(vectors[i],vectors[ids]).max()>.65:
                continue
            ids.append(i)
            if len(ids)==n:
                break
        return ids
    company=j['company'] or ''
    candidates=[i for i,s in enumerate(lines) if company and company.lower() in s.lower() and
        re.search(r'\b(we|our|employees|clients|people|team|business|company|provides|products|customers|technology|medarbejdere|kunder|virksomhed|vi|vores)\b',s,re.I)]
    org=ranked(company+' employees customers products industry clients services team',candidates,2)
    role=ranked((j['title'] or '')+' responsibilities tasks develop build experience skills requirements work team role qualifications opgaver erfaring arbejde udvikle',set(range(len(lines)))-set(org),4)
    return [lines[i] for i in sorted(org)],[lines[i] for i in sorted(role)]

def dossier(out,j,v,when,legacy=False):
    j=dict(j)
    org,role=extracts(j)
    try:
        meta=json.loads(j.get('source_meta') or '{}')
    except (ValueError,TypeError):
        meta={}
    if isinstance(meta,dict) and isinstance(meta.get('company_description'),str) and meta['company_description'].strip():
        org.insert(0,meta['company_description'][:800])
    published,field=publication(j)
    facts=v.get('facts') or {}
    record=dict(company=j['company'],title=j['title'],id=j['id'],source=j.get('source_url'),linkedin=j.get('url'),
                publication=published,publication_field=field,created=when.isoformat(timespec='seconds'),
                created_from='original folder, local clock' if legacy else 'local generation',facts=facts)
    (out/'Job.json').write_text(json.dumps(record,ensure_ascii=False,indent=2))
    (out/'Job_Description.txt').write_text(j['description'] or '')
    lines=[f"# {j['company']} | {j['title']}",'## Date e fonti','- Pubblicazione: '+published,
           '- Creazione CV: '+record['created']+(' (dalla cartella originale, fuso non registrato)' if legacy else ''),
           '- Scadenza: '+str(v.get('deadline_iso') or facts.get('deadline') or 'Non disponibile'),
           '- Fonte: '+str(j.get('source_url') or 'Non disponibile'),'- LinkedIn: '+str(j.get('url') or 'Non disponibile')]
    for k,label in [('location','Sede'),('schedule','Orario'),('work_mode','Modalità'),('start','Inizio'),('languages','Lingue')]:
        val=facts.get(k) or (j.get('email_location') if k=='location' else None)
        if val:
            lines.append('- '+label+': '+str(val))
    for title,items in [('Azienda e team',org),('Ruolo e attività',role),('Requisiti',list(dict.fromkeys(r['job_quote'] for r in v.get('requirements',[]) if r.get('job_quote') and r.get('weight')=='obbligatorio'))[:6])]:
        lines+=['## '+title,*(['- '+s for s in items] or ['Informazioni insufficienti nella fonte disponibile.'])]
    lines+=['Sintesi estrattiva nella lingua originale. Il testo completo salvato nel database è in Job_Description.txt.']
    if legacy:
        lines+=['Per questo archivio storico la fonte è il record attuale del database. Potrebbe essere cambiato dopo la generazione.']
    (out/'Offerta.md').write_text('\n\n'.join(lines)+'\n')

def audits(out,cv,j):
    from job_agent.verification import cv as verify_cv, letter as verify_letter
    files=[('CV.md',verify_cv),('Cover_letter.txt',verify_letter),('Motivation.txt',verify_letter)]
    for name,module in files:
        if (out/name).is_file():
            module.verify(out/name,cv,j['company'],j['description'])
