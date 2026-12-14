"""Private, isolated comparison of generators on frozen job descriptions."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter

from .config import ROOT

LOCAL = ('qwen3:4b','qwen3:32b')
CLOUD = 'gpt-5.4-mini'


def cases(root, ids):
    jobs=[]
    for path in sorted((root/'applications').glob('*/job/Job.json')):
        meta=json.loads(path.read_text())
        ident=str(meta['id'])
        if ids and ident not in ids:
            continue
        description=(path.parent/'Job_Description.txt').read_text().strip()
        if not ident.isdigit() or not description or not meta.get('company') or not meta.get('title'):
            raise ValueError(f'Dossier incompleto: {path}')
        jobs.append(dict(id=ident,company=meta['company'],title=meta['title'],description=description,
                         source_meta='{}',url=meta.get('linkedin'),source_url=meta.get('source')))
    if not jobs or (set(ids)-{j['id'] for j in jobs}):
        raise ValueError('Controlla ID e dossier nella cartella applications')
    return jobs


def environment(home,model):
    env=dict(os.environ, JOB_AGENT_HOME=str(home),HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',
             LLM_PROVIDER='openai' if model==CLOUD else 'ollama',
             OPENAI_MODEL=CLOUD,OLLAMA_MODEL=model,OLLAMA_URL='http://127.0.0.1:11434/api/chat')
    if model!=CLOUD:
        env.pop('OPENAI_API_KEY',None)
    return env


def calls(path):
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def price(records):
    if not records or any(r['estimated_usd'] is None for r in records):
        return None
    return round(sum(r['estimated_usd'] for r in records),9)


def audit_metrics(reports):
    claims=[c for r in reports for c in r['claims']]
    atoms=[a for c in claims if c['nli'] for a in c['nli']['atoms']]
    return dict(flags=sum(len(r['issues']) for r in reports)+sum(bool(c['issues']) for c in claims),
                checked_atoms=len(atoms),neutral=sum(a['label']=='neutral' for a in atoms),
                contradictions=sum(a['label']=='contradiction' for a in atoms))


def worker():
    from .generation import cv,letter
    from .verification import cv as audit_cv, letter as audit_letter
    from .nlp.runtime import STATUS
    from .config import provider
    spec=json.loads(sys.stdin.read())
    model=spec['model']
    expected=('openai' if model==CLOUD else 'ollama',model)
    if any(provider(k)!=expected for k in ('cv','letter','matching','extraction')):
        raise RuntimeError('Provider inatteso')
    db=None
    if spec['full']:
        from .persistence.database import connect
        from .matching.analyzer import review,category
        import httpx
        (ROOT/'data/jobs.db').touch()
        db=connect()
    log=ROOT/'data/provider-calls.jsonl'
    for job in spec['jobs']:
        folder=ROOT/job['id']
        folder.mkdir()
        start=len(calls(log))
        result=dict(model=spec.get('variant',model),id=job['id'],success=False)
        clock=perf_counter()
        stage='match'
        try:
            v=dict(requirements=[],checklist=[])
            if db is not None and spec.get('variant')!='V7':
                with httpx.Client(timeout=600,trust_env=False) as client:
                    v,_=review(db,client,job,category(job['title'],job['description']),spec['cv'],spec['prefs'])
                result['priority']=v['priority']
                result['eligibility']=v['eligibility']
            stage='cv'
            if spec.get('variant')=='V7':
                from . import editorial
                stage='strategy'
                with httpx.Client(timeout=180,trust_env=False) as client:
                    strategy=editorial.plan(client,job,spec['cv'],spec['prefs'],spec['style'])
                    result['band']=strategy['band']
                    stage='editorial'
                    md,name=editorial.write(client,folder,job,spec['cv'],spec['prefs'],spec['contact'],v,strategy,spec['style'])
            else:
                md,pdf=cv.generate(spec['cv'],job,v,spec['contact'],folder)
                (folder/'CV.md').write_text(md)
                (folder/'CV.pdf').write_bytes(pdf)
                stage='letter'
                name=letter.write_letter(v['checklist'],job,md,spec['cv'],folder)
            result['profile']='## Profile' in md
            result['generation_s']=round(perf_counter()-clock,3)
            stage='verify'
            before=perf_counter()
            reports=[audit_cv.verify(folder/'CV.md',spec['cv'],job['company'],job['description']),
                     audit_letter.verify(folder/(name+'.txt'),spec['cv'],job['company'],job['description'])]
            result.update(audit_metrics(reports),verify_s=round(perf_counter()-before,3),success=True,
                          devices=dict(STATUS))
        except Exception as exc:
            result.update(failed_stage=stage,error=type(exc).__name__)
            if isinstance(exc,ValueError) and stage in ('cv','letter'):
                result['validation_reason']=str(exc).split(':',1)[0][:100]
            print(job['id'],stage,type(exc).__name__,str(exc)[:180],flush=True)
        records=calls(log)[start:]
        result.update(seconds=round(perf_counter()-clock,3),calls=len(records),
                      provider_s=round(sum(r['seconds'] for r in records),3),estimated_usd=price(records))
        (folder/'result.json').write_text(json.dumps(result,indent=2))
        print(result,flush=True)
    if db is not None:
        db.close()


def summarize(run,models,jobs):
    blind=run/'blind'
    blind.mkdir()
    mapping={}
    rows=[]
    for j in jobs:
        names=list(models)
        random.SystemRandom().shuffle(names)
        for i,m in enumerate(names):
            src=run/m.replace(':','-')/j['id']
            result=src/'result.json'
            if not result.exists():
                rows.append(dict(model=m,id=j['id'],success=False,failed_stage='worker',estimated_usd=None))
                continue
            row=json.loads(result.read_text())
            rows.append(row)
            if row['success']:
                code=j['id']+'-'+chr(65+i)
                mapping[code]=m
                target=blind/code
                target.mkdir()
                for pdf in src.glob('*.pdf'):
                    shutil.copyfile(pdf,target/pdf.name)
                (target/'Job.txt').write_text(j['company']+' | '+j['title']+'\n'+j['description'])
    with (blind/'ratings.csv').open('w',newline='') as stream:
        writer=csv.writer(stream)
        writer.writerow(['code','accuracy_1_5','tailoring_1_5','letter_naturalness_1_5','notes'])
        writer.writerows([key,'','','',''] for key in mapping)
    (run/'key.json').write_text(json.dumps(mapping,indent=2))
    totals={}
    for m in models:
        group=[r for r in rows if r['model']==m]
        good=[r for r in group if r['success']]
        totals[m]=dict(completed=len(good),attempted=len(group),usd=price(group),
                       median_generation_s=statistics.median(r['generation_s'] for r in good) if good else None,
                       flagged_claims_and_issues=sum(r['flags'] for r in good),
                       atoms=sum(r['checked_atoms'] for r in good),
                       neutral=sum(r['neutral'] for r in good),contradictions=sum(r['contradictions'] for r in good))
        print(m,totals[m])
    (run/'summary.json').write_text(json.dumps(dict(totals=totals,results=rows),indent=2))
    return int(any(not row['success'] for row in rows))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ids',nargs='*')
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--include-openai',action='store_true',help='Send generation inputs to OpenAI at API rates')
    parser.add_argument('--full',action='store_true',help='Also benchmark extraction and matching, without eligibility filtering')
    args=parser.parse_args()
    jobs=cases(ROOT,args.ids)
    models=LOCAL+((CLOUD,) if args.include_openai else ())
    print(models, 'full' if args.full else 'generation only',flush=True)
    for job in jobs:
        print(job['id'],job['company'],job['title'])
    if not args.run:
        print('Preview only. Add --run to generate.')
        return
    if args.include_openai and not os.getenv('OPENAI_API_KEY','').strip():
        parser.error('OPENAI_API_KEY mancante')
    from .persistence.reviews import profile
    cv,prefs=profile()
    if not cv:
        parser.error('Profilo mancante')
    inputs=dict(cv=cv,prefs=prefs if args.full else '',jobs=jobs,full=args.full,
                contact=json.loads((ROOT/'profile/profile.json').read_text()))
    root=ROOT/'data/comparisons'
    root.mkdir(exist_ok=True,parents=True)
    run=Path(tempfile.mkdtemp(dir=root,prefix='run-'))
    print('Output:',run,flush=True)
    digest=hashlib.sha256(json.dumps(inputs,sort_keys=True).encode()).hexdigest()
    (run/'manifest.json').write_text(json.dumps(dict(input_sha256=digest,models=models,full=args.full)))
    for model in models:
        home=run/model.replace(':','-')
        (home/'data').mkdir(parents=True)
        shutil.copytree(ROOT/'config/prompts',home/'config/prompts')
        print('Model',model,flush=True)
        subprocess.run([sys.executable,'-m','job_agent.compare','_worker'],env=environment(home,model),
                       input=json.dumps(dict(inputs,model=model)),text=True,check=False)
    return summarize(run,models,jobs)


if __name__=='__main__':
    if sys.argv[1:]==['_worker']:
        worker()
    else:
        raise SystemExit(main())
