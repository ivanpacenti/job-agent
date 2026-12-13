"""Command line entry point."""
import argparse
import json
import os
import sqlite3
import subprocess
from pathlib import Path
import httpx
from .config import ROOT,provider

def arguments():
    parser=argparse.ArgumentParser(prog='job-agent',description='Job Agent 6 | candidature locali')
    parser.add_argument('--version',action='version',version='6.0.0')
    commands=parser.add_subparsers(dest='cmd',required=True)
    def cmd(name,help_text):
        return commands.add_parser(name,help=help_text)
    m=cmd('migrate','Importa una copia della V5')
    m.add_argument('source',type=Path)
    m.add_argument('--dry-run',action='store_true')
    cmd('doctor','Verifica configurazione e dati locali')
    cmd('init','Crea un database vuoto')
    for name in ('fetch','run','match'):
        p=cmd(name,dict(fetch='Importa annunci',run='Importa e valuta',match='Valuta offerte presenti')[name])
        if name!='match':
            group=p.add_mutually_exclusive_group()
            group.add_argument('--skip-mail',action='store_true')
            group.add_argument('--eml',type=Path,nargs='+')
            group.add_argument('--replay',type=Path)
            p.add_argument('--web',action='store_true',help='Abilita ricerca a pagamento')
            p.add_argument('--limit',type=int,default=10)
        if name!='fetch':
            p.add_argument('ids',nargs='*')
            p.add_argument('--category',choices=['student','graduate','other','unknown'])
    cmd('pending','Visualizza annunci in attesa')
    cmd('approve','Accetta descrizioni controllate').add_argument('ids',nargs='+')
    a=cmd('add','Salva link LinkedIn e descrizione facoltativa')
    a.add_argument('url')
    a.add_argument('--title')
    a.add_argument('--company')
    a.add_argument('--text',type=Path)
    a.add_argument('--clipboard',action='store_true')
    cmd('dashboard','Mostra le valutazioni').add_argument('--priority',choices=['high','medium','low','review'])
    a=cmd('apply','Prepara documenti senza inviare')
    a.add_argument('ids',nargs='+')
    a.add_argument('--letter',action='store_true')
    a.add_argument('--refresh',action='store_true')
    a=cmd('verify','Controlli NLP locali')
    g=a.add_mutually_exclusive_group(required=True)
    g.add_argument('id',nargs='?')
    g.add_argument('--all',action='store_true')
    g.add_argument('--file',type=Path)
    g=a.add_mutually_exclusive_group()
    g.add_argument('--cv',action='store_true')
    g.add_argument('--letter',action='store_true')
    a.add_argument('--company',default='')
    a.add_argument('--job',type=Path)
    cmd('status','Stato locale delle candidature')
    cmd('submitted','Registra un invio già avvenuto, senza inviare').add_argument('id')
    return parser.parse_args()

def doctor():
    import importlib.util
    checks={}
    for module in ('sklearn','lxml','pypdf','reportlab','httpx'):
        checks[module]=importlib.util.find_spec(module) is not None
    for stage in ('extraction','matching','cv','letter'):
        name,model=provider(stage)
        print(stage,name,model)
        if name=='openai':
            checks['OPENAI_API_KEY presente']=bool(os.getenv('OPENAI_API_KEY','').strip())
    for item in ('profile/experience.txt','profile/profile.json','config/settings.toml'):
        checks[item]=(ROOT/item).is_file()
    path=ROOT/'data/jobs.db'
    checks['SQLite']=False
    if path.is_file():
        db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
        checks['SQLite']=db.execute('pragma quick_check').fetchone()[0]=='ok'
        print('Offerte',db.execute('select count(*) from jobs').fetchone()[0])
        db.close()
    for key,ok in checks.items():
        print('OK' if ok else 'VERIFICA',key)
    print('Nessuna chiamata ai provider.')
    return int(not all(checks.values()))

