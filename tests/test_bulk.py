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
