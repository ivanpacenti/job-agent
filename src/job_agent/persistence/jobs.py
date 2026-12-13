import json,time

def save(db,j,r,method):
    meta={'company_description':r.get('company_description'),'datePosted':r.get('datePosted'),'method':method,'location':r.get('location') if isinstance(r.get('location'),str) else None}
    now=int(time.time())
    with db:
        return db.execute("""UPDATE jobs SET description=?,source_url=?,source_meta=?,fetch_status='retrieved',
                   checked_at=?,retry_at=?,fetch_error=NULL WHERE id=? AND trim(coalesce(description,''))=''
                   AND coalesce(fetch_status,'')!='closed' AND title=? AND company=?""",
                   (r['description'],r['url'],json.dumps(meta),now,now+604800,j['id'],j['title'],j['company'])).rowcount


