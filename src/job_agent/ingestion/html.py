"""Retry employer pages from a saved web_jobs report. No API or DB access."""
import argparse
import datetime as dt
import json
import re
from collections import Counter
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit
from httpx import HTTPError
from lxml import html, etree
from job_agent.ingestion.json_ld import postings, norm, CLOSED

# Only direct employer/tenant URLs in the December log.
SITES = {
    'demant': ('careers.demant.com', r'/demant/job/[^/]+/\d+/?'),
    'everllence': ('jobs.everllence.com', r'/job/[^/]+/\d+/?'),
    'nordea': ('careers.nordea.com', r'/job/[^/]+/\d+/?'),
    'nykredit': ('nykredit-career.talent-soft.com', r'/job/print-job-form-.*_\d+\.aspx'),
    'trackman': ('careers.trackman.com', r'/o/[^/]+/?'),
    'deloitte': ('jobs.smartrecruiters.com', r'/deloittenordic/\d+[^/]*/*'),
    'pfa': ('www.pfa.dk', r'/om-pfa/job-i-pfa/ledige-job/?'),
}


def links(row):
    company = norm(row.get('company'))
    if company not in SITES:
        return
    host, pattern = SITES[company]
    seen = set()
    for url, reason in row.get('attempts', []):
        u = urlsplit(url)
        if u.scheme!='https' or u.netloc!=host or not re.fullmatch(pattern,u.path,re.I):
            continue
        if re.search(r'\b(403|429)\b|Scadenza raggiunta',reason):
            continue
        query = [(k,v) for k,v in parse_qsl(u.query) if not k.lower().startswith(('utm_','trk'))]
        if company=='pfa' and not dict(query).get('id','').isdigit():
            continue
        clean = urlunsplit(('https',host,u.path,urlencode(query),''))
        if clean not in seen:
            seen.add(clean)
            yield clean


def text(node):
    return ' '.join(' '.join(node.itertext()).split())


def extract(row, body):
    doc = html.fromstring(body)
    items = []
    for script in doc.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            items.extend(postings(json.loads(script)))
        except (ValueError,TypeError):
            continue
    for node in doc.xpath('//script|//style|//nav|//footer|//noscript|//*[@hidden]|//*[@aria-hidden="true"]'):
        node.drop_tree()
    visible = text(doc).casefold()
    if any(s in visible for s in (*CLOSED,'stillingen er besat','ansøgningsfristen er udløbet','job has expired')):
        raise ValueError('chiusura esplicita')
    title = norm(row['title'])
    headings = [text(h) for h in doc.xpath('//h1|//h2|//*[@itemprop="title"]|//title')]
    matches = [p for p in items if norm(unescape(str(p.get('title',''))))==title]
    if len(matches)>1 or (len(items)>1 and not matches):
        raise ValueError('più annunci senza corrispondenza univoca')
    p = matches[0] if matches else (items[0] if items else {})
    actual = unescape(str(p.get('title') or ''))
    org = p.get('hiringOrganization') or {}
    company = unescape(str(org.get('name','') if isinstance(org,dict) else org))
    if company and norm(company) not in {norm(row['company'])+suffix for suffix in ('',' a s',' aps',' nordic',' denmark',' danmark')}:
        raise ValueError('azienda diversa: '+company)
    if not title or (actual and norm(actual)!=title) or (not actual and not any(
            (' '+title+' ') in (' '+norm(h)+' ') for h in headings)):
        raise ValueError(f'titolo diverso o assente: {actual or headings[:2]} | azienda: {company}')
    expiry = p.get('validThrough')
    if expiry and dt.date.fromisoformat(expiry[:10])<dt.date.today():
        raise ValueError('scaduto')
    candidates = []
    if isinstance(p.get('description'),str):
        fragment = html.fragment_fromstring(p['description'],create_parent=True)
        for node in fragment.xpath('.//script|.//style'):
            node.drop_tree()
        candidates.append(('JSON-LD',text(fragment)))
    for xpath in ['//*[@itemprop="description"]','//*[@id="job-description" or @id="jobDescription"]',
                  '//*[contains(@class,"jobdescription") or contains(@class,"job-description")]',
                  '//article','//main','//*[@role="main"]','//body']:
        nodes = doc.xpath(xpath)
        if len(nodes)==1:
            candidates.append((xpath,text(nodes[0])))
    for method,ad in candidates:
        if 400<=len(ad)<=60000 and len(set(norm(ad).split()))>=40:
            return dict(method=method,description=ad,company_found=company,title_found=actual or headings[:2],
                        company_description=(p.get("hiringOrganization") or {}).get("description") if isinstance(p.get("hiringOrganization"),dict) else None,datePosted=p.get("datePosted"),validThrough=expiry,location=p.get('jobLocation'))
    raise ValueError('contenuto insufficiente o dinamico')
