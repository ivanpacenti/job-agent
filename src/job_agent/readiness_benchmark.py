"""Reproducible offline retrieval checks and blind comparison of completed runs."""
import argparse
import json
from pathlib import Path
import random
import shutil
from statistics import mean

from .generation import direct, cv
from .generation.assurance import save, digest
from .persistence.reviews import profile

CASES = {
    'Software Engineer': 'Build REST APIs and user-facing applications. Test with CI/CD.',
    'Frontend Engineer': 'Design React and TypeScript forms that users can save and resume.',
    'Mobile Engineer': 'React Native, Swift, Firebase push notifications and mobile app delivery.',
    'Backend Engineer': 'Develop Python REST APIs with SQL databases and Docker.',
    'Platform Engineer': 'Automate release workflows using GitHub Actions and Python.',
    'DevOps Engineer': 'CI/CD pipelines, Kubernetes deployments and infrastructure management.',
    'DevSecOps Engineer': 'CI/CD, Terraform, Kubernetes and security reviews.',
    'MLOps Engineer': 'Build ML pipelines with Python, Docker and PyTorch.',
    'Graduate Developer': 'Support Python automation and automated testing.',
    'Weak fit: Embedded Engineer': 'Expert real-time embedded Rust and firmware engineering.',
}


def matrix(text: str) -> list:
    _,_,ev,work=cv.parse(text)
    result=[]
    for title,description in CASES.items():
        guide=direct._focus(dict(title=title,description=description),ev,work)
        graph=direct.accomplishments.graph(ev,description)
        result.append(dict(title=title,description=description,lead=guide['lead'],
                           top=guide['suggested'][:3],coverage=graph['skills']))
    return result


def summarize(root: Path) -> dict:
    rows=[json.loads(line) for line in (root/'results.jsonl').read_text().splitlines()]
    result={}
    for writer in sorted({r['writer'] for r in rows}):
        group=[r for r in rows if r['writer']==writer]
        result[writer]=dict(n=len(group),accepted=sum(not r['error'] for r in group),
            average_calls=mean(r['calls'] for r in group),average_seconds=mean(r['seconds'] for r in group),
            average_usd=mean(r['usd'] for r in group) if all(r['usd'] is not None for r in group) else None)
    return result


def blind(baseline: Path, candidate: Path, output: Path, seed: int) -> None:
    """Copy paired rendered artifacts only. Keep the key outside the review folder."""
    output.mkdir(mode=0o700,parents=True,exist_ok=False)
    rng=random.Random(seed)
    key={}
    for folder in sorted(baseline.glob('[0-9]*/gpt-6.2-sol')):
        ident=folder.parent.name
        sources=[folder,candidate/ident/'gpt-6.2-sol']
        if not ident.isdigit() or not all((p/'CV.pdf').is_file() and
                any((p/f).is_file() for f in ('Cover_letter.pdf','Motivation.pdf')) for p in sources):
            continue
        rng.shuffle(sources)
        for label,source in zip('AB',sources):
            target=output/ident/label
            target.mkdir(parents=True)
            for name in ('CV.pdf','Cover_letter.pdf','Motivation.pdf'):
                if (source/name).is_file():
                    shutil.copyfile(source/name,target/name)
            key[ident+'/'+label]=str(source)
    save(output.with_suffix('.key.json'),dict(seed=seed,pairs=key))
    if not key:
        raise ValueError('Nessuna coppia di PDF confrontabile')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--candidate',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--seed',type=int,default=173)
    args=parser.parse_args()
    if args.baseline and args.candidate:
        for path in (args.baseline,args.candidate):
            print(path,summarize(path))
        blind(args.baseline,args.candidate,args.out,args.seed)
    elif not args.baseline and not args.candidate:
        text,_=profile()
        if not text:
            parser.error('Profilo assente')
        if args.out.exists():
            parser.error('Scegli un nuovo file di output')
        save(args.out,dict(profile=digest(text),cases=matrix(text)))
    else:
        parser.error('Servono sia --baseline sia --candidate')


if __name__=='__main__':
    main()