def run(a):
    cmd=a.cmd
    root=ROOT/'applications'
    if not (ROOT/'config/settings.toml').exists():
        raise ValueError('Avvia dalla directory di job-agent-v6')
    if cmd=='doctor':
        return doctor()
    if cmd=='migrate':
        from .persistence.migration import migrate
        migrate(a.source,ROOT,a.dry_run)
        return
    from .persistence.database import connect
    if cmd=='init':
        for name in ('profile','data','applications'):
            (ROOT/name).mkdir(exist_ok=True,mode=0o700)
        (ROOT/'data/jobs.db').touch(exist_ok=False)
        connect().close()
        return
    from .services import tracking
    if cmd=='submitted':
        return tracking.submitted(root,a.id)
    if cmd=='status':
        return tracking.status(root)
    if cmd=='verify':
        cv=(ROOT/'profile/experience.txt').read_text()
        if a.file:
            if not (a.cv or a.letter):
                raise ValueError('Specifica --cv o --letter')
            if a.cv:
                from .verification.cv import verify
            else:
                from .verification.letter import verify
            verify(a.file,cv,a.company,a.job.read_text() if a.job else '')
            return
        kind='cv' if a.cv else 'letter' if a.letter else 'both'
        return tracking.verify(root,a.id,kind,cv)
    db=connect()
    from .services.dashboard import profile,show
    if cmd=='dashboard':
        return show(db,{'high':'alta','medium':'media','low':'bassa','review':'da verificare'}.get(a.priority))
    from .services import pipeline
    from .ingestion.email_reader import collect
    from .ingestion.web import import_mail
    from .matching.analyzer import report
    if cmd=='add':
        from .ingestion.email_reader import job_id
        ident=job_id(a.url)
        if not ident:
            raise ValueError('Link LinkedIn non riconosciuto')
        text=subprocess.check_output(['pbpaste'],text=True).strip() if a.clipboard else a.text.read_text().strip() if a.text else ''
        if (a.clipboard or a.text) and not (text and a.title and a.company):
            raise ValueError('Servono testo, --company e --title')
        with db:
            db.execute("INSERT OR IGNORE INTO jobs(id,url) VALUES(?,?)",(ident,f'https://www.linkedin.com/jobs/view/{ident}/'))
            db.execute("""UPDATE jobs SET title=coalesce(?,title),company=coalesce(?,company)
                WHERE id=? AND coalesce(description,'')='' AND coalesce(fetch_status,'')!='closed'""",(a.title,a.company,ident))
            if text:
                row=db.execute('SELECT * FROM jobs WHERE id=?',(ident,)).fetchone()
                if not pipeline.save(db,row,dict(description=text,url=row['url']),'manual'):
                    raise ValueError('Record già completo o chiuso')
        print(ident)
        return
    if cmd in ('approve','pending'):
        return pipeline.pending(db,None if cmd=='pending' else a.ids)
    with httpx.Client(timeout=100,trust_env=False) as client:
        if cmd=='apply':
            from .services.applications import prepare
            cv,prefs=profile()
            path=ROOT/'profile/profile.json'
            contact=json.loads(path.read_text()) if path.exists() else {}
            if not all(contact.get(k) for k in ('phone','email')):
                print('Controlla i contatti in profile/profile.json')
            failed=False
            for ident in dict.fromkeys(a.ids):
                try:
                    prepare(db,ident,cv,prefs,contact,root,a.letter,a.refresh)
                except (ValueError,TypeError,KeyError,IndexError,httpx.HTTPError,OSError) as exc:
                    failed=True
                    print(ident,exc)
            return int(failed)
        if cmd in ('fetch','run'):
            if a.limit<1:
                raise ValueError('--limit deve essere positivo')
            if a.replay:
                pipeline.replay(db,a.replay)
            elif a.eml:
                collect(db,a.eml)
            elif not a.skip_mail:
                import_mail(db)
            if a.web:
                pipeline.web(db,client,a.limit)
            if cmd=='fetch':
                return
        ids=[j[0] for j in db.execute("SELECT id FROM jobs WHERE fetch_status='retrieved' AND trim(description)!=''")
             if not a.ids or j[0] in a.ids]
        if ids:
            cat={'student':'student job','graduate':'graduate program','other':'altro','unknown':'da verificare'}.get(a.category)
            report(db,client,ids=ids,selected=cat)
        else:
            print('Nessuna descrizione disponibile')
        show(db)

def main():
    try:
        return run(arguments())
    except (ValueError,OSError,sqlite3.Error,httpx.HTTPError,subprocess.CalledProcessError) as error:
        print('Errore:',error)
        return 1
