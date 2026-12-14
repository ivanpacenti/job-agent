from unittest import TestCase
from unittest.mock import patch
from job_agent import benchmark as b


class Benchmark(TestCase):
    def test_baseline(self):
        with patch.object(b.grounding,'config',return_value=('','','')):
            result=b.retrieval()
        self.assertEqual(len(result['ranks']),len(b.CASES))
        self.assertLessEqual(result['top1'],result['top3'])

    def test_false_support(self):
        with patch.object(b.grounding,'inference',return_value=dict(label='entailment')):
            result=b.verify()
        self.assertEqual(result['correct']+result['false_support'],len(b.NLI))
        self.assertGreater(result['false_support'],0)

    def test_warmup_excluded(self):
        with patch.object(b,'retrieval',return_value={}) as task:
            result=b.timed(task,3)
        self.assertEqual(task.call_count,4)
        self.assertEqual(len(result['samples_ms']),3)
