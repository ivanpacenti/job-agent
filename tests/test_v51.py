from pathlib import Path
from unittest import TestCase,main
from datetime import datetime
import tempfile
from job_agent.generation.dossier import publication,folder_for,dossier
from job_agent.verification import cv as verify_cv, letter as verify_letter
PROFILE="""Example
PROFESSIONAL EXPERIENCE
MedTrace Pharma | Developer
- Built Python validation tools using Playwright.
Ranocchi Software | Developer
- Created REST APIs using Laravel and PHP and cut deployment time by 70%.
EDUCATION
DTU | MSc
Expected completion: December 2027"""
JOB=dict(company='Example A/S',title='QA / Software',description='Example A/S provides technology products for clients across Europe. You will build automated checks for web applications using Python.',id='123',checked_at=12345,mail_date='2021-01-01')
class Checks(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=Path(tmp.name)
    def audit(self,fun,text):
        p=self.d/'input.txt'
        p.write_text(text)
        result=fun(p,PROFILE)
        return str(result['issues'])+str([x['issues'] for x in result['claims']])
    def test_company(self):
        self.assertIn('python',self.audit(verify_letter.verify,'At Ranocchi Software, I built a Python service.'))
        self.assertNotIn('senza riscontro',self.audit(verify_letter.verify,'At MedTrace I built Python tools, and at Ranocchi I used PHP.'))
    def test_cv(self):
        self.assertIn('python',self.audit(verify_cv.verify,'## Experience\n### Ranocchi Software | Developer\n- Built Python tools.'))
    def test_numbers(self):
        self.assertIn('90%',self.audit(verify_letter.verify,'At Ranocchi I cut deployment time by 90%.'))
        self.assertNotIn('90%',self.audit(verify_letter.verify,'At Ranocchi I cut deployment time by 70%.'))
    def test_dates(self):
        self.assertEqual(publication(JOB)[0],'Non disponibile')
        self.assertEqual(publication(dict(JOB,source_meta='{"datePosted":"2026-12-01T10:00:00Z"}'))[0],'2026-12-01')
    def test_folder(self):
        now=datetime.now()
        a,b=[folder_for(self.d,JOB,now) for _ in range(2)]
        self.assertNotEqual(a,b)
        self.assertEqual(a.parent.parent,self.d)
        dossier(a,JOB,{},now)
        self.assertEqual((a/'Job_Description.txt').read_text(),JOB['description'])
        self.assertIn('technology products',(a/'Offerta.md').read_text())
    def test_unseen(self):
        self.assertIn('kubernetes',self.audit(verify_letter.verify,'I deployed Kubernetes on AWS.'))
if __name__=='__main__':
    main()
