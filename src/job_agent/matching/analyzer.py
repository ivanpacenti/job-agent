from job_agent.nlp.grounding import indirect
import argparse
import hashlib
import json
import os
import re

import httpx
from job_agent.persistence.database import ROOT, connect

from job_agent.config import prompt
from job_agent.providers.gateway import gateway
from job_agent.providers.schema import obj,array,choices,STRING
PROVIDER,MODEL,ask=gateway("matching")
EX_PROVIDER,EX_MODEL,extract=gateway("extraction")
CATEGORIES = ['student job', 'graduate program', 'altro', 'da verificare']
FIELDS = ('location','schedule','work_mode','start','deadline','salary','languages','seniority')
EXTRACT=prompt('extract')
ASSESS=prompt("assess") + """
Non inferire scala, throughput o sistemi distribuiti da API e Docker. Distinguere ERP,
CRM e contabilità. Nessuna equivalenza tra CI/CD e IaC. Se manca esperienza diretta nella
scala o nel contesto richiesto assegna incerto. Esamina separatamente ogni alternativa.
"""
CRITERION = obj({
    "label": STRING, "quote": STRING,
    "type": choices(["tecnico", "formazione", "lingua", "logistica", "altro"]),
    "weight": choices(["obbligatorio", "centrale", "preferenziale"]),
})
EXTRACT_SCHEMA = obj({"requirements": array(CRITERION), "facts": obj(dict.fromkeys(FIELDS, STRING))})
EVIDENCE = obj({
    "esito": choices(["soddisfatto", "incerto", "incompatibile"]),
    "proof_id": STRING,
    "origin": choices(["lavoro", "università", "altro", "da verificare"]),
    "assessment": STRING,
})


from job_agent.matching.rules import category, evaluate

def cited(quote, source):
    return isinstance(quote, str) and bool(quote.strip()) and ' '.join(quote.split()).casefold() in ' '.join(source.split()).casefold()


def evidence_lines(text, prefix):
    items = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if prefix == "C":
            if "@" in line and re.search(r"\S+@\S+\.\w+", line):
                continue
            if len(line.split()) < 3 and not re.search(r"\b(IELTS|C1|C2|B2|MSc|BSc)\b", line):
                continue
            if line.lstrip("# ").isupper() and not any(c.isdigit() for c in line):
                continue
        items[f"{prefix}{number}"] = line
    return items


