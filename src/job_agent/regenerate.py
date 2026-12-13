"""Re-evaluate and version existing local drafts without any search or submission."""
import argparse
import json
from contextlib import closing

import httpx

from .config import ROOT
from .persistence.database import connect
from .persistence.reviews import profile
from .services.tracking import folders
from .services.applications import prepare
from .matching.analyzer import review, category
from .shortlist import danish_required, exclusion


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ids', nargs='*', help='Default: all existing unsent drafts')
    parser.add_argument('--run', action='store_true', help='Call configured providers and create new versions')
    parser.add_argument('--allow-hours', action='store_true')
    args = parser.parse_args()
    root = ROOT/'applications'
    cv, prefs = profile()
    contact = json.loads((ROOT/'profile/profile.json').read_text())
    if not cv or not all(contact.get(k) for k in ('phone','email')):
        parser.error('Profilo incompleto')
    done = errors = 0
    with closing(connect()) as db, httpx.Client(timeout=120, trust_env=False) as client:
        for folder in folders(root):
            ident = (folder/'.job-id').read_text().strip()
            if args.ids and ident not in args.ids:
                continue
            if (folder/'submitted').exists():
                print(ident, 'già inviata, salto')
                continue
            row = db.execute("SELECT * FROM jobs WHERE id=? AND fetch_status='retrieved'", (ident,)).fetchone()
            if not row or not row['description'] or danish_required(row['description']):
                print(ident, 'testo assente, annuncio chiuso o danese obbligatorio')
                continue
            print(ident, row['company'], row['title'], flush=True)
            if not args.run:
                continue
            try:
                value, _ = review(db,client,row,category(row['title'],row['description']),cv,prefs)
                reason = exclusion(value,args.allow_hours)
                if reason:
                    print('Esclusa:',reason)
                    continue
                prepare(db,ident,cv,prefs,contact,root,letter=True,
                        schedule_draft=value['logistics']=='incompatibile')
                done += 1
            except (ValueError,TypeError,KeyError,IndexError,OverflowError,httpx.HTTPError,OSError) as exc:
                errors += 1
                print(ident, exc)
    if args.run:
        print('Nuove versioni:',done,'Errori:',errors)
    else:
        print('Anteprima senza chiamate API. Aggiungi --run per generare.')
    return int(bool(errors))


if __name__ == '__main__':
    raise SystemExit(main())
