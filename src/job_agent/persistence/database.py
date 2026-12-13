import sqlite3
from job_agent.config import ROOT

def connect():
    target=ROOT/'data/jobs.db'
    if not target.is_file():
        raise SystemExit("Esegui prima job-agent migrate o job-agent init")
    db = sqlite3.connect(target,timeout=30)
    db.row_factory = sqlite3.Row
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, url TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS browser_pauses(host TEXT PRIMARY KEY, until_ts INTEGER)')
        existing = {r[1] for r in db.execute('PRAGMA table_info(jobs)')}
        columns = {'title':'TEXT', 'company':'TEXT', 'description':'TEXT', 'source_url':'TEXT',
                   'source_meta':'TEXT', 'fetch_status':"TEXT DEFAULT 'pending'", 'checked_at':'INTEGER',
                   'retry_at':'INTEGER', 'fetch_error':'TEXT'}
        for name, kind in columns.items():
            if name not in existing:
                db.execute(f'ALTER TABLE jobs ADD COLUMN {name} {kind}')
        db.execute('CREATE TABLE IF NOT EXISTS alerts(job_id TEXT, subject TEXT, mail_date TEXT, PRIMARY KEY(job_id,subject,mail_date))')
        db.execute('''CREATE TABLE IF NOT EXISTS reviews(job_id TEXT, input_hash TEXT, model TEXT,
            category TEXT, priority TEXT, result_json TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(job_id,input_hash))''')
    return db
