import re
import subprocess
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from lxml import html
script = '''
tell application "Mail"
    set cutoff to (current date) - 30 * days
    set output to {}
    set foundMailbox to false

    repeat with mailAccount in accounts
        if exists mailbox "LinkedIn Jobs Alerts" of mailAccount then
            set foundMailbox to true
            set jobsBox to mailbox "LinkedIn Jobs Alerts" of mailAccount
            set alerts to (messages of jobsBox whose date received > cutoff)
            repeat with msg in alerts
                set end of output to source of msg
            end repeat
        end if
    end repeat

    if not foundMailbox then error "Casella LinkedIn Jobs Alerts non trovata negli account Mail"
    set AppleScript's text item delimiters to ASCII character 30
    return output as text
end tell
'''

def job_id(link):
    url = urlsplit(link)
    if not (url.hostname or '').endswith('.linkedin.com') and url.hostname != 'linkedin.com':
        return None
    match = re.search(r'/jobs/view/(?:[^/]*-)?(\d+)/?$', url.path)
    value = match[1] if match else parse_qs(url.query).get('currentJobId', [''])[0]
    return value if re.fullmatch(r'[0-9]+', value) else None


def collect(db, files=()):
    if files:
        messages = [Path(path).read_bytes() for path in files]
    else:
        raw = subprocess.check_output(['osascript', '-e', script])
        messages = [chunk.lstrip() for chunk in raw.split(b'\x1e') if chunk.strip()]
    ids = set()
    added = 0
    with db:
        for raw in messages:
            msg = BytesParser(policy=policy.default).parsebytes(raw)
            for part in msg.walk():
                if part.get_content_type() not in ('text/plain', 'text/html'):
                    continue
                body = part.get_content()
                if part.get_content_type() == 'text/html':
                    if not body.strip():
                        continue
                    anchors = html.fromstring(body).xpath('//a[@href]')
                    links = [(a.get('href'), ' '.join(a.text_content().split())) for a in anchors]
                else:
                    links = [(u.rstrip('.,)'), '') for u in re.findall(r'https?://[^\s<>"]+', body)]
                for url, title in links:
                    ident = job_id(url)
                    if not ident:
                        continue
                    ids.add(ident)
                    if title.lower() in ('apply', 'view job', 'vedi offerta', 'apply now'):
                        title = ''
                    link = f'https://www.linkedin.com/jobs/view/{ident}/'
                    added += db.execute('INSERT OR IGNORE INTO jobs(id,url,title) VALUES(?,?,?)',
                                        (ident, link, title)).rowcount
                    if title:
                        db.execute("UPDATE jobs SET title=? WHERE id=? AND COALESCE(title,'')=''", (title, ident))
                    # An alert subject sometimes identifies exactly one job and employer.
                    subject = str(msg.get('Subject', '')).strip()
                    prefix = f'{title} at '
                    if title and subject.casefold().startswith(prefix.casefold()):
                        company = subject[len(prefix):].strip()
                        if company and not re.search(r'\b(and|altr[ei]) \d+', company, re.I):
                            db.execute("UPDATE jobs SET company=? WHERE id=? AND COALESCE(company,'')=''",
                                       (company, ident))
                    db.execute('INSERT OR IGNORE INTO alerts VALUES(?,?,?)',
                               (ident, str(msg.get('Subject','')), str(msg.get('Date',''))))
    print(f'Email: {len(messages)} | Offerte distinte: {len(ids)} | Nuove: {added}')
