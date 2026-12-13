import tempfile,unittest
from unittest.mock import patch
from pathlib import Path
from job_agent.generation import cv as cv5
CV="""Example Person
Developer
Professional base: Copenhagen
PROFESSIONAL EXPERIENCE
Company | Developer
2025 to present | Part-time
- Built Python services.
EDUCATION
University | MSc
Enrolled since 2025 | Expected completion: December 2027
PERSONAL PROJECTS
Assistant | Python
- Evaluated 13
listings.
LANGUAGE CERTIFICATION
English C1"""
def claim(text,k):
    return {'text':text,'sources':[k]}
plan=dict(profile=claim('Python developer.','L7'),skills=[claim('Python','L7')],
          bullets=[claim('Built Python services.','L7'),claim('Evaluated 13 listings.','L13')])
class Tests(unittest.TestCase):
    def test_cv(self):
        with tempfile.TemporaryDirectory() as d,patch.object(cv5,'ROOT',Path(d)),patch.object(cv5,'ask',return_value=plan) as api:
            for i in range(2):
                md,pdf=cv5.generate(CV,dict(title='Developer',company='Test',description='Python'),dict(requirements=[]),{},Path(d)/str(i))
                self.assertIn('Expected December 2027',md)
                self.assertIn('Evaluated 13 listings.',md)
                self.assertEqual(md.split('## Languages')[-1].strip(),'English C1')
                self.assertTrue(pdf.startswith(b'%PDF'))
            self.assertEqual(api.call_count,1)
    def test_validation(self):
        _,_,ev,work=cv5.parse(CV)
        for bad in [claim('Made 99 reports','L7'),claim('Test','L999'),dict(text='Test',sources=['L7','L13'])]:
            with self.assertRaises(ValueError):
                cv5.check(dict(plan,bullets=[bad]),ev,work)
    def test_long(self):
        with self.assertRaises(OverflowError):
            cv5.pdf_bytes('# Name\n'+('very long content '*900))
if __name__=='__main__':
    unittest.main()
