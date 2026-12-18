"""Conservative assisted entry on reviewed job URLs. No navigation or submission."""
import re
from urllib.parse import urlsplit

from . import approval

SLUG = r'[A-Za-z0-9_-]+'
IDENT = r'[A-Fa-f0-9-]{36}'
ROUTES = {
    'jobs.ashbyhq.com': (rf'/{SLUG}/{IDENT}', '/application'),
    'jobs.lever.co': (rf'/{SLUG}/{IDENT}', '/apply'),
    'jobs.eu.lever.co': (rf'/{SLUG}/{IDENT}', '/apply'),
    'job-boards.greenhouse.io': (rf'/{SLUG}/jobs/[0-9]+', ''),
    'job-boards.eu.greenhouse.io': (rf'/{SLUG}/jobs/[0-9]+', ''),
    'boards.greenhouse.io': (rf'/{SLUG}/jobs/[0-9]+', ''),
    'jobs.smartrecruiters.com': (rf'/{SLUG}/[0-9]+(?:-{SLUG})?', ''),
}


def application_url(url):
    parsed = urlsplit(url)
    host = parsed.netloc
    pattern, suffix = ROUTES.get(host, ('', ''))
    if re.fullmatch(r'[a-z0-9-]+\.wd[0-9]+\.myworkdayjobs\.com', host):
        pattern, suffix = rf'(?:/[a-z]{{2}}-[A-Z]{{2}})?/{SLUG}/job/(?:{SLUG}/)*{SLUG}', '/apply'
    path = parsed.path.rstrip('/')
    if suffix:
        path = path.removesuffix(suffix)
    if parsed.scheme != 'https' or not pattern or not re.fullmatch(pattern, path):
        raise ValueError('Portale o URL non supportato. Compilazione manuale')
    return 'https://' + host + path + suffix


def ashby(page):
    return page.url.startswith('https://jobs.ashbyhq.com/')


def scope(page):
    forms = page.locator('form')
    if not ashby(page):
        return forms
    # Some Ashby pages render a separate resume parser or no native form.
    # Require the two system fields together in one unambiguous container.
    if forms.count()==1:
        return forms
    name = page.locator('input[id="_systemfield_name"]:visible')
    email = page.locator('input[id="_systemfield_email"]:visible')
    if not name.count():
        name = page.get_by_label(label('(?:full )?name'))
    if not email.count():
        email = page.get_by_label(label('e-?mail(?: address)?'))
    if name.count()!=1 or email.count()!=1:
        return forms
    for selector in ('form','[role=form]','main','#root','body'):
        region = page.locator(selector).filter(has=name).filter(has=email)
        if region.count()==1 and (selector=='form' or not region.locator('form').count()):
            return region
    return forms


def check_page(page, url):
    if page.url != url or application_url(url) != url or scope(page).count() != 1:
        raise ValueError('Form o indirizzo diverso da quello previsto')
    if page.locator('input[type=password], [data-sitekey]:visible, [class*="captcha" i]:visible:not(.grecaptcha-badge), iframe:visible:not(.grecaptcha-badge iframe)').count():
        raise ValueError('Controllo di accesso o frame visibile. Procedi manualmente')


def label(pattern):
    return re.compile(r'^\s*(?:' + pattern + r')\s*:?\s*\*?\s*$', re.I)


CONTACTS = [
    ('name', '(?:full )?name', ('text',)),
    ('email', 'e-?mail(?: address)?', ('text', 'email')),
    ('phone', '(?:mobile |contact )?phone(?: number)?', ('text', 'tel')),
    ('first', 'first name|given name', ('text',)),
    ('last', 'last name|family name|surname', ('text',)),
    ('linkedin', 'linkedin(?: profile)?(?: url| link)?', ('url','text')),
    ('location', '(?:current )?location|city of residence', ('text','search')),
]


def field(page, key, pattern):
    form = scope(page)
    node = form.get_by_label(label(pattern))
    if key=='location' and node.count()==0 and ashby(page):
        node = form.get_by_role('combobox', name=label(pattern))
    if ashby(page) and key in ('name','email','phone','resume','linkedin','location') and (node.count()==0 or key=='resume'):
        system = form.locator(f'input[id="_systemfield_{key}"], input[name="_systemfield_{key}"]')
        if system.count():
            return system
        if key=='resume':
            # Avoid the separate autofill-from-resume input.
            exact = form.get_by_label(label('resume|résumé|cv|resume / cv'))
            if exact.count()==1:
                return exact
            return system

    return node


def diagnostics(page, url):
    return dict(indirizzo_atteso=page.url == url, form=page.locator('form').count(),
                ambiti=scope(page).count(), input_visibili=page.locator('input:visible').count(),
                allegati=page.locator('input[type=file]').count(),
                frame=page.locator('iframe').count(),
                cv_ashby=field(page,'resume','resume').count() if ashby(page) else None,
                tipi=page.locator('input,textarea').evaluate_all(
                    "els => els.map(e=>e.type).filter(t=>t!=='hidden').slice(0,20)"),
                riconosciuti=[key for key, pattern, _ in CONTACTS
                              if field(page,key,pattern).count()==1])


