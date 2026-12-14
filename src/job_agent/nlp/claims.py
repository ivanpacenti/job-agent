"""Conservative English CV normalization. Original wording remains in reports."""
import re
from . import runtime

VERBS = ('built|developed|implemented|designed|deployed|integrated|migrated|automated|'
         'refactored|tested|validated|managed|evaluated|audited|created|maintained|'
         'worked|measured|compared|redesigned|combined|used|containerized|wrote')
GERUNDS = {'integrating':'integrated','migrating':'migrated','measuring':'measured',
           'evaluating':'evaluated','deploying':'deployed'}
HEDGE = re.compile(r"\b(?:not|no|never|without|didn't|helped|assisted|supported|may|could|would|"
                   r"hope|want|plan|interested|team|we|partly|contributed|aim|learning|if|or)\b",re.I)


def split(text):
    text=' '.join(text.lstrip(' •-').split())
    result=[]
    for sentence in re.split(r'(?<=[.!?])\s+(?=[A-Z])',text):
        sentence=sentence.rstrip('.')
        if not sentence:
            continue
        start=re.match(r'^(?P<prefix>(?:At [^,]+, )?)(?:I )?(?P<verb>'+VERBS+r')\b',sentence,re.I)
        if not start or HEDGE.search(sentence):
            result.append(sentence+'.')
            continue
        prefix=start['prefix']+'I '
        phrase=start['verb'].lower()+sentence[start.end():]
        gerunds='|'.join(GERUNDS) if re.search(r',\s+(?:'+'|'.join(GERUNDS)+r')\s',phrase) else r'(?!)'
        parts=re.split(r'(?:,\s+|,?\s+and\s+(?:I )?)(?=(?:'+VERBS+'|'+gerunds+r')\s)',phrase)
        if len(parts)>1 and ' ' not in parts[0]:
            if (parts[0],parts[1].split()[0]) in {('developed','deployed'),('designed','implemented'),
                                                   ('built','deployed'),('designed','developed')}:
                parts[0]+=' '+parts[1].partition(' ')[2]
            else:
                parts=[phrase]
        if any(' ' not in part or part.split()[1] in ('it','this','them') for part in parts):
            parts=[phrase]
        for part in parts:
            verb,_,tail=part.partition(' ')
            result.append(prefix+GERUNDS.get(verb,verb)+' '+tail+'.')
    return result


def assess(premise,text):
    atoms=[]
    # Compare complete statements, never substrings of negated or qualified claims.
    sources={' '.join(s.split()) for s in re.split(r'(?<=[.!?])\s+',premise)}
    for claim in split(text):
        # Only accept a literal full sentence or the first action of an
        # explicit first-person coordination. Keep all other atoms under NLI.
        literal=claim in sources or any(
            s.startswith(claim[:-1]+' and ') and claim.startswith('I ')
            and not HEDGE.search(s) and not re.search(r'\b(?:only|theory|hypothetically|simulation)\b',s,re.I)
            and len(split(s))>1 and claim==split(s)[0]
            for s in sources)
        prediction=(dict(label='entailment',confidence=1.0,method='literal')
                    if literal else runtime.assess(premise,claim))
        if not prediction:
            return None
        atoms.append(dict(claim=claim,**prediction))
    if not atoms:
        return None
    worst=max(atoms,key=lambda a:({'entailment':0,'neutral':1,'contradiction':2}[a['label']],
                                  -a['confidence'] if a['label']=='entailment' else a['confidence']))
    return dict(label=worst['label'],confidence=worst['confidence'],atoms=atoms)
