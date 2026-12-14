"""Evidence constraints and optional local semantic models. No downloads."""
from functools import lru_cache
import os
from pathlib import Path
import re

PATTERNS = {
    'real-time': r'real[ -]?time',
    'startup': r'start[ -]?ups?|scale[ -]?ups?',
    'large-scale': r'large[ -]scale|at scale',
    'distributed': r'distributed',
    'high-throughput': r'high[ -]throughput',
    'IaC': r'infrastructure as code|iac|terraform|pulumi|cloudformation',
    'Terraform': r'terraform',
    'financial data': r'financial data(?: workflows?)?',
    'financial records': r'financial records?',
    'financial controls': r'financial controls?',
    'ERP': r'erp',
    'CRM': r'crm',
    'production': r'production|live infrastructure',
    'team lead': r'led a team|managed a team|team lead',
    'ownership': r'owned|ownership',
    'performance tuning': r'performance (?:tuning|optimi[sz]ation)|optimi[sz]ed queries',
}


def qualifiers(text):
    return {k for k, pattern in PATTERNS.items()
            if re.search(r'\b(?:'+pattern+r')\b', text, re.I)}


def gaps(text, proof):
    return sorted(qualifiers(text) - qualifiers(proof))


def indirect(quote, proof):
    if re.search(r'\b(?:or|either|eller)\b', quote, re.I):
        return False
    return bool(gaps(quote, proof))


def origin(section, text):
    if re.search(r'\b(?:aspire|want to learn|interested in learning|learning goals?)\b', text, re.I):
        return 'aspiration'
    if re.search(r'\b(?:theoretical|theory only)\b', text, re.I):
        return 'theory'
    return {'PROFESSIONAL EXPERIENCE':'work','SELECTED ACADEMIC PROJECTS':'academic',
            'PERSONAL PROJECTS':'personal','EDUCATION':'academic'}.get(section,'unspecified')


def config():
    return tuple(os.getenv('JOB_AGENT_'+k, '') for k in ('EMBED','RERANK','NLI'))


@lru_cache(maxsize=3)
def local(kind, path):
    if not Path(path).is_dir():
        raise ValueError(f'Modello locale assente: {path}')
    try:
        from sentence_transformers import SentenceTransformer, CrossEncoder
    except ImportError as exc:
        raise ValueError('Installa sentence-transformers per i modelli locali') from exc
    cls = SentenceTransformer if kind == 'embed' else CrossEncoder
    return cls(path, local_files_only=True, trust_remote_code=False)


def rank(query, evidence, limit=8, *, benchmark=False):
    from .retrieval import model
    from sklearn.metrics.pairwise import cosine_similarity
    keys = [k for k,v in evidence.items() if v['bullet'] and v['kind'] in ('work','project')
            and v.get('context') not in ('aspiration','theory')]
    if not keys:
        return []
    texts = [evidence[k]['text'] for k in keys]
    embed, rerank, _ = config()
    bank = model().fit_transform([query, *texts])
    scores = cosine_similarity(bank[:1],bank[1:])[0]
    if not benchmark:
        from .runtime import order
        return [keys[i] for i in order(query,texts,scores,limit)]
    if embed:
        vectors = local('embed',embed).encode([query,*texts], normalize_embeddings=True)
        scores = .35*scores + .65*cosine_similarity(vectors[:1],vectors[1:])[0]
    best = sorted(range(len(keys)),key=lambda i:-scores[i])[:max(limit,16)]
    if rerank:
        values = local('rerank',rerank).predict([(query,texts[i]) for i in best])
        best = [i for _,i in sorted(zip(values,best),key=lambda pair:-float(pair[0]))]
    return [keys[i] for i in best[:limit]]


def inference(premise, claim):
    path = config()[2]
    if not path:
        return None
    return classify(local('nli',path),premise,claim)


def classify(net,premise,claim):
    labels = {int(i):str(v).lower() for i,v in net.model.config.id2label.items()}
    if set(labels.values()) != {'entailment','neutral','contradiction'}:
        raise ValueError('Servono etichette NLI esplicite: entailment, neutral, contradiction')
    probs = net.predict([(premise,claim)],apply_softmax=True)[0]
    index = int(probs.argmax())
    return {'label':labels[index],'confidence':round(float(probs[index]),3)}
