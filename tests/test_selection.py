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

    def test_payment_api_does_not_inherit_framework(self):
        _,_,ev,work=cv.parse(PROFILE)
        ev['L13']['text']='Implemented HTTP integrations for external payment services.'
        ev['L14']['text']='Worked with Laravel on a separate project.'
        plan=dict(bullets=[dict(text='Integrated payments with Laravel.',sources=['L13'])])
        fixed=cv.repair_bullets(plan,ev,{'priority':{}})
        self.assertEqual(fixed['bullets'][0]['text'],ev['L13']['text'])
        self.assertEqual(fixed['bullets'][0]['sources'],['L13'])

    def test_mobile_lead_over_web(self):
        _,_,ev,work=cv.parse(PROFILE)
        job=dict(title='Software Engineer (Mobile)',description='React Native, TypeScript, mobile apps')
        focus=[dict(quote=job['description'],sources=['L11'],direct=True,weight='primary')]
        guide=selection.brief(job,ev,work,focus,['L11'])
        self.assertEqual(guide['lead'],'L10')
        self.assertIsNone(guide['project'])
        self.assertIn('Flutter',ev[guide['lead']]['text'])

    def test_role_filename_and_version(self):
        import hashlib
        from job_agent.web_dashboard import version_info,download_name
        with tempfile.TemporaryDirectory() as tmp:
            version=Path(tmp).resolve()/'Example Mobile'/'history'/'v1'
            (version/'internal').mkdir(parents=True)
            file=version/'current'/'Applicant_CV.pdf'
            self.assertIn('Mobile',download_name(file))
            docs={'a':file}
            self.assertTrue(version_info(docs,PROFILE)['stale'])
            (version/'internal/CV_coverage.json').write_text(json.dumps(dict(
                profile_hash=hashlib.sha256(PROFILE.strip().encode()).hexdigest())))
            self.assertFalse(version_info(docs,PROFILE)['stale'])
            self.assertTrue(version_info(docs,PROFILE+'updated')['stale'])

    def test_mobile_letter_retries_web_opening(self):
        from job_agent.generation import letter
        from unittest.mock import Mock
        ask=Mock(side_effect=[dict(body='I like frontend ownership at Example and your web product.'),
                              dict(body='I am applying for the mobile role at Example. I built a Flutter app.')])
        with tempfile.TemporaryDirectory() as tmp, patch.object(letter,'ROOT',Path(tmp)), patch.object(
                letter,'gateway',return_value=('openai','test',ask)):
            job=dict(title='Software Engineer (Mobile)',company='Example',description='Mobile team')
            name=letter.write_letter([],job,'## Experience\nFlutter',PROFILE,Path(tmp),fresh=True,
                                     editorial=dict(evidence=cv.parse(PROFILE)[2]))
            self.assertIn('mobile role',(Path(tmp)/(name+'.txt')).read_text())
            self.assertEqual(ask.call_count,2)

    def test_sparse_mobile_composition(self):
        profile=PROFILE.replace('- Automated documentation with Python.', '''- Developed automation solutions used by other engineers in a medical technology company.
- Automated software documentation generation with Python and GitHub Actions.
- Integrated release pipelines with Nexus using Python and Docker.
- Used Playwright for browser automation and document processing.''')
        ev=cv.parse(profile)[2]
        def item(fragment,text=None):
            k=next(k for k,v in ev.items() if fragment in v['text'])
            return dict(text=text or ev[k]['text'],sources=[k])
        plan=dict(profile=item('Flutter','Built a mobile application with Flutter.'),
                  bullets=[item('automation solutions'),item('Flutter')],
                  skills=[item(t,t) for t in ('Flutter','Python','Docker','Playwright','GitHub Actions')])
        job=dict(title='Mobile engineer',company='Example',description='Flutter and automated testing')
        with tempfile.TemporaryDirectory() as tmp, patch.object(cv,'ROOT',Path(tmp)), patch.object(
                cv,'gateway',return_value=('openai','test',lambda *args:plan)):
            md,pdf=cv.generate(profile,job,dict(requirements=[]),{},Path(tmp),fresh=True,editorial={})
            report=json.loads((Path(tmp)/'CV_coverage.json').read_text())
        self.assertNotIn('automation solutions used by',md)
        self.assertGreaterEqual(report['bullets_by_entry']['L5'],2)
        self.assertIn('## Profile\n\nBuilt a mobile application with Flutter.\n',md)
        self.assertEqual(report['profile_status'],'validated')
        self.assertGreater(report['utilization'],0)
        self.assertLessEqual(report['utilization'],1)
        self.assertEqual(report['pages'],1)
        self.assertIn('Mobile: Flutter',md)
        self.assertIn('Cloud & DevOps:',md)
