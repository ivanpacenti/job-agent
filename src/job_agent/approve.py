"""Explicit human approval and optional assisted entry. Never clicks Submit."""
import argparse
from contextlib import closing
import json
import re
import sqlite3

from .config import ROOT
from .services import approval
from .persistence.reviews import profile


def application_url(url: str) -> str:
    match=re.fullmatch(r'https://jobs\.ashbyhq\.com/([a-zA-Z0-9_-]+)/([a-fA-F0-9-]{36})(?:/application)?/?',url)
    if not match:
        raise ValueError('Portale o URL non supportato. Compilazione manuale')
    return 'https://jobs.ashbyhq.com/'+match[1]+'/'+match[2]+'/application'


def fill(page, url: str, values: dict) -> list[str]:
    """Only unambiguous empty visible text fields in a single supported form."""
    if page.url!=url or application_url(url)!=url or page.locator('form').count()!=1:
        raise ValueError('Form non riconosciuto')
    if page.locator('iframe, input[type=password], [data-sitekey], [class*="captcha" i]').count():
        raise ValueError('Controllo di accesso o frame presente. Procedi manualmente')
    fields=[]
    for key, label, kinds in [('name','(?:full )?name',('text',)),
                              ('email','email(?: address)?',('text','email')),
                              ('phone','phone(?: number)?',('text','tel'))]:
        node=page.locator('form').get_by_label(re.compile('^'+label+r'\s*\*?$',re.I))
        if node.count()!=1 or not values.get(key) or not node.is_visible() or not node.is_editable():
            continue
        if not node.evaluate("e => e.tagName === 'INPUT'") or (node.get_attribute('type') or 'text') not in kinds:
            continue
        if page.url!=url:
            raise ValueError('Navigazione inattesa')
        if not node.input_value():
            node.fill(values[key], timeout=3000)
            fields.append(key)
    if not fields:
        raise ValueError('Nessun campo supportato vuoto. Procedi manualmente')
    return fields


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('id')
    parser.add_argument('--fill',action='store_true')
    args=parser.parse_args()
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
        page.locator('form').first.wait_for(timeout=10000)
        approval.require_approval(dest)
        print('Compilati',fill(page,url,values))
        input('Allega i PDF indicati, verifica le risposte e invia manualmente. Premi Invio per chiudere. ')


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError,sqlite3.Error) as exc:
        raise SystemExit(f'Approvazione interrotta: {exc}') from None
