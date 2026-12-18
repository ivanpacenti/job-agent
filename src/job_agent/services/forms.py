"""Conservative assisted entry on reviewed job URLs. No navigation or submission."""
import re
from urllib.parse import urlsplit

from . import approval, form_fields as schema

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
    if host=='jobs.smartrecruiters.com' and re.fullmatch(rf'/oneclick-ui/company/{SLUG}/publication/{IDENT}',path):
        pattern=rf'/oneclick-ui/company/{SLUG}/publication/{IDENT}'
    if suffix:
        path = path.removesuffix(suffix)
    if parsed.scheme != 'https' or not pattern or not re.fullmatch(pattern, path):
        raise ValueError('Portale o URL non supportato. Compilazione manuale')
    return 'https://' + host + path + suffix


class ConfirmedSite(str):
    """Exact address shown for approval, valid for one CLI invocation."""


def destination(stored, manual=None):
    if not manual:
        return application_url(stored)
    parsed = urlsplit(manual)
    if (parsed.scheme!='https' or not parsed.hostname or parsed.hostname!=urlsplit(stored).hostname
            or not re.fullmatch(r'[a-zA-Z0-9.-]+',parsed.netloc)
            or not re.fullmatch(r'[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}',parsed.netloc)
            or parsed.fragment or '\\' in manual or any(c.isspace() for c in manual)):
        raise ValueError('Usa un URL HTTPS sullo stesso dominio dell’annuncio, senza frammenti')
    return ConfirmedSite(manual)


def scope(page):
    forms = page.locator('form')
    if forms.count()==1:
        return forms
    return schema.application_region(page)


def open_form(page,url,timeout=30000):
    response=page.goto(url,wait_until='domcontentloaded',timeout=timeout)
    if response and not response.ok:
        return url,response
    if (page.url!=url or urlsplit(url).hostname!='jobs.smartrecruiters.com'
            or '/oneclick-ui/' in url or isinstance(url,ConfirmedSite)):
        return url,response
    company=urlsplit(url).path.split('/')[1]
    prefix='https://jobs.smartrecruiters.com/oneclick-ui/company/'+company+'/publication/'
    links=page.locator('a[href*="/oneclick-ui/"]')
    if not links.count():
        page.wait_for_timeout(1200)
    targets=set()
    for link in links.evaluate_all('els => els.map(e=>e.href)'):
        path=link.split('?')[0].split('#')[0]
        if path.startswith(prefix) and re.fullmatch(IDENT,path[len(prefix):]):
            targets.add(path)
    if len(targets)!=1 or page.url!=url:
        return url,response
    target=application_url(targets.pop())
    return target,page.goto(target,wait_until='domcontentloaded',timeout=timeout)


def check_page(page, url):
    if page.url != url or (not isinstance(url, ConfirmedSite) and application_url(url) != url) or scope(page).count() != 1:
        raise ValueError('Form o indirizzo diverso da quello previsto')
    if isinstance(url,ConfirmedSite) and not schema.plausible(schema.resolve(schema.scan(scope(page)))):
        raise ValueError('Non riconosco una candidatura sul dominio personalizzato')
    if page.locator('input[type=password], [data-sitekey]:visible:not(.grecaptcha-badge), [class*="captcha" i]:visible:not(.grecaptcha-badge, .grecaptcha-badge *)').count():
        raise ValueError('Controllo di accesso visibile. Procedi manualmente')
    # Never enter embedded frames. Only tolerate the separate LinkedIn widget
    # and passive badge. Interactive challenges and unknown frames stop entry.
    frames=page.locator('iframe:visible:not(.grecaptcha-badge iframe)')
    if frames.count() and frames.evaluate_all('els => els.some(e => e.title !== "LinkedIn Embedded Content")'):
        raise ValueError('Frame visibile da verificare manualmente')


CONTACTS = [key for key in schema.TYPES if key not in ('resume','letter')]


def field(page, key):
    return schema.locate(scope(page),key)


