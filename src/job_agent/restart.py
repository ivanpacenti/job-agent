"""Rebuild local offers from source, or swap back a complete snapshot."""
import argparse
from datetime import datetime
from pathlib import Path
import sqlite3
import tempfile
from contextlib import closing

import httpx
from .config import ROOT
from .shortlist import BOARDS, discover, reset


def restore(root, name):
    source = root/name
    if (Path(name).name != name or not name.startswith('backups-shortlist-')
            or source.is_symlink() or not source.is_dir()):
        raise ValueError('Backup non valido')
    names = ('data','applications')
    for base in (source,root):
        for part in names:
            folder = base/part
            if folder.is_symlink() or not folder.is_dir():
                raise ValueError('Archivio incompleto')
    db = source/'data/jobs.db'
    if db.is_symlink() or not db.is_file():
        raise ValueError('Database di backup assente')
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as con:
        if con.execute('PRAGMA quick_check').fetchone()[0]!='ok':
            raise ValueError('Database danneggiato')
        con.execute('SELECT id FROM jobs LIMIT 1')
    target = Path(tempfile.mkdtemp(dir=root,prefix='backups-shortlist-'+datetime.now().strftime('%Y%m%d-%H%M%S-')))
    moves = []
    try:
        for part in names:
            for a,b in [(root/part,target/part),(source/part,root/part)]:
                a.rename(b)
                moves.append((a,b))
    except BaseException:
        for a,b in reversed(moves):
            b.rename(a)
        raise
    print('Ripristino completato. Stato precedente salvato in',target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--reset',action='store_true')
    action.add_argument('--restore',metavar='NOME_BACKUP')
    args = parser.parse_args()
    if args.restore:
        return restore(ROOT,args.restore)
    with httpx.Client(timeout=30,trust_env=False) as client:
        rows = discover(client,BOARDS)
    print('Offerte dirette Ashby:',len(rows))
    if not args.reset:
        print('Anteprima. Usa --reset a dashboard ferma per includere Apple Mail.')
        return
    if not rows:
        raise SystemExit('Nessuna offerta Ashby. Archivio invariato.')
    backup = reset(ROOT,rows,mail=True)
    print('Per tornare indietro: uv run python -m job_agent.restart --restore',backup.name)


if __name__=='__main__':
    main()
