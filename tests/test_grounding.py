from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, Mock

import numpy as np

from job_agent.nlp import grounding as g
from job_agent.generation import cv
from job_agent.verification.letter import verify


class Grounding(unittest.TestCase):
    def test_scale_and_domain(self):
        for phrase in ('real-time validation','startup environments','large-scale APIs',
                       'high throughput','distributed services','infrastructure as code','Terraform'):
            self.assertTrue(g.indirect(phrase,'Deployed REST APIs with Docker and GitHub Actions'))
        self.assertFalse(g.indirect('IaC','Managed Terraform configurations'))

    def test_contexts(self):
        self.assertEqual(g.origin('PERSONAL PROJECTS','Built a tool'),'personal')
        self.assertEqual(g.origin('SELECTED ACADEMIC PROJECTS','Trained a model'),'academic')
        self.assertEqual(g.origin('PROFILE','I want to learn Go'),'aspiration')
        self.assertEqual(g.origin('PROFILE','Theoretical knowledge of networks'),'theory')

    def test_cited_claims(self):
        evidence={'L1':dict(kind='work',entry='A',bullet=True,context='work',
                            text='Built Python APIs with GitHub Actions.')}
        def claim(text):
            return dict(text=text,sources=['L1'])
        for phrase in ('React-adjacent','Git','real-time APIs','startup environments'):
            with self.assertRaises(ValueError):
                cv.check(dict(profile=claim(phrase), skills=[claim('Python')],
                              bullets=[claim('Built Python APIs.')]),evidence,[])

    def test_motivation(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'letter.txt'
            p.write_text('I’m applying for the Platform Engineer role. I built a Python service.')
            result=verify(p,'I built a Python service.')
            self.assertEqual([x['text'] for x in result['claims']],['I built a Python service.'])

    def test_ranking(self):
        rows={k:dict(bullet=True,kind='work',text=t) for k,t in
              [('a','Built Flutter apps'),('b','Integrated ERP systems')]}
        with patch.object(g,'config',return_value=('','','')):
            self.assertEqual(g.rank('ERP systems', rows)[0],'b')

    def test_optional_models(self):
        net=Mock()
        net.model.config.id2label={0:'neutral',1:'contradiction',2:'entailment'}
        net.predict.return_value=np.array([[.1,.8,.1]])
        with patch.object(g,'config',return_value=('','','local')), patch.object(g,'local',return_value=net):
            self.assertEqual(g.inference('a','b')['label'],'contradiction')
            net.model.config.id2label={0:'LABEL_0'}
            with self.assertRaises(ValueError):
                g.inference('a','b')

    def test_older_work(self):
        source="""Example Person
Developer
Professional base: Copenhagen
PROFESSIONAL EXPERIENCE
First | Developer
- Built Python tools.
Second | Developer
- Built Python APIs.
Third | Logistics
- Integrated ERP systems.
EDUCATION
Example University | BSc"""
        _,_,ev,_=cv.parse(source)
        bullets=[dict(text=v['text'],sources=[k]) for k,v in ev.items() if v['bullet']]
        plan=dict(profile=bullets[0],skills=[dict(text='Python',sources=bullets[0]['sources'])],bullets=bullets)
        with TemporaryDirectory() as d,patch.object(cv,'ROOT',Path(d)),patch.object(cv,'ask',return_value=plan):
            md,_=cv.generate(source,dict(title='Finance',company='Example',description='ERP'),
                             dict(requirements=[]),{},Path(d))
            self.assertIn('Integrated ERP systems.',md.split('Earlier Experience')[1])
