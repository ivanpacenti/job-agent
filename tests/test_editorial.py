import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from job_agent import editorial
from job_agent.providers.schema import validate

PROFILE="""Example Person
Developer
Professional base: Copenhagen
PROFESSIONAL EXPERIENCE
Company | Software Developer
2025 - Present
- Developed Python services.
- Automated testing using Playwright.
EDUCATION
University | MSc Computer Science
Expected completion: December 2027"""
JOB=dict(id='7',company='Example',title='Developer',description='Develop Python APIs for product teams.')
V=dict(checklist=[],requirements=[])


class Editorial(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for mod in (editorial,editorial.cv,editorial.letter):
            target=patch.object(mod,'ROOT',self.root)
            target.start()
            self.addCleanup(target.stop)
        self.reviews=['pass']
        self.asked=[]
        def ask(client,prompt,schema,data):
            self.asked.append((prompt,data))
            if prompt==editorial.STRATEGY:
                result=dict(band='Stretch opportunity',reason='Python',direct=[
                    dict(task='API',reason='Python',sources=['L7','L8'])],transferable=[],
                    gaps=[],questions=[],cv_angle='Backend',letter_angle='Testing')
            elif prompt==editorial.EDITOR:
                result=dict(verdict=self.reviews.pop(0),notes=['Check scope'])
            elif 'body' in schema['properties']:
                result=dict(body='I am applying to Example. I automated testing using Playwright.')
            else:
                claim=dict(text='Developed Python services.',sources=['L7'])
                result=dict(profile=claim,skills=[dict(text='Python',sources=['L7'])],bullets=[claim])
            validate(result,schema)
            return result
        for mod in (editorial,editorial.cv,editorial.letter):
            p=patch.object(mod,'gateway',return_value=('openai','test',ask))
            p.start()
            self.addCleanup(p.stop)

    def plan(self):
        return editorial.plan(None,JOB,PROFILE,'',editorial.preferences())

    def test_strategy_cache_and_style(self):
        self.plan()
        self.plan()
        self.assertEqual(len(self.asked),1)
        self.assertEqual(self.asked[0][1]['vacancy'],JOB['description'])
        editorial.feedback('Use short paragraphs.')
        self.plan()
        self.assertEqual(len(self.asked),2)
        with self.assertRaises(ValueError):
            editorial.feedback(' ')

    def test_rewrite_and_full_evidence(self):
        self.reviews=['revise','pass']
        md,name=editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')
        self.assertNotIn('Playwright',md)
        self.assertIn('Playwright',(self.root/(name+'.txt')).read_text())
        self.assertTrue((self.root/'CV.pdf').read_bytes().startswith(b'%PDF'))
        self.assertEqual(len(json.loads((self.root/'Editorial.json').read_text())['reviews']),2)

    def test_unresolved(self):
        self.reviews=['unsupported']*2
        with self.assertRaisesRegex(ValueError,'Revisione V7'):
            editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')

    def test_v7_manual_without_current_review(self):
        with patch('job_agent.persistence.reviews.cached',return_value=None),patch('job_agent.generation.dossier.audits'):
            editorial.run(None,JOB,PROFILE,'',{})
        self.assertEqual(len(list(self.root.glob('applications/*/current/*_CV.pdf'))),1)