def wait_ready(page, url, *, timeout=45):
    """Wait for usable controls, including forms whose shell renders first."""
    from time import monotonic
    end = monotonic() + timeout
    last = None
    while monotonic() < end:
        if page.url != url:
            raise ValueError('Indirizzo cambiato dopo il caricamento')
        form = scope(page)
        if form.count()==1 and form.is_visible() and not form.locator('[aria-busy=true]:visible').count() and form.get_attribute('aria-busy',timeout=1000)!='true':
            ready = []
            for key, pattern, _ in CONTACTS:
                node = field(page,key,pattern)
                if node.count()==1 and node.is_visible() and node.is_editable(timeout=1000):
                    ready.append(key)
            files = form.locator('input[type=file]').count()
            signature = (ready, files, form.locator('input,textarea,select').count())
            if ready or files:
                if last != signature:
                    stable = monotonic()
                elif monotonic()-stable >= (1 if ready else 5):
                    check_page(page, url)
                    return
                last = signature
            else:
                last = None
        else:
            last = None
        page.wait_for_timeout(250)
    raise ValueError('Nessun form stabile con campi riconosciuti entro il tempo previsto')


def same_place(option, location):
    def parts(value):
        return [' '.join(x.casefold().split()) for x in value.split(',')]
    expected = parts(location)
    result = parts(option)
    if result == expected:
        return True
    return (len(expected)==2 and len(result)==3 and result[0]==expected[0]
            and result[-1]==expected[-1] and bool(result[1]))


def enter_location(page, url, node, value):
    from time import monotonic
    node.fill(value, timeout=3000)
    options = page.locator('[role=listbox]:visible [role=option]:visible')
    end = monotonic()+4
    while monotonic()<end:
        lists = page.locator('[role=listbox]:visible')
        controls = node.get_attribute('aria-controls') or node.get_attribute('aria-owns')
        if lists.count()==1 and controls and lists.first.get_attribute('id') not in controls.split():
            return False
        labels = options.all_inner_texts() if lists.count()==1 else []
        if labels:
            matches = [x for x in labels if same_place(x,value)]
            if len(matches)==1:
                check_page(page,url)
                choice = options.filter(has_text=re.compile(r'^\s*'+re.escape(matches[0])+r'\s*$'))
                if choice.count()==1 and choice.evaluate("e => !e.closest('button,a,input,[aria-disabled=true]')"):
                    choice.click(timeout=2000)
                    return True
            return False
        page.wait_for_timeout(200)
    return (node.get_attribute('role')!='combobox' and not node.get_attribute('aria-autocomplete')
            and not node.get_attribute('aria-expanded') and node.input_value()==value)


def fill(page, url, values, *, allow_empty=False):
    check_page(page, url)
    fields = []
    for key, pattern, kinds in CONTACTS:
        if not values.get(key) or (key in ('first','last') and 'name' in fields):
            continue
        node = field(page,key,pattern)
        if node.count() != 1 or not node.is_visible() or not node.is_editable():
            continue
        if not node.evaluate("e => e.tagName === 'INPUT'") or (node.get_attribute('type') or 'text') not in kinds:
            continue
        check_page(page, url)
        if not node.input_value():
            if key=='location':
                if not enter_location(page,url,node,values[key]):
                    print('Location da confermare manualmente nel menu.')
                    continue
            else:
                node.fill(values[key], timeout=3000)
            fields.append(key)
    if not fields and not allow_empty:
        raise ValueError('Nessun campo supportato vuoto. Procedi manualmente')
    return fields


def attach(page, url, dest, token):
    version = approval.active(dest).resolve(strict=True)
    docs = version/'current'
    cvs = list(docs.glob('*_CV.pdf'))
    letters = list(docs.glob('*_Cover_letter.pdf'))
    if len(cvs) != 1 or len(letters) > 1:
        raise ValueError('PDF ambigui')
    uploaded = []
    for files, pattern in [(cvs, r'(?:(?:upload|attach) (?:your )?)?(?:cv|résumé|resume|curriculum vitae|resume\s*/\s*cv)'),
                           (letters, r'(?:(?:upload|attach) (?:your )?)?cover letter(?: \(optional\))?')]:
        check_page(page, url)
        if not files:
            continue
        node = field(page,'resume' if files is cvs else 'letter',pattern)
        if node.count() != 1 or not node.is_enabled():
            continue
        if not node.evaluate("""e => e.type === 'file' && e.tagName === 'INPUT'
            && !e.multiple && !e.files.length && !e.closest('[inert],[aria-hidden=true]')
            && (!e.accept || e.accept.toLowerCase().split(',').some(t =>
                ['.pdf','application/pdf','*/*'].includes(t.trim())))"""):
            continue
        path = files[0]
        if path.is_symlink() or not path.resolve().is_relative_to(version):
            raise ValueError('Percorso PDF non valido')
        data = path.read_bytes()
        if approval.active(dest).resolve(strict=True) != version or approval.require_approval(dest) != token:
            raise ValueError('Versione cambiata')
        check_page(page, url)
        node.set_input_files(dict(name=path.name, mimeType='application/pdf', buffer=data), timeout=5000)
        uploaded.append(path.name)
    return uploaded


def remaining(page, url):
    check_page(page, url)
    return scope(page).evaluate(r"""form => [...new Set([...form.querySelectorAll(
        'input,textarea,select,[role=combobox],[role=checkbox]')].filter(e =>
        !e.disabled && e.type !== 'hidden' && (e.required || e.getAttribute('aria-required') === 'true')
        && (e.validity?.valueMissing || (['checkbox','radio'].includes(e.type)
            ? !e.checked && ![...form.querySelectorAll('input')].some(x => e.type==='radio' && x.name===e.name && x.checked)
            : !(e.value || '').trim()))).map(e => (e.labels?.[0]?.innerText ||
        e.getAttribute('aria-label') || e.name || 'Campo senza etichetta').replace(/[\x00-\x1f]/g,' ').slice(0,100)))]""")
