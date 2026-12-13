"""One stable job directory, immutable version paths, and an atomic active pointer."""
import json
import re
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

def safe(text):
    return ' '.join(re.sub(r'[\x00-\x1f/\\:*?"<>|]+',' ',str(text)).split()).strip('. ')[:70] or 'Untitled'

def locate(root,ident):
    for marker in root.glob('*/.job-id'):
        if marker.read_text().strip()==str(ident):
            return marker.parent

def copy_bundle(folder,version,name):
    for group in ('current','job','review','internal'):
        (version/group).mkdir(mode=0o700)
    for f in folder.iterdir():
        if f.is_symlink() or not f.is_file() or f.name.startswith('.'):
            continue
        if f.name in ('CV.pdf','Cover_letter.pdf','Motivation.pdf'):
            to=version/'current'/(name+'_'+f.name)
        elif f.name in ('Offerta.md','Job_Description.txt','Job.json'):
            to=version/'job'/f.name
        elif f.name in ('Checklist.md','Matching.md') or f.name.startswith('Verification_'):
            to=version/'review'/f.name
        else:
            to=version/'internal'/f.name
        shutil.copy2(f,to)

def publish(root,folder,j,cv,v,stamp=None):
    root.mkdir(exist_ok=True,parents=True,mode=0o700)
    dest=locate(root,j['id'])
    if dest is None:
        label=safe(j['company'])+' - '+safe(j['title'])
        dest=root/label
        index=1
        while dest.exists() or dest.is_symlink():
            index+=1
            dest=root/f'{label} ({index})'
        dest.mkdir(mode=0o700)
        (dest/'.job-id').write_text(str(j['id']))
    history=dest/'history'
    history.mkdir(exist_ok=True)
    label=stamp or folder.name
    target=history/label
    n=1
    while target.exists():
        n+=1
        target=history/f'{label} ({n})'
    for group in ('current','job','review','internal'):
        link=dest/group
        if not link.is_symlink():
            link.symlink_to('.active/'+group,target_is_directory=True)
    with tempfile.TemporaryDirectory(dir=history) as t:
        version=Path(t)/'snapshot'
        version.mkdir()
        name=safe(cv.splitlines()[0].title()).replace(' ','_') if cv.strip() else 'Candidate'
        copy_bundle(folder,version,name)
        if v:
            lines=['# Matching',v.get('summary',''),*v.get('flags',[])]
            for r in v.get('requirements',[]):
                lines.append(f"- {r['label']} ({r['esito']})")
            (version/'review/Matching.md').write_text('\n\n'.join(lines))
        version.rename(target)
    link=dest/('.active-'+uuid4().hex)
    link.symlink_to(Path('history')/target.name,target_is_directory=True)
    link.replace(dest/'.active')
    if root/'.staging' in folder.parents:
        shutil.rmtree(folder)
        try:
            folder.parent.rmdir()
        except OSError:
            pass
    print(j["id"],dest.name)
    return dest
