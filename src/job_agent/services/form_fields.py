"""Portable field recognition. Only metadata, never input values or page HTML."""
from collections import defaultdict
import re
import unicodedata

ALIASES = {
    'name': 'name|full name|your name|candidate name|first and last name|nome e cognome|nome completo|navn|fulde navn|fuldt navn|vollstandiger name|nom complet|nombre completo',
    'first': 'first|first name|given name|forename|nome|fornavn|vorname|prenom|nombre',
    'last': 'last|last name|family name|surname|cognome|efternavn|nachname|nom|apellido|apellidos',
    'email': 'email|email address|e mail|e mail address|mailadresse|e mail adresse|emailadresse|indirizzo email|indirizzo e mail|correo electronico|courriel|adresse e mail',
    'phone': 'phone|mobile|mobile phone|phone number|mobile number|contact number|telephone|telephone number|tel|telefon|telefonnummer|mobil|mobilnummer|telefono|cellulare|numero di telefono|telefonnummer mobil',
    'linkedin': 'linkedin|linkedin profile link|linkedin public profile|linkedin url|linkedin profile|linkedin profile url|linkedin link|profilo linkedin|profil linkedin|linkedin profil|url linkedin',
    'github': 'github|github username url|github url|github profile|github profile url|github link|profilo github|profil github|github profil',
    'location': 'location|your location|location city|city state country|where are you based|where are you located|current location|city of residence and country|city country|by og land|localita|luogo di residenza|standort|ubicacion',
    'city': 'city|town|city of residence|current city|address level2|by|bopaelsby|citta|citta di residenza|stadt|wohnort|ville|ciudad',
    'country': 'country|country name|country of residence|land|bopaelsland|paese|paese di residenza|pays|pais',
    'resume': 'resume|cv|resume cv|cv resume|curriculum|curriculum vitae|lebenslauf|resume file|cv file|carica cv|vedhaeft cv',
    'letter': 'cover letter|cover letter file|motivation letter|letter of motivation|lettera di presentazione|ansogning|motiveret ansogning|anschreiben|lettre de motivation|carta de presentacion',
}
KEYS = {alias:key for key,line in ALIASES.items() for alias in line.split('|')}
TYPES = {key:{'text'} for key in ALIASES}
TYPES.update(email={'text','email'}, phone={'text','tel'}, linkedin={'text','url'},
             github={'text','url'}, location={'text','search'}, city={'text','search'},
             country={'text','select-one'}, resume={'file'}, letter={'file'})
DENY = re.compile(r'\b(references?|referrer|referral|manager|emergency|recruiter|supervisor|guardian|previous|preferred location|desired|billing|newsletter|autofill|parser|consent|salary|password|honeypot|trap|search jobs|contact person|referent|ansvarlig|referenza)\b')


def norm(value):
    value = re.sub(r'([a-z])([A-Z])',r'\1 \2',value or '').casefold().replace('ø','o').replace('æ','ae')
    value = ''.join(c for c in unicodedata.normalize('NFKD',value) if not unicodedata.combining(c))
    return ' '.join(re.findall('[a-z0-9]+',value)).replace('linked in','linkedin').replace('git hub','github')


def identify(item):
    if item.get('disabled') or item.get('hidden'):
        return None
    labels = [norm(x) for x in item.get('labels',[]) if x.strip()]
    ids = [norm(item.get(k)) for k in ('id','name','automation')]
    if DENY.search(' '.join(labels+ids+[norm(item.get('section')),norm(item.get('placeholder'))])):
        return None
    def key(x):
        x = re.sub(r' (?:optional|required|obbligatorio|facoltativo|valgfri|pflichtfeld|pdf|pdf doc docx)$','',x)
        x = re.sub(r'^(?:upload |attach |your |upload your |attach your )','',x)
        return KEYS.get(x)
    if item['type']=='file':
        # The provider may wrap the upload control in a live status message.
        labels = ['resume' if x.startswith('resume cv attach resume cv') else x
                  for x in labels if x not in ('attach','upload','choose file','upload file')]
    explicit = {key(x) for x in labels}
    if labels and None in explicit:
        return None
    auto = (item.get('auto') or '').lower().split()
    hints = {key(re.sub(r'^(?:applicant|candidate|application|personal info|systemfield|user|contact) ', '', x)) for x in ids}
    if auto:
        token = auto[-1]
        hints.add({'tel':'phone','email':'email','name':'name','given-name':'first',
                   'family-name':'last','address-level2':'city','country-name':'country',
                   'country':'country'}.get(token))
    if 'location' in explicit and 'city' in hints:
        hints.remove('city')
    candidates = (explicit | hints) - {None}
    if not candidates and not labels and item['type']!='file':
        candidates = {key(norm(item.get('placeholder')))} - {None}
    if len(candidates)!=1:
        return None
    result = candidates.pop()
    return result if item['type'] in TYPES[result] else None


