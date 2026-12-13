"""Source collection and cached search workflow."""
import json,os,time
from job_agent.persistence.jobs import save
from job_agent.ingestion.legacy import check
from job_agent.ingestion.web import search

def replay(db,path):
    ids=set()
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        r=json.loads(line)
        j=db.execute('SELECT * FROM jobs WHERE id=?',(r['id'],)).fetchone()
        reason=check(r,j)
        if not reason:
            if save(db,j,r,'replay-v4'):
                ids.add(j['id'])
        print(r['id'],reason or 'importata')
    print(len(ids),'nuove descrizioni, nessuna ricerca API')
    return ids


def web(db,client,limit):
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS v4_search(id TEXT PRIMARY KEY, ts INTEGER, payload TEXT)')
    key=os.getenv('OPENAI_API_KEY','').strip()
    if not key:
        raise SystemExit('OPENAI_API_KEY mancante')
    rows=db.execute("""SELECT j.* FROM jobs j LEFT JOIN v4_search s ON s.id=j.id
          WHERE trim(coalesce(description,''))='' AND coalesce(fetch_status,'')!='closed'
          AND trim(coalesce(title,''))!='' AND trim(coalesce(company,'')) NOT IN ('','?')
          AND coalesce(s.ts,0)<? AND coalesce(s.payload,'') NOT LIKE '%"status": "review"%'
          ORDER BY j.id DESC LIMIT ?""",(int(time.time())-86400,limit)).fetchall()
    for row in rows:
        j=dict(row)
        r=dict(id=j['id'],title=j['title'],company=j['company'])
        search(client,j,key,r)
        with db:
            db.execute('INSERT OR REPLACE INTO v4_search VALUES (?,?,?)',(j['id'],int(time.time()),json.dumps(r)))
        if r['status']=='verified':
            save(db,j,r,'web')
        print(j['id'],r['status'],r.get('url',''),r.get('estimated_usd','?'),'USD stimati')

def pending(db,ids):
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS v4_search(id TEXT PRIMARY KEY, ts INTEGER, payload TEXT)')
    for q in db.execute('SELECT payload FROM v4_search').fetchall():
        r=json.loads(q[0])
        if r['status']!='review':
            continue
        j=db.execute('SELECT * FROM jobs WHERE id=?',(r['id'],)).fetchone()
        if not j or j['description'] or j['fetch_status']=='closed':
            continue
        if ids is None:
            print(r['id'],r['company'],r['title'],r['url'],r['description'],sep='\n')
        elif r['id'] in ids and j['title']==r['title'] and j['company']==r['company']:
            print(r['id'],'importate',save(db,j,r,'manual'))
