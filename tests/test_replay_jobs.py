import unittest,json
from unittest.mock import patch
from job_agent.ingestion import html as r
url='https://careers.trackman.com/o/student-assistant-software-quality-assurance'
row=dict(company='Trackman',title='Student Assistant, Software Quality Assurance',attempts=[[url+'?utm_source=openai','x'],[url,'x']])
ad=' '.join('word'+str(n) for n in range(120))
body='<h1>'+row['title']+'</h1><main>'+ad+'</main>'
class Test(unittest.TestCase):
    def test_links(self):
        self.assertEqual(list(r.links(row)),[url])
    def test_offsite(self):
        self.assertFalse(list(r.links(dict(row,attempts=[['https://example.com/o/123','x']]))))
    def test_closed(self):
        with self.assertRaises(ValueError): r.extract(row,body+' no longer accepting applications')
    def test_wrong(self):
        with self.assertRaises(ValueError): r.extract(row,body.replace(row['title'],'Golf tester'))
    def test_company(self):
        p={'@type':'JobPosting','title':row['title'],'hiringOrganization':{'name':'TrackMan A/S'},'description':ad}
        self.assertEqual(r.extract(row,'<script type="application/ld+json">'+json.dumps(p)+'</script>')['description'],ad)
