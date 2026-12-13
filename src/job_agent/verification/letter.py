"""Offline letter audit, independent of the CV and its generated references."""
import re
from job_agent.nlp.retrieval import read,check,index_profile,clean,sentences

def verify(path,profile,company='',ad=''):
    text,pages=read(path)
    _,orgs=index_profile(profile)
    issues=[]
    if company and company.casefold() not in text.casefold():
        issues.append('Azienda destinataria non citata. Controlla intestazione e motivazione.')
    if pages and pages>1 or len(text.split())>300:
        issues.append('Lettera lunga. Controlla il limite di parole.')
    if path.suffix=='.txt' and path.with_suffix('.pdf').exists():
        pdf,n=read(path.with_suffix('.pdf'))
        if n>1 or clean(pdf)!=clean(text):
            issues.append('Controllare PDF e corrispondenza con il testo')
    if re.search(r"the part of the vacancy|what stands out to me",text,re.I):
        issues.append('Apertura generica da semplificare')
    phrases=[clean(s) for s in sentences(text) if len(s.split())>=6]
    if len(phrases)!=len(set(phrases)):
        issues.append('Frase ripetuta nella lettera')
    claims=[]
    for s in sentences(text.replace('\n',' ') if pages else text):
        if re.match(r'^(Dear |Kind regards|Best regards)',s,re.I):
            continue
        if re.match(r"^I(?:['’]m| am) (?:applying|interested|drawn|excited)\b",s,re.I) and not re.search(
                r"\b(?:my|experience|background|previously|built|worked|implemented|developed|led|using|used|years|skills)\b|\d+%",s,re.I):
            continue
        markers=[]
        for alias,owner in orgs.items():
            for m in re.finditer(r'\b'+re.escape(alias)+r'\b',s,re.I):
                markers.append((m.start(),owner))
        markers.sort()
        if not markers and re.search(r'\b(?:I|we) (?:worked|developed|implemented|built|led|migrated|refactored)\b',s,re.I) and re.search(r'\bat [A-Z][a-z]+',s):
            issues.append('Verifica attribuzione a organizzazione o progetto: '+s)
        if markers:
            for i,(pos,owner) in enumerate(markers):
                start=0 if i==0 else pos
                end=markers[i+1][0] if i+1<len(markers) else len(s)
                claims.append((s[start:end],owner))
        elif re.search(r"\b(I|my|we|our)\b",s,re.I) and not re.search(r'\bI (would|hope|look forward|want to)\b',s,re.I):
            claims.append((s,''))
    return check('Letter',path,profile,claims,company,ad,issues)
