import json
from datetime import date
from job_agent.matching.analyzer import category,review_key
from job_agent.config import ROOT


def profile():
    return tuple((ROOT/"profile"/f).read_text().strip() if (ROOT/"profile"/f).exists() else '' for f in ('experience.txt','preferences.txt'))


def cached(db,job,cv,prefs):
    key=review_key(job,category(job['title'],job['description']),cv,prefs)
    r=db.execute('SELECT result_json FROM reviews WHERE job_id=? AND input_hash=?',(job['id'],key)).fetchone()
    return json.loads(r[0]) if r else None


