"""Offline CV audit, independent of the letter and generator."""
import re
from job_agent.nlp.retrieval import read,check,index_profile,clean

def verify(path,profile,company='',ad=''):
    text,pages=read(path)
    issues=[]
    if pages and pages>1:
        issues.append('CV su più pagine')
    if pages:
        text=re.sub(r'\n(?=[a-z])',' ',text)
    else:
        text=re.sub(r'(?m)^#+ ','',text)
    _,orgs=index_profile(profile)
    claims=[]
    section=owner=''
    for line in text.splitlines():
        s=line.strip()
        if not s:
            continue
        if s in ('Experience','Professional Experience','Profile','Selected Projects','Technical Skills','Education','Languages','Earlier Experience'):
            section=s
            owner=''
            continue
        if section in ('Experience','Professional Experience','Earlier Experience') and '|' in s and not s.startswith(('-','•')):
            owner=next((v for a,v in orgs.items() if s.casefold().startswith(a.casefold())),s.split('|')[0].strip())
            continue
        if section=='Education' and '|' in s and s.split('|')[0].strip().casefold() not in profile.casefold():
            issues.append('Istituto non riscontrato: '+s)
        if section in ('Profile','Technical Skills') or s.startswith(('- ','•')):
            claims.append((s,owner))
        elif section=='Education' and 'expected' in s.lower():
            expected=s.lower().split('expected')[-1].strip(': ')
            if not expected or expected not in profile.lower():
                issues.append('Data di laurea prevista senza riscontro')
    if not claims:
        issues.append('Formato CV non riconosciuto, ricerca generica')
        claims=[(s,'') for s in text.splitlines() if len(s)>40 and '@' not in s]
    if path.suffix=='.md':
        pdf=path.with_suffix('.pdf')
        if pdf.exists():
            body,pages=read(pdf)
            if pages!=1:
                issues.append('PDF con più pagine')
            if not body.strip() or any(clean(s.lstrip('- ')) not in clean(body) for s,_ in claims):
                issues.append('Controllare corrispondenza tra Markdown e testo PDF')
    return check('CV',path,profile,claims,company,ad,issues)
