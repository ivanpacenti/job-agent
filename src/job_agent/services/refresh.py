"""Dashboard batches. Check estimated spend before each paid request."""
from contextlib import closing
import json
from datetime import date
from urllib.parse import urlsplit
from .recovery import norm, city, CLOSED
import os
import time
import httpx

from job_agent.config import ROOT, SETTINGS
from job_agent.ingestion.feed_cache import FeedCache
from job_agent.persistence.database import connect
from job_agent.persistence.jobs import save
from job_agent.persistence.reviews import cached, profile
from job_agent.providers.metrics import RATES, usage
from job_agent.ingestion.web import import_mail, search
from job_agent.shortlist import BOARDS, discover as ashby, scores, exclusion, danish_required
from job_agent.ingestion.boards import collect, EXCLUDE
from job_agent.services.recovery import recover, trusted, duplicates, import_direct


def batch_error(ident, stage, exc):
    from job_agent.editorial import ReviewFailure
    if isinstance(exc, ReviewFailure):
        return f'{ident} · {stage} · {exc}'
    detail = type(exc).__name__
    if isinstance(exc, ValueError) and str(exc).strip():
        detail += ' · ' + ' '.join(str(exc).split())[:180]
    return f'{ident} · {stage} · {detail}'


def discover(client,boards,errors):
    feeds=FeedCache(client,ROOT/'data/feed-cache',SETTINGS.get('discovery',{}))
    entries=ashby(feeds,{**boards,'spaak':'Spaak'}) + collect(feeds,errors)
    return list({row[0]:row for row in entries}.values())


def selection(db,hidden,cv,prefs,*,v7=False):
    from job_agent import editorial
    style=editorial.preferences() if v7 else None
    from job_agent.persistence.archive import locate
    jobs = [dict(j) for j in db.execute("SELECT * FROM jobs WHERE fetch_status='retrieved' ORDER BY id")
            if j['id'] not in hidden and j['title'] and j['description']]
    for j in jobs:
        j['existing'] = bool(locate(ROOT/'applications',j['id']))
    jobs.sort(key=lambda j:not j['existing'])
    skip = duplicates(jobs)
    ready = []
    for job in jobs:
        if job['id'] in skip or job['existing'] or EXCLUDE.search(job['title']) or danish_required(job['description']):
            continue
        value = cached(db,job,cv,prefs)
        if v7:
            plan = editorial.saved(job,cv,prefs,style)
            if not plan or plan['band'] not in editorial.BANDS[:3] or (value and exclusion(value,False)):
                continue
            if plan.get('deadline') and plan['deadline'] < date.today().isoformat():
                continue
            ready.append((-plan.get('match',100-20*editorial.BANDS.index(plan['band'])),job['id']))
            continue
        if (not value or value['eligibility']!='compatibile' or value['priority']=='bassa'
                or exclusion(value,False)):
            continue
        score,_ = scores(job,value)
        ready.append((-score,job['id']))
    return [ident for _,ident in sorted(ready)[:5]]


def generate_top(db,client,hidden,cv,prefs,progress,counts,errors,*,v7=False):
    from job_agent.providers.metrics import batch_client
    from job_agent.services.applications import prepare
    ids = selection(db,hidden,cv,prefs,v7=v7)
    if not ids:
        return 'Nessuna nuova offerta idonea con valutazione aggiornata'
    contact = json.loads((ROOT/'profile/profile.json').read_text())
    if not cv or not all(contact.get(k) for k in ('phone','email')):
        raise ValueError('Profilo incompleto')
    token = batch_client.set(client)
    try:
        for i,ident in enumerate(ids):
            progress('Bozze',i,len(ids))
            try:
                if v7:
                    from job_agent import editorial
                    row=db.execute('SELECT * FROM jobs WHERE id=?',(ident,)).fetchone()
                    editorial.run(db,row,cv,prefs,contact,direct_mode=True)
                else:
                    prepare(db,ident,cv,prefs,contact,ROOT/'applications',letter=True)
                counts['bozze'] = counts.get('bozze',0)+1
            except StopBatch as exc:
                progress('Bozze',i,len(ids))
                return str(exc)
            except (ValueError,TypeError,KeyError,OSError,httpx.HTTPError) as exc:
                errors.append(batch_error(ident,'Bozze',exc))
            progress('Bozze',i+1,len(ids))
    finally:
        batch_client.reset(token)
    return 'Conclusa con errori' if errors else 'Elaborazione conclusa'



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
        model=kwargs['json']['model']
        if model not in RATES or (url.endswith('/responses') and model!='gpt-5.4-mini'):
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
                cost = usage('openai',model,body)['estimated_usd']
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


