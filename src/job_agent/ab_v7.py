"""Five-job controlled experiment using the same OpenAI model for both variants."""
import argparse
from pathlib import Path
from contextlib import closing
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile

from .config import ROOT
from .compare import CLOUD, environment, summarize
from .editorial import preferences
from .persistence.reviews import profile

DEFAULT = ['4501330745','1013156297404901537333081','815146558701618193070115',
           '353591216156764603997842','860688397285756518400444']


def select(db,ids):
    result=[]
    for ident in dict.fromkeys(ids):
        row=db.execute("SELECT * FROM jobs WHERE id=? AND fetch_status='retrieved' AND trim(description)!=''",(ident,)).fetchone()
        if row and ident.isdigit():
            result.append(dict(row))
        else:
            raise ValueError('Descrizione non disponibile per '+ident+'. Specifica gli ID da confrontare.')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ids',nargs='*')
    parser.add_argument('--run',action='store_true',help='Use paid OpenAI calls for both versions')
    args=parser.parse_args()
    with closing(sqlite3.connect((ROOT/'data/jobs.db').as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        jobs=select(db,args.ids or DEFAULT)
    for job in jobs:
        print(job['id'],job['company'],job['title'])
    if not args.run:
        print('Anteprima. --run usa OpenAI a pagamento per entrambe le versioni.')
        return
    cv,prefs=profile()
    if not cv or not os.getenv('OPENAI_API_KEY','').strip():
        parser.error('Profilo o chiave API assenti')
    root=ROOT/'data/comparisons'
    root.mkdir(exist_ok=True,parents=True)
    run=Path(tempfile.mkdtemp(prefix='v7-',dir=root))
    print(run,flush=True)
    spec=dict(cv=cv,prefs=prefs,style=preferences(),contact=json.loads((ROOT/'profile/profile.json').read_text()),
              jobs=jobs,full=True,model=CLOUD)
    for variant in ('V6','V7'):
        home=run/variant
        (home/'data').mkdir(parents=True)
        shutil.copytree(ROOT/'config/prompts',home/'config/prompts')
        subprocess.run([sys.executable,'-m','job_agent.compare','_worker'],env=environment(home,CLOUD),
                       input=json.dumps(dict(spec,variant=variant)),text=True,check=True)
    return summarize(run,('V6','V7'),jobs)


if __name__=='__main__':
    raise SystemExit(main())
