"""Re-run local checks on saved writer output. No API, approval or publication."""
import argparse
from datetime import datetime
import json
from pathlib import Path

from .config import ROOT
from .generation import assurance, cv, direct
from .persistence.reviews import profile
from .providers.schema import validate


def replay(record: Path, dest: Path, text: str, contact: dict):
    source=json.loads((record.parent/'Source.json').read_text())
    job=source['job']
    _,groups,ev,work=cv.parse(text)
    if source['profile_version']!=assurance.digest(text) or source['evidence_version']!=assurance.digest(ev):
        raise ValueError('Profilo o prove cambiati')
    required={k:[i for i,r in ev.items() if r['entry']==k and r['bullet']] for k in work[:2]}
    guide=direct._focus(job,ev,work)
    events=json.loads(record.read_text())['events']
    pair=events[0]['output']
    validate(pair,direct.PAIR)
    try:
        direct.render_pair(dest,job,text,contact,dict(requirements=[],checklist=[]),dict(evidence=ev),pair,ev,groups,required,guide)
    except ValueError as exc:
        for item in pair['cv']['bullets']:
            if item['text'][:60] in str(exc):
                print('Punto da verificare:',item['text'])
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=Path)
    folder=parser.parse_args().run
    records=sorted(folder.glob('*/gpt-6.2-sol/Run.json'))
    if not records:
        parser.error('Nessuna risposta Sol archiviata')
    text,_=profile()
    contact=json.loads((ROOT/'profile/profile.json').read_text())
    output=ROOT/'data/local-replay'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    print(output)
    failed=0
    for record in records:
        ident=record.parent.parent.name
        try:
            replay(record,output/ident,text,contact)
            print(ident,'PDF verificati localmente, revisione Terra non eseguita')
        except (ValueError,IndexError,KeyError,OSError,OverflowError) as exc:
            failed+=1
            print(ident,'Da verificare:',exc)
    print(f'{len(records)-failed}/{len(records)} valide localmente, nessuna chiamata API')
    return int(bool(failed))


if __name__=='__main__':
    raise SystemExit(main())