def usable(row,item):
    if item.get('status')!='review' or str(item.get('id'))!=str(row['id']):
        return False
    for field in ('company','title'):
        expected=norm(row[field] or '')
        found=norm(item.get(field+'_found') or item.get(field) or '')
        if not expected or norm(item.get(field) or '')!=expected or found not in (
                {expected,expected+' nordic'} if field=='company' else {expected}):
            return False
    text=(item.get('description') or '').strip()
    if len(text)<400 or any(w in text.casefold() for w in CLOSED):
        return False
    try:
        link=urlsplit(item.get('url') or '')
        if link.scheme not in ('http','https') or not link.hostname:
            return False
        if item.get('validThrough') and date.fromisoformat(item['validThrough'][:10])<date.today():
            return False
    except (TypeError,ValueError):
        return False
    expected=city(dict(row).get('email_location'))
    places=item.get('cities') or item.get('location')
    cities={city(x) for x in (places if isinstance(places,list) else [places])}-{''}
    return not expected or not cities or expected in cities


def import_pending(db,past,hidden):
    count=0
    for row in db.execute("SELECT * FROM jobs WHERE trim(coalesce(description,''))='' AND coalesce(fetch_status,'')!='closed'").fetchall():
        ident=str(row['id'])
        ts,item=past.get(ident,(0,{}))
        if ident not in hidden and ts and ts>=time.time()-7*86400 and usable(row,item):
            count+=save(db,row,item,'web-auto')
    return count


def diagnosis(job, past):
    if job['fetch_status']=='closed':
        return 'Annuncio chiuso',None
    if (job['description'] or '').strip():
        return 'Valutazione mancante o non aggiornata',None
    if not all((job[k] or '').strip() not in ('','?') for k in ('company','title')):
        return 'Azienda o titolo assente',None
    delay=max(1,int(SETTINGS.get('discovery',{}).get('search_retry_seconds',86400)))
    ts,r = past.get(str(job['id']),(0,{}))
    if r.get('status')=='review' and ts and ts+delay<=time.time():
        return '',None
    if r.get('status')=='review' and not usable(job,r):
        return 'Fonte non valida. Nuova ricerca disponibile dopo la pausa configurata',None
    if r.get('status')=='review':
        if (job['title']==r.get('title') and job['company']==r.get('company')
                and r.get('description') and r.get('url') and str(job['id'])==str(r.get('id'))):
            return 'Importazione automatica al prossimo aggiornamento',dict(url=r['url'],text=r['description'])
        return 'Corrispondenza da ricontrollare',None
    if ts and ts+delay>time.time():
        return 'Ultima ricerca senza conferma. Riprova dopo la pausa configurata',None
    return '',None


def enrich(db,client,row):
    key = os.getenv('OPENAI_API_KEY','').strip()
    if not key:
        raise StopBatch('OPENAI_API_KEY mancante')
    result = {k:row[k] for k in ('id','title','company')}
    search(client,dict(row),key,result)
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS v4_search(id TEXT PRIMARY KEY, ts INTEGER, payload TEXT)')
        db.execute('INSERT OR REPLACE INTO v4_search VALUES(?,?,?)',(row['id'],int(time.time()),json.dumps(result)))
    if usable(row,result):
        result['status']='verified'
    if result['status']=='verified':
        save(db,row,result,'web')
    return 'non confermata' if result['status']=='review' else result['status']


