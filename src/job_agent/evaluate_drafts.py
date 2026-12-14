"""Audit current draft evidence without updating applications or opening the jobs database."""
import json
from pathlib import Path
import tempfile
from time import perf_counter

from sklearn.metrics.pairwise import cosine_similarity
from .config import ROOT
from .nlp import runtime, claims as atomic
from .nlp.retrieval import model
from .verification.letter import verify


def audit(folder, profile, pool):
    items=json.loads((folder/'internal/Evidence.json').read_text())
    # Text comparison avoids relying on line numbers after profile edits.
    texts=pool
    if not texts:
        raise ValueError('Nessuna fonte nel dossier')
    features=model()
    bank=features.fit_transform(texts)
    details=[]
    for row in items:
        if row['kind']=='skills':
            continue
        claim=row['text']
        expected=set(row['evidence'].values())
        scores=cosine_similarity(features.transform([claim]),bank)[0]
        base=sorted(range(len(texts)),key=lambda i:-scores[i])[:3]
        hybrid=runtime.order(claim,texts,scores,3)
        def hit(indices):
            return next((k for k,i in enumerate(indices,1) if texts[i] in expected),None)
        details.append(dict(claim=claim,tfidf=hit(base),hybrid=hit(hybrid) if runtime.STATUS.get('embed') in ('cpu','mps') else None,
                            sources=[texts[i] for i in hybrid],
                            raw_nli=runtime.assess(' '.join(row['evidence'].values()),claim),
                            cited_nli=atomic.assess(' '.join(row['evidence'].values()),claim)))
    letter=None
    for name in ('Cover_letter.txt','Motivation.txt'):
        src=folder/'internal'/name
        if src.is_file() and profile:
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/name
                path.write_bytes(src.read_bytes())
                company=json.loads((folder/'job/Job.json').read_text())['company']
                letter=verify(path,profile,company)
            break
    return dict(name=folder.name,claims=details,letter=letter)


def summary(reports):
    claims=[c for r in reports for c in r['claims']]
    return dict(total=len(claims),**{mode:dict(top1=sum(c[mode]==1 for c in claims),
                    top3=sum(c[mode] is not None for c in claims)) for mode in ('tfidf','hybrid')},
                nli_checked=sum(c['cited_nli'] is not None for c in claims))


def main():
    source=ROOT/'profile/experience.txt'
    profile=source.read_text() if source.exists() else ''
    result=[]
    errors=[]
    start=perf_counter()
    files=sorted((ROOT/'applications').glob('*/internal/Evidence.json'))
    pool={}
    valid=[]
    for path in files:
        try:
            pool.update(dict.fromkeys(t for row in json.loads(path.read_text())
                                      for t in row['evidence'].values() if t.strip()))
            valid.append(path)
        except (ValueError,TypeError,KeyError,OSError) as exc:
            errors.append([path.parent.parent.name,str(exc)])
    for folder in valid:
        root=folder.parent.parent
        try:
            print(root.name,flush=True)
            result.append(audit(root,profile,list(pool)))
        except (ValueError,KeyError,TypeError,OSError) as exc:
            errors.append([root.name,str(exc)])
    if not result:
        raise SystemExit('Nessun dossier valutabile: '+str(errors))
    output=ROOT/'data/draft-benchmark.json'
    output.parent.mkdir(exist_ok=True)
    stats=summary(result)
    from collections import Counter
    stats['transitions']=dict(Counter(
        c['raw_nli']['label']+' -> '+c['cited_nli']['label']
        for d in result for c in d['claims'] if c.get('raw_nli') and c.get('cited_nli')))
    if runtime.STATUS.get('embed') not in ('cpu','mps'):
        stats['hybrid']='non disponibile'
    stats['pool_size']=len(pool)
    report=dict(summary=stats,models=runtime.STATUS,elapsed_s=round(perf_counter()-start,2),
                errors=errors,dossiers=result)
    output.write_text(json.dumps(report,indent=2,ensure_ascii=False))
    print('Riscontro con fonti citate, non accuratezza fattuale:',stats)
    print('Modelli:',runtime.STATUS,'Errori:',errors,'Report:',output)
    return int(bool(errors))


if __name__=='__main__':
    raise SystemExit(main())
