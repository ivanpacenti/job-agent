"""Public vacancy feeds. Only fixed board endpoints are contacted."""
import hashlib
from html import unescape
import json
import re
from urllib.parse import urlsplit
import httpx
from lxml import html, etree

from .json_ld import CLOSED
from ..shortlist import ROLE

FEEDS = {
    'greenhouse': {'airtamejobs':'Airtame','autoproff':'AutoProff'},
    'lever': {'veo':'Veo'},
    'smart': {'DeloitteNordic':'Deloitte','Netcompany1':'Netcompany','devoteam':'Devoteam'},
}
AREA = re.compile(r'\b(copenhagen|københavn|lyngby|frederiksberg|hellerup|ballerup|nordhavn|hørsholm|søborg|glostrup|gladsaxe|gentofte)\b',re.I)
EXCLUDE = re.compile(r'\b(hardware|firmware|embedded linux|swedish speaking|sales engineer|gtm engineer)\b',re.I)


def suitable(title,city):
    return (AREA.search(city) and not EXCLUDE.search(title)
            and (ROLE.search(title) or re.search(r'\b(IT consultant|platform|cloud|SRE|DevSecOps|data scientist)\b',title,re.I)))


def clean(value):
    node = html.fragment_fromstring(unescape(value or ''),create_parent=True)
    for el in node.xpath('.//script|.//style'):
        el.drop_tree()
    return ' '.join(' '.join(node.itertext()).split())


def get(client,url):
    response = client.get(url,timeout=15)
    response.raise_for_status()
    return response.json()


def feed(client,kind,slug):
    if kind=='greenhouse':
        data = get(client,f'https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true')
        for j in data['jobs']:
            yield j['title'],j['location']['name'],clean(j.get('content')),j['absolute_url'],j.get('first_published')
    elif kind=='lever':
        for j in get(client,f'https://api.lever.co/v0/postings/{slug}?mode=json'):
            body = [j.get('descriptionPlain') or clean(j.get('description'))]
            body += [clean(item['content']) for item in j.get('lists',[])]
            body.append(j.get('additionalPlain') or '')
            yield j['text'],j['categories']['location'],'\n'.join(body),j['hostedUrl'],None
    else:
        base = f'https://api.smartrecruiters.com/v1/companies/{slug}/postings'
        page = get(client,base+'?country=dk&limit=100')
        for item in page['content']:
            city = item.get('location',{}).get('city') or ''
            if not suitable(item['name'],city) or not re.fullmatch(r'[\w-]+',str(item['id'])):
                continue
            j = get(client,base+'/'+str(item['id']))
            sections = j['jobAd']['sections']
            body = '\n'.join(clean((sections.get(k) or {}).get('text')) for k in
                             ('jobDescription','qualifications','additionalInformation'))
            yield j['name'],j['location']['city'],body,j['postingUrl'],j.get('releasedDate')


def collect(client,errors):
    rows = {}
    for kind,boards in FEEDS.items():
        for slug,company in boards.items():
            try:
                for title,city,ad,url,date in feed(client,kind,slug):
                    link = urlsplit(url)
                    if (not suitable(title,city) or len(ad.strip())<400 or link.scheme!='https'
                            or not link.hostname or any(t in ad.lower() for t in CLOSED)):
                        continue
                    ident = str(int(hashlib.sha256((kind+slug+link.path+link.query).encode()).hexdigest()[:20],16))
                    meta = json.dumps(dict(method=kind,location=city,datePosted=date))
                    rows[ident] = (ident,title,company,ad,url,meta)
            except (httpx.HTTPError,TypeError,KeyError,ValueError,AttributeError,etree.LxmlError) as exc:
                errors.append(company+' · '+type(exc).__name__)
    return list(rows.values())
