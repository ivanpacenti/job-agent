import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch, Mock
import numpy as np
from job_agent.nlp import runtime as rt
from job_agent.evaluate_drafts import summary


class LocalRuntime(TestCase):
    def test_merge(self):
        order=rt.merge([0,1,2,3],[3,2,1,0])
        self.assertEqual(set(order[:3]),{0,1,2})
        self.assertEqual(order[0],2)

    def test_cache(self):
        net=Mock()
        net.encode.return_value=np.ones((1,2))
        with tempfile.TemporaryDirectory() as tmp, patch.object(rt,'ROOT',Path(tmp)):
            for line in ['abc','abc','different']:
                rt.vectors(net,'snapshot', [line])
            self.assertEqual(net.encode.call_count,2)

    def test_fallback(self):
        with patch.object(rt,'preferred',return_value='mps'),patch.object(rt,'_CPU',set()),patch.object(
                rt,'load',side_effect=[RuntimeError(), 'ok']) as load:
            self.assertEqual(rt.attempt('embed','demo',str),'ok')
            self.assertEqual(load.call_args.args[-1],'cpu')

    def test_unavailable(self):
        with patch.object(rt,'_DISABLED',set()),patch.object(rt,'preferred',side_effect=ImportError()),self.assertWarns(UserWarning):
            self.assertIsNone(rt.attempt('embed','absent',str))

    def test_summary(self):
        result=summary([dict(claims=[dict(tfidf=None,hybrid=2,cited_nli=None)])])
        self.assertEqual(result['hybrid'],dict(top1=0,top3=1))
        self.assertEqual(result['nli_checked'],0)
