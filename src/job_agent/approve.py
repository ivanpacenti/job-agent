"""Assisted entry without an approval prompt when --fill is used. Never clicks Submit."""
import argparse
from contextlib import closing
import json
import sqlite3
import re

from .config import ROOT
from .services import approval
from .services.browser import launch
from .persistence.reviews import profile
from .services.forms import destination, fill, wait_ready, diagnostics


def linkedin_url(value):
    value = value.strip()
    if not value.startswith('https://'):
        value = 'https://' + value
    match = re.fullmatch(r'https://(?:[a-z]{2,3}\.)?linkedin\.com/in/([\w%-]+)/?(?:[?#].*)?', value, re.I)
    return 'https://www.linkedin.com/in/'+match[1]+'/' if match else ''


def extras(contact, md, path, *, prompt=True):
    result = {}
    lines = md.split('## ',1)[0].splitlines()
    location = contact.get('location') or contact.get('city')
    if not location:
        location = next((line.split('|')[0].strip() for line in lines[1:] if '|' in line), '')
    if isinstance(location,str) and location.strip() and '@' not in location and not any(c.isdigit() for c in location):
        result['location'] = location.strip()
    link = contact.get('linkedin') or contact.get('linkedin_url') or contact.get('linkedIn')
    normalized = linkedin_url(link) if isinstance(link,str) else ''
    if not normalized and path.is_file():
        normalized = linkedin_url(path.read_text().strip())
    if not normalized and prompt:
        while True:
            raw = input('URL del profilo LinkedIn (salvato localmente, Invio per saltare) ').strip()
            if not raw:
                break
            normalized = linkedin_url(raw)
            if normalized:
                path.write_text(normalized)
                path.chmod(0o600)
                break
            print('Formato richiesto https://www.linkedin.com/in/nome-profilo/')
    if normalized:
        result['linkedin'] = normalized
    return result


def inspect_form(url):
    """No profile, approval, form edits or uploads."""
    from playwright.sync_api import sync_playwright, Error
    with sync_playwright() as pw:
        browser = launch(pw,headless=True)
        page = browser.new_page(service_workers='block')
        try:
            page.goto(url, wait_until='domcontentloaded', timeout=30000)
            wait_ready(page,url,timeout=20)
        except (Error,ValueError) as exc:
            print('Verifica incompleta',str(exc) if isinstance(exc,ValueError) else type(exc).__name__)
        finally:
            if not page.is_closed():
                print('Diagnostica',diagnostics(page,url))
            browser.close()


def contacts(version,cv,args):
    contact=json.loads((ROOT/'profile/profile.json').read_text())
    values=dict(name=cv.splitlines()[0].strip(),phone=contact['phone'],email=contact['email'])
    md=(version/'internal/CV.md').read_text()
    if not all(x.strip() and x.casefold() in md.split('## ',1)[0].casefold() for x in values.values()):
        raise ValueError('I contatti non coincidono con il CV')
    if args.linkedin:
        contact['linkedin']=linkedin_url(args.linkedin)
        if not contact['linkedin']:
            raise ValueError('URL LinkedIn non valido')
    if args.location:
        contact['location']=args.location
        contact['city']=args.location.split(',')[0].strip()
    values.update(extras(contact,md,ROOT/'profile/linkedin.txt',prompt=False))
    github=contact.get('github') or contact.get('github_url') or ''
    if isinstance(github,str) and re.fullmatch(r'https://(?:www[.])?github[.]com/[A-Za-z0-9-]+/?',github):
        values['github']=github
    for key in ('city','country'):
        value=contact.get(key)
        if isinstance(value,str) and value.strip():
            values[key]=value.strip()
    if 'location' in values:
        values.setdefault('city',values['location'].split(',')[0].strip())
    parts=values['name'].split()
    if len(parts)==2:
        values.update(first=parts[0],last=parts[1])
    return values,md


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ids',nargs='*')
    from .batch_forms import PORTALS
    parser.add_argument('--portals',nargs='+',choices=PORTALS,help='Alterna le piattaforme selezionate con --top')
    parser.add_argument('--top',type=int,help='Prepara fino a N candidature attive con PDF')
    parser.add_argument('--no-ai',action='store_true',help='Salta le risposte automatiche')
    parser.add_argument('--fill',action='store_true')
    parser.add_argument('--inspect',action='store_true',help='Esamina solo i campi senza leggere il profilo o compilare')
    parser.add_argument('--attach',action='store_true',help='Carica CV e cover letter approvati. Il portale può riceverli subito.')
    parser.add_argument('--site',metavar='HTTPS_URL',help='Pagina di candidatura sul dominio originale da verificare prima della compilazione')
    parser.add_argument('--location',help='Città e paese per questa candidatura')
    parser.add_argument('--linkedin',help='URL LinkedIn per questa candidatura')
    parser.add_argument('--motivation',action='store_true',help='Inserisci una risposta motivazionale prima di approvare')
    args=parser.parse_args()
    if args.top is not None and (args.ids or not 1<=args.top<=20):
        parser.error('Usa --top da 1 a 20 oppure gli ID')
    if not args.ids and args.top is None:
        parser.error('Specifica almeno un ID o --top N')
    if (args.linkedin or args.location or args.motivation) and not args.fill:
        parser.error('I dati della candidatura richiedono --fill')
    if args.inspect and (args.fill or args.attach):
        parser.error('--inspect non consente compilazione o allegati')
    if args.site and not (args.fill or args.inspect):
        parser.error('--site richiede --fill o --inspect')
    if args.attach and not args.fill:
        parser.error('--attach richiede --fill')
    if args.portals and not args.top:
        parser.error('--portals richiede --top')
    if args.inspect and args.top:
        if args.site:
            parser.error('--site richiede un solo ID')
        from .batch_forms import inspect_many
        return inspect_many(args)
    if args.fill:
        if (args.top is not None or len(args.ids)>1) and (args.site or args.motivation):
            parser.error('--site e --motivation richiedono un singolo ID')
        from .batch_forms import run
        return run(args,contacts)
    if len(args.ids)!=1 or args.top is not None:
        parser.error('Serve --fill per il blocco')
    args.id=args.ids[0]
    with closing(sqlite3.connect((ROOT/'data/jobs.db').as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        row=db.execute('SELECT * FROM jobs WHERE id=?',(args.id,)).fetchone()
        if not row:
            parser.error('Offerta assente')
        job=dict(row)
    stored=job.get('source_url') or job.get('url') or ''
    if args.inspect:
        return inspect_form(destination(stored,args.site))
    cv,_=profile()
    dest,token=approval.review(ROOT/'applications',job,cv)
    version=approval.active(dest)
    if not (version/'internal/Source.json').exists():
        print('Bozza storica verificata dai file archiviati. Controlla i PDF prima di approvare.')
    print(job['company'],job['title'],version.name,token)
    for path in sorted((version/'current').glob('*.pdf')):
        print(path)
    print((version/'review/Verification_Quality.md').read_text())
    answer=input('Dopo aver letto i PDF e verificato i dati, scrivi APPROVO oppure RIFIUTO. Invio annulla: ')
    if answer not in ('APPROVO','RIFIUTO'):
        return
    approval.decide(dest,token,answer=='APPROVO')


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError,sqlite3.Error) as exc:
        raise SystemExit(f'Approvazione interrotta: {exc}') from None
