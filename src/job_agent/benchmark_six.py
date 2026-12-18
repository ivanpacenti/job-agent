"""Benchmark the six highest active dashboard matches in a private directory."""
import argparse
from datetime import date, datetime
from itertools import combinations
import json
import os
import re
from zipfile import ZipFile, ZIP_DEFLATED

import httpx
from . import compare_direct as bench, editorial, web_dashboard
from .config import ROOT

WRITER = 'gpt-6.2-sol'


def select(rows):
    eligible = {}
    for row in rows:
        v = row.get('v7') or {}
        deadline = v.get('deadline') or row.get('deadline')
        if row.get('archived') or row.get('status') == 'closed':
            continue
        if deadline and deadline < date.today().isoformat():
            continue
        if (v.get('match') or 0) >= 70:
            eligible.setdefault(str(row['id']), (v['match'], deadline, row))
    return sorted(eligible.values(), key=lambda item: -item[0])[:6]


def words(text):
    return re.findall(r'\w+', text.casefold())


def content(text, cv):
    if cv:
        text = text.partition('## Education')[0]
        text = '\n'.join(line for line in text[text.index('## '):].splitlines()
                         if not line.startswith('#')) if '## ' in text else text
    else:
        text = re.sub(r'(?i)^\s*dear [^\n,]+,?', '', text)
        text = re.split(r'(?im)^\s*(?:kind regards|best regards|sincerely|yours sincerely|best),', text)[0]
    return text.strip()


def overlap(a, b):
    def grams(text):
        tokens = words(text)
        return set(zip(tokens, tokens[1:], tokens[2:]))
    left, right = grams(a), grams(b)
    if not left or not right:
        return 'N/D'
    return f'{len(left & right)/len(left | right):.1%}'


def documents(root, row):
    folder = root / str(row['job']) / WRITER
    name = next((n for n in ('Cover_letter', 'Motivation') if (folder/(n+'.pdf')).is_file()), None)
    if not name or not (folder/'CV.pdf').is_file():
        return
    paths = [folder/'CV.md', folder/(name+'.txt')]
    if all(p.is_file() for p in paths):
        return content(paths[0].read_text(), True), content(paths[1].read_text(), False), [
            folder/'CV.pdf', folder/(name+'.pdf')]


