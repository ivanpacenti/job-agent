from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from job_agent import benchmark_six as b


def sample():
    return [dict(id=str(i), company='Firm'+str(i), title='Dev', description='web',
                 v7=dict(match=70+i)) for i in range(6)]


class Benchmark(TestCase):
    def test_select(self):
        rows = sample()
        for change in (dict(archived=True), dict(status='closed'), dict(v7=dict(match=90, deadline='2000-01-01')),
                       dict(v7=dict(match=69))):
            rows.append(dict(dict(id='extra', v7=dict(match=90)), **change))
        self.assertEqual([x[0] for x in b.select(rows)], list(range(75, 69, -1)))

    def test_content(self):
        self.assertEqual(b.content('# Name\nphone\n## Experience\n### Firm\n- Wrote code\n## Education\nDTU', True), '- Wrote code')
        self.assertEqual(b.content('Dear Team,\nHello there\nBest regards,\nIvan', False), 'Hello there')

    def simulate(self, cost, budget):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root/'profile').mkdir()
        (root/'profile/profile.json').write_text('{}')
        jobs = sample()[::-1]

        def run(client, folder, job, *args):
            dest = folder/job['id']/b.WRITER
            dest.mkdir(parents=True)
            for name in ('CV.md','CV.pdf','Cover_letter.pdf','Cover_letter.txt','Source.json'):
                (dest/name).write_text('Built web apps with TypeScript')
            return dict(renders=True, error=None, state='READY_FOR_APPROVAL', human_review=False,
                        seconds=10, score=90, usd=cost, job=job['id'], metrics=[])

        with (patch.object(b,'ROOT',root), patch.object(b.web_dashboard,'listing',return_value=jobs),
              patch.object(b.bench,'jobs',return_value=jobs), patch.object(b.bench,'profile',return_value=('cv','')),
              patch.object(b.editorial,'source',return_value={}), patch.object(b.editorial,'preferences'),
              patch.object(b.bench,'run_one',side_effect=run), patch.dict('os.environ',OPENAI_API_KEY='mock'),
              patch('sys.argv',['test','--live','--budget',str(budget)])):
            b.main()
        return next(root.rglob('benchmark.zip'))

    def test_all(self):
        with ZipFile(self.simulate(.05,.5)) as z:
            self.assertEqual(len(z.namelist()),13)
            self.assertFalse(any('Source' in n for n in z.namelist()))
            report = z.read('report.md').decode()
            self.assertIn('6/6 (100.0%)',report)
            self.assertIn('0.3000 USD',report)
            self.assertEqual(report.count('| 100.0% | 100.0% |'),15)

    def test_partial(self):
        for cost in (None,.05):
            with ZipFile(self.simulate(cost,.05)) as z:
                self.assertIn('Tentate 1/6',z.read('report.md').decode())
