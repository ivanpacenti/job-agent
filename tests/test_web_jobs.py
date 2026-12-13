import os,unittest,tempfile,sys
from unittest.mock import patch
from job_agent.ingestion import web as w
import json,httpx

class TestWeb(unittest.TestCase):
    def setUp(self):
        self.j=dict(id=w.BATCH[0],company='Company',title='Dev',email_location='Copenhagen, DK')
        self.p=dict(title='Dev',hiringOrganization=dict(name='Company'),description='Develop applications. '*30,
                    jobLocation=dict(address=dict(addressLocality='Copenhagen')),
                    sameAs='https://www.linkedin.com/jobs/view/'+self.j['id']+'/',**{'@type':'JobPosting'})
    def body(self):
        return '<script type="application/ld+json">'+json.dumps(self.p)+'</script>'
    def check_page(self):
        return w.inspect_page(self.j,'https://company.example/job',self.body())
    def test_exact(self):
        self.assertEqual(self.check_page()['status'],'verified')
    def test_other_id(self):
        self.p['sameAs']='https://www.linkedin.com/jobs/view/123/'
        with self.assertRaises(ValueError): self.check_page()
    def test_missing_id(self):
        self.p.pop('sameAs')
        self.assertEqual(self.check_page()['status'],'review')
    def test_location(self):
        self.j['email_location']='Aarhus'
        self.assertEqual(self.check_page()['status'],'review')
    def test_expired(self):
        self.p['validThrough']='2020-01-01'
        with self.assertRaises(ValueError): self.check_page()
    def test_private(self):
        with self.assertRaises(ValueError): w.download('https://127.0.0.1/a')
    def test_mail(self):
        body='<div><a href="https://www.linkedin.com/jobs/view/123/">Dev</a><p>Company · Copenhagen</p></div>'
        self.assertEqual(list(w.mail_hints(body)),[('123',('Company','Copenhagen'))])