def diagnostics(page, url):
    region = scope(page)
    items = schema.scan(region) if region.count()==1 else []
    keys = schema.resolve(items)
    return dict(indirizzo_atteso=page.url == url, form=page.locator('form').count(),
                ambiti=region.count(), input_visibili=page.locator('input:visible').count(),
                allegati=page.locator('input[type=file]').count(), frame=page.locator('iframe').count(),
                tipi=[item['type'] for item in items if not item['hidden']][:25],
                riconosciuti=list(keys), ambigui=sorted({schema.identify(i) for i in items}
                                                        -set(keys)-{None}))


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
            ready = list(schema.resolve(schema.scan(form)))
            files = form.locator('input[type=file]').count()
            signature = (ready, files, form.locator('input,textarea,select').count())
            if ready or files:
                if last != signature:
                    stable = monotonic()
                elif monotonic()-stable >= (1 if set(ready) & set(CONTACTS) else 5):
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
    for key in CONTACTS:
        if not values.get(key) or (key in ('first','last') and 'name' in fields):
            continue
        node = field(page,key)
        if node.count() != 1 or not node.is_visible() or not node.is_editable():
            continue
        check_page(page, url)
        node = schema.bind(node,key)
        if not node.input_value():
            if key=='country' and node.evaluate("e=>e.tagName==='SELECT'"):
                options = node.evaluate("e => Array.from(e.options).filter(o=>!o.disabled).map(o=>o.label)")
                matches = [x for x in options if x.strip().casefold()==values[key].casefold()]
                if len(matches)!=1:
                    continue
                node.select_option(label=matches[0],timeout=2500)
            elif key in ('location','city'):
                if not enter_location(page,url,node,values[key]):
                    print('Location da confermare manualmente nel menu.')
                    continue
            else:
                node.fill(values[key], timeout=3000)
            if key not in ('location','city','country') and node.input_value()!=values[key]:
                print('Verifica campo',key)
                continue
            fields.append(key)
    if not fields and not allow_empty:
        raise ValueError('Nessun campo supportato vuoto. Procedi manualmente')
    return fields


def attach(page, url, dest, token, *, validate=None):
    version = approval.active(dest).resolve(strict=True)
    docs = version/'current'
    cvs = list(docs.glob('*_CV.pdf'))
    letters = list(docs.glob('*_Cover_letter.pdf'))
    if len(cvs) != 1 or len(letters) > 1:
        raise ValueError('PDF ambigui')
    uploaded = []
    for files, key in [(cvs,'resume'),(letters,'letter')]:
        check_page(page, url)
        if not files:
            continue
        node = field(page,key)
        if node.count() != 1 or not node.is_enabled():
            continue
        node = schema.bind(node,key)
        if not node.evaluate("""e => e.type === 'file' && e.tagName === 'INPUT'
            && !e.multiple && !e.files.length && !e.closest('[inert],[aria-hidden=true]')
            && (!e.accept || e.accept.toLowerCase().split(',').some(t =>
                ['.pdf','application/pdf','*/*'].includes(t.trim())))"""):
            continue
        path = files[0]
        if path.is_symlink() or not path.resolve().is_relative_to(version):
            raise ValueError('Percorso PDF non valido')
        data = path.read_bytes()
        if approval.active(dest).resolve(strict=True) != version or (validate() if validate else approval.require_approval(dest)) != token:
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


def motivation_target(page,url,company):
    """Only a single company-specific question qualifies."""
    check_page(page,url)
    company = schema.norm(company)
    candidates = []
    for node in scope(page).locator('textarea:visible').element_handles():
        captions = node.evaluate("""e => {
            const labels = [...(e.labels || [])].map(l=>l.innerText);
            labels.push(e.getAttribute('aria-label'));
            for(const id of (e.getAttribute('aria-labelledby') || '').split(/\\s+/))
                labels.push(document.getElementById(id)?.innerText);
            for(let box=e.parentElement, i=0; box && i<4; box=box.parentElement,i++){
                if(box.querySelectorAll('input,select,textarea').length!==1) break;
                labels.push(...[...box.querySelectorAll('label,legend,h2,h3,h4')].map(l=>l.innerText));
            }
            return labels.filter(Boolean)
        }""")
        for caption in captions:
            question = schema.norm(caption)
            if company and question in {'why '+company,'why '+company+' and why now',
                    'why do you want to join '+company,'why do you want to work at '+company,
                    'why are you interested in '+company,'why are you interested in this role',
                    'why do you want to work here','what interests you about this role'}:
                candidates.append((node,question))
                break
    return candidates[0] if len(candidates)==1 else (None,None)


def fill_motivation(page,url,company,response,expected=None):
    node,question = motivation_target(page,url,company)
    if not node or (expected and expected!=question):
        return 'domanda non identificata in modo univoco, completa a mano'
    if node.input_value() or not node.is_editable():
        return 'campo già compilato o non modificabile'
    limit = node.evaluate('e=>e.maxLength')
    if limit>=0 and len(response)>limit:
        return 'risposta troppo lunga'
    check_page(page,url)
    node.fill(response,timeout=3000)
    return 'inserita' if node.input_value()==response else 'verifica sul portale'