def batch(action,budget,hidden,update):
    start = time.monotonic()
    counts = {}
    errors = []
    with closing(connect()) as db, BudgetClient(budget) as client:
        def progress(stage,done,total):
            update(dict(stage=stage,done=done,total=total,usd=round(client.spent,6),
                        elapsed=int(time.monotonic()-start),errors=errors[-5:],counts=dict(counts)))
        if action in ('recover','sync','web','all','all7','top7'):
            imported=import_pending(db,history(db),hidden)
            if imported:
                counts['automatiche']=imported
        if action in ('recover','sync','web','all','all7'):
            progress('Recupero locale',0,1)
            counts.update({k:v for k,v in recover(db,ROOT,history(db),hidden).items() if v})
            progress('Recupero locale',1,1)
            if action=='recover':
                return 'Elaborazione conclusa'
        if action in ('sync','boards'):
            progress('Portali aziendali',0,1)
            before = db.execute('SELECT count(*) FROM jobs').fetchone()[0]
            direct = discover(client,BOARDS,errors)
            try:
                if action=='sync':
                    import_mail(db)
            except Exception as exc:
                errors.append('Apple Mail: '+type(exc).__name__)
            linked = import_direct(db,direct,history(db),hidden)
            if linked:
                counts['collegate'] = linked
            counts['nuove'] = db.execute('SELECT count(*) FROM jobs').fetchone()[0]-before
            progress('Portali aziendali',1,1)
            if action=='boards':
                return 'Conclusa con errori' if errors else 'Elaborazione conclusa'
        cv,prefs = profile()
        if action in ('top','top7'):
            return generate_top(db,client,hidden,cv,prefs,progress,counts,errors,v7=action=='top7')
        from job_agent import editorial
        style=editorial.preferences()
        phases = ['web','all'] if action=='sync' else [action]
        for phase in phases:
            web = phase=='web'
            stage = 'Ricerca web' if web else 'Matching'
            past = history(db)
            rows = []
            jobs = [dict(r) for r in db.execute('SELECT * FROM jobs ORDER BY id')
                    if r['id'] not in hidden and r['fetch_status']!='closed']
            if not web:
                jobs.sort(key=lambda j:not (j['description'] and editorial.saved(j,cv,prefs,style)))
                skip = duplicates(jobs)
                if skip:
                    counts['duplicati'] = len(skip)
                with db:
                    db.execute('CREATE TABLE IF NOT EXISTS similar_jobs(id TEXT PRIMARY KEY,original TEXT)')
                    db.execute('DELETE FROM similar_jobs')
                    db.executemany('INSERT INTO similar_jobs VALUES(?,?)',skip.items())
            for row in jobs:
                if EXCLUDE.search(row['title'] or '') or (not web and row['id'] in skip):
                    continue
                if str(row['id']) in hidden:
                    continue
                if web:
                    if not diagnosis(row,past)[0]:
                        rows.append(row)
                elif row['fetch_status']=='retrieved' and (row['description'] or '').strip() and row['title'] and not editorial.saved(row,cv,prefs,style):
                    rows.append(row)
            if not web and rows and not cv:
                raise ValueError('Profilo assente')
            progress(stage,0,len(rows))
            for i,row in enumerate(rows):
                try:
                    if web:
                        label = enrich(db,client,row)
                    else:
                        editorial.plan(client,row,cv,prefs,style)
                        label = 'valutate'
                except StopBatch as exc:
                    progress(stage,i,len(rows))
                    return str(exc)
                except (ValueError,KeyError,TypeError,IndexError,httpx.HTTPError,OSError) as exc:
                    label = 'errori'
                    errors.append(batch_error(row['id'],stage,exc))
                counts[label] = counts.get(label,0)+1
                progress(stage,i+1,len(rows))
    return 'Conclusa con errori' if errors else 'Elaborazione conclusa'
