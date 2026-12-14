import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from pypdf import PdfReader
from job_agent.generation import cv,selection


PROFILE="""Sample Person
Developer
Professional base: Copenhagen
PROFESSIONAL EXPERIENCE
Current | Developer
2025 - Present
- Automated documentation with Python.
Previous | Developer
2023 - 2025
- Developed a Flutter app for a reseller pilot.
- Built interactive forms using React and TypeScript.
- Maintained database migrations.
- Fixed API errors.
- Automated builds.
EDUCATION
University | MSc
PERSONAL PROJECTS
Shop | Independent project
- Built a storefront with Angular and TypeScript.
"""


class Selection(unittest.TestCase):
    def test_frontend_pdf(self):
        job=dict(title='Frontend Engineer',company='Example',description='React and TypeScript')
        evidence=cv.parse(PROFILE)[2]
        def claim(key):
            return dict(text=evidence[key]['text'],sources=[key])
        plan=dict(profile=claim('L7'),skills=[dict(text='Python',sources=['L7'])],
                  bullets=[claim(k) for k in ('L7','L10','L10','L12','L13','L14')])
        focus=dict(quote=job['description'],sources=['L11'],direct=True,weight='primary')
        with tempfile.TemporaryDirectory() as tmp, patch.object(cv,'ROOT',Path(tmp)), patch.object(
                cv,'gateway',return_value=('openai','test',lambda *args:plan)):
            md,pdf=cv.generate(PROFILE,job,dict(requirements=[]),{},Path(tmp),fresh=True,
                               editorial=dict(strategy=dict(focus=[focus])))
            report=json.loads((Path(tmp)/'CV_coverage.json').read_text())
        pages=PdfReader(BytesIO(pdf)).pages
        self.assertEqual(len(pages),1)
        self.assertIn('React and TypeScript',pages[0].extract_text())
        self.assertIn('Shop | Independent project',md)
        self.assertEqual(md.count('reseller pilot'),1)
        self.assertLess(md.index('interactive forms'),md.index('Flutter'))
        self.assertIn('Automated builds',md)
        self.assertFalse(report['missing_in_pdf'])
        self.assertEqual(report['core'],['react','typescript'])

    def test_distinct_stacks(self):
        self.assertNotIn('react',selection.terms('React Native'))
        self.assertNotIn('react native',selection.terms('React'))

    def test_no_optional_project(self):
        _,_,ev,work=cv.parse(PROFILE)
        guide=selection.brief(dict(title='Python engineer',description='Python\nNICE TO HAVE\nAngular'),
                              ev,work,[],[])
        self.assertIsNone(guide['project'])
        self.assertEqual(guide['lead'],'L7')
