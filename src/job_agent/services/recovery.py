"""Recover by identity. Similarity never transfers text between records."""
from contextlib import closing
from datetime import date
import json
import re
import sqlite3
import time
from urllib.parse import urlsplit
from ..ingestion.html import SITES
from ..ingestion.json_ld import norm,CLOSED
from ..persistence.jobs import save

TRUST = dict(SITES, **{
    'redpill linpro':('careers.redpill-linpro.com',r'/jobs/\d+[^/]*'),
    'nykredit':('nykredit-career.talent-soft.com',r'/job/(?:print-job-form|job)-.*_\d+\.aspx'),
    'netcompany':('jobs.smartrecruiters.com',r'/netcompany1/\d+[^/]*/*')})


def official(company,url):
    host,pattern = TRUST.get(norm(company),('',r'(?!)'))
    try:
        parts = urlsplit(url or '')
        return (parts.scheme=='https' and parts.netloc==host and bool(re.fullmatch(pattern,parts.path,re.I))
                and (norm(company)!='pfa' or bool(re.search(r'(?:^|&)id=\d+(?:&|$)',parts.query))))
    except ValueError:
        return False


def city(value):
    if isinstance(value,dict):
        value = (value.get('address') or {}).get('addressLocality')
    if not isinstance(value,str):
        return ''
    name = norm(value.split(',')[0])
    return 'copenhagen' if name in ('københavn','copenhagen') else name


def consistent(row,item):
    return (str(row['id'])==str(item.get('id')) and all(norm(row[k]) and norm(row[k])==norm(item.get(k))
            for k in ('title','company')) and official(row['company'],item.get('url'))
            and len((item.get('description') or '').strip())>=400
            and not any(word in item['description'].lower() for word in CLOSED))


def trusted(row,item):
    if item.get('status')!='review' or not consistent(row,item):
        return False
    if item.get('validThrough') and str(item['validThrough'])[:10]<date.today().isoformat():
        return False
    if item.get('method'):
        title = item.get('title_found')
        if not isinstance(title,str) or norm(title)!=norm(row['title']):
            return False
        if norm(item.get('company_found')) not in (norm(row['company']),norm(row['company'])+' nordic'):
            return False
    elif 'cities' not in item:
        return False
    expected = city(dict(row).get('email_location'))
    locations = item.get('cities') or item.get('location')
    places = locations if isinstance(locations,list) else [locations]
    return bool(expected and {city(x) for x in places}=={expected})


def recover(db,root,past,hidden):
    todo = {r['id']:r for r in db.execute("""SELECT * FROM jobs WHERE trim(coalesce(description,''))=''
        AND coalesce(fetch_status,'')!='closed'""") if r['id'] not in hidden}
    counts = {'ufficiali':0,'da backup':0}
    for ident,row in list(todo.items()):
        ts,item = past.get(ident,(0,{}))
        if ts and ts>=time.time()-7*86400 and trusted(row,item) and save(db,row,item,'official'):
            counts['ufficiali']+=1
            del todo[ident]
    for path in sorted(root.glob('backups-shortlist-*/data/jobs.db'),reverse=True):
        if not todo:
            break
        if path.resolve()!=path:
            continue
        try:
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as old:
                old.row_factory = sqlite3.Row
                for ident,row in list(todo.items()):
                    r = old.execute("SELECT * FROM jobs WHERE id=? AND fetch_status='retrieved'",(ident,)).fetchone()
                    if not r:
                        continue
                    item = dict(r,url=r['source_url'])
                    if not consistent(row,item):
                        continue
                    try:
                        meta = json.loads(r['source_meta'] or '{}')
                    except ValueError:
                        continue
                    if not isinstance(meta,dict) or meta.get('method') not in ('manual','web','official','replay-v4'):
                        continue
                    if city(meta.get('location')) and city(dict(row).get('email_location')) and city(meta['location'])!=city(dict(row)['email_location']):
                        continue
                    if not r['checked_at'] or r['checked_at']<time.time()-7*86400:
                        continue
                    current = past.get(ident,(0,{}))[1]
                    if current.get('url') and not same_page(row['company'],current['url'],item['url']):
                        continue
                    if current.get('validThrough') and str(current['validThrough'])[:10]<date.today().isoformat():
                        continue
                    if save(db,row,{**meta,**item},meta['method']):
                        with db:
                            db.execute('UPDATE jobs SET checked_at=? WHERE id=?',(r['checked_at'],ident))
                        counts['da backup']+=1
                        del todo[ident]
        except sqlite3.OperationalError as exc:
            counts['backup non leggibili']=counts.get('backup non leggibili',0)+1
    return counts


def duplicates(rows):
    from ..nlp import runtime
    groups = {}
    for row in rows:
        meta = row.get('source_meta')
        try:
            location = (json.loads(meta or '{}') or {}).get('location')
        except (ValueError,AttributeError):
            location = None
        place = city(row.get('email_location') or location)
        if place and row.get('company') and row.get('title') and row.get('description'):
            groups.setdefault((norm(row['company']),norm(row['title']),place),[]).append(row)
    result = {}
    for group in groups.values():
        if len(group)<2:
            continue
        texts = [norm(j['description']) for j in group]
        path = runtime.paths()[0]
        vectors = runtime.attempt('embed',path,lambda net:runtime.vectors(net,path,texts)) if path else None
        for i,text in enumerate(texts):
            for k in range(i):
                if group[k]['id'] in result:
                    continue
                a,b = set(text.split()),set(texts[k].split())
                if (text==texts[k] or (vectors is not None and float(vectors[i]@vectors[k])>=.98
                        and len(a&b)/max(1,len(a|b))>=.90 and re.findall(r'\d+',text)==re.findall(r'\d+',texts[k]))):
                    result[group[i]['id']]=group[k]['id']
                    break
    return result


def same_page(company,left,right):
    if not official(company,left) or not official(company,right):
        return False
    a,b = urlsplit(left),urlsplit(right)
    def key(u):
        if u.netloc=='jobs.smartrecruiters.com':
            return re.match(r'/(\w+)/(\d+)',u.path).group().lower()
        if u.netloc in ('careers.nordea.com','careers.demant.com','jobs.everllence.com'):
            return u.path.rstrip('/').split('/')[-1]
        return u.path.rstrip('/')+'?'+u.query
    return key(a)==key(b)


def import_direct(db,rows,past,hidden):
    pending = [dict(j) for j in db.execute("""SELECT * FROM jobs WHERE trim(coalesce(description,''))=''
               AND coalesce(fetch_status,'')!='closed'""") if j['id'] not in hidden]
    existing = {(norm(j['company']),norm(j['title']),j['source_url']) for j in
                db.execute("SELECT company,title,source_url FROM jobs WHERE source_url IS NOT NULL")}
    linked = 0
    with db:
        for ident,title,company,body,url,raw in rows:
            key = norm(company),norm(title),url
            if key in existing:
                continue
            existing.add(key)
            meta = json.loads(raw)
            place = city(meta.get('location'))
            matches = [j for j in pending if place and city(j.get('email_location'))==place
                       and norm(title)==norm(j['title']) and norm(company)==norm(j['company'])
                       and same_page(company,url,past.get(j['id'],(0,{}))[1].get('url'))]
            if len(matches)==1:
                if save(db,matches[0],dict(meta,description=body,url=url),'official'):
                    linked+=1
                continue
            db.execute("""INSERT OR IGNORE INTO jobs(id,title,company,description,source_url,source_meta,fetch_status)
                          VALUES(?,?,?,?,?,?,'retrieved')""",(ident,title,company,body,url,raw))
    return linked
