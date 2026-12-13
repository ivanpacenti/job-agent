"""Fresh search and resumable drafting. No submissions or recruiter outreach."""
import argparse
import hashlib
import json
import os
import re
import tempfile
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .config import ROOT, provider
from .persistence.archive import locate
from .persistence.database import connect

BOARDS = {'teton': 'Teton', 'corti': 'Corti', 'pandektes': 'Pandektes'}
ROLE = re.compile(r'engineer|developer|devops|mlops|software|cybersecurity|udvikler|student.*(?:data|automation|AI\b)', re.I)
SENIOR = re.compile(r'\b(senior|sr|staff|principal|lead|director|manager|head|vp)\b', re.I)
DANISH = re.compile(
    r'\b(?:fluent in Danish|fluent Danish|Danish (?:is )?(?:mandatory|required|essential)|'
    r'must (?:be able to )?(?:speak|write|understand) Danish|flydende dansk|'
    r'krav at du (?:taler|skriver) dansk)\b', re.I)


def danish_required(text):
    for line in re.split(r'[.!?;\n]', text):
        if DANISH.search(line) and not re.search(
                r'not (?:required|mandatory|essential)|optional|nice.to.have|a plus|preferred|ikke et krav', line, re.I):
            return True
    return False


def schedule_only(v):
    conflicts = [r for r in v['requirements'] if r['type'] == 'logistica' and r['esito'] == 'incompatibile']
    return bool(conflicts) and all(
        re.search(r'full[ -]?time|hours per week|timer om ugen|fuldtid', r['job_quote'], re.I)
        and not re.search(r'visa|permit|relocat|on.site|office|hybrid|start|residen|citizen|clearance', r['job_quote'], re.I)
        for r in conflicts)


def posting(board, company, job):
    title = job.get('title') or ''
    ad = (job.get('descriptionPlain') or '').strip()
    city = job.get('location') or ''
    url = job.get('jobUrl') or ''
    parts = urlsplit(url)
    if (job.get('isListed') is not True or parts.scheme != 'https' or parts.netloc != 'jobs.ashbyhq.com'
            or not parts.path.lower().startswith('/' + board.lower() + '/')
            or not re.search(r'copenhagen|københavn|lyngby|frederiksberg', city, re.I)
            or not title.strip() or not ROLE.search(title) or len(ad) < 400):
        return
    kind = job.get('employmentType')
    if kind != 'FullTime' and not (kind in ('PartTime', 'Intern') and re.search('student|intern', title, re.I)):
        return
    ident = str(int(hashlib.sha256(parts.path.encode()).hexdigest()[:20], 16))
    meta = dict(location=city, method='ashby', datePosted=job.get('publishedAt'), employment=kind)
    return ident, title, company, ad, url, json.dumps(meta)


def discover(client, boards):
    jobs = {}
    for board, company in boards.items():
        try:
            response = client.get('https://api.ashbyhq.com/posting-api/job-board/' + board, timeout=20)
            response.raise_for_status()
            for item in response.json()['jobs']:
                row = posting(board, company, item)
                if row:
                    jobs[row[0]] = row
        except (httpx.HTTPError, TypeError, ValueError, KeyError, AttributeError) as exc:
            print(company, 'fonte non disponibile:', exc)
    return list(jobs.values())


def reset(root, rows, mail=False):
    from .persistence import database
    if root != database.ROOT:
        raise ValueError("Percorso database inatteso")
    if not mail and not any(not danish_required(row[3]) for row in rows):
        raise ValueError('Nessuna offerta diretta utilizzabile. Archivio invariato.')
    targets = [root/'data', root/'applications']
    if any(p.is_symlink() or (p.exists() and not p.is_dir()) for p in targets):
        raise ValueError('Percorsi dati non standard')
    backup = Path(tempfile.mkdtemp(prefix=datetime.now().strftime('backups-shortlist-%Y%m%d-%H%M%S-'), dir=root))
    print('Backup:', backup, flush=True)
    moved, created = [], []
    try:
        for path in targets:
            if path.exists():
                path.rename(backup/path.name)
                moved.append(path)
            path.mkdir(mode=0o700)
            created.append(path)
        (root/'data/jobs.db').touch(mode=0o600)
        with closing(connect()) as db, db:
            db.executemany("""INSERT INTO jobs(id,title,company,description,source_url,source_meta,fetch_status)
                              VALUES(?,?,?,?,?,?,'retrieved')""", rows)
            if mail:
                from .ingestion.web import import_mail
                import_mail(db)
                if not rows and not db.execute("SELECT 1 FROM jobs WHERE trim(company)!='' AND trim(title)!=''").fetchone():
                    raise ValueError('Nessuna offerta da Mail o Ashby. Archivio ripristinato.')
    except BaseException:
        for path in reversed(created):
            path.rename(backup/('failed-' + path.name))
        for path in moved:
            (backup/path.name).rename(path)
        raise
    return backup


def scores(row, v):
    text = row['description']
    title = row['title']
    tech = [r for r in v['requirements'] if r['type'] == 'tecnico']
    hit = sum(r['esito'] == 'soddisfatto' for r in tech)
    growth = [term for term in ('devops','platform','mlops','cloud','kubernetes','security','ci/cd','infrastructure','machine learning')
              if term in (title+' '+text).lower()]
    level = 'senior' if SENIOR.search(title) else ('student' if re.search('student|intern\\b', title, re.I) else 'standard')
    match = hit / len(tech) if tech else 0
    score = 60*match + 8*min(3, len(growth)) + {'standard': 16, 'student': 5, 'senior': -18}[level]
    if v['logistics'] != 'compatibile':
        score -= 5
    info = f"Tecnici {hit}/{len(tech)} | Crescita {', '.join(growth) or '?'} | Livello {level} | Disponibilità {v['logistics']}"
    return score, info


