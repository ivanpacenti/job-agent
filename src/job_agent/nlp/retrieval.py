"""Local evidence retrieval. No API, model downloads, database or generator imports."""
from . import grounding, runtime, claims as atomic
import argparse
import hashlib
import json
import re
from pathlib import Path
from job_agent.config import SETTINGS
OPTIONS=SETTINGS.get("nlp",{})
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion
from sklearn.metrics.pairwise import cosine_similarity

TECH = 'Python|FastAPI|SQL|PostgreSQL|MySQL|AWS|Docker|React|Azure DevOps|Azure|Kubernetes|Terraform|GitHub Actions|Git|Playwright|Linux|PHP|Laravel|Flutter|Dart|Bash|Jama|Proxmox|Firebase|Redis|Kafka|Snowflake|dbt|Ollama|OpenAI|RAG|GraphQL|JavaScript|TypeScript|Java|Rust|SPARQL|SSH|REST APIs?|CI/CD|CIFAR-10|PyTorch|Jenkins|NLP|LLMs?|SQLite|Inertia.js|RDFLib|Laminas|REST|Power BI|Angular|Kotlin|Swift|Scala|C#|C\\+\\+'
def skills(s):
    return {re.sub(r'^(llm|rest api)s$',r'\1',t.casefold()) for t in re.findall(r'(?<![\w+#])(?:'+TECH+r')(?![\w+#])',s,re.I)}

def metrics(s):
    return set(re.findall(r'(?<!\w)\d+(?:[.,]\d+)*(?:%|x| million| billion)?(?!\w)',s.lower()))

def sentences(s):
    return [t.strip(' •-') for t in re.split(r'(?<=[.!?])\s+(?=[A-ZÆØÅ])|\n+',s) if len(t.strip())>10]

def model():
    return FeatureUnion([('words',TfidfVectorizer(ngram_range=(1,2),stop_words='english')),
                         ('chars',TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5)))],
                        transformer_weights={'words':.8,'chars':.6})

def clean(s):
    return ' '.join(s.casefold().replace('•',' ').replace('–','-').split())

def read(path):
    if path.suffix.lower()!='.pdf':
        return path.read_text(),None
    from pypdf import PdfReader
    pages=PdfReader(path).pages
    return '\n'.join(p.extract_text() or '' for p in pages),len(pages)

def index_profile(profile):
    rows=[]
    section=owner=''
    employers={}
    for i,raw in enumerate(profile.splitlines(),1):
        s=raw.strip()
        if not s or '@' in s or re.search(r'^\+?\d[ \d-]{7,}$',s):
            continue
        if s in ('PROFILE','PROFESSIONAL EXPERIENCE','EDUCATION','TECHNICAL EXPERIENCE BY CONTEXT',
                 'PERSONAL PROJECTS','SELECTED ACADEMIC PROJECTS','LANGUAGE CERTIFICATION'):
            section=s
            owner=''
            continue
        if section=='PROFESSIONAL EXPERIENCE' and ' | ' in s and not s.startswith('-') and not re.search(r'\b(19|20)\d\d\b',s):
            owner=s.split(' | ')[0].strip()
            alias=re.split(r'\s+|\(',owner)[0]
            if alias.casefold()=='italian':
                alias='Italian Army'
            if len(alias)>2:
                employers[alias]=owner
        rows.append((i,owner,s))
    if not rows:
        raise ValueError('Profilo vuoto')
    return rows,employers

