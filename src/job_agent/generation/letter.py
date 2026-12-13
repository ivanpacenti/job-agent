import hashlib,json,os
from job_agent.config import ROOT
import httpx
from job_agent.config import prompt
from job_agent.providers.schema import obj,STRING
from job_agent.providers.gateway import gateway
from job_agent.generation.pdf import letter_pdf
PROVIDER,MODEL,ask=gateway('letter')

def write_letter(items,j,md,cv,folder):
    short=any('300 parole' in x for x in items)
    task='Write a first-person motivation response without salutation, maximum 270 words, explaining suitability and contribution.' if short else 'Write only the body of an English cover letter, 160-240 words, no heading, greeting or signature.'
    instruction=task+prompt('letter')
    payload=dict(company=j['company'],role=j['title'],ad=j['description'],cv=md[md.index('## '):])
    digest=hashlib.sha256(json.dumps([instruction,payload,MODEL,PROVIDER],sort_keys=True).encode()).hexdigest()
    folder_cache=ROOT/'data/cache/letters'
    key=folder_cache/(digest+'.json')
    if key.is_file():
        response=json.loads(key.read_text())
    else:
        with httpx.Client(trust_env=False,timeout=120) as client:
            response=ask(client,instruction,obj({'body':STRING}),payload)
    body=response['body'].strip()
    if not body or len(body.split())>300:
        raise ValueError('Lettera vuota o troppo lunga. CV salvato.')
    if not key.exists():
        folder_cache.mkdir(mode=0o700,parents=True,exist_ok=True)
        tmp=key.with_suffix(f'.{os.getpid()}.tmp')
        tmp.write_text(json.dumps(response))
        tmp.replace(key)
    if not short:
        body='Dear Hiring Team,\n\n'+body+'\n\nKind regards,\n'+cv.splitlines()[0].title()
    name='Motivation' if short else 'Cover_letter'
    (folder/(name+'.txt')).write_text(body)
    (folder/(name+'.pdf')).write_bytes(letter_pdf(body))
    return name
