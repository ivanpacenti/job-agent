"""Validate the December replay locally. Optional matching runs on a SQLite snapshot."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import unquote
from dotenv import load_dotenv
from job_agent.persistence.database import ROOT
from job_agent.ingestion.html import links, norm

# Reviewed sources, employer references and content anchors for this batch only.
BATCH = {
    '4501359715': ('744000166656094', 'SRTA'),
    '4499037030': ('1464262333', 'Graduate Programme'),
    '4501330745': ('1465029733', 'Job ID: 7135'),
    '4497522082': ('5710.aspx', 'Reference 2026-5710'),
    '4467985442': ('student-assistant-software-quality-assurance', 'Software Quality Assurance'),
}


def check(r, job):
    ident = r['id']
    ad = (r.get('description') or (r.get('previous') or {}).get('description') or '').strip()
    if not ad:
        return 'testo assente'
    if len(re.findall(r'cookies?|jsessionid|accept all|reject all',ad,re.I))>=4:
        return 'banner cookie'
    if ad.endswith(('...', '…')):
        return 'testo troncato'
    if ident not in BATCH or r.get('status')!='review':
        return 'fuori dal gruppo esaminato'
    if not job or job['fetch_status']=='closed' or (job['description'] or '').strip():
        return 'record assente, chiuso o già compilato'
    if any(not norm(job[k]) or norm(job[k])!=norm(r[k]) for k in ('title','company')):
        return 'dati discordanti'
    url = r.get('url','')
    ref, anchor = BATCH[ident]
    if url not in links(dict(r,attempts=[[url,'']])) or not unquote(url).rstrip('/').endswith(ref):
        return 'URL inatteso'
    if len(ad)<1500 or norm(anchor) not in norm(ad):
        return 'testo incompleto o riferimento mancante'
    if any(s in ad.casefold() for s in ('no longer accepting applications','stillingen er besat','ansøgningsfristen er udløbet','job has expired')):
        return 'chiusura rilevata'
    deadline = re.search(r'Ansøgningsfrist\s+(\d\d-\d\d-\d{4})',ad,re.I)
    if deadline and dt.datetime.strptime(deadline[1],'%d-%m-%Y').date()<dt.date.today():
        return 'scaduta'
    if r.get('validThrough') and dt.date.fromisoformat(r['validThrough'][:10])<dt.date.today():
        return 'scaduta'
    return ''
