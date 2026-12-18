"""Explicit human approval and optional assisted entry. Never clicks Submit."""
import argparse
from contextlib import closing
import json
import sqlite3
import re

from .config import ROOT
from .services import approval
from .services.browser import launch
from .persistence.reviews import profile
from .services.forms import destination, attach, fill, remaining, wait_ready, diagnostics


def linkedin_url(value):
    value = value.strip()
    if not value.startswith('https://'):
        value = 'https://' + value
    match = re.fullmatch(r'https://(?:[a-z]{2,3}\.)?linkedin\.com/in/([\w%-]+)/?(?:[?#].*)?', value, re.I)
    return 'https://www.linkedin.com/in/'+match[1]+'/' if match else ''


def extras(contact, md, path):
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
    if not normalized:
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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('id')
    parser.add_argument('--fill',action='store_true')
    parser.add_argument('--inspect',action='store_true',help='Esamina solo i campi senza leggere il profilo o compilare')
    parser.add_argument('--attach',action='store_true',help='Carica CV e cover letter approvati. Il portale può riceverli subito.')
    parser.add_argument('--site',metavar='HTTPS_URL',help='Pagina di candidatura sul dominio originale da verificare prima di APPROVO')
    parser.add_argument('--location',help='Città e paese per questa candidatura')
    parser.add_argument('--linkedin',help='URL LinkedIn per questa candidatura')
    parser.add_argument('--motivation',action='store_true',help='Inserisci una risposta motivazionale prima di approvare')
    args=parser.parse_args()
    if (args.linkedin or args.location or args.motivation) and not args.fill:
        parser.error('I dati della candidatura richiedono --fill')
    if args.inspect and (args.fill or args.attach):
        parser.error('--inspect non consente compilazione o allegati')
    if args.site and not (args.fill or args.inspect):
        parser.error('--site richiede --fill o --inspect')
    if args.attach and not args.fill:
        parser.error('--attach richiede --fill')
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
    if args.fill:
        url=destination(stored,args.site)
        contact=json.loads((ROOT/'profile/profile.json').read_text())
        values=dict(name=cv.splitlines()[0].strip(),phone=contact['phone'],email=contact['email'])
        md=(version/'internal/CV.md').read_text()
        if not all(x.strip() and x.casefold() in md.split('## ',1)[0].casefold() for x in values.values()):
            raise ValueError('I contatti non coincidono con il CV')
        if args.linkedin:
            contact['linkedin']=linkedin_url(args.linkedin)
            if not contact['linkedin']:
                parser.error('URL LinkedIn non valido')
        if args.location:
            contact['location']=args.location
            contact['city']=args.location.split(',')[0].strip()
        values.update(extras(contact,md,ROOT/'profile/linkedin.txt'))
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
        motivation = input('Incolla la risposta motivazionale su una riga, Invio per saltare. ').strip() if args.motivation else ''
        if args.attach:
            print('Con APPROVO autorizzi anche il caricamento immediato di CV e cover letter. Nessun invio automatico.')
        print('Dati da condividere con il portale',url,values)
        from playwright.sync_api import sync_playwright
    answer=input('Dopo aver letto i PDF e verificato i dati, scrivi APPROVO oppure RIFIUTO. Invio annulla: ')
    if answer not in ('APPROVO','RIFIUTO'):
        return
    approval.decide(dest,token,answer=='APPROVO')
    if not args.fill or answer!='APPROVO':
        return
    with sync_playwright() as pw:
        browser=launch(pw,headless=False)
        page=browser.new_page()
        page.goto(url,wait_until='domcontentloaded',timeout=30000)
        from playwright.sync_api import Error
        attach_pending=args.attach
        while not page.is_closed():
            try:
                print('Attendo i campi del modulo, fino a 45 secondi...', flush=True)
                wait_ready(page,url)
                if approval.require_approval(dest)!=token:
                    raise ValueError('Versione cambiata')
                print('Compilati',fill(page,url,values,allow_empty=True))
                if attach_pending:
                    attach_pending=False
                    print('File selezionati, controlla sul portale',attach(page,url,dest,token))
                if motivation:
                    from .services.forms import fill_motivation
                    print('Risposta motivazionale',fill_motivation(page,url,job['company'],motivation))
                print('Campi obbligatori vuoti rilevati',remaining(page,url))
            except (Error,ValueError,OSError) as exc:
                print('Automazione interrotta.',str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
            if page.is_closed():
                break
            print('Diagnostica',diagnostics(page,url))
            if input('Verifica i dati e gli allegati. Invio manuale sul sito. Scrivi RIPROVA per i campi vuoti oppure premi Invio per chiudere. ').strip()!='RIPROVA':
                break
            if args.attach and not attach_pending:
                print('Per evitare doppi caricamenti, il nuovo tentativo riguarda solo i contatti.')


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError,sqlite3.Error) as exc:
        raise SystemExit(f'Approvazione interrotta: {exc}') from None
