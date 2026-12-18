import unittest
from job_agent.generation import accomplishments as ac, direct, cv, composition


class Evidence(unittest.TestCase):
    def test_mobile(self):
        rows = {str(i):dict(kind='work',entry='x',bullet=True,context='work',text=t)
                for i,t in enumerate(['Fixed native iOS issues using Swift.',
                                      'Built the Flutter helpdesk app from scratch.',
                                      'Implemented push notifications.'])}
        guide=direct._focus(dict(title='Mobile Engineer',description='Swift, iOS and React Native'),rows,['x'])
        self.assertEqual(guide['lead'],'1')
        self.assertGreater(guide['priority']['2'],guide['priority']['0'])
        self.assertIn('transferable',ac.graph(rows,'React Native')['skills']['react native'])
        self.assertEqual(ac.graph(rows,'Terraform')['skills']['terraform'],'missing')

    def test_scope(self):
        for text,proof in [('Owned Kubernetes in production','Troubleshot Kubernetes in staging'),
                           ('Commercially launched the site','Partial deployment to Amazon S3'),
                           ('Built React Native app','Built a Flutter app and React web UI')]:
            with self.assertRaises(ValueError):
                ac.scope(text,proof)
        ac.scope('Debugged Kubernetes in staging','Troubleshot Kubernetes in staging')

    def test_platform(self):
        rows={str(i):dict(kind='work',entry='x',bullet=True,context='work',text=t)
              for i,t in enumerate(['Debugged pipelines.', 'Automated manual documentation using GitHub Actions.'])}
        guide=direct._focus(dict(title='DevSecOps',description='CI/CD pipelines'),rows,['x'])
        self.assertEqual(guide['lead'],'1')
        self.assertIn('Browser automation: Playwright',composition.skill_lines(
            ['Playwright','Python','React','SQL','Docker'],{}))


class Approval(unittest.TestCase):
    def test_receipt_and_version(self):
        import json
        import tempfile
        from pathlib import Path
        from job_agent.services import approval, tracking
        from job_agent.persistence.archive import publish
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'applications'
            src=Path(tmp)/'stage'
            src.mkdir()
            job=dict(company='Example',title='Role',id='1',source='https://example.com/jobs/1')
            (src/'Job.json').write_text(json.dumps(job))
            (src/'Job_Description.txt').write_text('example')
            (src/'Source.json').write_text('{}')
            (src/'CV.pdf').write_bytes(b'old')
            dest=publish(root,src,job,'Person',{})
            token=approval.identity(approval.active(dest))
            approval.decide(dest,token,True)
            approval.require_approval(dest)
            (src/'CV.pdf').write_bytes(b'changed')
            publish(root,src,job,'Person',{})
            with self.assertRaises(ValueError):
                tracking.submitted(root,'1')
            with self.assertRaises(ValueError):
                approval.decide(dest,token,True)
            approval.decide(dest,approval.identity(approval.active(dest)),True)
            tracking.submitted(root,'1')
            with self.assertRaises(ValueError):
                tracking.submitted(root,'1')
            with self.assertRaises(ValueError):
                approval.unsent(root,approval.keys(dict(job,id='2'),'example'))

    def test_closed(self):
        from job_agent.services.approval import check_job
        for row in [dict(fetch_status='closed'),dict(source_meta={'validThrough':'2001-01-01'})]:
            with self.assertRaises(ValueError):
                check_job(row)


class Discovery(unittest.TestCase):
    def test_throttle(self):
        import httpx
        from pathlib import Path
        import tempfile
        from job_agent.ingestion.feed_cache import FeedCache, retry_at
        self.assertEqual(retry_at('4000',10,3600),4010)
        requests=[]
        def get(req):
            requests.append(req)
            return httpx.Response(429 if len(requests)>1 else 200,json={'jobs':[]})
        with tempfile.TemporaryDirectory() as tmp, httpx.Client(transport=httpx.MockTransport(get)) as client:
            cache=FeedCache(client,Path(tmp),{})
            for _ in range(2):
                self.assertEqual(cache.get('https://test.invalid/a',timeout=5).json(),{'jobs':[]})
            cache.get('https://test.invalid/b',timeout=5)
            with self.assertRaises(httpx.RequestError):
                cache.get('https://test.invalid/c',timeout=5)
            self.assertEqual(len(requests),2)


class Browser(unittest.TestCase):
    def test_local_form(self):
        import os
        if not os.getenv('TEST_CHROMIUM'):
            self.skipTest('Set TEST_CHROMIUM for offline browser fixture')
        from playwright.sync_api import sync_playwright
        from job_agent.approve import fill
        url='https://jobs.ashbyhq.com/example/'+'a'*36+'/application'
        values=dict(name='Example Person',email='test@example.org',phone='123')
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ['TEST_CHROMIUM'])
            page=browser.new_page()
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body="""
                <form><label>Name<input></label><label>Email<input type=email></label>
                <label>Phone<input value=existing></label><label>Salary<input></label>
                <input type=checkbox><button type=submit>Submit</button></form>"""))
            page.goto(url)
            self.assertEqual(fill(page,url,values),['name','email'])
            self.assertEqual(page.get_by_label('Phone').input_value(),'existing')
            self.assertEqual(page.get_by_label('Salary').input_value(),'')
            self.assertFalse(page.locator('[type=checkbox]').is_checked())
            page.set_content('<form><input type=password></form>')
            with self.assertRaises(ValueError):
                fill(page,url,values)
            browser.close()

    def test_fill_only_explicit_contacts(self):
        from unittest.mock import MagicMock
        from job_agent.approve import fill
        url='https://jobs.ashbyhq.com/example/'+'a'*36+'/application'
        page=MagicMock(url=url)
        form,obstacle=MagicMock(),MagicMock()
        form.count.return_value=1
        obstacle.count.return_value=0
        page.locator.side_effect=lambda selector: form if selector=='form' else obstacle
        name,email,phone=[MagicMock() for _ in range(3)]
        for field in (name,email,phone):
            field.count.return_value=1
            field.get_attribute.return_value='text'
            field.input_value.return_value=''
        email.count.return_value=2
        phone.input_value.return_value='existing'
        from unittest.mock import patch
        name.input_value.side_effect=['','Example']
        resolver=patch('job_agent.services.forms.field',side_effect=[name,email,phone])
        resolver.start()
        self.enterContext(patch('job_agent.services.form_fields.bind',side_effect=lambda n,k:n))
        self.addCleanup(resolver.stop)
        self.assertEqual(fill(page,url,dict(name='Example',email='a@b.c',phone='123')),['name'])
        name.fill.assert_called_once()
        email.fill.assert_not_called()
        phone.fill.assert_not_called()
        obstacle.count.return_value=1
        with self.assertRaises(ValueError):
            fill(page,url,dict(name='Example'))


