"""Quality of the actual application pair, independent of the vacancy fit score."""
import json
import re
from pypdf import PdfReader
from ..providers.schema import choices, obj, STRING

WEIGHTS = dict(relevance=25, evidence=20, credibility=20, writing=15,
               extraction=10, concision=5, layout=5)
LABELS = dict(relevance='Pertinenza', evidence='Riscontri concreti',
              credibility='Credibilità', writing='Scrittura',
              extraction='Estrazione PDF e struttura ATS', concision='Assenza di ripetizioni',
              layout='Impaginazione')
CRITERIA = ('relevance','evidence','credibility','writing','concision')
RATING = obj(dict(score=choices([str(i) for i in range(101)]),reason=STRING))
RATINGS = obj({k:RATING for k in CRITERIA})
RUBRIC = """
Rate the submitted CV and letter together as documents. Never rate the applicant's
likelihood of selection. Do not penalize gaps in the person's background. Evaluate
whether they use the best available honest examples for this role. For each rating
write one specific sentence in Italian citing the relevant document, with a fix
where needed. 90-100 excellent, 80-89 effective, 70-79 needs a focused edit,
below 70 needs rewriting. Rate independently:
relevance: prioritize the role's core work and concrete features early;
evidence: show supported tools applied to actual tasks, especially in work bullets;
credibility: verify attribution, scope, dates, scale, metrics, and decisions.
A pilot is not public rollout. Similar workflows do not imply the same operating
environment. Any unsupported claim requires verdict unsupported regardless of score;
writing: plain English, clear profile, natural motivation and readable short paragraphs.
Avoid technology inventories in letters, inflated impact, or invented tool choices;
concision: avoid redundant bullets and a letter that merely repeats the CV.
Select target for the weakest document even for pass. Include specific corrections
in notes for any score below 80. Do not give points for keyword repetition.
"""


def pdf_checks(folder, name, body):
    # CV text and order have already been checked against the Markdown by selection.
    cv=json.loads((folder/'CV_coverage.json').read_text())
    pages=PdfReader(folder/(name+'.pdf')).pages
    text=' '.join(page.extract_text() or '' for page in pages)
    def clean(value):
        return re.sub('[^a-z0-9]','',value.casefold())
    if not clean(text) or clean(text)!=clean(body):
        raise ValueError('Testo della lettera diverso dal PDF. Controllare caratteri e ordine.')
    headings=set(cv['headings'])
    missing={'Experience','Technical Skills','Education'}-headings
    extraction=100-15*len(missing)-min(40,10*len(cv['missing_in_pdf']))
    layout=100
    if cv['font_pt']<10:
        layout-=15
    if cv['utilization']<.75 or cv['utilization']>.98:
        layout-=10
    if len(pages)>1:
        layout-=30
    return dict(
        extraction=dict(score=extraction,reason=(
            f"Testo estratto in ordine da entrambi i PDF. Sezioni mancanti {len(missing)}. "
            f"Termini centrali assenti {', '.join(cv['missing_in_pdf']) or 'nessuno'}.")),
        layout=dict(score=layout,reason=(
            f"CV di {cv['pages']} pagina, corpo {cv['font_pt']} pt, "
            f"spazio utilizzato {cv['utilization']:.0%}. Pagine lettera {len(pages)}.")))


def evaluate(decision, checks, issues=()):
    ratings={**decision['ratings'],**checks}
    metrics=[dict(key=k,label=LABELS[k],weight=w,score=int(ratings[k]['score']),
                  reason=ratings[k]['reason']) for k,w in WEIGHTS.items()]
    if any(not 0<=m['score']<=100 for m in metrics):
        raise ValueError('Voto di revisione fuori scala')
    score=sum(m['score']*m['weight'] for m in metrics)//100
    reasons=[msg for _,key,msg in issues if key=='credibility']
    if decision['verdict']=='unsupported':
        reasons.append('Affermazione senza riscontro. '+next(iter(decision['notes']),ratings['credibility']['reason']))
    if int(ratings['credibility']['score'])<70:
        reasons.append('Credibilità sotto 70. '+ratings['credibility']['reason'])
    blocked=bool(reasons)
    manual=decision['verdict']=='revise'
    if blocked:
        label='Revisione obbligatoria'
    elif manual:
        label='Correzioni richieste, verifica manuale'
    elif score>=90:
        label='Pronta per la revisione finale'
    elif score>=80:
        label='Buona, miglioramenti facoltativi'
    elif score>=70:
        label='Revisione mirata'
    else:
        label='Rigenerazione necessaria'
    return dict(score=score,label=label,metrics=metrics,blocked=blocked,manual=manual,reasons=reasons,
                target='both' if score<70 else decision['target'],notes=decision['notes'])


def save(folder, history, selected=-1, **metadata):
    latest=history[selected]
    result=dict(**latest,**metadata,attempts=[h['score'] for h in history])
    (folder/'Quality.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    lines=[f"# Qualità candidatura · {latest['score']}/100",latest['label'],
           'Controllo locale dei PDF. Nessuna certificazione ATS esterna.',
           'Punteggi per tentativo · '+' → '.join(map(str,result['attempts']))]
    for m in latest['metrics']:
        lines.append(f"## {m['label']} · {m['score']}/100 · peso {m['weight']}%\n{m['reason']}")
    (folder/'Verification_Quality.md').write_text('\n\n'.join(lines+latest['notes']))
