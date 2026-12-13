"""Read-only import into an empty v6 workspace. No paid calls."""
from pathlib import Path
from datetime import datetime
import json
import shutil
import sqlite3
import tempfile
from .archive import publish

def backup(src,dst):
    original=sqlite3.connect(src.resolve().as_uri()+'?mode=ro',uri=True)
    copy=sqlite3.connect(dst)
    try:
        original.backup(copy)
        if copy.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise ValueError('Controllo integrità SQLite fallito')
        tables={r[0] for r in copy.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'jobs' not in tables:
            raise ValueError('Tabella jobs assente')
        return {name:copy.execute(f'SELECT count(*) FROM {name}').fetchone()[0] for name in ('jobs','reviews','alerts') if name in tables}
    finally:
        original.close()
        copy.close()

def migrate(source,root,dry=False):
    source=source.expanduser().resolve()
    db=source/'jobs-v4.db'
    if not db.exists():
        db=source/'jobs.db'
    if not db.is_file() or not (source/'experience.txt').is_file():
        raise ValueError('Servono experience.txt e jobs-v4.db o jobs.db nella cartella sorgente')
    if source==root:
        raise ValueError('Usa una cartella V6 separata dalla V5')
    targets=['profile','applications','data']
    if (source/'.env').is_file() and not (root/'.env').exists():
        targets.append('.env')
    for name in targets:
        p=root/name
        if p.exists() or p.is_symlink():
            raise ValueError(f'{p} esiste già. Migrazione interrotta per proteggere i dati.')
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage=Path(tmp)
        for sub in ('data','profile','applications'):
            (stage/sub).mkdir(mode=0o700)
        counts=backup(db,stage/'data/jobs.db')
        print('SQLite',db,counts)
        for n in ('profile.json','experience.txt','preferences.txt'):
            if (source/n).is_file():
                shutil.copyfile(source/n,stage/'profile'/n)
        if '.env' in targets:
            shutil.copyfile(source/'.env',stage/'.env')
            (stage/'.env').chmod(0o600)
        for a,b in [('drafts-v5/.cache','data/cache/cv'),('web-results','data/web-results')]:
            if (source/a).is_dir():
                shutil.copytree(source/a,stage/b,symlinks=True)
        cv=(source/'experience.txt').read_text()
        if not cv.strip():
            raise ValueError('Profilo vuoto')
        jobs={}
        with sqlite3.connect(stage/'data/jobs.db') as conn:
            conn.row_factory=sqlite3.Row
            for row in conn.execute('select * from jobs'):
                jobs[str(row['id'])]=dict(row)
        conn.close()
        versions=[]
        seen=set()
        for f in (source/'applications').glob('*/*/Job.json'):
            job=json.loads(f.read_text())
            stamp=datetime.fromisoformat(job['created']).strftime('%Y-%m-%d alle %H.%M.%S')
            versions.append((stamp,f.parent,job))
            marker=f.with_name('Original.txt')
            if marker.exists():
                seen.add(marker.read_text().strip())
        for f in (source/'drafts-v5').glob('*/*/CV.pdf'):
            folder=f.parent
            ident=folder.parent.name
            if ident+'/'+folder.name in seen:
                continue
            if ident not in jobs:
                print('Bozza senza record, conservata solo nella V5:',folder)
                continue
            stamp=datetime.strptime(folder.name,'%Y%m%d-%H%M%S-%f').strftime('%Y-%m-%d alle %H.%M.%S')
            versions.append((stamp,folder,jobs[ident]))
        for stamp,folder,j in sorted(versions,key=lambda r:(r[0],str(r[1]))):
            if not (folder/'CV.pdf').is_file():
                print('Versione incompleta, solo in V5:',folder)
                continue
            if not (folder/'Job.json').exists():
                from job_agent.generation.dossier import dossier
                temp=stage/'legacy'/folder.parent.name/folder.name
                shutil.copytree(folder,temp,symlinks=True)
                dossier(temp,j,{},datetime.strptime(stamp,'%Y-%m-%d alle %H.%M.%S'),True)
                folder=temp
            publish(stage/'applications',folder,j,cv,{},stamp)
        n=len(list((stage/'applications').glob('*/history/*/current/*_CV.pdf')))
        print('Versioni CV importabili:',n)
        (stage/'data/migration.json').write_text(json.dumps(dict(counts=counts,versions=n,source=db.name)))
        if dry:
            print('Simulazione completata. Nessun dato installato.')
            return
        moved=[]
        try:
            for name in targets:
                if (root/name).exists():
                    raise FileExistsError(root/name)
                (stage/name).rename(root/name)
                moved.append(name)
        except Exception:
            for name in reversed(moved):
                (root/name).rename(stage/name)
            raise
        print('Migrazione completata:',root)
