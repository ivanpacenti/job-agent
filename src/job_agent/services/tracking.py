"""Operations on local application snapshots. No external submissions."""
import hashlib
import fcntl
from . import approval
import json
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from job_agent.persistence.archive import locate

def folders(root):
    return sorted(p.parent for p in root.glob('*/.job-id') if p.parent.name!='.staging')

def require(root,ident):
    dest=locate(root,ident)
    if dest is None:
        raise ValueError(f'Candidatura {ident} assente')
    return dest

def submitted(root,ident):
    with (root/'.submission.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        _record(root,ident)


def _record(root,ident):
    dest=require(root,ident)
    identifiers=approval.job_keys(dest)
    approval.unsent(root,identifiers)
    token=None
    if any((dest/'internal'/name).exists() for name in ('Source.json','Quality.json')):
        token=approval.require_approval(dest)
    now=datetime.now().astimezone()
    active=(dest/'.active').resolve(strict=True)
    if not any((active/'current').glob('*_CV.pdf')):
        raise ValueError('Nessun CV disponibile')
    target=dest/'submitted'/now.strftime('%Y%m%d-%H%M%S-%f')
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        snapshot=Path(tmp)/'files'
        shutil.copytree(active/'current',snapshot)
        files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in snapshot.glob('*.pdf')}
        (snapshot/'receipt.json').write_text(json.dumps(dict(recorded_at=now.isoformat(),
            version=active.name,sha256=files,identifiers=sorted(identifiers),approval=token,state='SUBMITTED'),indent=2))
        if token and (approval.require_approval(dest)!=token or
                      files!={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (active/'current').glob('*.pdf')}):
            raise ValueError('Versione cambiata durante la registrazione')
        snapshot.rename(target)
    print('Registrazione manuale. Nessun invio esterno.',target)

def status(root):
    for dest in folders(root):
        ident=(dest/'.job-id').read_text().strip()
        sent=sorted((dest/'submitted').glob('*/receipt.json'))
        state='bozza'
        if (dest/'decision.json').exists() and not sent:
            try:
                approval.require_approval(dest)
                state='approvata'
            except ValueError:
                state='rifiutata o da verificare'
        if sent:
            data=json.loads(sent[-1].read_text())
            state='invio registrato '+data['recorded_at'][:10]
            if data['version']!=(dest/'.active').resolve().name:
                state+=' (versione precedente)'
        print(ident,'|',dest.name,'|',state)

def verify(root,ident,kind,cv):
    from job_agent.verification import cv as verify_cv, letter
    targets=[require(root,ident)] if ident else folders(root)
    if not targets:
        raise ValueError('Nessuna candidatura')
    for folder in targets:
        meta=json.loads((folder/'job/Job.json').read_text())
        ad=(folder/'job/Job_Description.txt').read_text()
        print(folder.name)
        for file,module in [('CV.md',verify_cv),('Cover_letter.txt',letter),('Motivation.txt',letter)]:
            if kind=='cv' and module is letter or kind=='letter' and module is verify_cv:
                continue
            original=folder/'internal'/file
            if not original.exists():
                continue
            pdf=list((folder/'current').glob('*_'+original.stem+'.pdf'))
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/file
                shutil.copyfile(original,path)
                if pdf:
                    shutil.copyfile(pdf[0],path.with_suffix('.pdf'))
                module.verify(path,cv,meta['company'],ad)
                for report in path.parent.glob('Verification_*'):
                    shutil.copyfile(report,folder/'review'/report.name)
