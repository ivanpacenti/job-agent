from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import httpx

from job_agent import restart
from job_agent.persistence import database
from job_agent.services import refresh, dashboard_tasks


class RefreshTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for module in (database,refresh,dashboard_tasks):
            p = patch.object(module,'ROOT',self.root)
            p.start()
            self.addCleanup(p.stop)
        (self.root/'data').mkdir()
        (self.root/'data/jobs.db').touch()
        (self.root/'applications').mkdir()
        (self.root/'applications/old').touch()
        with closing(database.connect()) as db,db:
            db.execute("INSERT INTO jobs(id,company,title) VALUES('1','Example','Developer')")

    def test_reset_restore(self):
        rows = [('2','Engineer','New','Docker','https://example.org','{}')]
        backup = restart.reset(self.root,rows)
        with closing(database.connect()) as db:
            self.assertEqual(db.execute('SELECT id FROM jobs').fetchone()[0],'2')
        restart.restore(self.root,backup.name)
        self.assertTrue((self.root/'applications/old').exists())
        with closing(database.connect()) as db:
            self.assertEqual(db.execute('SELECT id FROM jobs').fetchone()[0],'1')
        with self.assertRaises(ValueError):
            restart.restore(self.root,'../data')

    def test_import_rollback(self):
        with patch('job_agent.ingestion.web.import_mail',side_effect=RuntimeError),self.assertRaises(RuntimeError):
            restart.reset(self.root,[],mail=True)
        self.assertTrue((self.root/'applications/old').exists())
        with closing(database.connect()) as db:
            self.assertEqual(db.execute('SELECT id FROM jobs').fetchone()[0],'1')

    def test_full_model_budget(self):
        def answer(request):
            return httpx.Response(200,json=dict(usage=dict(prompt_tokens=1000,completion_tokens=500,
                prompt_tokens_details=dict(cached_tokens=200))))
        with refresh.BudgetClient(.009,transport=httpx.MockTransport(answer)) as client:
            url='https://api.openai.com/v1/chat/completions'
            client.post(url,json=dict(model='gpt-5.4'))
            self.assertAlmostEqual(client.spent,.00955)
            with self.assertRaises(refresh.StopBatch):
                client.post(url,json=dict(model='gpt-5.4'))

    def test_threshold(self):
        def answer(request):
            return httpx.Response(200,json=dict(usage=dict(prompt_tokens=100,completion_tokens=3000)))
        with refresh.BudgetClient(.01,transport=httpx.MockTransport(answer)) as client:
            client.post('https://api.openai.com/v1/chat/completions',json=dict(model='gpt-5.4-mini'))
            with self.assertRaises(refresh.StopBatch):
                client.post('https://api.openai.com/v1/chat/completions',json=dict(model='gpt-5.4-mini'))
        for x in (None,False,-1,0,float('nan')):
            with self.assertRaises(ValueError):
                dashboard_tasks.Tasks().enqueue('all','',x)

    def test_proposed_description(self):
        def search(client,job,key,result):
            result.update(status='review',description='Developer work. '*40,url='https://example.org')
        with patch.dict('os.environ',OPENAI_API_KEY='fake'), patch.object(refresh,'search',side_effect=search) as mocked:
            for _ in range(2):
                refresh.batch('web',1,set(),lambda p:None)
            self.assertEqual(mocked.call_count,1)
        with closing(database.connect()) as db:
            job = db.execute('SELECT * FROM jobs').fetchone()
            self.assertEqual(job['description'],'Developer work. '*40)
            self.assertEqual(job['fetch_status'],'retrieved')

    def test_pending_on_analysis(self):
        import time
        item=dict(id='1',company='Example',title='Developer',status='review',
                  description='Developer work. '*40,url='https://example.org')
        with closing(database.connect()) as db,db:
            db.execute('CREATE TABLE IF NOT EXISTS v4_search(id TEXT PRIMARY KEY, ts INTEGER, payload TEXT)')
            db.execute('INSERT INTO v4_search VALUES(?,?,?)',('1',int(time.time()),json.dumps(item)))
        with patch.object(refresh,'profile',return_value=('CV','')),patch('job_agent.editorial.plan') as plan:
            refresh.batch('all7',1,set(),lambda p:None)
            self.assertEqual(plan.call_args.args[1]['description'],item['description'])

    def test_conflicts(self):
        row=dict(id='1',company='Example',title='Developer',email_location='Copenhagen')
        item=dict(row,status='review',description='Developer work. '*40,url='https://example.org')
        self.assertTrue(refresh.usable(row,item))
        for edit in (dict(company_found='Other'),dict(title_found='Writer'),dict(cities=['Rome']),
                     dict(description='short'),dict(validThrough='2001-01-01'),dict(id='2')):
            self.assertFalse(refresh.usable(row,item|edit))

    def test_full(self):
        direct = [('2','Engineer','New','Docker','https://example.org','{}')]
        events = []
        with patch.object(refresh,'discover',return_value=direct),patch.object(refresh,'import_mail'),patch.object(refresh,'profile',return_value=('CV','')),patch.object(refresh,'cached',return_value=None),patch('job_agent.editorial.plan') as review:
            refresh.batch('sync',1,{'1'},events.append)
            review.assert_called_once()
            self.assertEqual(events[-1]['counts'],{'nuove':1,'valutate':1})
            self.assertEqual(events[-1]['done'],1)