def extract_ad(db, client, title, ad):
    payload = {"title": title, "annuncio": ad}
    signature = json.dumps([EX_PROVIDER, EX_MODEL, EXTRACT, EXTRACT_SCHEMA, payload])
    key = hashlib.sha256(signature.encode()).hexdigest()
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS job_extractions (
            fingerprint TEXT PRIMARY KEY, content TEXT NOT NULL)""")
    cached = db.execute("SELECT content FROM job_extractions WHERE fingerprint=?", (key,)).fetchone()
    if cached:
        return json.loads(cached[0])
    result = extract(client, EXTRACT, EXTRACT_SCHEMA, payload)
    requirements = result["requirements"]
    if requirements and all(cited(item["quote"], ad) for item in requirements):
        with db:
            db.execute("INSERT OR IGNORE INTO job_extractions VALUES (?,?)",
                       (key, json.dumps(result, ensure_ascii=False)))
    return result


def review_key(row,cat,cv,prefs):
    ad=row["description"]
    inputs = ["agent4-1", PROVIDER, MODEL, EXTRACT, ASSESS, EXTRACT_SCHEMA, EVIDENCE,
              row["title"], row["company"], cat, ad, cv, prefs, dict(row).get("source_meta"), dict(row).get("email_location")]
    if (EX_PROVIDER,EX_MODEL)!=(PROVIDER,MODEL): inputs.extend([EX_PROVIDER,EX_MODEL])
    key = hashlib.sha256(json.dumps(inputs, ensure_ascii=False).encode()).hexdigest()
    return key


def review(db, client, row, cat, cv, prefs):
    ad = row["description"]
    key = review_key(row,cat,cv,prefs)
    cached = db.execute("SELECT result_json FROM reviews WHERE job_id=? AND input_hash=?",
                        (row["id"], key)).fetchone()
    if cached:
        return json.loads(cached[0]), "cache"

    duplicate = db.execute("SELECT result_json FROM reviews WHERE input_hash=? LIMIT 1",
                           (key,)).fetchone()
    if duplicate:
        existing = json.loads(duplicate[0])
        with db:
            db.execute("INSERT OR IGNORE INTO reviews "
                       "(job_id,input_hash,model,category,priority,result_json) VALUES (?,?,?,?,?,?)",
                       (row["id"], key, MODEL, cat, existing["priority"], duplicate[0]))
        return existing, "cache"
    cv_lines = evidence_lines(cv, "C")
    pref_lines = evidence_lines(prefs, "P")
    if not cv_lines:
        raise ValueError("experience.txt non contiene righe utilizzabili")
    extracted = extract_ad(db, client, row["title"], ad)
    criteria = {f"r{i}": r for i, r in enumerate(extracted["requirements"], 1)
                if cited(r["quote"], ad)}
    if not criteria:
        raise ValueError("Nessun requisito verificabile")
    discarded = len(criteria) != len(extracted["requirements"])
    languages = {"Danese": r"\b(danish|danese|dansk)\b", "Inglese": r"\b(english|inglese|engelsk)\b"}
    expanded = {}
    seen = set()
    for ident, req in criteria.items():
        labels = [lang for lang, pattern in languages.items() if re.search(pattern, req["quote"], re.I)]
        joint = re.search(r"\b(danish and english|english and danish|dansk og engelsk|engelsk og dansk)\b",
                          " ".join(req["quote"].lower().split()))
        if joint and len(labels) == 2:
            for lang in labels:
                token = (lang, req["quote"], req["weight"])
                if token not in seen:
                    expanded[ident + lang] = dict(req, label=lang, type="lingua")
                    seen.add(token)
        else:
            expanded[ident] = req
    criteria = expanded
    decision = obj({
        "criterion_id": choices(list(criteria)),
        **EVIDENCE["properties"],
        "proof_id": choices(["NONE", *cv_lines, *pref_lines]),
    })
    schema = obj({"priority": choices(["alta", "media", "bassa", "da verificare"]),
                  "summary": STRING, "questions": array(STRING),
                  "highlights_ids": array(choices(list(cv_lines))),
                  "scores": array(decision)})
    value = ask(client, ASSESS, schema, {"title": row["title"], "cv": cv_lines,
                "preferences": pref_lines, "criteria": criteria})
    answers = value.pop("scores")
    scores = {item.pop("criterion_id"): item for item in answers}
    if set(scores) != set(criteria) or len(answers) != len(criteria):
        raise ValueError("Valutazione incompleta o duplicata. Estrazione riutilizzabile.")
    ranked = [cv_lines[k] for k in value.pop("highlights_ids")]
    rows = []
    for ident, criterion in criteria.items():
        score = scores[ident]
        ref = score.pop("proof_id").strip()
        pool = pref_lines if criterion["type"] == "logistica" else cv_lines
        proof = pool.get(ref, "")
        valid = bool(proof)
        pattern = languages.get(criterion["label"])
        if pattern:
            valid = valid and bool(re.search(pattern, proof, re.I))
        if valid and criterion['type']=='tecnico' and score['esito']=='soddisfatto' and indirect(criterion['quote'],proof):
            score.update(esito='incerto', assessment='Scala o contesto senza prova diretta')
        if not valid:
            proof = ""
            score.update(esito="incerto", origin="da verificare", assessment="da verificare")
        rows.append({"label": criterion["label"], "weight": criterion["weight"],
                     "type": criterion["type"], "job_quote": criterion["quote"],
                     "cv_quote": proof, **score})

    if not any(r["cv_quote"] for r in rows):
        raise ValueError(f"Nessuna prova valida su {len(rows)} requisiti, "
                         f"{len(cv_lines)} righe CV inviate. Esito non salvato.")
    value["requirements"] = rows
    value["facts"] = {k: v if cited(v, ad) else None for k, v in extracted["facts"].items()}
    meta = json.loads(dict(row).get("source_meta") or "{}")
    location = meta.get("location") or dict(row).get("email_location")
    if location:
        value["facts"]["location"] = location
    for field in ("start", "deadline"):
        phrase = value["facts"].get(field) or ""
        if not re.search(r"\d|snarest|as soon as possible|immediately|hurtigst|løbende|rolling|until filled|january|february|march|april|may|june|july|august|september|october|november|december", phrase, re.I):
            value["facts"][field] = None
    value["technical_priority"] = value["priority"]
    covered = [r for r in rows if r["esito"] == "soddisfatto" and r["type"] == "tecnico"]
    direct = [r["cv_quote"] for r in covered if r["weight"] != "preferenziale"]
    value["highlights"] = list(dict.fromkeys([q for q in ranked if q in direct] + direct))[:3]
    evaluate(value,ad,cv,cat,discarded)
    with db:
        db.execute(
            """INSERT OR REPLACE INTO reviews
               (job_id, input_hash, model, category, priority, result_json)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (row["id"], key, MODEL, cat, value["priority"],
             json.dumps(value, ensure_ascii=False)),
        )
    return value, "salvata"


