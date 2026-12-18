"""Local dashboard. Run with python -m job_agent.web_dashboard."""
import argparse
import re
from .services.dashboard_tasks import Tasks, archived, costs
from .generation.dossier import publication

QUEUE = Tasks()
from contextlib import closing
from datetime import date
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from urllib.parse import quote, urlsplit
import webbrowser

from .config import ROOT
from .persistence.reviews import cached, category, profile

PAGE = Path(__file__).with_name('dashboard.html')
ORDER = ['alta', 'media', 'da verificare', 'bassa', 'da valutare', 'da approvare', 'non trovata', 'in attesa', 'scaduta', 'chiusa']


def bundles(root):
    result = {}
    if root.is_symlink():
        return result
    for marker in root.glob('*/.job-id'):
        dest = marker.parent
        if marker.is_symlink() or dest.is_symlink() or not marker.is_file():
            continue
        try:
            active = (dest / '.active').resolve(strict=True)
            if active.parent != dest / 'history':
                continue
            docs = {}
            for file in (active / 'current').glob('*.pdf'):
                if (file.resolve().parent == active / 'current' and not file.is_symlink()
                        and file.is_file() and file.name.endswith(('_CV.pdf','_Cover_letter.pdf','_Motivation.pdf'))):
                    token = hashlib.sha256(str(file).encode()).hexdigest()
                    docs[token] = file
            reports = {}
            for kind in ('CV','Letter'):
                report = active / 'review' / f'Verification_{kind}.md'
                if report.is_file() and report.resolve() == report:
                    reports[kind] = report.read_text()
            receipts = sorted(dest.glob('submitted/*/receipt.json'))
            sent = ''
            if receipts and receipts[-1].resolve() == receipts[-1]:
                receipt = json.loads(receipts[-1].read_text())
                sent = str(receipt['recorded_at'])[:10]
                if receipt['version'] != active.name:
                    sent += ' (versione precedente)'
            result[marker.read_text().strip()] = docs, reports, sent
        except (OSError, ValueError, KeyError, RuntimeError):
            continue
    return result


def download_name(file):
    role = re.sub(r'[^\w.-]+','_',file.parents[3].name).strip('_')[:80]
    return role+'_'+file.name


def version_info(docs,profile_text):
    if not docs:
        return {}
    version=next(iter(docs.values())).parent.parent
    meta=version/'internal/CV_coverage.json'
    result=dict(version=version.name,stale=True)
    quality=version/'internal/Quality.json'
    if quality.is_file() and quality.resolve()==quality:
        try:
            q=json.loads(quality.read_text())
            if isinstance(q,dict) and isinstance(q.get('score'),int) and isinstance(q.get('metrics'),list):
                result['quality']=q
        except (ValueError,OSError):
            pass
    if meta.is_file() and meta.resolve()==meta:
        try:
            expected=hashlib.sha256(profile_text.strip().encode()).hexdigest()
            result['stale']=json.loads(meta.read_text()).get('profile_hash')!=expected
        except (ValueError,OSError,AttributeError):
            pass
    return result


def creation(docs):
    if docs:
        meta = next(iter(docs.values())).parent.parent/'job/Job.json'
        if meta.is_file() and meta.resolve()==meta:
            try:
                return json.loads(meta.read_text()).get('created','')[:10]
            except (ValueError,TypeError,AttributeError):
                pass
    return ''


def details(review, job):
    raw = review.get('technical_count') or ''
    hit = re.fullmatch(r'(\d+)/(\d+)',raw)
    score = round(100*int(hit[1])/int(hit[2])) if hit and int(hit[2]) else None
    title, ad = job['title'] or '', job['description'] or ''
    kind = category(title,ad)
    if kind not in ('graduate program','student job'):
        types = [t for t in ('full','part') if re.search(r'\b'+t+r'[ -]?time\b',title+' '+ad,re.I)]
        kind = ' / '.join(t+'-time' for t in types) or 'non specificato'
    deadline = review.get('deadline_iso')
    days = (date.fromisoformat(deadline)-date.today()).days if deadline else None
    missing = [r.get('label') for r in review.get('requirements',[]) if
               r.get('type')=='tecnico' and r.get('esito')!='soddisfatto']
    return dict(score=score,category=kind,days=days,missing=missing,published=publication(dict(job))[0])


def assisted(job):
    from .services.forms import application_url
    try:
        application_url(job['source_url'] or job['url'] or '')
    except ValueError:
        return False
    return job['fetch_status']=='retrieved'


