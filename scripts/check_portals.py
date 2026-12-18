"""Read-only public examples. Never load a candidate profile or touch the forms."""
import json
from time import monotonic
from playwright.sync_api import Error, sync_playwright
from job_agent.services import forms, form_fields

EXAMPLES = {
    'lever': 'https://jobs.lever.co/veo/285e7620-596a-48ed-ade9-b2fd637e86a2',
    'greenhouse': 'https://job-boards.greenhouse.io/autoproff/jobs/7993826003',
    'smartrecruiters': 'https://jobs.smartrecruiters.com/DeloitteNordic/744000166600110-software-developer-analyst',
    'workday': 'https://simcorp.wd3.myworkdayjobs.com/en-US/SimCorp_Jobs/job/Copenhagen/Full-Stack-Developer_R-211684',
}


def probe(page, url):
    result = {}
    response = page.goto(url, wait_until='domcontentloaded', timeout=25000)
    result['http'] = response.status if response else None
    if page.url != url:
        return dict(result, status='redirect')
    if response and not response.ok:
        return dict(result, status='http_error')
    try:
        forms.wait_ready(page,url,timeout=10)
        state='ready'
    except ValueError:
        state='manual'
    if page.url != url:
        return dict(result,status='redirect')
    info=forms.diagnostics(page,url)
    keys=info['riconosciuti']
    if not form_fields.plausible(keys):
        state='manual'
    return dict(result,status=state,fields=keys,ambiguous=info['ambigui'],
                visible=info['input_visibili'],files=info['allegati'],frames=info['frame'])


if __name__=='__main__':
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        for platform, source in EXAMPLES.items():
            start=monotonic()
            page=browser.new_page(service_workers='block',accept_downloads=False)
            try:
                result=probe(page,forms.application_url(source))
            except (ValueError,Error) as exc:
                result=dict(status=type(exc).__name__)
            finally:
                page.context.close()
            print('PORTAL_RESULT',platform,json.dumps(result),round(monotonic()-start,1),flush=True)
        browser.close()
