from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
from threading import Event, Thread
import unittest
from unittest.mock import patch

from job_agent import web_dashboard as web
from job_agent.services import dashboard_tasks as tasks
from job_agent.persistence import database


class Actions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root/'data').mkdir()
        (self.root/'data/jobs.db').touch()
        for module in (tasks,database,web):
            p = patch.object(module,'ROOT',self.root)
            p.start()
            self.addCleanup(p.stop)
        db = database.connect()
        with db:
            db.execute("INSERT INTO jobs(id,company,title,description,fetch_status) VALUES('7','Acme','Engineer','Full-time','retrieved')")
        db.close()

    def test_priority_and_score(self):
        value = dict(priority='da verificare',technical_priority='alta',deadline_iso='2099-12-01',
                     eligibility='compatibile',logistics='da confermare',technical_count='9/11')
        with patch.object(web,'cached',return_value=value):
            row = web.listing(self.root,{})[0]
            self.assertEqual((row['score'],row['priority'],row['category']),(82,'alta','full-time'))
            value['eligibility']='da verificare'
            self.assertEqual(web.listing(self.root,{})[0]['priority'],'da verificare')

    def test_archive_and_cost(self):
        tasks.perform('archive','7')
        self.assertTrue(web.listing(self.root,{})[0]['archived'])
        tasks.perform('restore','7')
        self.assertFalse(web.listing(self.root,{})[0]['archived'])
        (self.root/'data/provider-calls.jsonl').write_text('{"provider":"openai","estimated_usd":0.04}\n{"provider":"openai","estimated_usd":null}\n')
        self.assertEqual(tasks.costs(),dict(usd=.04,calls=1,unknown=1))

    def test_queue(self):
        waiting = Event()
        q = tasks.Tasks()
        with patch.object(tasks,'perform',side_effect=lambda a,i:waiting.wait(2)):
            q.enqueue('match','7')
            for action,ident in [('fresh','7'),('archive','../7'),('shell','8')]:
                with self.assertRaises(ValueError):
                    q.enqueue(action,ident)
            waiting.set()
            q.pool.shutdown()
            self.assertEqual(q.snapshot()['version'],1)

    def test_generate(self):
        (self.root/'profile').mkdir()
        (self.root/'profile/profile.json').write_text('{"phone":"123","email":"a@example.net"}')
        with patch.object(tasks,'profile',return_value=('CV','')),patch('job_agent.services.applications.prepare') as prepare:
            for action in ('fresh','generate'):
                tasks.perform(action,'7')
                self.assertEqual(prepare.call_args.kwargs['fresh'],action=='fresh')

    def test_origin(self):
        with web.ThreadingHTTPServer(('127.0.0.1',0),web.Handler) as server, patch.object(web.QUEUE,'enqueue') as submit:
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                def post(origin):
                    client = HTTPConnection(*server.server_address,timeout=4)
                    client.request('POST','/tasks',json.dumps(dict(action='match',id='7')),
                                   {'Content-Type':'application/json','Origin':origin,'X-Job-Agent':'dashboard'})
                    response=client.getresponse()
                    response.read()
                    client.close()
                    return response.status
                self.assertEqual(post('https://example.net'),403)
                self.assertEqual(post(f'http://127.0.0.1:{server.server_port}'),200)
                submit.assert_called_once_with('match','7')
            finally:
                server.shutdown()
