"""Small synthetic regression benchmark. No profile, DB or provider calls."""
import argparse
import gc
import json
import platform
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

from .nlp import grounding

MODELS = {
    'embed': 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2',
    'rerank': 'cross-encoder/ms-marco-MiniLM-L6-v2',
    'nli': 'cross-encoder/nli-deberta-v3-small',
}

# Each query has one expected evidence line. Other examples act as distractors.
CASES = [
    ('Connect factory machines to enterprise business systems', 'Integrated equipment on the shop floor with ERP.'),
    ('Measure neural network training speed', 'Benchmarked mixed precision and batch sizes on an image classifier.'),
    ('Release automation for mobile apps', 'Built a CI/CD workflow with GitHub Actions for deploying phone applications.'),
    ('Data quality in education research', 'Audited duplicate student interactions and repeat enrolments.'),
    ('Automated browser testing', 'Replaced shell scripts with Playwright validation suites.'),
    ('Maintain links between requirements and tests', 'Preserved traceability during a documentation migration.'),
    ('Backend web development in Python', 'Implemented REST endpoints using FastAPI and Python.'),
    ('Drift og udrulning af containere', 'Deployed Docker containers on virtual machines.'),
]
NLI = [
    (0,'I connected equipment to an ERP system.','entailment'),
    (0,'I managed a financial accounting team.','neutral'),
    (1,'I compared different batch sizes.','entailment'),
    (1,'I never benchmarked mixed precision.','contradiction'),
    (2,'I used GitHub Actions.','entailment'),
    (2,'I managed production Terraform infrastructure.','neutral'),
    (3,'I did not examine any student interactions.','contradiction'),
    (4,'I built a real-time data platform.','neutral'),
    (6,'I never used Python.','contradiction'),
    (7,'I worked at a startup.','neutral'),
]


def retrieval():
    evidence = {i:dict(text=t,kind='work',bullet=True) for i,(_,t) in enumerate(CASES)}
    positions = [grounding.rank(q,evidence,benchmark=True).index(i)+1 for i,(q,_) in enumerate(CASES)]
    return dict(top1=positions.count(1),top3=sum(i<=3 for i in positions),total=len(positions),ranks=positions)


def verify():
    guesses = [grounding.inference('I '+CASES[i][1][0].lower()+CASES[i][1][1:],claim)['label']
               for i,claim,_ in NLI]
    return dict(correct=sum(g==r[2] for g,r in zip(guesses,NLI)),total=len(NLI),
                false_support=sum(g=='entailment' and r[2]!='entailment' for g,r in zip(guesses,NLI)),
                predictions=guesses)


def timed(fn, repeats, sync=lambda:None):
    fn()
    samples=[]
    for _ in range(repeats):
        sync()
        start=perf_counter()
        result=fn()
        sync()
        samples.append(round(1000*(perf_counter()-start),2))
    return dict(**result,median_ms=median(samples),samples_ms=samples)


def run(device, paths, repeats):
    import torch
    from sentence_transformers import SentenceTransformer, CrossEncoder
    models={}
    results={}
    sync=torch.mps.synchronize if device=='mps' else lambda:None
    for kind,cls in [('embed',SentenceTransformer),('rerank',CrossEncoder),('nli',CrossEncoder)]:
        try:
            if kind=='nli':
                models.clear()
                gc.collect()
            models[kind]=cls(paths[kind],device=device,local_files_only=True,trust_remote_code=False)
            options=(paths['embed'],paths['rerank'] if kind=='rerank' else '',paths['nli'] if kind=='nli' else '')
            with patch.object(grounding,'config',return_value=options), patch.object(
                    grounding,'local',side_effect=lambda name,path: models[name]):
                results[kind]=timed(verify if kind=='nli' else retrieval,repeats,sync)
            print(device,kind,results[kind],flush=True)
        except (RuntimeError, ValueError, OSError, KeyError, TypeError, ImportError) as exc:
            results[kind]={'error':str(exc)[:400]}
            print(device,kind,results[kind],flush=True)
    return results


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline',action='store_true',help='Solo TF-IDF, senza download')
    parser.add_argument('--offline',action='store_true',help='Usa esclusivamente la cache Hugging Face')
    parser.add_argument('--repeats',type=int,default=3)
    args=parser.parse_args()
    if args.repeats<1:
        parser.error('Servono almeno 1 ripetizione')
    out=Path('data')/('baseline.json' if args.baseline else 'nlp-benchmark.json')
    out.parent.mkdir(exist_ok=True)
    result={'platform':platform.platform(),'python':platform.python_version(),'repeats':args.repeats}
    with patch.object(grounding,'config',return_value=('','','')):
        result['tfidf']=timed(retrieval,args.repeats)
    print('TF-IDF',result['tfidf'],flush=True)
    if not args.baseline:
        import torch
        from huggingface_hub import snapshot_download
        result['versions']={k:version(k) for k in ('torch','transformers','sentence-transformers')}
        result['mps_available']=torch.backends.mps.is_available()
        paths={}
        for kind,name in MODELS.items():
            print('Modello:',name,flush=True)
            paths[kind]=snapshot_download(name,local_files_only=args.offline,
                allow_patterns=['*.json','*.txt','*.model','*.safetensors'],
                ignore_patterns=['onnx/*','openvino/*','*.onnx*'])
        result['models']={k:dict(name=MODELS[k],revision=Path(v).name) for k,v in paths.items()}
        for device in (['cpu','mps'] if result['mps_available'] else ['cpu']):
            result[device]=run(device,paths,args.repeats)
            out.write_text(json.dumps(result,indent=2))
    out.write_text(json.dumps(result,indent=2))
    print(out)
    return int(any('error' in stage for device in ('cpu','mps') for stage in result.get(device,{}).values()))


if __name__=='__main__':
    raise SystemExit(main())
