"""Network-isolated application scenarios. Never load a third-party page."""
import os
import unittest

from job_agent.services import forms, form_fields as schema


class Recognition(unittest.TestCase):
    def test_conflicts_and_duplicates(self):
        for item in [dict(labels=['Recruiter Email'],auto='email'),
                     dict(labels=['Name'],id='firstName'),dict(name='email',section='References'),
                     dict(auto='email',hidden=True),dict(name='name',disabled=True),
                     dict(labels=['Desired Location']), dict(labels=['Full name'],section='Emergency contact')]:
            self.assertIsNone(schema.identify(dict(type='text',**item)),item)
        self.assertEqual(schema.resolve([dict(type='text',auto='email')]*2),{})

    def test_destinations(self):
        base='https://careers.example.org/jobs/42'
        for url in ['https://careers.example.org.evil.org/jobs','http://careers.example.org/apply',
                    'https://other.example.org/apply','https://me@careers.example.org/apply']:
            with self.assertRaises(ValueError):
                forms.destination(base,url)
        self.assertEqual(forms.destination(base,base),base)

    def test_autocomplete_tokens(self):
        for token,key in [('given-name','first'),('family-name','last'),('section-a given-name','first'),
                          ('country-name','country'),('additional-name',None),('organization',None)]:
            self.assertEqual(schema.identify(dict(type='text',auto=token)),key)
        self.assertFalse(schema.plausible({'email'}))

    def test_signals(self):
        for value,key in [('First Name *','first'),('lastName','last'),('Efternavn','last'),
                          ('GitHub URL','github'),('Prénom','first'),('Città','city'),
                          ('Correo electrónico','email'),('Lebenslauf','resume'),('LinkedIn Profile','linkedin')]:
            self.assertEqual(schema.identify(dict(type='file' if key=='resume' else 'text',labels=[value])),key)


@unittest.skipUnless(os.getenv('TEST_CHROMIUM'),'Run scripts/test_browser.py')
class BrowserMatrix(unittest.TestCase):
    def test_distinct_layouts(self):
        from playwright.sync_api import sync_playwright
        values=dict(first='Test',last='Person',name='Test Person',email='test@example.org',
                    github='https://github.com/example',phone='123',country='Denmark')
        custom='https://careers.example.org/jobs/42'
        cases=[
            ('https://jobs.lever.co/demo/'+'a'*36+'/apply',
             '<form><input autocomplete="given-name"><input autocomplete="family-name"><input autocomplete=email></form>',
             ['first','last','email']),
            ('https://job-boards.greenhouse.io/demo/jobs/123',
             '<form><input name="newsletter"></form><form><input id="first_name"><input id="last_name"><input id="email"><label>GitHub URL<input type=url></label></form>',
             ['first','last','email','github']),
            ('https://jobs.smartrecruiters.com/demo/123-role',
             '<main><label>Navn<input></label><label>E-mail<input></label><label>Telefonnummer<input type=tel></label></main>',
             ['name','email','phone']),
            ('https://demo.wd5.myworkdayjobs.com/en-US/Demo/job/City/Job_123/apply',
             '<form><input data-automation-id="firstName"><input data-automation-id="lastName"><input aria-label="Email Address"><select aria-label="Country"><option value="">Select</option><option>Denmark</option></select></form>',
             ['first','last','email','country']),
            (forms.destination(custom,custom),
             '<div role=form><span id=f>Nome</span><input aria-labelledby=f><label>Cognome<input></label><input placeholder="Indirizzo email"></div>',
             ['first','last','email']),
            ('https://jobs.ashbyhq.com/demo/'+'b'*36+'/application',
             '<main><input id="_systemfield_name"><input id="_systemfield_email"><input name=phone value=existing><input name=phone type=hidden></main>',
             ['name','email'])]
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ['TEST_CHROMIUM'])
            for url,html,expected in cases:
                with self.subTest(url=url):
                    page=browser.new_page()
                    page.route('**/*',lambda route: route.fulfill(content_type='text/html',body=html))
                    page.goto(url)
                    page.evaluate("""() => {
                        window.sent=false;
                        document.addEventListener('submit',e=>{window.sent=true;e.preventDefault()});
                        document.querySelector('form,main,[role=form]').insertAdjacentHTML('beforeend',
                            '<input aria-label="Salary"><input type="checkbox" required><button type="submit">Submit</button>');
                    }""")
                    forms.wait_ready(page,url,timeout=5)
                    self.assertCountEqual(forms.fill(page,url,values),expected)
                    for key in expected:
                        self.assertEqual(forms.field(page,key).input_value(),values[key])
                    self.assertEqual(forms.fill(page,url,values,allow_empty=True),[])
                    self.assertFalse(page.get_by_label('Salary').input_value())
                    self.assertFalse(page.locator('[type=checkbox]').is_checked())
                    self.assertFalse(page.evaluate('window.sent'))
                    page.set_content('<form><label>Email<input></label></form>')
                    stale = forms.field(page,'email')
                    page.evaluate("""() => document.querySelector('form').insertAdjacentHTML(
                        'afterbegin','<input aria-label="Salary">')""")
                    with self.assertRaises(ValueError):
                        schema.bind(stale,'email')
                    self.assertFalse(page.get_by_label('Salary').input_value())
                    page.close()

            page=browser.new_page()
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body="""
            <main><input autocomplete=name><input autocomplete=email>
            <div><label>Linkedin *</label><div><input type=url></div></div>
            <div><span>GitHub</span><div><input type=url></div></div>
            <div><span>Location</span><div><input autocomplete=address-level2 role=combobox aria-controls=cities></div></div>
            <div role=listbox id=cities><div role=option onclick="window.chosen=true">Copenhagen, Capital Region, Denmark</div></div>
            <div><h3>Why Example and why now?</h3><textarea></textarea></div>
            <label>Salary<textarea></textarea></label></main>"""))
            url=cases[-1][0]
            page.goto(url)
            self.assertEqual(forms.fill(page,url,dict(location='Copenhagen, Denmark',
                linkedin='https://www.linkedin.com/in/demo/')),['linkedin','location'])
            self.assertTrue(page.evaluate('window.chosen'))
            self.assertFalse(page.locator('input[type=url]').last.input_value())
            forms.fill_motivation(page,url,'Other','wrong')
            self.assertFalse(page.locator('textarea').first.input_value())
            self.assertEqual(forms.fill_motivation(page,url,'Example','Approved response'),'inserita')
            self.assertFalse(page.get_by_label('Salary').input_value())
            page.close()
            browser.close()


class PublicMarkup(unittest.TestCase):
    def test_file_captions(self):
        for ident,caption,expected in [('resume','Attach','resume'),('cover_letter','Attach','letter'),
                ('resume',"Resume/CV ATTACH RESUME/CVCouldn't auto-read resume.",'resume'),
                ('other','Attach',None),('resume','Cover letter',None)]:
            self.assertEqual(schema.identify(dict(type='file',id=ident,labels=[caption])),expected)

    def test_linked_form(self):
        from unittest.mock import Mock
        page=Mock(url='https://jobs.smartrecruiters.com/Example/123-role')
        target='https://jobs.smartrecruiters.com/oneclick-ui/company/Example/publication/'+'a'*36
        links=page.locator.return_value.evaluate_all
        links.return_value=[target,target+'?trk=1',target.replace('Example','Other')]
        self.assertEqual(forms.open_form(page,page.url)[0],target)
        links.return_value=[target,target.replace('a'*36,'b'*36)]
        self.assertEqual(forms.open_form(page,page.url)[0],page.url)