def check(kind,path,profile,claims,company='',ad='',extra=()):
    rows,companies=index_profile(profile)
    texts=[r[2] for r in rows]
    features=model()
    bank=features.fit_transform(texts)
    issues=list(extra)
    matches=[]
    for text,employer in claims:
        sub=[i for i,r in enumerate(rows) if not employer or r[1]==employer]
        if not sub:
            issues.append('Azienda non riconosciuta: '+employer)
            continue
        similarities=cosine_similarity(features.transform([text]),bank[sub])[0]
        top=runtime.order(text,[texts[i] for i in sub],similarities,max(1,int(OPTIONS.get("top_k",3))))
        # Add exact context hits beyond top-k, still scoped to the same employer.
        remaining=grounding.qualifiers(text)
        for i in top:
            remaining -= grounding.qualifiers(texts[sub[i]])
        if remaining:
            for i in sorted(range(len(sub)), key=lambda i:-similarities[i]):
                hits=remaining & grounding.qualifiers(texts[sub[i]])
                if hits:
                    top.append(i)
                    remaining -= hits
                if not remaining:
                    break
        refs=[rows[sub[i]] for i in top]
        support=' '.join(texts[i] for i in sub)
        missing=skills(text)-skills(support)
        nums=metrics(text)-metrics(' '.join(t[2] for t in refs))
        premise=' '.join(t[2] for t in refs)
        notes=[]
        missing_context=grounding.gaps(text,premise)
        if missing_context:
            notes.append('Contesto non documentato nelle fonti vicine: '+', '.join(missing_context))
        # Skills lists are checked by token and evidence rules, not sentence NLI.
        is_list=kind=='CV' and text.count(',')>=2 and not text.endswith('.') and all(
            len(term.split())<=3 for term in text.split(','))
        verdict=None if is_list else atomic.assess(premise,text)
        if verdict and verdict['label']!='entailment':
            notes.append('NLI da verificare: '+verdict['label'])
        if missing:
            notes.append('Tecnologie senza riscontro'+(' presso '+employer if employer else '')+': '+', '.join(sorted(missing)))
        if nums:
            notes.append('Numeri da verificare: '+', '.join(sorted(nums)))
        if max(similarities)<float(OPTIONS.get("threshold",.16)):
            notes.append('Somiglianza lessicale debole')
        if re.search(r'\b(led|managed a team|expert|fluent|certified|owned|architected)\b',text,re.I) and not re.search(r'\b(led|managed a team|expert|fluent|certified|owned|architected)\b',support,re.I):
            notes.append('Livello di responsabilità o qualifica da confermare')
        matches.append(dict(text=text,company=employer,issues=notes,nli=verdict,
            sources=[dict(line=r[0],text=r[2],cosine=round(float(similarities[i]),3)) for i,r in zip(top,refs)]))
    if not matches:
        issues.append('Nessuna affermazione analizzabile')
    count=len(issues)+sum(bool(m['issues']) for m in matches)
    payload=dict(local_models=dict(runtime.STATUS),document=path.name,type=kind,company=company,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                 profile_sha256=hashlib.sha256(profile.encode()).hexdigest(),issues=issues,claims=matches,
                 status='Da verificare' if count else 'Nessun avviso automatico')
    if ad:
        payload['job_terms_not_mentioned']=sorted(skills(ad)-skills(read(path)[0]))
    out=path.with_name('Verification_'+kind)
    out.with_suffix('.json').write_text(json.dumps(payload,indent=2,ensure_ascii=False))
    lines=[f'# {kind} | '+payload['status'],f'{len(matches)} passaggi esaminati. {count} controlli da rivedere.',
           'TF-IDF su parole e caratteri. La similarità non dimostra la verità di una frase.',*issues]
    lines.append('Modelli locali: '+str(runtime.STATUS))
    for m in matches:
        if m['nli']:
            verdict=m['nli']
            lines.extend([f"- Riscontro letterale | {a['claim']}" if a.get('method')=='literal' else f"- {a['label']} ({a['confidence']:.1%}) | {a['claim']}" for a in verdict['atoms']])
            heading="### Riscontro letterale" if all(a.get('method')=='literal' for a in verdict['atoms']) else f"### NLI {verdict['label']} ({verdict['confidence']:.1%})"
            lines.extend([heading,m['text'],
                          *[f"- L{r['line']} | {r['text']}" for r in m['sources']]])
        if m['issues']:
            lines.extend(['### '+' · '.join(m['issues']),m['text'],*['- L'+str(r['line'])+' | '+r['text'] for r in m['sources']]])
    if payload.get('job_terms_not_mentioned'):
        lines+=['Termini dell’annuncio assenti, non necessariamente obbligatori: '+', '.join(payload['job_terms_not_mentioned'])]
    out.with_suffix('.md').write_text('\n\n'.join(lines)+'\n')
    print(kind,payload['status'],count)
    return payload