class Benchmark(unittest.TestCase):
    def test_matrix(self):
        from job_agent.readiness_benchmark import matrix
        rows=matrix("""Example
Role
Base
PROFESSIONAL EXPERIENCE
Company | Developer
- Built a Flutter helpdesk application from scratch.
- Built interactive ISA tax forms using React and TypeScript so users could save and resume.
- Automated manual releases with Python and GitHub Actions.
EDUCATION
Example | University""")
        self.assertEqual(len(rows),10)
        self.assertEqual(rows[1]['lead'],'L7')
        self.assertEqual(rows[2]['lead'],'L6')
        self.assertEqual(rows[-1]['coverage']['rust'],'missing')


class PaidPathSimulation(unittest.TestCase):
    def test_strict_contract_and_usage(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import httpx
        from job_agent import compare_direct as bench
        from job_agent.providers import metrics
        from job_agent.verification.quality import CRITERIA
        from job_agent.services import approval
        from job_agent.persistence.archive import publish
        from job_agent.generation.dossier import dossier
        from datetime import datetime
        text="""Example Person
Software Developer
Professional base: Copenhagen
PROFESSIONAL EXPERIENCE
Company | Developer
2025 - Present
- Developed Python services.
EDUCATION
University | MSc Computer Science
Expected completion: December 2027"""
        job=dict(id='7',company='Example',title='Developer',description='Develop Python APIs.',fetch_status='retrieved')
        claim=dict(text='Developed Python services.',sources=['L7'])
        pair=dict(cv=dict(profile=dict(text='Python developer.',sources=['L7']),
                          skills=[dict(text='Python',sources=['L7'])],bullets=[claim]),
                  letter='I am applying to Example because I like building Python services.')
        review=dict(ratings={k:dict(score='90',reason='ok') for k in CRITERIA},
                    verdict='pass',target='both',notes=[],findings=[],edits=[])
        def post(req):
            data=json.loads(req.content)
            self.assertTrue(data['response_format']['json_schema']['strict'])
            payload=pair if data['model']=='gpt-6.2-sol' else review
            return httpx.Response(200,json=dict(choices=[dict(finish_reason='stop',
                message=dict(content=json.dumps(payload)))],usage=dict(prompt_tokens=10000,completion_tokens=1000)))
        with tempfile.TemporaryDirectory() as tmp, httpx.Client(transport=httpx.MockTransport(post)) as client:
            root=Path(tmp)
            with patch.object(metrics,'ROOT',root),patch.dict('os.environ',{'OPENAI_API_KEY':'fixture'}):
                result=bench.run_one(client,root,job,text,dict(email='fixture@example.org',phone='+4512345678'),
                    bench.editorial.source(job,text,'',''), 'gpt-6.2-sol',.1)
            self.assertIsNone(result['error'],result)
            self.assertEqual(result['calls'],2)
            self.assertEqual(result['usd'],.045)
            path=root/'7/gpt-6.2-sol'
            from job_agent.replay_direct import replay
            replay(path/'Run.json',root/'offline',text,dict(email='fixture@example.org',phone='+4512345678'))
            self.assertTrue((root/'offline/CV.pdf').is_file())
            dossier(path,job,{},datetime.now().astimezone())
            publish(root/'apps',path,job,text,{})
            # Simulate the archived direct format predating Run.json and Source.json.
            for filename in ('Source.json','Run.json'):
                (path/filename).unlink()
            legacy=root/'legacy'
            publish(legacy,path,job,text,{})
            old,old_token=approval.review(legacy,job,text)
            self.assertFalse((old/'internal/Source.json').exists())
            with self.assertRaises(ValueError):
                approval.review(legacy,job,text+' changed')
            with self.assertRaises(ValueError):
                approval.review(legacy,dict(job,title='Other'),text)
            approval.decide(old,old_token,True)
            approval.require_approval(old)
            dest,token=approval.review(root/'apps',job,text)
            approval.decide(dest,token,True)
            approval.require_approval(dest)
            next((dest/'current').glob('*_CV.pdf')).write_bytes(b'changed')
            with self.assertRaises(ValueError):
                approval.require_approval(dest)


class Launch(unittest.TestCase):
    def test_explicit_non_release(self):
        proof='The project had a partial deployment and was never commercially launched.'
        for phrase in ('was never commercially launched','stopped before commercial launch',
                       'was not commercially released','did not reach production'):
            ac.scope('The project '+phrase+'.',proof)
        for claim in ('Commercially released the platform.', 'Was not commercially launched but later released to production.'):
            with self.assertRaises(ValueError):
                ac.scope(claim,proof)