def report(db, client, ids=(), selected=None, evaluate=True):
    if evaluate:
        print(f"Modello: {PROVIDER} / {MODEL}", flush=True)
    profile = ROOT / 'profile' / 'experience.txt'
    cv = profile.read_text().strip() if evaluate and profile.exists() else ''
    preferences = ROOT / 'profile' / 'preferences.txt'
    prefs = preferences.read_text().strip() if preferences.exists() else ''
    if evaluate and not cv:
        print('Aggiungi experience.txt per abilitare la valutazione. Importazione disponibile.')
    for row in db.execute('SELECT * FROM jobs ORDER BY company,title').fetchall():
        if ids and row['id'] not in ids:
            continue
        cat = category(row['title'],row['description'])
        if selected and selected != cat:
            continue
        print(f"\n{row['id']} | {row['company'] or '?'} | {row['title'] or '?'} | {cat}\n{row['url']}",flush=True)
        status = row['fetch_status']
        if status == 'closed':
            print('Candidature chiuse | archiviata')
            continue
        if row['fetch_error']:
            print(status, '|', row['fetch_error'])
        if not row['description'] or status in ('unavailable','not_found','blocked','unverified','incomplete','rate_limited','retry'):
            print('In attesa di una descrizione o di una fonte attiva.')
            continue
        print('Fonte:',row['source_url'] or 'descrizione già presente nel DB; stato attuale da verificare')
        if cv:
            try:
                result, mode = review(db,client,row,cat,cv,prefs)
            except (httpx.HTTPError,ValueError,TypeError,KeyError) as error:
                print(f'{PROVIDER} ({MODEL}): {error}. Valutazione da riprovare.')
                if isinstance(error,httpx.ConnectError):
                    cv = ''  # conserva la lista delle offerte anche con Ollama offline
                continue
            print(f"{result['priority'].upper()} ({mode}) | Logistica: {result['logistics']}")
            print("Idoneità", result["eligibility"], "| Tecnici",result["technical_count"])
            print(result["summary"])
            for item in result["checklist"]:
                print("  [ ]",item)
            for bullet in result["highlights"]:
                print(f"  CV: {bullet}")
            for req in result["requirements"]:
                print(f"\n[{req['weight']} · {req['esito']}] {req['label']} | {req['job_quote']}")
                print(f"  Prova: {req['cv_quote'] or 'da verificare'}")

            for field, value in result["facts"].items():
                if value:
                    print(f"  {field}: {value}")
