import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from job_agent import shortlist as s


class ShortlistTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch('job_agent.persistence.database.ROOT', self.root)
        env.start()
        self.addCleanup(env.stop)
        for folder in ('applications','profile','data/cache','data/batches'):
            (self.root/folder).mkdir(parents=True)
            (self.root/folder/'old').write_text('test')
        (self.root/'data/jobs.db').write_text('old')
        self.job = dict(title='Platform Engineer', location='Copenhagen', descriptionPlain='Python '*100,
                        employmentType='FullTime', jobUrl='https://jobs.ashbyhq.com/demo/123', isListed=True)
        self.row = s.posting('demo','Demo',self.job)

    def test_reset(self):
        backup = s.reset(self.root, [self.row])
        for item in ('applications/old','data/cache/old','data/batches/old','data/jobs.db'):
            self.assertTrue((backup/item).exists())
        self.assertTrue((self.root/'profile/old').exists())
        self.assertFalse((self.root/'applications/old').exists())
        self.assertFalse((self.root/'data/cache').exists())
        with closing(s.connect()) as db:
            self.assertEqual(db.execute('select count(*) from reviews').fetchone()[0],0)
            self.assertEqual(db.execute('select title from jobs').fetchone()[0],'Platform Engineer')

    def test_rollback(self):
        with self.assertRaises(sqlite3.IntegrityError):
            s.reset(self.root, [self.row, self.row])
        self.assertEqual((self.root/'data/jobs.db').read_text(),'old')
        self.assertTrue((self.root/'applications/old').exists())

    def test_empty(self):
        with self.assertRaises(ValueError):
            s.reset(self.root, [])
        self.assertEqual((self.root/'data/jobs.db').read_text(),'old')

    def test_sources(self):
        for change in (dict(location='London'),dict(isListed=False),dict(jobUrl='https://example.com')):
            self.assertIsNone(s.posting('demo','Demo',dict(self.job,**change)))

    def test_language(self):
        self.assertTrue(s.danish_required('Fluent Danish required'))
        self.assertFalse(s.danish_required('Fluent Danish is a plus'))

    def test_hours(self):
        item = dict(type='logistica', esito='incompatibile',job_quote='Full time')
        v = dict(deadline_iso='', requirements=[item], logistics='incompatibile', eligibility='compatibile')
        self.assertTrue(s.exclusion(v, False))
        self.assertFalse(s.exclusion(v, True))
        item['job_quote']='Full time on-site'
        self.assertTrue(s.exclusion(v, True))

    def test_mail_fallback(self):
        def mail(db):
            db.execute("INSERT INTO jobs(id,company,title) VALUES('11','Example','Developer')")
        with patch('job_agent.ingestion.web.import_mail',mail):
            s.reset(self.root, [], mail=True)
        with closing(s.connect()) as db:
            self.assertEqual(db.execute('SELECT id FROM jobs').fetchone()[0],'11')

    def test_empty_mail_rollback(self):
        with patch('job_agent.ingestion.web.import_mail'), self.assertRaises(ValueError):
            s.reset(self.root, [], mail=True)
        self.assertEqual((self.root/'data/jobs.db').read_text(),'old')