def listing(root, archive):
    target = root / 'data/jobs.db'
    if not target.is_file():
        return []
    rows = []
    cv, prefs = profile()
    from .editorial import saved,preferences
    style = preferences()
    hidden = archived()
    with closing(sqlite3.connect(target.as_uri()+'?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        from .services.refresh import history, diagnosis
        past = history(db)
        from .ingestion.boards import EXCLUDE
        similar = dict(db.execute('SELECT id,original FROM similar_jobs')) if db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='similar_jobs'").fetchone() else {}
        for job in db.execute('SELECT * FROM jobs'):
            ident = str(job['id'])
            title, ad = job['title'] or '', job['description'] or ''
            status = job['fetch_status']
            review = (cached(db,job,cv,prefs) if ad and title and status=='retrieved' else None) or {}
            reason,candidate = diagnosis(job,past) if not review else ('',None)
            deadline = review.get('deadline_iso') or ''
            priority = review.get('priority') or ('da valutare' if ad else 'in attesa')
            if not ad and candidate:
                priority = 'da approvare'
            elif not ad and past.get(ident,(0,{}))[1].get('status')=='missing':
                priority = 'non trovata'
            if ident in similar:
                reason = 'Possibile duplicato di '+similar[ident]+'. Escluso dal matching in blocco.'
            elif EXCLUDE.search(title):
                reason = 'Fuori dai ruoli target. Escluso dalle operazioni in blocco.'
            original = priority
            if (priority=='da verificare' and review.get('eligibility')=='compatibile'
                    and review.get('logistics')=='da confermare' and 'full-time' in ad.lower()):
                priority = review.get('technical_priority') or priority
            if status == 'closed':
                priority = 'chiusa'
            elif deadline and deadline < date.today().isoformat():
                priority = 'scaduta'
            docs, reports, sent = archive.get(ident, ({},{},''))
            rows.append(dict(id=ident,assisted=assisted(job),v7=saved(job,cv,prefs,style) if ad else None,reason=reason,candidate=candidate, title=title or 'Ruolo da recuperare',
                company=job['company'] or 'Azienda sconosciuta', ad=ad, status=status,
                url=job['source_url'] or job['url'], priority=priority, deadline=deadline,
                **details(review,job), sent=sent, reports=reports, archived=ident in hidden,
                original=original, created=creation(docs),
                docs={k:download_name(v) for k,v in docs.items()}, **version_info(docs,cv),
                review={k:review.get(k) for k in ('summary','flags','technical_count','eligibility','logistics','requirements')}))
    return sorted(rows,key=lambda r:(ORDER.index(r['priority']) if r['priority'] in ORDER else len(ORDER),
                                     r['deadline'] or '9999',r['company']))


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, mime, filename=None, inline=False):
        self.send_response(200)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        if filename:
            self.send_header('Content-Disposition',("inline" if inline else "attachment")+"; filename*=UTF-8''"+quote(filename))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        host = f'127.0.0.1:{self.server.server_port}'
        if (self.path not in ('/tasks','/feedback') or self.headers.get('Host')!=host
                or self.headers.get('Origin')!='http://'+host
                or self.headers.get('Content-Type')!='application/json'
                or self.headers.get('X-Job-Agent')!='dashboard'):
            return self.send_error(403)
        try:
            length = int(self.headers.get('Content-Length','0'))
            if not 0 < length <= 8192:
                raise ValueError
            request = json.loads(self.rfile.read(length))
            if self.path=='/feedback':
                from .editorial import feedback
                feedback(request['note'])
                return self.reply(b'{}','application/json')
            if 'budget' in request:
                QUEUE.enqueue(request['action'],request['id'],request['budget'])
            else:
                QUEUE.enqueue(request['action'],request['id'])
        except (ValueError,KeyError,TypeError):
            return self.send_error(400)
        self.reply(b'{}','application/json')

    def do_GET(self):
        if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}' or self.headers.get('Sec-Fetch-Site') == 'cross-site':
            return self.send_error(403)
        path = urlsplit(self.path).path
        if path == '/':
            return self.reply(PAGE.read_bytes(),'text/html; charset=utf-8')
        if path == '/tasks':
            return self.reply(json.dumps(QUEUE.snapshot()).encode(),'application/json')
        if path == '/costs':
            return self.reply(json.dumps(costs()).encode(),'application/json')
        archive = bundles(ROOT / 'applications')
        if path == '/jobs':
            try:
                return self.reply(json.dumps(listing(ROOT,archive)).encode(),'application/json')
            except (sqlite3.Error,ValueError):
                return self.send_error(503)
        if path.startswith(('/pdf/','/preview/')):
            for docs, _, _ in archive.values():
                file = docs.get(path.split('/',2)[2])
                if file:
                    return self.reply(file.read_bytes(),'application/pdf',download_name(file),path.startswith('/preview/'))
        self.send_error(404)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--no-open',action='store_true')
    args = parser.parse_args()
    with ThreadingHTTPServer(('127.0.0.1',args.port),Handler) as server:
        url = f'http://127.0.0.1:{server.server_port}/'
        print(url,flush=True)
        if not args.no_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
