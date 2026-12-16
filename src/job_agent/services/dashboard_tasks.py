"""One FIFO worker per dashboard process. No outbound application submission."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from threading import Lock
from time import monotonic

import httpx

from job_agent.config import ROOT
from job_agent.persistence.database import connect
from job_agent.persistence.reviews import profile, category
from job_agent.services import tracking

BATCH = {'all7':'Analizza tutte','top7':'Prepara bozze','recover':'Recupero locale','boards':'Importa portali','top':'Prepara fino a 5 bozze','web':'Recupera descrizioni','all':'Analizza tutte','sync':'Aggiornamento completo'}
TITLES = {'assess7':'Analizza','direct':'Prepara bozza','draft7':'Prepara bozza',**BATCH,'import':'Importa da Apple Mail', 'match':'Analizza', 'generate':'Genera candidatura',
          'fresh':'Rigenera', 'submitted':'Registra invio', 'archive':'Archivia', 'restore':'Ripristina'}


def archived():
    folder = ROOT/'data/dashboard-archive'
    return {p.name for p in folder.glob('*') if p.name.isdigit()}


def costs():
    total = known = unknown = 0
    for path in (ROOT/'data/provider-calls.jsonl', ROOT/'data/dashboard-web.jsonl'):
        if not path.is_file():
            continue
        with path.open() as stream:
            for line in stream:
                try:
                    record = json.loads(line)
                    if record['provider'] != 'openai':
                        continue
                    total += float(record['estimated_usd'])
                    known += 1
                except (KeyError, TypeError, ValueError):
                    unknown += 1
    return dict(usd=round(total,6),calls=known,unknown=unknown)


def perform(action, ident):
    if action not in TITLES or (action != 'import' and not ident.isdigit()):
        raise ValueError('Azione non valida')
    with closing(connect()) as db:
        if action == 'import':
            from job_agent.ingestion.web import import_mail
            count = lambda: db.execute('SELECT count(*) FROM jobs').fetchone()[0]
            before = count()
            import_mail(db)
            return f'{count()-before} nuove offerte'
        row = db.execute('SELECT * FROM jobs WHERE id=?',(ident,)).fetchone()
        if not row:
            raise ValueError('Offerta assente')
        if action in ('archive','restore'):
            marker = ROOT/'data/dashboard-archive'/ident
            marker.parent.mkdir(exist_ok=True,mode=0o700)
            if action == 'archive':
                marker.touch()
            else:
                marker.unlink(missing_ok=True)
            return 'Vista aggiornata'
        output = ROOT/'applications'
        if action == 'submitted':
            if any((tracking.require(output,ident)/'internal'/name).exists() for name in ('Source.json','Quality.json')):
                from .approval import review
                review(output,dict(row),profile()[0])
            tracking.submitted(output,ident)
            return 'Registrazione locale completata'
        if row['fetch_status']!='retrieved' or not (row['description'] or '').strip():
            raise ValueError('Descrizione non disponibile')
        cv,prefs = profile()
        if not cv:
            raise ValueError('Profilo assente')
        if action=='assess7':
            from job_agent.editorial import run
            return run(db,row,cv,prefs,{},assess_only=True)
        if action == 'match':
            from job_agent.matching.analyzer import review
            with httpx.Client(timeout=120,trust_env=False) as client:
                _,mode = review(db,client,row,category(row['title'],row['description']),cv,prefs)
            return 'Valutazione '+mode
        from job_agent.services.applications import prepare
        contact = json.loads((ROOT/'profile/profile.json').read_text())
        if not all(contact.get(k) for k in ('phone','email')):
            raise ValueError('Completa i contatti in profile/profile.json')
        if action in ('direct','draft7'):
            from job_agent.editorial import run
            return run(db,row,cv,prefs,contact,direct_mode=action=="direct",regenerate=True)
        prepare(db,ident,cv,prefs,contact,output,letter=True,refresh=True,fresh=action=='fresh')
        return 'Nuova versione salvata'


class Tasks:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.lock = Lock()
        self.rows = []
        self.version = 0

    def snapshot(self):
        with self.lock:
            return dict(version=self.version, tasks=[dict(r) for r in self.rows])

    def enqueue(self,action,ident,budget=None):
        if not isinstance(action,str) or action not in TITLES or not isinstance(ident,str):
            raise ValueError
        if action in ('recover','boards'):
            budget = 0
        elif action in BATCH and (type(budget) not in (int,float) or not 0.01<=budget<=100):
            raise ValueError
        if (ident!='' if action in BATCH or action=='import' else not (ident.isascii() and ident.isdigit() and len(ident)<=64)):
            raise ValueError
        with self.lock:
            busy = [r for r in self.rows if r['state'] in ('in coda','in corso')]
            if len(busy)>=20 or any(r['id']==ident for r in busy):
                raise ValueError
            row = dict(id=ident,budget=budget,title=TITLES[action],state='in coda')
            self.rows = [row,*self.rows[:29]]
            self.pool.submit(self._run,row,action)

    def _run(self,row,action):
        with self.lock:
            row.update(state='in corso')
        start = monotonic()
        try:
            if action in BATCH:
                from .refresh import batch
                def notify(progress):
                    with self.lock:
                        row['progress'] = progress
                message = batch(action,row['budget'],archived(),notify)
                state = 'completata' if message=='Elaborazione conclusa' else 'da verificare'
            else:
                message = perform(action,row['id'])
                state = 'completata' 
        except (Exception,SystemExit) as exc:
            state = 'errore'
            from job_agent.editorial import ReviewFailure
            message = str(exc) if isinstance(exc, ReviewFailure) else str(exc)[:200] if isinstance(exc,(ValueError,SystemExit)) else type(exc).__name__
        with self.lock:
            row.update(state=state,message=message,seconds=round(monotonic()-start,1))
            self.version += 1
