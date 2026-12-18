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


def check_page(page, url):
    if page.url != url or application_url(url) != url or page.locator('form').count() != 1:
        raise ValueError('Form o indirizzo diverso da quello previsto')
    if page.locator('iframe, input[type=password], [data-sitekey], [class*="captcha" i]').count():
        raise ValueError('Controllo di accesso o frame presente. Procedi manualmente')


def label(pattern):
    return re.compile(r'^\s*(?:' + pattern + r')\s*:?\s*\*?\s*$', re.I)


def fill(page, url, values, *, allow_empty=False):
    check_page(page, url)
    fields = []
    for key, pattern, kinds in [
        ('name', '(?:full )?name', ('text',)),
        ('email', 'e-?mail(?: address)?', ('text', 'email')),
        ('phone', '(?:mobile |contact )?phone(?: number)?', ('text', 'tel')),
        ('first', 'first name|given name', ('text',)),
        ('last', 'last name|family name|surname', ('text',)),
    ]:
        if not values.get(key) or (key in ('first','last') and 'name' in fields):
            continue
        node = page.locator('form').get_by_label(label(pattern))
        if node.count() != 1 or not node.is_visible() or not node.is_editable():
            continue
        if not node.evaluate("e => e.tagName === 'INPUT'") or (node.get_attribute('type') or 'text') not in kinds:
            continue
        if page.url != url:
            raise ValueError('Navigazione inattesa')
        if not node.input_value():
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
        node = page.locator('form').get_by_label(label(pattern))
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
    return page.locator('form').evaluate(r"""form => [...new Set([...form.querySelectorAll(
        'input,textarea,select,[role=combobox],[role=checkbox]')].filter(e =>
        !e.disabled && e.type !== 'hidden' && (e.required || e.getAttribute('aria-required') === 'true')
        && (e.validity?.valueMissing || (['checkbox','radio'].includes(e.type)
            ? !e.checked && ![...form.elements].some(x => e.type==='radio' && x.name===e.name && x.checked)
            : !(e.value || '').trim()))).map(e => (e.labels?.[0]?.innerText ||
        e.getAttribute('aria-label') || e.name || 'Campo senza etichetta').replace(/[\x00-\x1f]/g,' ').slice(0,100)))]""")
