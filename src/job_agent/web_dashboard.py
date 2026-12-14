"""Read-only local dashboard. Run with python -m job_agent.web_dashboard."""
import argparse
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
ORDER = ['alta', 'media', 'da verificare', 'bassa', 'da valutare', 'in attesa', 'scaduta', 'chiusa']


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


def listing(root, archive):
    target = root / 'data/jobs.db'
    if not target.is_file():
        return []
    rows = []
    cv, prefs = profile()
    with closing(sqlite3.connect(target.as_uri()+'?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        for job in db.execute('SELECT * FROM jobs'):
            ident = str(job['id'])
            title, ad = job['title'] or '', job['description'] or ''
            status = job['fetch_status']
            review = (cached(db,job,cv,prefs) if ad and title and status=='retrieved' else None) or {}
            deadline = review.get('deadline_iso') or ''
            priority = review.get('priority') or ('da valutare' if ad else 'in attesa')
            if status == 'closed':
                priority = 'chiusa'
            elif deadline and deadline < date.today().isoformat():
                priority = 'scaduta'
            docs, reports, sent = archive.get(ident, ({},{},''))
            rows.append(dict(id=ident, title=title or 'Ruolo da recuperare',
                company=job['company'] or 'Azienda sconosciuta', ad=ad, status=status,
                url=job['source_url'] or job['url'], priority=priority, deadline=deadline,
                category=category(title,ad) if title else '', sent=sent, reports=reports,
                docs={k:v.name for k,v in docs.items()},
                review={k:review.get(k) for k in ('summary','flags','technical_count','eligibility','logistics','requirements')}))
    return sorted(rows,key=lambda r:(ORDER.index(r['priority']) if r['priority'] in ORDER else len(ORDER),
                                     r['deadline'] or '9999',r['company']))


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, mime, filename=None):
        self.send_response(200)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        if filename:
            self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(filename))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}' or self.headers.get('Sec-Fetch-Site') == 'cross-site':
            return self.send_error(403)
        path = urlsplit(self.path).path
        if path == '/':
            return self.reply(PAGE.read_bytes(),'text/html; charset=utf-8')
        archive = bundles(ROOT / 'applications')
        if path == '/jobs':
            try:
                return self.reply(json.dumps(listing(ROOT,archive)).encode(),'application/json')
            except (sqlite3.Error,ValueError):
                return self.send_error(503)
        if path.startswith('/pdf/'):
            for docs, _, _ in archive.values():
                file = docs.get(path[5:])
                if file:
                    return self.reply(file.read_bytes(),'application/pdf',file.name)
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
