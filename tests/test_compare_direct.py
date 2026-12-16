import sqlite3
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from job_agent import compare_direct as bench
from job_agent.generation import direct
from job_agent.providers.metrics import usage


class DirectChecks(TestCase):
    def test_pilot(self):
        plan = dict(bullets=[dict(text='Distributed the application to selected resellers for Android and iOS.', sources=['L2'])])
        result = direct._activities(plan, {}, {}, {}, '')
        self.assertIn('a mobile application', result['bullets'][0]['text'])
        self.assertEqual(result['bullets'][0]['sources'], ['L2'])

    def test_advisory(self):
        md = '### Example | Developer\n- Developed forms.\n- Developed the application.'
        self.assertEqual(len(direct._style_notes(md, 'My strongest directly relevant example is')), 3)
        self.assertFalse(direct._style_notes(md.replace('Developed the application','Built components'), 'At Example I built forms.'))

    def test_cost(self):
        body = dict(usage=dict(prompt_tokens=10000, completion_tokens=1000,
                               prompt_tokens_details=dict(cached_tokens=2000)))
        self.assertEqual(usage('openai', 'gpt-6.2-sol', body)['estimated_usd'], .0262)
        self.assertEqual(usage('openai', bench.JUDGE, body)['estimated_usd'], .0131)

    def test_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'data').mkdir()
            db = sqlite3.connect(root/'data/jobs.db')
            db.execute('create table jobs(id text, company text,title text,description text)')
            db.execute("insert into jobs values('1','Example','Web','React')")
            db.commit()
            db.close()
            with patch.object(bench,'ROOT',root), patch.object(bench,'profile',return_value=('cv','')), patch('sys.argv',['test','1']), patch.object(bench,'run_one') as run:
                bench.main()
                run.assert_not_called()
            self.assertFalse((root/'applications').exists())

    def test_partial_targets_and_explicit_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'jobs.db'
            db = sqlite3.connect(path)
            db.execute('create table jobs(id text, company text,title text,description text)')
            db.executemany('insert into jobs values(?,?,?,?)', [
                ('1',' Teton ','Software  Engineer (Frontend)','React'),
                ('2','Teton','Software Engineer (Mobile)','Flutter'),
                ('3','Pandektes','Platform Engineer','  '),
                ('4','Pandektes','Senior Platform Engineer','Cloud')])
            db.commit()
            self.assertEqual([r['id'] for r in bench.jobs(path, [])], ['1','2'])
            with self.assertRaises(SystemExit):
                bench.jobs(path, ['1','3'])
            db.execute("insert into jobs select '5',company,title,description from jobs where id='2'")
            db.commit()
            db.close()
            self.assertEqual([r['id'] for r in bench.jobs(path, [])], ['1'])
            self.assertEqual(bench.jobs(path, ['4'])[0]['id'], '4')
