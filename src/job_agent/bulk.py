"""Run from the project root: uv run python -m job_agent.bulk --help."""
import argparse
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv


def seed(db, source):
    """Import complete descriptions only. Never copy reviews or overwrite local rows."""
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as old, db:
        fields = 'id,url,title,company,description,source_url,source_meta,fetch_status'
        rows = old.execute(f"""SELECT {fields} FROM jobs WHERE fetch_status='retrieved'
                            AND trim(description)!='' AND trim(company)!='' AND trim(title)!=''
                            ORDER BY id DESC""")
        db.executemany(f'INSERT OR IGNORE INTO jobs({fields}) VALUES(?,?,?,?,?,?,?,?)', rows)


def rank(v):
    deadline = v['deadline_iso']
    if deadline and date.fromisoformat(deadline) < date.today():
        return None
    if 'incompatibile' in (v['eligibility'], v['logistics']):
        return None
    if v['priority'] in ('alta', 'media'):
        return (v['priority'] != 'alta', deadline or '9999-12-31')


def review_pending(db, interactive):
    from .ingestion.legacy import check
    from .persistence.jobs import save

    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v4_search'").fetchone():
        return
    rows = db.execute("""SELECT j.*, s.payload FROM jobs j JOIN v4_search s ON s.id=j.id
                         WHERE coalesce(j.fetch_status,'')!='closed'
                         AND trim(coalesce(j.description,''))='' ORDER BY j.id DESC""").fetchall()
    waiting = 0
    for row in rows:
        item = json.loads(row['payload'])
        if item.get('status') != 'review':
            continue
        if any(not row[k] or item.get(k) != row[k] for k in ('id', 'company', 'title')):
            print(row['id'], 'metadati discordanti')
            continue
        ad = item.get('description', '').strip()
        if not ad or not item.get('url'):
            continue
        if not interactive:
            waiting += 1
            continue
        print(row['id'], row['company'], row['title'], item['url'], sep=' | ')
        try:
            reason = check(item, row)
        except (ValueError, KeyError, TypeError):
            reason = 'dati non validi'
        if not reason:
            save(db, row, item, 'replay-v4')
            print('Confermata dai controlli del replay')
            continue
        if reason in ('scaduta', 'chiusura rilevata', 'banner cookie', 'testo troncato'):
            print(reason)
            continue
        print(''.join(c for c in ad if c.isprintable() or c == '\n'))
        print('Verifica azienda, ruolo, sede e scadenza:', item.get('validThrough') or '?')
        if input('Usare per la bozza? [s/N] ').strip().lower() == 's':
            save(db, row, item, 'manual')
        else:
            waiting += 1
    if waiting:
        print('Descrizioni in attesa:', waiting, '| Per esaminarle usa --resume NOME_LOTTO --review')


def process(db, args, home):
    from .ingestion.web import import_mail
    from .matching.analyzer import review, category
    from .persistence.reviews import profile
    from .services.applications import prepare
    from .services.pipeline import web

    cv, prefs = profile()
    contact = json.loads((home/'profile/profile.json').read_text())
    if not cv or not all(contact.get(k) for k in ('phone', 'email')):
        raise ValueError('Controlla esperienza e contatti nel profilo')
    if not args.skip_mail:
        import_mail(db)
    errors = 0
    chosen = []
    with httpx.Client(timeout=120, trust_env=False) as client:
        if args.web:
            web(db, client, args.web)
        review_pending(db, args.review)
        print('Offerte distinte:', db.execute('SELECT count(*) FROM jobs').fetchone()[0])
        rows = db.execute("""SELECT * FROM jobs WHERE fetch_status='retrieved'
            AND trim(description)!='' AND trim(company)!='' AND trim(title)!=''
            ORDER BY checked_at DESC, id DESC LIMIT ?""", (args.limit,)).fetchall()
        for row in rows:
            try:
                cat = category(row['title'], row['description'])
                v, _ = review(db, client, row, cat, cv, prefs)
                key = rank(v)
                print(row['company'], row['title'], v['priority'], '' if key else 'esclusa')
                if key:
                    chosen.append((key, row['id']))
            except (ValueError, KeyError, TypeError, httpx.HTTPError, OSError) as exc:
                errors += 1
                print(row['id'], 'matching:', exc)
    done = 0
    for _, ident in sorted(chosen)[:args.top]:
        try:
            prepare(db, ident, cv, prefs, contact, home/'applications')
            done += 1
        except (ValueError, KeyError, TypeError, IndexError, OverflowError, httpx.HTTPError, OSError) as exc:
            errors += 1
            print(ident, 'CV:', exc)
    print(f'Descrizioni selezionate: {len(rows)} | CV: {done} | Errori: {errors}')
    return int(bool(errors))


def main():
    parser = argparse.ArgumentParser(description='Nuovo lotto isolato in data/batches, senza invii')
    parser.add_argument('--reuse', action='store_true', help='Importa anche descrizioni locali complete')
    parser.add_argument('--skip-mail', action='store_true', help='Salta Apple Mail (ultimi 30 giorni)')
    parser.add_argument('--web', type=int, default=0, help='Numero massimo di ricerche a pagamento')
    parser.add_argument('--limit', type=int, default=15, help='Numero massimo di offerte da valutare')
    parser.add_argument('--top', type=int, default=5, help='Numero massimo di CV da tentare')
    parser.add_argument('--resume', help='Nome del lotto in data/batches, senza nuove ricerche')
    parser.add_argument('--review', action='store_true', help='Verifica risultati salvati prima del matching')
    args = parser.parse_args()
    if args.resume and (args.web or args.reuse):
        parser.error('--resume non accetta --web o --reuse')
    if args.web < 0 or args.limit < 1 or args.top < 0 or (args.skip_mail and not args.reuse):
        parser.error('Controlla limiti e sorgenti')
    root = Path.cwd()
    load_dotenv(root/'.env')
    for item in ('config/settings.toml', 'profile/experience.txt', 'profile/profile.json'):
        if not (root/item).is_file():
            parser.error(f'Manca {item} nella directory corrente')
    batches = root/'data/batches'
    batches.mkdir(parents=True, exist_ok=True)
    if args.resume:
        home = (batches / args.resume).resolve()
        target = home/'data/jobs.db'
        if home.parent != batches.resolve() or not target.is_file() or target.resolve() != target:
            parser.error('Lotto non valido')
        args.skip_mail = True
        print('Ripresa:', home)
    else:
        home = Path(tempfile.mkdtemp(prefix=datetime.now().strftime('%Y-%m-%d_%H-%M-%S_'), dir=batches))
        print('Lotto:', home, flush=True)
        for name in ('config', 'profile'):
            (home/name).symlink_to(root/name, target_is_directory=True)
        (home/'data').mkdir()
        (home/'data/jobs.db').touch()
    os.environ['JOB_AGENT_HOME'] = str(home)
    # Configuration paths are bound at import time.
    from .persistence.database import connect, ROOT
    if ROOT != home.resolve():
        raise RuntimeError('Avvia in un processo nuovo con python -m job_agent.bulk')
    with closing(connect()) as db:
        if args.reuse:
            seed(db, root/'data/jobs.db')
        return process(db, args, home)


if __name__ == '__main__':
    raise SystemExit(main())
