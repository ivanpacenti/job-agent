import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from job_agent.persistence.migration import migrate
from job_agent.persistence.archive import locate,publish
from job_agent.services.tracking import submitted

class Migration(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.old=self.root/'old'
        self.old.mkdir()
        (self.old/'experience.txt').write_text('Example Person')
        (self.old/'.env').write_text('LLM_PROVIDER=ollama')
        for filename,count in [('jobs.db',1),('jobs-v4.db',2)]:
            db=sqlite3.connect(self.old/filename)
            db.execute('create table jobs(id text primary key)')
            db.executemany('insert into jobs values (?)',[(str(i),) for i in range(count)])
            db.commit()
            db.close()
        self.job=dict(id='1',title='Backend / AI',company='ACME',created='2026-12-13T21:00:00')
        self.source=self.old/'applications/ACME/version'
        self.source.mkdir(parents=True)
        (self.source/'Job.json').write_text(json.dumps(self.job))
        (self.source/'CV.pdf').write_bytes(b'old')
        (self.source/'Evidence.json').write_text('[]')
        (self.source/'Original.txt').write_text('1/20261213-210000-000000')
        d=self.old/'drafts-v5/1/20261213-210000-000000'
        d.mkdir(parents=True)
        (d/'CV.pdf').write_bytes(b'old')

    def test_dry(self):
        migrate(self.old,self.root,True)
        self.assertEqual(list(self.root.iterdir()),[self.old])

    def test_copy(self):
        saved=(self.old/'jobs-v4.db').read_bytes()
        migrate(self.old,self.root)
        self.assertEqual((self.old/'jobs-v4.db').read_bytes(),saved)
        result=json.loads((self.root/'data/migration.json').read_text())
        self.assertEqual(result['counts']['jobs'],2)
        self.assertEqual(result['versions'],1)
        with self.assertRaises(ValueError):
            migrate(self.old,self.root)

    def test_snapshot(self):
        migrate(self.old,self.root)
        apps=self.root/'applications'
        dest=locate(apps,'1')
        self.assertEqual(len(list((dest/'current').iterdir())),1)
        submitted(apps,'1')
        (self.source/'CV.pdf').write_bytes(b'new')
        publish(apps,self.source,self.job,'Example Person',{})
        self.assertEqual(next((dest/'current').glob('*.pdf')).read_bytes(),b'new')
        self.assertEqual(next((dest/'submitted').glob('*/*.pdf')).read_bytes(),b'old')

    def test_failure(self):
        (self.source/'Job.json').write_text('{')
        with self.assertRaises(ValueError):
            migrate(self.old,self.root)
        self.assertFalse((self.root/'data').exists())
