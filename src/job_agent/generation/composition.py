"""Compose from cited evidence only. Keep the final text independently auditable."""
import re
from .selection import terms


def usable(row):
    text=row['text']
    return (row['bullet'] and row['context'] in ('work','academic','personal')
            and 6<=len(text.split())<=32 and len(text)<=245
            and not re.search(r'@|https?://|^#|\bL\d+\b|\bI\b|^Studied\b',text))


def candidates(ev, owner, guide):
    scores=guide['priority']
    ids=[k for k,v in ev.items() if v['entry']==owner and usable(v)]
    return sorted(ids,key=lambda k: (k==guide['lead'], scores.get(k,0)+
                  min(2,len(terms(ev[k]['text'])))),reverse=True)


def supplement(plan,ev,work,guide):
    """Offer the fitter concrete alternatives to a sparse or generic draft."""
    bullets=list(plan['bullets'])
    owners=list(work[:2])
    if guide['project']:
        owners.append(ev[guide['project']]['entry'])
    for owner in owners:
        ranked=candidates(ev,owner,guide)
        if len(ranked)<2:
            continue
        def owned(item):
            return bool(item['sources']) and all(ev.get(k,{}).get('entry')==owner for k in item['sources'])
        have=[b for b in bullets if owned(b)]
        if len(have)==1 and len(have[0]['text'].split())<=14 and not terms(have[0]['text']):
            if any(terms(ev[k]['text']) for k in ranked):
                bullets.remove(have.pop())
        used={k for b in have for k in b['sources']}
        seen=set().union(*(terms(b['text']) for b in have))
        limit=2 if owner not in work else 6 if ev.get(guide['lead'],{}).get('entry')==owner else 3
        for ref in ranked:
            if len(have)>=limit:
                break
            text=ev[ref]['text']
            new=terms(text)-seen
            if ref in used or not new:
                continue
            if owner in work and re.search(r'AI-assisted|limited exposure',text,re.I):
                continue
            if guide['priority'].get(ref,0)<=0 and (owner not in work or len(have)>=2):
                continue
            item=dict(text=text,sources=[ref])
            bullets.append(item)
            have.append(item)
            seen.update(new)
    return dict(plan,bullets=bullets)


def summary(ev, work, guide):
    """Summarize documented roles and tools without copying their bullet text."""
    from job_agent.nlp.retrieval import TECH
    owners=sorted(work[:2],key=lambda o:o!=ev.get(guide['lead'],{}).get('entry'))
    lines=[]
    sources=[]
    for owner in owners:
        title=ev[owner]['text'].split('|')
        if len(title)<2:
            continue
        tools={}
        refs=[]
        for k in candidates(ev,owner,guide):
            text=ev[k]['text']
            if re.search(r'AI-assisted|limited exposure|basic knowledge',text,re.I):
                continue
            names=re.findall(r'(?<![\w+#])(?:'+TECH+r')(?![\w+#])',text,re.I)
            for name in names:
                if name.casefold() not in tools and len(tools)<4:
                    tools[name.casefold()]=name
                    refs.append(k)
            if len(tools)>=2:
                break
        if not tools:
            continue
        names=list(tools.values())
        stack=', '.join(names[:-1])+' and '+names[-1] if len(names)>1 else names[0]
        role=title[1].strip()
        employer=title[0].strip()
        first=not lines
        if first:
            lines.append(f'{role} with experience using {stack} at {employer}.')
        else:
            lines.append(f'Worked with {stack} as {role} at {employer}.')
        # Use only short phrases found in the selected employer's evidence.
        phrases=[]
        for k in candidates(ev,owner,guide):
            match=re.search(r'\b(cross-platform mobile application|remote push notifications|'
                            r'unit tests|integration tests|software documentation generation|'
                            r'interactive UI controls|dynamic form generation|API response caching|'
                            r'CI/CD pipelines|document processing|release automation)\b',ev[k]['text'],re.I)
            if match and match[0].casefold() not in {p.casefold() for p in phrases}:
                phrase=match[0]
                phrases.append(phrase if phrase!='cross-platform mobile application' else 'a '+phrase)
                refs.append(k)
                if len(phrases)==3:
                    break
        if len(phrases)>=2:
            subjects=', '.join(phrases[:-1])+' and '+phrases[-1]
            if first:
                lines.append(f'Work included {subjects}.')
            else:
                lines[-1]=f'Worked on {subjects} at {employer}.'
        sources.extend([owner,*dict.fromkeys(refs)])
    if len(' '.join(lines).split())<45:
        for key,row in ev.items():
            if row['kind']!='education' or not re.search(r'\bin progress\b',row['text'],re.I):
                continue
            school,sep,degree=ev[row['entry']]['text'].partition(' | ')
            if sep and degree.startswith('MSc in '):
                short=re.search(r'\(([A-Z]{2,8})\)$',school)
                lines.append(f'Currently pursuing an {degree} at {short[1] if short else school}.')
                sources.extend([row['entry'],key])
                break
    if not lines:
        return None
    return dict(text=' '.join(lines),sources=sources)


CATEGORIES = [
    ('Mobile',r'flutter|dart|firebase|swift|kotlin|android|ios|react native|testflight|expo|sqflite'),
    ('Frontend',r'react|angular|typescript|javascript|css|html|vue|inertia|vite|tailwind'),
    ('Testing',r'playwright|pytest|selenium|testing|maestro|cypress|jest'),
    ('Cloud & DevOps',r'aws|amazon|azure|gcp|docker|kubernetes|proxmox|linux|github|ci/cd|terraform|nexus|git|ansible|cloudfront'),
    ('Databases',r'sql|postgres|mysql|redis'),
    ('Data & ML',r'pytorch|tensorflow|dvc|pandas|numpy|llm|nlp|rdf|sparql'),
    ('Backend',r'python|java|php|laravel|fastapi|laminas|api|rest|graphql|c#|asp.net|node'),
]


def skill_lines(skills,selected):
    body=' '.join(s for items in selected.values() for s in items).casefold()
    unique=list(dict.fromkeys(skills))
    unique.sort(key=lambda s:s.casefold() not in body)
    groups={}
    for skill in unique[:14]:
        group=next((label for label,pat in CATEGORIES if re.search(pat,skill,re.I)),'Other')
        groups.setdefault(group,[]).append(skill)
    if len(unique)<5 or len(groups)<2:
        return [', '.join(unique)]
    return [label+': '+', '.join(values) for label,values in groups.items()]
