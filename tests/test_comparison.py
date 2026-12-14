from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import json

from job_agent import compare
from job_agent.nlp.claims import split, assess
from job_agent.providers.metrics import usage


class Comparison(unittest.TestCase):
    def test_flutter(self):
        parts=split('Developed and deployed an app in Flutter and Dart, integrating REST APIs and migrating services to Laravel.')
        self.assertEqual(parts,['I developed an app in Flutter and Dart.','I deployed an app in Flutter and Dart.',
                                 'I integrated REST APIs.','I migrated services to Laravel.'])

    def test_keep_scope(self):
        self.assertEqual(split('Built tools to reduce documentation and testing work.'),['I built tools to reduce documentation and testing work.'])
        for phrase in ('I helped build and deploy services.', 'I did not build or deploy the service.',
                       'We developed and deployed the app.'):
            self.assertEqual(split(phrase),[phrase])
        self.assertEqual(split('At Example, I developed and deployed tools.')[1],'At Example, I deployed tools.')

    def test_contradiction_wins(self):
        with patch('job_agent.nlp.runtime.assess',side_effect=[
                dict(label='entailment',confidence=.99),dict(label='contradiction',confidence=.7)]):
            verdict=assess('test','Built services and implemented APIs.')
            self.assertEqual(verdict['label'],'contradiction')
            self.assertEqual(len(verdict['atoms']),2)

    def test_cost(self):
        body={'usage':{'prompt_tokens':2000,'completion_tokens':100,'prompt_tokens_details':{'cached_tokens':1000}}}
        self.assertAlmostEqual(usage('openai',compare.CLOUD,body)['estimated_usd'],.001275)
        self.assertIsNone(compare.price([{'estimated_usd':None}]))
        self.assertEqual(usage('ollama','qwen3:4b',{})['estimated_usd'],0)

    def test_local_isolation(self):
        with patch.dict('os.environ',{'OPENAI_API_KEY':'private','OLLAMA_URL':'https://example.com'}):
            env=compare.environment(Path('/tmp/test'),compare.LOCAL[1])
            self.assertNotIn('OPENAI_API_KEY',env)
            self.assertEqual(env['LLM_PROVIDER'],'ollama')
            self.assertTrue(env['OLLAMA_URL'].startswith('http://127.0.0.1:'))

    def test_failures_count(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.assertEqual(compare.summarize(root,compare.LOCAL,[dict(id='12')]),1)
            rows=json.loads((root/'summary.json').read_text())['results']
            self.assertEqual(len(rows),2)
            self.assertFalse(any(r['success'] for r in rows))
