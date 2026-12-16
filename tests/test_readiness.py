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
        form.get_by_label.side_effect=[name,email,phone]
        self.assertEqual(fill(page,url,dict(name='Example',email='a@b.c',phone='123')),['name'])
        name.fill.assert_called_once()
        email.fill.assert_not_called()
        phone.fill.assert_not_called()
        obstacle.count.return_value=1
        with self.assertRaises(ValueError):
            fill(page,url,dict(name='Example'))
