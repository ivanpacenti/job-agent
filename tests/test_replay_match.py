import unittest
from job_agent.ingestion.legacy import check
row=dict(id='4501330745',company='Nordea',title='Junior Software Engineer - Cockpit',
         status='review',url='https://careers.nordea.com/job/Cockpit/1465029733/',
         description='Job ID: 7135 '+'text '*400)
job=dict(row,description=None,fetch_status='rate_limited')
class Test(unittest.TestCase):
    def test_allowed(self):
        self.assertEqual(check(row,job),'')
    def test_exclusions(self):
        for changes in [dict(description='cookies '*500),dict(description=row['description']+'...'),
                        dict(url='https://wrong.example/1465029733/'),dict(validThrough='2001-01-01'),
                        dict(company='Other'),dict(description='text '*400)]:
            self.assertTrue(check(dict(row,**changes),job))
    def test_protect(self):
        for changes in [dict(description='existing'),dict(fetch_status='closed')]:
            self.assertTrue(check(row,dict(job,**changes)))
