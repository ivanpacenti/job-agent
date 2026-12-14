"""Calibrate willingness to apply separately from screening risk."""
import html
import unicodedata

RUBRIC = """
First identify the defining responsibility and the other distinct core outcomes.
Assess each once, grouping synonyms and alternative tools. For each direct or
transferable point give a short exact contiguous quote from the vacancy in quote,
mark weight primary (defining work), core (other major outcome) or supporting.
Cite specific evidence of doing the work, explain the bridge and its limits.
Prefer work/project bullets over headings. Preferences are never evidence.
A delivered cross-platform app is transferable to building mobile features on
another framework. It does not demonstrate that framework, push delivery or
native debugging. Likewise CI for a web app alone cannot establish mobile fit.
List uncovered responsibilities and explicit stack gaps in gaps. Optional
examples are not separate penalties. Ask only questions that change a decision.
Assess distance independently of stack overlap. adjacent means same kind of
work at plausible scope, distant means different work or major seniority gap,
blocked requires an explicit non-negotiable constraint contradicted by evidence.
Unknown availability is a question. Estimate screening risk separately in Italian
including explicit production stack demands. Give a concrete argument for applying
and the strongest objection in reason. Recommend Stretch when the defining work
transfers and other core outcomes are demonstrated despite a real learning curve.
Reserve Strong for demonstrated readiness. Do not write transferable skills as
direct experience in document angles. Choose band last.
"""


def calibrate(result, vacancy, evidence):
    def norm(text):
        text = unicodedata.normalize('NFKC', html.unescape(text)).casefold()
        text = text.translate(str.maketrans("’‘“”‐‑–—", "''\"\"----", "\u00ad\u200b"))
        return ' '.join(text.split())

    ad = norm(vacancy)
    anchors = []
    rejected = []
    kept = {'direct': [], 'transferable': []}
    for group in ('direct', 'transferable'):
        for item in result[group]:
            refs = item['sources']
            if not refs or any(ref not in evidence for ref in refs):
                rejected.append('Fonte assente o sconosciuta')
                continue
            quote = norm(item['quote'])
            if not quote or quote not in ad:
                rejected.append('Citazione non trovata nell’annuncio')
                continue
            kept[group].append(item)
            proofs = {norm(evidence[k]['text']) for k in refs
                      if evidence[k]['bullet'] and evidence[k]['kind'] in ('work','project')}
            if proofs and item['weight'] != 'supporting':
                anchors.append((item['weight'], quote, proofs))
    if rejected:
        if not any(kept.values()):
            raise ValueError('Nessun riscontro valido. '+rejected[0])
        result.update(kept)
        result.setdefault('questions', []).append(
            f'Riscontri esclusi per fonti o citazioni non verificabili: {len(rejected)}. '
            'Il punteggio del modello può risentirne.')
    bridge = any(w == 'primary' and q not in other and other not in q
                 and a - b and b - a
                 for w,q,a in anchors for _,other,b in anchors)
    band = result['band']
    result['model_band'] = band
    if result['distance'] == 'adjacent' and bridge and band in ('Weak match','Not recommended'):
        result['band'] = 'Stretch opportunity'
    return result
