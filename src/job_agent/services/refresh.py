"""Dashboard batches. Check estimated spend before each paid request."""
from contextlib import closing
import json
import os
import time
import httpx

from job_agent.config import ROOT
from job_agent.persistence.database import connect
from job_agent.persistence.jobs import save
from job_agent.persistence.reviews import cached, category, profile
from job_agent.providers.metrics import usage
from job_agent.matching.analyzer import review
from job_agent.ingestion.web import import_mail, search
from job_agent.shortlist import BOARDS, discover


class StopBatch(Exception):
    pass


class BudgetClient(httpx.Client):
    def __init__(self, budget, **kwargs):
        super().__init__(timeout=180,trust_env=False,**kwargs)
        self.budget = budget
        self.spent = 0

    def post(self,url,**kwargs):
        if not url.startswith('https://api.openai.com/'):
            return super().post(url,**kwargs)
        if self.spent >= self.budget:
            raise StopBatch('Soglia di spesa raggiunta')
        if kwargs['json']['model']!='gpt-5.4-mini':
            raise StopBatch('Prezzo non disponibile per questo modello')
        try:
            response = super().post(url,**kwargs)
            if not response.is_success:
                raise StopBatch(f'OpenAI HTTP {response.status_code}')
            body = response.json()
            if url.endswith('/responses'):
                u = body['usage']
                cached_tokens = (u.get('input_tokens_details') or {}).get('cached_tokens',0)
                cost = sum(x['type']=='web_search_call' for x in body['output'])*.01
                cost += ((u['input_tokens']-cached_tokens)*.75+cached_tokens*.075+u['output_tokens']*4.5)/1e6
                with (ROOT/'data/dashboard-web.jsonl').open('a') as log:
                    log.write(json.dumps(dict(provider='openai',estimated_usd=cost))+'\n')
            else:
                cost = usage('openai','gpt-5.4-mini',body)['estimated_usd']
            self.spent += cost
        except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError,OSError) as exc:
            raise StopBatch('Costo non verificabile, esecuzione sospesa') from exc
        return response


def history(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v4_search'").fetchone():
        return {}
    result = {}
    for ident,ts,payload in db.execute('SELECT id,ts,payload FROM v4_search'):
        try:
            item = json.loads(payload)
            if isinstance(item,dict):
                result[str(ident)] = (ts,item)
        except (TypeError,ValueError):
            pass
    return result


def diagnosis(job, past):
    if job['fetch_status']=='closed':
        return 'Annuncio chiuso',None
    if (job['description'] or '').strip():
        return 'Valutazione mancante o non aggiornata',None
    if not all((job[k] or '').strip() not in ('','?') for k in ('company','title')):
        return 'Azienda o titolo assente',None
    ts,r = past.get(str(job['id']),(0,{}))
    if r.get('status')=='review':
        if (job['title']==r.get('title') and job['company']==r.get('company')
                and r.get('description') and r.get('url') and str(job['id'])==str(r.get('id'))):
            return 'Verifica la fonte prima di approvare',dict(url=r['url'],text=r['description'])
        return 'Corrispondenza da ricontrollare',None
    if ts and ts+86400>time.time():
        return 'Ultima ricerca senza conferma. Riprova dopo 24 ore',None
    return '',None


def approve(db,job):
    _,candidate = diagnosis(job,history(db))
    if not candidate or not save(db,job,dict(description=candidate['text'],url=candidate['url']),'manual'):
        raise ValueError('Descrizione non disponibile o già aggiornata')
    return 'Descrizione approvata'


def enrich(db,client,row):
    key = os.getenv('OPENAI_API_KEY','').strip()
    if not key:
        raise StopBatch('OPENAI_API_KEY mancante')
    result = {k:row[k] for k in ('id','title','company')}
    search(client,dict(row),key,result)
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS v4_search(id TEXT PRIMARY KEY, ts INTEGER, payload TEXT)')
        db.execute('INSERT OR REPLACE INTO v4_search VALUES(?,?,?)',(row['id'],int(time.time()),json.dumps(result)))
    if result['status']=='verified':
        save(db,row,result,'web')
    return result['status']


def batch(action,budget,hidden,update):
    start = time.monotonic()
    counts = {}
    errors = []
    with closing(connect()) as db, BudgetClient(budget) as client:
        def progress(stage,done,total):
            update(dict(stage=stage,done=done,total=total,usd=round(client.spent,6),
                        elapsed=int(time.monotonic()-start),errors=errors[-5:],counts=dict(counts)))
        if action=='sync':
            progress('Ashby e Apple Mail',0,1)
            before = db.execute('SELECT count(*) FROM jobs').fetchone()[0]
            direct = discover(client,BOARDS)
            with db:
                db.executemany("""INSERT OR IGNORE INTO jobs(id,title,company,description,source_url,source_meta,fetch_status)
                                  VALUES(?,?,?,?,?,?,'retrieved')""",direct)
            try:
                import_mail(db)
            except Exception as exc:
                errors.append('Apple Mail: '+type(exc).__name__)
            counts['nuove'] = db.execute('SELECT count(*) FROM jobs').fetchone()[0]-before
        cv,prefs = profile()
        phases = ['web','all'] if action=='sync' else [action]
        for phase in phases:
            web = phase=='web'
            stage = 'Ricerca web' if web else 'Matching'
            past = history(db)
            rows = []
            for row in db.execute('SELECT * FROM jobs ORDER BY id'):
                if str(row['id']) in hidden:
                    continue
                if web:
                    if not diagnosis(row,past)[0]:
                        rows.append(row)
                elif row['fetch_status']=='retrieved' and (row['description'] or '').strip() and not cached(db,row,cv,prefs):
                    rows.append(row)
            if not web and rows and not cv:
                raise ValueError('Profilo assente')
            progress(stage,0,len(rows))
            for i,row in enumerate(rows):
                try:
                    if web:
                        label = enrich(db,client,row)
                    else:
                        review(db,client,row,category(row['title'],row['description']),cv,prefs)
                        label = 'valutate'
                except StopBatch as exc:
                    progress(stage,i,len(rows))
                    return str(exc)
                except (ValueError,KeyError,TypeError,IndexError,httpx.HTTPError,OSError) as exc:
                    label = 'errori'
                    errors.append(str(row['id'])+' · '+type(exc).__name__)
                counts[label] = counts.get(label,0)+1
                progress(stage,i+1,len(rows))
    return 'Conclusa con errori' if errors else 'Elaborazione conclusa'
