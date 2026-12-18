"""Explicit human approval and optional assisted entry. Never clicks Submit."""
import argparse
from contextlib import closing
import json
import sqlite3

from .config import ROOT
from .services import approval
from .persistence.reviews import profile
from .services.forms import application_url, attach, fill, remaining


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('id')
    parser.add_argument('--fill',action='store_true')
    parser.add_argument('--attach',action='store_true',help='Carica CV e cover letter approvati. Il portale può riceverli subito.')
    args=parser.parse_args()
    if args.attach and not args.fill:
        parser.error('--attach richiede --fill')
    with closing(sqlite3.connect((ROOT/'data/jobs.db').as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        row=db.execute('SELECT * FROM jobs WHERE id=?',(args.id,)).fetchone()
        if not row:
            parser.error('Offerta assente')
        job=dict(row)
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
        url=application_url(job.get('source_url') or job.get('url') or '')
        contact=json.loads((ROOT/'profile/profile.json').read_text())
        values=dict(name=cv.splitlines()[0].strip(),phone=contact['phone'],email=contact['email'])
        md=(version/'internal/CV.md').read_text()
        if not all(x.strip() and x.casefold() in md.split('## ',1)[0].casefold() for x in values.values()):
            raise ValueError('I contatti non coincidono con il CV')
        parts=values['name'].split()
        if len(parts)==2:
            values.update(first=parts[0],last=parts[1])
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
        browser=pw.chromium.launch(headless=False)
        page=browser.new_page()
        page.goto(url,wait_until='domcontentloaded',timeout=30000)
        from playwright.sync_api import Error
        try:
            page.locator('form').first.wait_for(timeout=10000)
            if approval.require_approval(dest)!=token:
                raise ValueError('Versione cambiata')
            print('Compilati',fill(page,url,values,allow_empty=True))
            if args.attach:
                print('File selezionati, controlla sul portale',attach(page,url,dest,token))
            print('Campi obbligatori vuoti rilevati',remaining(page,url))
        except (Error,ValueError,OSError) as exc:
            print('Automazione interrotta. Verifica manualmente i campi e gli allegati.',str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
        input('Controlla tutti i dati e i PDF. Solo tu puoi inviare. Premi Invio per chiudere. ')


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError,sqlite3.Error) as exc:
        raise SystemExit(f'Approvazione interrotta: {exc}') from None
