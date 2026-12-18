import os
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch, MagicMock

from pypdf import PdfReader

from job_agent.generation.direct import letter_focus
from job_agent.generation.pdf import pdf_bytes
from job_agent.services import forms


class Assisted(TestCase):
    def test_profile_contacts(self):
        from job_agent.approve import extras, linkedin_url
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'linkedin.txt'
            md = '# Example\nCopenhagen, Denmark | e@example.org | 333\n## Experience'
            with patch('builtins.input',return_value='linkedin.com/in/example/?utm_source=test') as ask:
                values = extras({},md,path)
                self.assertEqual(values,dict(location='Copenhagen, Denmark',linkedin='https://www.linkedin.com/in/example/'))
                self.assertEqual(extras({},md,path),values)
                ask.assert_called_once()
            self.assertFalse(linkedin_url('https://linkedin.com.example.net/in/demo'))
            self.assertEqual(extras(dict(location='Aarhus, Denmark'),md,path)['location'],'Aarhus, Denmark')

    def test_location_matching(self):
        self.assertTrue(forms.same_place('Copenhagen, Capital Region, Denmark','Copenhagen, Denmark'))
        self.assertFalse(forms.same_place('Copenhagen, NY, USA','Copenhagen, Denmark'))
        self.assertFalse(forms.same_place('Copenhagen','Copenhagen, Denmark'))

    def test_routes(self):
        for route in ['jobs.lever.co/Example/'+'a'*36+'/apply',
                      'job-boards.greenhouse.io/Firm/jobs/1234',
                      'jobs.smartrecruiters.com/Firm/1234-role',
                      'example.wd5.myworkdayjobs.com/en-US/Firm/job/City/Job_123/apply']:
            url = 'https://'+route
            self.assertEqual(forms.application_url(url+'?utm_source=news'), url)
        for url in ['https://jobs.lever.co.evil.org/a/'+36*'a',
                    'https://job-boards.greenhouse.io@domain.org/Firm/jobs/123',
                    'http://jobs.smartrecruiters.com/Firm/123']:
            with self.assertRaises(ValueError):
                forms.application_url(url)

    def test_frontend(self):
        focus = letter_focus(dict(title='Frontend Engineer',description='React, TypeScript'),
                             'React and TypeScript', 'React Native and Flutter')
        self.assertIn('react', focus['cv_only'])
        self.assertEqual(focus['family'], 'frontend')

    def test_pdf(self):
        text = PdfReader(BytesIO(pdf_bytes('# Candidate\n## Experience\n- Wrote scripts'))).pages[0].extract_text()
        self.assertNotIn(chr(127),text)
        self.assertIn('Wrote scripts',text)

    def test_attachment_version_and_mapping(self):
        with TemporaryDirectory() as tmp:
            # macOS /var is an alias of /private/var. Reproduce this on Linux too.
            root = Path(tmp)/'alias'
            actual = Path(tmp)/'actual'
            actual.mkdir()
            root.symlink_to(actual, target_is_directory=True)
            docs = root/'current'
            docs.mkdir()
            for name in ('CV','Cover_letter'):
                (docs/('Ivan_'+name+'.pdf')).write_bytes(name.encode())
            url = 'https://jobs.lever.co/Example/'+'a'*36+'/apply'
            page = MagicMock(url=url)
            form, obstacle = MagicMock(), MagicMock()
            form.count.return_value = 1
            obstacle.count.return_value = 0
            page.locator.side_effect = lambda key: form if key=='form' else obstacle
            nodes = {'Resume':MagicMock(),'Cover letter':MagicMock()}
            for node in nodes.values():
                node.count.return_value = 1
            lookup = patch.object(forms,'field',side_effect=lambda _,key:nodes[{'resume':'Resume','letter':'Cover letter'}[key]])
            lookup.start()
            self.enterContext(patch('job_agent.services.form_fields.bind',side_effect=lambda n,k:n))
            self.addCleanup(lookup.stop)
            with (patch.object(forms.approval,'active',return_value=root),
                  patch.object(forms.approval,'require_approval',return_value='ok')):
                with self.assertRaises(ValueError):
                    forms.attach(page,url,root,'stale')
                for node in nodes.values():
                    node.set_input_files.assert_not_called()
                forms.attach(page,url,root,'ok')
                self.assertEqual(nodes['Resume'].set_input_files.call_args.args[0]['buffer'],b'CV')
                self.assertEqual(nodes['Cover letter'].set_input_files.call_args.args[0]['buffer'],b'Cover_letter')
                page.click.assert_not_called()
                outside = Path(tmp)/'outside'
                docs.rename(outside)
                docs.symlink_to(outside, target_is_directory=True)
                with self.assertRaisesRegex(ValueError, 'Percorso PDF non valido'):
                    forms.attach(page,url,root,'ok')
                for node in nodes.values():
                    node.set_input_files.assert_called_once()

    def test_scope_without_native_form(self):
        page, empty, main = MagicMock(), MagicMock(), MagicMock()
        empty.count.return_value=0
        empty.all.return_value=[]
        main.locator.return_value=empty
        page.locator.return_value=empty
        empty.all.return_value=[main]
        items=[dict(type='text',id='_systemfield_name'),dict(type='email',id='_systemfield_email')]
        with patch.object(forms.schema,'scan',return_value=items):
            self.assertIs(forms.scope(page),main)
            items.append(items[0])
            self.assertEqual(forms.scope(page).count(),0)

    def test_wait_for_late_fields(self):
        url = 'https://jobs.ashbyhq.com/example/'+'a'*36+'/application'
        page = MagicMock(url=url)
        form, empty, email = MagicMock(), MagicMock(), MagicMock()
        clock = [0.]
        page.wait_for_timeout.side_effect = lambda ms: clock.__setitem__(0,clock[0]+ms/1000)
        page.locator.side_effect = lambda selector: form if selector=='form' else empty
        form.count.return_value=1
        empty.count.return_value=0
        form.locator.return_value=empty
        form.get_by_label.side_effect=lambda regex: email if clock[0]>=12 and regex.fullmatch('Email') else empty
        email.count.return_value=1
        with patch('time.monotonic',side_effect=lambda: clock[0]), patch.object(
                forms.schema,'scan',side_effect=lambda _: [dict(type='email',name='email')] if clock[0]>=12 else []):
            with self.assertRaises(ValueError):
                forms.wait_ready(page,url,timeout=2)
            forms.wait_ready(page,url)
            self.assertGreaterEqual(clock[0],13)
            page.url='https://example.com/'
            with self.assertRaises(ValueError):
                forms.wait_ready(page,url)

    @skipUnless(os.getenv('TEST_CHROMIUM'), 'Set TEST_CHROMIUM for offline test')
    def test_no_submit(self):
        from playwright.sync_api import sync_playwright
        with TemporaryDirectory() as tmp, sync_playwright() as pw:
            root = Path(tmp)
            docs = root/'current'
            docs.mkdir()
            for name in ('CV','Cover_letter'):
                (docs/('Ivan_'+name+'.pdf')).write_bytes(b'%PDF-fixture')
            browser = pw.chromium.launch(executable_path=os.environ['TEST_CHROMIUM'])
            page = browser.new_page()
            url = 'https://jobs.ashbyhq.com/example/'+'a'*36+'/application'
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body="""
            <form onsubmit="window.sent=true;return false">
              <label>First name *<input required></label><label>Last name<input value="old"></label>
              <label>Resume / CV<input type=file accept=".pdf"></label>
              <label>Cover Letter<input type=file></label><label>Other<input type=file></label>
              <label>Salary<input required></label><label>Consent<input type=checkbox required></label>
              <button type=submit>Submit</button></form>"""))
            page.goto(url)
            page.set_content("""<form></form><script>
                setTimeout(()=>document.querySelector('form').innerHTML =
                '<input type=email id="_systemfield_email">', 500)
                </script>""")
            forms.wait_ready(page,url,timeout=6)
            self.assertEqual(forms.fill(page,url,dict(email='demo@example.com')),['email'])
            self.assertEqual(page.locator('input').input_value(),'demo@example.com')
            page.set_content("""<main><input type=file id="parser">
                <input id="_systemfield_name"><input type=email id="_systemfield_email">
                <input type=file id="_systemfield_resume">
                <iframe style="display:none" src="about:blank"></iframe></main>""")
            forms.wait_ready(page,url,timeout=6)
            self.assertEqual(forms.fill(page,url,dict(name='Demo',email='demo@example.com')),['name','email'])
            with (patch.object(forms.approval,'active',return_value=root.resolve()),
                  patch.object(forms.approval,'require_approval',return_value='ok')):
                self.assertEqual(forms.attach(page,url,root,'ok'),['Ivan_CV.pdf'])
            self.assertFalse(page.locator('#parser').input_value())
            self.assertIn('resume',forms.diagnostics(page,url)['riconosciuti'])
            page.evaluate("document.querySelector('iframe').style.display='block'")
            with self.assertRaises(ValueError):
                forms.check_page(page,url)
            page.set_content("""<form><label>Linkedin<input type=url></label>
                <label>GitHub<input type=url></label>
                <label>Location<input role=combobox aria-controls=cities></label>
                <div role=listbox id=cities><div role=option onclick="window.picked=true">Copenhagen, Denmark</div></div>
                <button>Submit</button></form>""")
            values=dict(linkedin='https://www.linkedin.com/in/demo/',location='Copenhagen, Denmark')
            self.assertEqual(forms.fill(page,url,values),['linkedin','location'])
            self.assertTrue(page.evaluate('window.picked'))
            self.assertEqual(page.get_by_label('GitHub').input_value(),'')
            page.reload()
            self.assertEqual(forms.fill(page,url,dict(first='Ivan',last='P')),['first'])
            self.assertEqual(page.get_by_label('Last name').input_value(),'old')
            with (patch.object(forms.approval,'active',return_value=root),
                  patch.object(forms.approval,'require_approval',return_value='ok')):
                with self.assertRaises(ValueError):
                    forms.attach(page,url,root,'stale')
                self.assertEqual(forms.attach(page,url,root,'ok'),['Ivan_CV.pdf','Ivan_Cover_letter.pdf'])
                self.assertEqual(forms.attach(page,url,root,'ok'),[])
            self.assertFalse(page.get_by_label('Other').input_value())
            self.assertEqual(forms.remaining(page,url),['Salary','Consent'])
            self.assertFalse(page.evaluate('window.sent'))
            browser.close()