def exclusion(v, allow):
    if v['deadline_iso'] and date.fromisoformat(v['deadline_iso']) < date.today():
        return 'scaduta'
    if any(r['type']=='lingua' and r['weight']=='obbligatorio' and re.search(r'danish|dansk',r['job_quote'],re.I)
           and r['esito']!='soddisfatto' for r in v['requirements']):
        return 'danese richiesto o da verificare'
    if v['eligibility']=='incompatibile':
        return 'requisito incompatibile'
    if v['logistics']=='incompatibile' and not (allow and schedule_only(v)):
        return 'logistica incompatibile'
    return ''


def draft(db, client, args, cv, prefs, contact):
    from .matching.analyzer import review, category
    from .services.applications import prepare
    rows = db.execute("SELECT * FROM jobs WHERE fetch_status='retrieved' AND trim(description)!=''").fetchall()
    def order(row):
        full = json.loads(row['source_meta'] or '{}').get('employment') == 'FullTime'
        return bool(SENIOR.search(row['title'])), not full, row['id']
    ready, report, seen = [], [], set()
    errors = attempts = 0
    for row in sorted(rows, key=order):
        ident, title, ad = row['id'], row['title'], row['description']
        key = (row['company'].casefold(), title.casefold())
        label = f"{row['company']} | {title}"
        if key in seen or danish_required(ad):
            report.append(label+' | duplicato o danese obbligatorio')
            continue
        if attempts >= args.limit:
            break
        seen.add(key)
        attempts += 1
        try:
            v, _ = review(db, client, row, category(title, ad), cv, prefs)
            reason = exclusion(v, args.allow_hours)
            score, info = scores(row, v)
            report.append(f"{label} | {info} | {reason or 'valutata'} | {row['source_url']}")
            if not reason:
                ready.append((-score, ident, v['logistics']=='incompatibile'))
        except (ValueError, KeyError, TypeError, httpx.HTTPError, OSError) as exc:
            errors += 1
            report.append(f'{label} | errore: {exc}')
        print(report[-1], flush=True)
    (ROOT/'data/shortlist.txt').write_text('\n'.join(report))
    done = 0
    for _, ident, override in sorted(ready)[:args.top]:
        if locate(ROOT/'applications', ident):
            print(ident, 'già preparata')
            continue
        try:
            prepare(db, ident, cv, prefs, contact, ROOT/'applications', letter=True, schedule_draft=override)
            done += 1
        except (ValueError, KeyError, TypeError, IndexError, OverflowError, httpx.HTTPError, OSError) as exc:
            errors += 1
            print(ident, exc)
    print(f'Valutazioni tentate: {attempts} | Nuovi CV con lettera: {done} | Errori: {errors}')
    return int(bool(errors))


def main():
    parser = argparse.ArgumentParser(description='Nuova selezione con CV e lettere in inglese')
    group = parser.add_mutually_exclusive_group(required=True)
    for name in ('preview','reset','resume'):
        group.add_argument('--'+name, action='store_true')
    parser.add_argument('--allow-hours', action='store_true', help='Bozze anche con conflitto di orario')
    parser.add_argument('--limit', type=int, default=20)
    parser.add_argument('--top', type=int, default=5)
    parser.add_argument('--mail-web', type=int, default=0, help='Importa anche Apple Mail e cerca N descrizioni a pagamento')
    parser.add_argument('--board', action='append', default=[], metavar='slug=Company')
    args = parser.parse_args()
    if args.top < 1 or args.limit < 1 or args.mail_web < 0 or (args.mail_web and not args.reset):
        parser.error('Limiti non validi o --mail-web senza --reset')
    if ROOT != Path.cwd().resolve() or not (ROOT/'src/job_agent/shortlist.py').is_file():
        parser.error('Avvia dalla radice del progetto v6 senza JOB_AGENT_HOME')
    boards = BOARDS.copy()
    for entry in args.board:
        slug, _, company = entry.partition('=')
        if not re.fullmatch('[a-zA-Z0-9_-]+',slug) or not company.strip():
            parser.error('Usa --board slug=Company')
        boards[slug] = company.strip()
    with httpx.Client(timeout=120, trust_env=False) as client:
        if not args.resume:
            rows = discover(client, boards)
            for row in rows:
                print(row[2], row[1], json.loads(row[-1])['employment'], row[4])
            print('Annunci diretti:', len(rows))
            if args.preview:
                return
        from .persistence.reviews import profile
        cv, prefs = profile()
        contact = json.loads((ROOT/'profile/profile.json').read_text())
        if not cv or not all(contact.get(k) for k in ('phone','email')):
            parser.error('Profilo incompleto')
        if (args.mail_web or any(provider(k)[0]=='openai' for k in ('matching','extraction','cv','letter'))) and not os.getenv('OPENAI_API_KEY','').strip():
            parser.error('OPENAI_API_KEY mancante')
        if args.reset:
            for name in ('assess','extract','cv','letter'):
                if not (ROOT/f'config/prompts/{name}.md').is_file():
                    parser.error(f'Prompt mancante: {name}')
            try:
                reset(ROOT, rows, mail=bool(args.mail_web))
            except ValueError as exc:
                parser.error(str(exc))
        with closing(connect()) as db:
            if args.mail_web:
                from .services.pipeline import web
                try:
                    web(db, client, args.mail_web)
                except httpx.HTTPError as error:
                    print('Ricerca interrotta:', error)
            if args.mail_web or args.resume:
                from .bulk import review_pending
                review_pending(db, True)
            return draft(db, client, args, cv, prefs, contact)


if __name__ == '__main__':
    raise SystemExit(main())