def report(root, rows, ads):
    n = len(rows)
    ready = sum(r['ready'] for r in rows)
    done = sum(r['completed'] for r in rows)
    known = all(r['usd'] is not None for r in rows)
    spent = sum(r['usd'] or 0 for r in rows)
    lines = ['# Benchmark delle sei offerte', '',
             f'Tentate {n}/6 · Completate {done}/6 ({done/6:.1%}) · Pronte per approvazione {ready}/6',
             f'Completate sui tentativi {done/n:.1%} · Tempo medio {sum(r["seconds"] for r in rows)/n:.1f} s',
             f'Costo stimato escluso matching {spent:.4f} USD · Media per tentativo {spent/n:.4f} USD'
             if known else 'Costo incompleto, media non disponibile.']
    if known and done:
        lines.append(f'Costo per bozza completata, inclusi fallimenti {spent/done:.4f} USD')
    lines += ['', 'Una bozza completata ha entrambi i PDF e nessun errore. Controllare lo stato prima di usarla.',
              'I voti del revisore riguardano la coppia CV e lettera. Verificare i fatti sul profilo, soprattutto dopo correzioni.']
    pairs = {}
    files = []
    for i, r in enumerate(rows, 1):
        lines += ['', f'## {i}. {r["company"]} / {r["title"]} ({r["match"]}%)',
                  f'{r["state"] or "Errore"} · Qualità {r["score"]} · {r["seconds"]} s · {r["usd"]} USD']
        if r['error']:
            lines.append(r['error'].replace(str(root), '.'))
        for m in r['metrics']:
            if m['key'] in ('credibility', 'evidence', 'relevance', 'concision'):
                lines += ['', f'**{m["label"]} {m["score"]}** {m["reason"]}']
        if not r['completed']:
            continue
        doc = documents(root, r)
        if not doc:
            lines.append('Testi mancanti per il confronto.')
            continue
        cv, letter, pdfs = doc
        pairs[i] = cv, letter
        files.extend(pdfs)
        ad = set(words(ads[i-1]))
        others = set().union(*(set(words(x)) for j, x in enumerate(ads, 1) if j != i))
        specific = sorted(w for w in ad - others if len(w) >= 5 and w in words(letter))
        lines += ['', 'Azienda citata nella lettera ' + ('sì' if r['company'].casefold() in letter.casefold() else 'no'),
                  'Termini della lettera esclusivi di questo annuncio nel campione · ' + (', '.join(specific[:12]) or 'nessuno')]
    lines += ['', '## Somiglianza tra le bozze completate', '',
              'Jaccard sulle sequenze di tre parole. Esclusi contatti, formazione e intestazioni del CV e saluti standard della lettera. Il 100% indica sequenze identiche. Il riuso di fatti può essere appropriato.',
              '', '| Offerte | CV | Lettere |', '|---|---:|---:|']
    for i, j in combinations(pairs, 2):
        cv, letter = (overlap(a, b) for a, b in zip(pairs[i], pairs[j]))
        lines.append(f'| {i} e {j} | {cv} | {letter} |')
    path = root/'report.md'
    path.write_text('\n'.join(lines)+'\n')
    with ZipFile(root/'benchmark.zip', 'w', ZIP_DEFLATED) as archive:
        for f in [path, *files]:
            archive.write(f, f.relative_to(root))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--budget', type=float, default=.50)
    args = parser.parse_args()
    if not 0 < args.budget < float('inf'):
        parser.error('Budget non valido')
    sample = select(web_dashboard.listing(ROOT, web_dashboard.bundles(ROOT/'applications')))
    for score, _, row in sample:
        print(score, row['id'], row['company'], row['title'])
    if len(sample) != 6:
        parser.error(f'Trovate {len(sample)} offerte valide su 6. Nessuna chiamata API.')
    jobs = bench.jobs(ROOT/'data/jobs.db', [str(r['id']) for _, _, r in sample])
    for job, (_, deadline, _) in zip(jobs, sample):
        bench.check_job(job, deadline)
    if not args.live:
        print('Anteprima gratuita. Usa --live per generare.')
        return
    if not os.getenv('OPENAI_API_KEY', '').strip():
        parser.error('OPENAI_API_KEY mancante')
    cv, prefs = bench.profile()
    if not cv:
        parser.error('Profilo mancante')
    contact = json.loads((ROOT/'profile/profile.json').read_text())
    root = ROOT/'data/dashboard-benchmark'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    root.mkdir(parents=True, mode=0o700)
    print(root, flush=True)
    rows = []
    spent = 0.
    with httpx.Client(timeout=180, trust_env=False) as client:
        for job, (score, _, _) in zip(jobs, sample):
            if spent >= args.budget:
                print('Soglia di spesa raggiunta')
                break
            full = editorial.source(job, cv, prefs, editorial.preferences())
            r = bench.run_one(client, root, job, cv, contact, full, WRITER, min(.15, args.budget-spent))
            completed = bool(r['renders'] and not r['error'] and r['state'] in ('READY_FOR_APPROVAL','HUMAN_REVIEW'))
            r.update(company=job['company'], title=job['title'], match=score, completed=completed,
                     ready=completed and r['state']=='READY_FOR_APPROVAL' and not r['human_review'])
            rows.append(r)
            with (root/'results.jsonl').open('a') as stream:
                print(json.dumps(r), file=stream)
            report(root, rows, [j['description'] for j in jobs])
            print(len(rows), r['company'], r['state'], r['usd'], r['seconds'], flush=True)
            if r['usd'] is None:
                print('Costo sconosciuto, confronto interrotto')
                break
            spent += r['usd']
    print(root/'benchmark.zip')


if __name__ == '__main__':
    main()
