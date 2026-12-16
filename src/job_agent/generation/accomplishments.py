"""Conservative retrieval hints. Only raw evidence may support a claim."""
import re
from collections import defaultdict
from .selection import terms

TOPICS = {
    'mobile': r'flutter|helpdesk|android|ios|swift|push notifications|testflight',
    'web': r'\bisa\b|tax analysis|web app|react(?! native)|typescript|frontend',
    'automation': r'documentation|nexus|github actions|ci/cd|pipelines?',
}
FACETS = {
    'ownership': r'from scratch|owned|ownership',
    'testing': r'test(s|ing)?|validation',
    'delivery': r'distribut\w*|deploy\w*|pilot|release',
    'impact': r'manual|by hand|feedback|saving|resume|users?|tickets?|automate\w*',
    'limits': r'staging|pilot|partial\w*|limited|assisted|targeted|prototype',
}
BRIDGES = {
    'react native': {'flutter','react','typescript'},
    'kubernetes': {'docker'}, 'jenkins': {'github actions'},
    'azure devops': {'github actions'}, 'aws': {'azure','gcp'},
    'terraform': set(), 'python': set(),
}


def matches(pattern: str, text: str) -> bool:
    return bool(re.search(r'\b(?:'+pattern+r')\b', text, re.I))


def graph(ev: dict, role: str) -> dict:
    groups = defaultdict(lambda: defaultdict(list))
    practical, knowledge = set(), set()
    for ref, row in ev.items():
        text = row['text']
        if row['context'] == 'aspiration':
            continue
        if row['context'] == 'theory' or row['kind'] not in ('work','project') or not row['bullet']:
            knowledge.update(terms(text))
            continue
        practical.update(terms(text))
        topic = next((k for k,p in TOPICS.items() if matches(p,text)), 'other')
        group = groups[row['entry']+'/'+row['context']+'/'+topic]
        group['activity'].append(ref)
        for key, pattern in FACETS.items():
            if matches(pattern,text):
                group[key].append(ref)
    links = {}
    for skill in sorted(terms(role)):
        near = sorted(practical & BRIDGES.get(skill,set()))
        links[skill] = ('direct' if skill in practical else
                        'transferable from '+', '.join(near) if near else
                        'related knowledge' if skill in knowledge else 'missing')
    return dict(groups=dict(groups), skills=links)


def prioritize(guide: dict, ev: dict, title: str) -> None:
    family = guide['family']
    if matches('devsecops|mlops', title):
        family = guide['family'] = 'platform'
    for ref in guide['priority']:
        text = ev[ref]['text']
        bonus = 0
        if family == 'mobile':
            if matches(r'helpdesk|mobile app(?:lication)?|flutter app',text) and matches(
                    r'built|developed|from scratch|ownership|architect\w*',text):
                bonus = 30
            elif matches('push notifications|firebase cloud messaging', text):
                bonus = 12
            elif matches('swift|targeted|minor',text):
                bonus = -15
        elif family == 'frontend':
            if terms(text) & {'react','typescript'}:
                bonus = 10
            if matches('forms?|resume|user interface|interactive',text):
                bonus += 6
        elif family == 'platform' and matches(TOPICS['automation'],text):
            bonus = 7 + 7 * matches(FACETS['impact'],text)
        guide['priority'][ref] += bonus
    order = sorted(guide['priority'], key=guide['priority'].get, reverse=True)
    guide['suggested'] = [r for r in order if guide['priority'][r]>0][:14]
    recent = [r for r in guide['suggested'] if ev[r]['kind']=='work']
    if recent and family != 'general':
        guide['lead'] = recent[0]


def scope(text: str, proof: str) -> None:
    text = affirmative(text,proof)
    proof = affirmative(proof,proof)
    for pattern in (r'led|managed a team', r'independently|solely', r'expert|expertise',
                    r'commercial(?:ly)?|publicly launched', r'owned|ownership',
                    r'senior|principal', r'production'):
        if matches(pattern,text) and not matches(pattern,proof):
            raise ValueError('Ambito non documentato ('+pattern+'): '+text[:95])
    if matches(r'commercial launch|commercially released|launched',text) and matches(
            r'not launched|never launched|not released|before launch|unfinished|partial(?:ly)?',proof):
        raise ValueError('Lancio commerciale non dimostrato')
    if matches('pilot|staging|partial deployment|prototype', proof) and matches(
            r'production|commercially|publicly released|public launch',text):
        raise ValueError('Verificare ambito del rilascio: '+text[:95])
    if matches('kubernetes|kubectl',text) and matches('staging',proof) and not matches('staging',text):
        raise ValueError('Specificare staging per Kubernetes')
    if 'react native' in terms(text) and 'react native' not in terms(proof):
        raise ValueError('React Native non dimostrato')


def affirmative(text: str, proof: str) -> str:
    """Exclude only explicit non-release clauses, never a following positive claim."""
    if not matches(r'partial(?:ly)?|pilot|prototype|unfinished|not launched|never launched|not released|before (?:commercial )?launch|no commercial launch|did not launch', proof):
        return text
    return re.sub(
        r'\b(?:(?:was |has |had )?(?:not|never) (?:been )?(?:commercially |publicly )?(?:launched|released)'
        r'|(?:did not|never) launch(?: commercially)?'
        r'|(?:without (?:a )?|no |prior to |before (?:a )?)(?:commercial|public) (?:launch|release)'
        r'|(?:did not|never) (?:reach|go into) (?:commercial launch|production))\b',
        '',text,flags=re.I)
