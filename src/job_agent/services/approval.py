"""Approval for one immutable bundle. There is deliberately no submit API."""
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl, urlencode

from ..generation.assurance import digest, save
from ..persistence.archive import locate


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def active(dest: Path) -> Path:
    version = (dest/'.active').resolve(strict=True)
    if version.parent != (dest/'history').resolve():
        raise ValueError('Versione non valida')
    return version


def identity(version: Path) -> str:
    files = [*sorted((version/'current').glob('*.pdf')), version/'job/Job.json',
             version/'job/Job_Description.txt']
    files.extend(p for p in (version/'internal/Quality.json', version/'internal/Source.json') if p.exists())
    if not any(p.name.endswith('_CV.pdf') for p in files):
        raise ValueError('CV assente')
    if any(p.is_symlink() or not p.resolve().is_relative_to(version) for p in files):
        raise ValueError('Percorso documento non valido')
    return digest([version.name,[(p.name,sha256(p.read_bytes()).hexdigest()) for p in files]])


def keys(meta: dict, description: str) -> set[str]:
    result = {'id:'+str(meta['id'])}
    for key in ('linkedin','source','url','source_url'):
        link=urlsplit(meta.get(key) or '')
        if link.hostname and link.path.strip('/'):
            query=urlencode(sorted((k,v) for k,v in parse_qsl(link.query)
                                   if not k.lower().startswith(('utm_', 'trk', 'trackingid'))))
            result.add('url:'+link.hostname+link.path.rstrip('/')+('?'+query if query else ''))
    if description.strip() and meta.get('company') and meta.get('title'):
        result.add('text:'+digest([' '.join(t.lower().split()) for t in
                                  (meta['company'],meta['title'],description)]))
    return result


def job_keys(dest: Path) -> set[str]:
    meta=dest/'job/Job.json'
    result={'id:'+(dest/'.job-id').read_text().strip()}
    if meta.exists():
        description=dest/'job/Job_Description.txt'
        result.update(keys(json.loads(meta.read_text()),description.read_text() if description.exists() else ''))
    return result


def unsent(root: Path, identifiers: set[str]) -> None:
    for receipt in root.glob('*/submitted/*/receipt.json'):
        data=json.loads(receipt.read_text())
        recorded=set(data.get('identifiers',[])) or job_keys(receipt.parents[2])
        if recorded & identifiers:
            raise ValueError('Invio già registrato per questa offerta o duplicato')


def check_job(job: dict, deadline: str = '') -> None:
    meta=job.get('source_meta') or {}
    if isinstance(meta,str):
        try:
            meta=json.loads(meta)
        except ValueError:
            meta={}
    if job.get('fetch_status')=='closed':
        raise ValueError('Offerta chiusa')
    for raw in (deadline,job.get('deadline_iso'),(meta or {}).get('validThrough')):
        if raw and date.fromisoformat(str(raw)[:10]) < date.today():
            raise ValueError('Offerta scaduta')


def review(root: Path, job: dict, profile: str) -> tuple[Path,str]:
    dest=locate(root,str(job['id']))
    if dest is None:
        raise ValueError('Bozza non trovata')
    version=active(dest)
    source=json.loads((version/'internal/Source.json').read_text())
    check_job(job,source.get('deadline',''))
    if job.get('fetch_status')!='retrieved' or any(job.get(k)!=source['job'].get(k)
            for k in ('id','title','company','description','source_url','url')):
        raise ValueError('Annuncio cambiato o non disponibile')
    if (version/'job/Job_Description.txt').read_text()!=job['description']:
        raise ValueError('Descrizione della versione non coerente')
    if source['profile_version']!=digest(profile):
        raise ValueError('Profilo cambiato')
    quality=json.loads((version/'internal/Quality.json').read_text())
    if quality['blocked'] or quality['score']<source['threshold']:
        raise ValueError('Revisione non superata')
    unsent(root,job_keys(dest))
    return dest, identity(version)


def decide(dest: Path, token: str, approved: bool) -> None:
    version=active(dest)
    if token != identity(version):
        raise ValueError('Documenti cambiati. Riapri la versione aggiornata')
    if approved:
        unsent(dest.parent,job_keys(dest))
    save(dest/'decision.json',dict(version=version.name,token=token,
         state='APPROVED' if approved else 'REJECTED', at=stamp()))


def require_approval(dest: Path) -> str:
    version=active(dest)
    token=identity(version)
    path=dest/'decision.json'
    decision=json.loads(path.read_text()) if path.exists() else {}
    if decision.get('token')!=token or decision.get('state')!='APPROVED':
        raise ValueError('Approvazione assente o superata per questa versione')
    unsent(dest.parent,job_keys(dest))
    return token