def resolve(items):
    groups = defaultdict(list)
    for index,item in enumerate(items):
        key = identify(item)
        if key:
            groups[key].append(index)
    return {k:v[0] for k,v in groups.items() if len(v)==1}


SELECTOR = 'input,select'
SCAN = r"""nodes => nodes.map(e => {
    const attr = name => e.getAttribute(name) || '';
    const root = e.getRootNode();
    const text = el => (el?.textContent || '').trim().slice(0,160);
    const labels = [...(e.labels || [])].map(text);
    const refs = attr('aria-labelledby').split(/\s+/).filter(Boolean);
    labels.push(attr('aria-label'),...refs.map(id=>text(root.getElementById(id))));
    // Custom components often render the caption outside the input wrapper.
    if (!labels.some(x=>x.trim())) {
        for (let box=e.parentElement, depth=0; box && depth<4; box=box.parentElement,depth++) {
            if (box.querySelectorAll('input:not([type=hidden]),textarea,select').length !== 1) break;
            const captions = [...box.querySelectorAll('label,legend,h2,h3,h4,[data-label]')]
              .filter(l=>!l.htmlFor || l.htmlFor===e.id).map(text).filter(Boolean);
            if (captions.length) { labels.push(...captions); break; }
            const before=box.firstElementChild;
            if (before && !before.contains(e) && !before.querySelector('input,textarea,select,button,a')
                && !before.matches('label,button,a') && text(before) && text(before).length<50) {
                labels.push(text(before)); break;
            }
        }
    }
    const section = text(e.closest('fieldset')?.querySelector('legend'));
    const rect = e.getBoundingClientRect();
    const hidden = !!e.closest('[inert],[aria-hidden=true]') || (e.type !== 'file' &&
      (!rect.width || !rect.height || rect.right<0 || getComputedStyle(e).visibility !== 'visible' ||
       getComputedStyle(e).opacity === '0'));
    return {labels, section, id:e.id, name:e.name, auto:e.autocomplete,
        placeholder:attr('placeholder'), automation:attr('data-automation-id'),
        type:e.type, hidden, disabled:e.matches(':disabled') || e.readOnly || attr('aria-disabled')==='true'};
})"""


def scan(region):
    return region.locator(SELECTOR).evaluate_all(SCAN)


def plausible(keys):
    return ('email' in keys and bool(set(keys) & {'name','first','last','resume'})
            or 'resume' in keys and bool(set(keys) & {'name','first','last','linkedin'}))


def application_region(page):
    # Prefer the unique application among search, newsletter and parser forms.
    for selector in ('form','[role=form]','main','body'):
        candidates = []
        for region in page.locator(selector).all():
            if selector!='form' and region.locator('form').count():
                continue
            keys = resolve(scan(region))
            if plausible(keys):
                candidates.append(region)
        if len(candidates)==1:
            return candidates[0]
        if candidates:
            break
    return page.locator('form:not(form)')


def locate(region, key):
    controls = region.locator(SELECTOR)
    index = resolve(scan(region)).get(key)
    return controls.nth(index) if index is not None else region.locator('input:not(input)')


def bind(locator, key):
    """Pin the exact DOM element so a later re-render cannot retarget nth()."""
    handle = locator.element_handle(timeout=1500)
    if handle is None:
        raise ValueError('Campo rimosso. Riprova dopo il caricamento.')
    metadata = handle.evaluate('el => (' + SCAN + ')([el])[0]')
    if identify(metadata) != key:
        raise ValueError('Campi cambiati durante la compilazione. Usa RIPROVA.')
    return handle
