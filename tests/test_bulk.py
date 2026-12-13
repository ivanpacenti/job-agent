import sqlite3
import tempfile
import unittest
from pathlib import Path
from job_agent.bulk import seed, rank


class BulkTest(unittest.TestCase):
    def test_seed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'jobs.db'
            old = sqlite3.connect(path)
            new = sqlite3.connect(':memory:')
            for db in (old, new):
                db.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY,url,title,company,description,source_url,source_meta,fetch_status)')
            old.executemany("INSERT INTO jobs VALUES(?, '', 'QA','A',?,'','',?)",
                            [('1','description','retrieved'),('2','','retrieved'),('3','text','closed')])
            old.commit()
            seed(new, path)
            seed(new, path)
            self.assertEqual(new.execute('SELECT id FROM jobs').fetchall(), [('1',)])
            self.assertEqual(old.execute('SELECT count(*) FROM jobs').fetchone()[0], 3)
            old.close()
            new.close()

    def test_rank(self):
        v = dict(priority='alta', deadline_iso=None, eligibility='ok', logistics='ok')
        self.assertLess(rank(v), rank(dict(v, priority='media')))
        for change in (dict(priority='da verificare'), dict(deadline_iso='2000-01-01'),
                       dict(logistics='incompatibile'), dict(eligibility='incompatibile')):
            self.assertIsNone(rank(dict(v, **change)))

    def test_pending_requires_decision_and_persists(self):
        import json
        from unittest.mock import patch
        from job_agent.bulk import review_pending
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE jobs(id,title,company,description,fetch_status,source_url,source_meta,checked_at,retry_at,fetch_error);
            INSERT INTO jobs(id,title,company) VALUES('123','QA','A');
            CREATE TABLE v4_search(id,payload);
        """)
        item = dict(id='123', title='QA', company='A', status='review',
                    description='test', url='https://example.org')
        db.execute('INSERT INTO v4_search VALUES (?,?)', ('123', json.dumps(item)))
        with patch('builtins.input', side_effect=['', 's']) as ask:
            review_pending(db, False)
            review_pending(db, True)
            self.assertIsNone(db.execute('SELECT description FROM jobs').fetchone()[0])
            review_pending(db, True)
            review_pending(db, True)
            self.assertEqual(ask.call_count, 2)
        self.assertEqual(db.execute('SELECT description FROM jobs').fetchone()[0], 'test')
