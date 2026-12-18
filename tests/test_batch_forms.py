import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase,skipUnless
from unittest.mock import patch,Mock
from job_agent import batch_forms as b


class Batch(TestCase):
    def test_shortlist(self):
        default=dict(archived=False,sent='',docs={'cv':'a'},assisted=True,priority='alta')
        rows=[dict(default,id=str(i),v7={'match':i}) for i in range(6)]
        rows[5]['archived']=True
        rows[4]['sent']='yesterday'
        rows[3]['priority']='scaduta'
        rows[2]['docs']={}
        self.assertEqual(b.shortlist(rows),['1','0'])

    def test_cost_and_separation(self):
        with TemporaryDirectory() as tmp,patch.object(b,'ROOT',Path(tmp)):
            ask=Mock(return_value={'answer':'I develop software.'})
            with patch.object(b,'gateway',return_value=('openai','writer',ask)):
                for ident in (1,1,2):
                    job=dict(id=ident,company='A',title='Dev',description='work')
                    b.response(None,job,'Email private\n## Experience\ncode','why a',100)
                self.assertEqual(ask.call_count,2)
                self.assertNotIn('private',ask.call_args.args[-1]['cv'])

    def test_skip_rejected(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'internal').mkdir()
            (root/'internal/Quality.json').write_text('{}')
            (root/'decision.json').write_text('{"token":"id","state":"REJECTED"}')
            with patch.object(b.approval,'review',return_value=(root,'id')),patch.object(b.approval,'active',return_value=root):
                with self.assertRaisesRegex(ValueError,'rifiutata'):
                    b.validate({},'cv')

    @skipUnless(os.getenv('TEST_CHROMIUM'),'Browser environment required')
    def test_two_companies(self):
        from playwright.sync_api import sync_playwright
        args=SimpleNamespace(motivation=False,no_ai=False,attach=False)
        with sync_playwright() as pw,patch('builtins.input',side_effect=AssertionError('unexpected prompt')):
            browser=pw.chromium.launch(executable_path=os.environ['TEST_CHROMIUM'])
            for company in ('Alpha','Beta'):
                page=browser.new_page()
                url=f'https://jobs.lever.co/{company}/'+36*'a'+'/apply'
                html=f"""<form onsubmit="window.sent=true;return false"><label>Name<input></label>
                    <label>Email<input type=email></label><label>Why {company} and why now?<textarea></textarea></label>
                    <label>Salary<textarea></textarea></label><button>Submit</button></form>"""
                page.route('**/*',lambda route:route.fulfill(content_type='text/html',body=html))
                with patch.object(b,'response',return_value='My answer for '+company):
                    b.prepare(page,url,dict(company=company),'## CV',dict(name='Demo',email='demo@example.com'),
                              args,None,None,None,lambda:None)
            self.assertEqual(len(browser.contexts),2)
            for ctx,company in zip(browser.contexts,('Alpha','Beta')):
                page=ctx.pages[0]
                self.assertEqual(page.locator('textarea').first.input_value(),'My answer for '+company)
                self.assertFalse(page.get_by_label('Salary').input_value())
                self.assertFalse(page.evaluate('window.sent'))
            browser.close()


class Portals(TestCase):
    def test_round_robin(self):
        lever='https://jobs.lever.co/firm/'
        green='https://job-boards.greenhouse.io/firm/jobs/123'
        rows=[('1',lever+'a'*36),('2',lever+'b'*36),('3',green),('4',green+'?trk=dup'),
              ('5','https://jobs.ashbyhq.com/firm/'+'c'*36),('6','https://invalid.example')]
        self.assertEqual(b.diverse(rows,['greenhouse','lever']),['3','1','2'])
        self.assertEqual(b.portal('https://firm.wd5.myworkdayjobs.com/External/job/Role_4'),'workday')
        self.assertEqual(b.portal('https://jobs.smartrecruiters.com/Firm/1234'),'smartrecruiters')
