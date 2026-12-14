"""Optional local inference. No provider requests or automatic weight downloads."""
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import tempfile
import warnings

import numpy as np
from job_agent.config import ROOT

STATUS = {}
_DISABLED = set()
_CPU = set()


@lru_cache(maxsize=3)
def cached(kind):
    try:
        from huggingface_hub import snapshot_download
        from job_agent.benchmark import MODELS
        path = Path(snapshot_download(MODELS[kind], local_files_only=True))
        if (path/'model.safetensors').is_file():
            return str(path)
    except Exception as exc:
        STATUS[kind] = 'unavailable: '+type(exc).__name__
    return ''


def paths():
    if os.getenv('JOB_AGENT_NLP','auto').lower()=='off':
        return ('','','')
    return tuple(os.environ.get('JOB_AGENT_'+k.upper()) if 'JOB_AGENT_'+k.upper() in os.environ
                 else cached(k) for k in ('embed','rerank','nli'))


def preferred():
    import torch
    if os.getenv('JOB_AGENT_DEVICE','auto').lower()!='cpu' and torch.backends.mps.is_available():
        return 'mps'
    return 'cpu'


@lru_cache(maxsize=3)
def load(kind,path,device):
    from sentence_transformers import SentenceTransformer, CrossEncoder
    cls = SentenceTransformer if kind=='embed' else CrossEncoder
    return cls(path,device=device,local_files_only=True,trust_remote_code=False)


def attempt(kind,path,action):
    key=(kind,path)
    if not path or key in _DISABLED:
        return None
    try:
        device='cpu' if key in _CPU else preferred()
        try:
            result=action(load(kind,path,device))
        except Exception:
            if device!='mps':
                raise
            _CPU.add(key)
            device='cpu'
            result=action(load(kind,path,device))
        STATUS[kind]=device
        return result
    except Exception as exc:
        STATUS[kind]='fallback: '+type(exc).__name__
        _DISABLED.add(key)
        warnings.warn(f'{kind} disattivato per questa sessione: {exc}')
        return None


def vectors(net,path,texts):
    # Cache only the evidence corpus. Never persist search strings or raw profile text.
    key=hashlib.sha256(json.dumps([path,texts],ensure_ascii=False).encode()).hexdigest()
    directory=ROOT/'data/cache/embeddings'
    target=directory/(key+'.npy')
    try:
        values=np.load(target,allow_pickle=False)
        if values.ndim==2 and len(values)==len(texts) and np.isfinite(values).all():
            return values
    except (OSError,ValueError,EOFError):
        pass
    values=np.asarray(net.encode(texts,normalize_embeddings=True))
    try:
        directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        with tempfile.NamedTemporaryFile(dir=directory,delete=False) as tmp:
            np.save(tmp,values,allow_pickle=False)
        os.replace(tmp.name,target)
    except OSError as exc:
        warnings.warn(f'Cache non disponibile: {exc}')
    return values


def merge(first,second):
    # Keep the original three candidates, rerank within this group and then the rest.
    return sorted(first,key=lambda i:(first.index(i)>=3, first.index(i)+2*second.index(i)))


def order(query,texts,lexical,limit):
    embed,rerank,_=paths()
    scores=np.asarray(lexical)
    def similarity(net):
        q=net.encode([query],normalize_embeddings=True)[0]
        return vectors(net,embed,texts) @ q
    semantic=attempt('embed',embed,similarity)
    if semantic is not None:
        scores=.35*scores+.65*semantic
    best=sorted(range(len(texts)),key=lambda i:-scores[i])[:max(limit,16)]
    def reorder(net):
        values=net.predict([(query,texts[i]) for i in best])
        return [i for _,i in sorted(zip(values,best),key=lambda pair:-float(pair[0]))]
    second=attempt('rerank',rerank,reorder)
    return (merge(best,second) if second else best)[:limit]


def assess(premise,claim):
    from .grounding import classify
    return attempt('nli',paths()[2],lambda net: classify(net,premise,claim))
