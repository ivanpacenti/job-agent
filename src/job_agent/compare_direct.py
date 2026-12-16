"""Offline preflight by default. --live runs isolated drafts with a common reviewer."""
import argparse
from contextlib import closing
from datetime import datetime
import json
import os
import sqlite3
from time import perf_counter

import httpx

from . import editorial
from .config import ROOT, SETTINGS
from .services.approval import check_job
from .generation import direct
from .persistence.reviews import profile
from .providers import openai
from .providers.metrics import Meter

TARGETS = [('Teton', 'Software Engineer (Frontend)'), ('Teton', 'Software Engineer (Mobile)'),
           ('Pandektes', 'Platform Engineer')]
WRITERS = ('gpt-5.4', 'gpt-6.2-sol')
JUDGE = 'gpt-6.1-terra'


def jobs(path, ids):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = []
        if ids:
            for ident in dict.fromkeys(ids):
                row = db.execute('SELECT * FROM jobs WHERE id=?', (ident,)).fetchone()
                if not row or not (row['description'] or '').strip():
                    raise SystemExit(f'{ident}: annuncio assente o senza descrizione.')
                rows.append(dict(row))
        else:
            def norm(value):
                return ' '.join((value or '').casefold().split())

            entries = db.execute('SELECT * FROM jobs').fetchall()
            for company, title in TARGETS:
                candidates = [r for r in entries if norm(company) in norm(r['company'])
                              or norm(title) == norm(r['title'])]
                found = [r for r in candidates if norm(company) == norm(r['company'])
                         and norm(title) == norm(r['title']) and norm(r['description'])]
                if len(found) == 1:
                    rows.append(dict(found[0]))
                    continue
                print(f'Salto {company} / {title}: {len(found)} corrispondenze con descrizione.')
                for row in candidates:
                    state = 'con descrizione' if norm(row['description']) else 'senza descrizione'
                    print('  ID', row['id'], row['company'], row['title'], state)
        if not rows:
            raise SystemExit('Nessuna offerta utilizzabile. Specifica gli ID con descrizione.')
        return rows


def backend(model, stage, records):
    def ask(client, prompt, schema, data):
        meter = Meter(client, 'benchmark_'+stage, 'openai', model)
        try:
            result = openai.complete(meter, prompt, schema, data, model)
            meter.row['ok'] = True
            return result
        finally:
            meter.save()
            records.append(meter.row)
    return 'openai', model, ask


def run_one(client, root, job, cv, contact, full, writer, limit):
    records = []
    folder = root / str(int(job['id'])) / writer
    started = perf_counter()
    error = None
    try:
        direct.write(client, folder, job, cv, contact, dict(requirements=[], checklist=[]),
                     full, dict(SETTINGS.get('direct',{}),max_usd=limit), backend(writer, 'writer', records),
                     backend(JUDGE, 'judge', records), editorial.EDITOR, editorial.REVIEW,
                     editorial.ReviewFailure)
    except (ValueError, httpx.HTTPError, OverflowError) as exc:
        error = str(exc)[:500]
    path = folder / 'Quality.json'
    quality = json.loads(path.read_text()) if path.exists() else {}
    costs = [r['estimated_usd'] for r in records]
    trace=folder/'Run.json'
    run=json.loads(trace.read_text()) if trace.exists() else {}
    reviews=[e['output'] for e in run.get('events',[]) if 'ratings' in e['output']]
    return dict(state=run.get('state'), recovered=run.get('reused',0),
                human_review=quality.get('manual'), metrics=quality.get('metrics',[]),
                corrected=bool(run.get('applied')),
                findings=[f['severity'] for d in reviews for f in d.get('findings',[])],
                renders=(folder/'CV.pdf').exists() and any((folder/f).exists() for f in ('Cover_letter.pdf','Motivation.pdf')),
                job=job['id'], writer=writer, judge=JUDGE, error=error,
                score=quality.get('score'), attempts=quality.get('attempts'),
                seconds=round(perf_counter()-started, 2), calls=len(records),
                usd=None if None in costs else round(sum(costs), 7))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ids', nargs='*')
    parser.add_argument('--sol-only',action='store_true',help='Confronta con la baseline Sol già salvata')
    parser.add_argument('--live', action='store_true', help='Invia dati a OpenAI a pagamento')
    parser.add_argument('--budget', type=float, default=.45, help='USD totali, ultima chiamata esclusa dal controllo preventivo')
    args = parser.parse_args()
    if not 0 < args.budget < float('inf'):
        parser.error('Budget non valido')
    rows = jobs(ROOT/'data/jobs.db', args.ids)
    writers=('gpt-6.2-sol',) if args.sol_only else WRITERS
    for job in rows:
        check_job(job)
    cv, prefs = profile()
    if not cv:
        parser.error('Profilo mancante')
    for job in rows:
        print(job['id'], job['company'], job['title'])
    print('Generatori', writers, 'Revisore', JUDGE, 'Soglia USD', args.budget)
    if not args.live:
        print('Simulazione senza chiamate API. Usa --live per generare.')
        return
    if not os.getenv('OPENAI_API_KEY', '').strip():
        parser.error('OPENAI_API_KEY mancante')
    contact = json.loads((ROOT/'profile/profile.json').read_text())
    root = ROOT/'data/direct-comparison'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    root.mkdir(parents=True, mode=0o700)
    print(root)
    spent = 0.
    with httpx.Client(timeout=180, trust_env=False) as client:
        for job in rows:
            full = editorial.source(job, cv, prefs, editorial.preferences())
            for writer in writers:
                if spent >= args.budget:
                    print('Soglia raggiunta')
                    return
                row = run_one(client, root, job, cv, contact, full, writer,
                              min(.15, args.budget-spent))
                print({k:v for k,v in row.items() if k!='metrics'}, flush=True)
                with (root/'results.jsonl').open('a') as stream:
                    print(json.dumps(row), file=stream)
                if row['usd'] is None:
                    print('Costo sconosciuto, confronto interrotto')
                    return
                spent += row['usd']
                print(f'Totale stimato USD {spent:.4f}')


if __name__ == '__main__':
    main()
