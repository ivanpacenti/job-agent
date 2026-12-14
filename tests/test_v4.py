import os,sqlite3,tempfile,json,unittest
from pathlib import Path
from unittest.mock import patch
from job_agent.persistence import database as store
from job_agent.matching import analyzer as match
from job_agent.services import pipeline,applications as apply,dashboard
from job_agent.generation import letter
from job_agent.matching.rules import evaluate,category,parse_date
from job_agent.ingestion.legacy import BATCH

CV="""Example Person
Software Developer
Professional base: Copenhagen

PROFESSIONAL EXPERIENCE
Company | Software Developer
2025 - Present
- Developed Python services and automated test workflows.

EDUCATION
University | MSc Computer Science
Expected completion: December 2027

LANGUAGE CERTIFICATION
IELTS C1"""
def grade(ad,cat='graduate program',**facts):
    v={'facts':facts,'technical_priority':'alta','requirements':[dict(weight='obbligatorio',type='tecnico',job_quote='Python',esito='soddisfatto')]}
    evaluate(v,ad,CV,cat,False)
    return v

class Test(unittest.TestCase):
    def test_summer(self):
        v=grade('Du afslutter din kandidatuddannelse til sommer',deadline='Ansøgningsfrist 08-01-2027')
        self.assertEqual(v['eligibility'],'incompatibile')
    def test_demant(self):
        self.assertEqual(grade('300 words',start='1st of September 2027')['priority'],'da verificare')
    def test_docs(self):
        v=grade('attach CV and transcript',cat='student job')
        self.assertEqual(len(v['checklist']),2)
        self.assertEqual(v['priority'],'alta')
    def test_categories(self):
        self.assertEqual(category('AI Analyst','student assistants'),'student job')
        self.assertEqual(category('Bliv graduate i data',''),'graduate program')
    def test_date(self):
        self.assertEqual(str(parse_date('January 8th 2027')),'2027-01-08')
        self.assertEqual(str(parse_date('31.01.2027')),'2027-01-31')
    def test_flow(self):
        with tempfile.TemporaryDirectory() as d,patch.object(store,'ROOT',Path(d)),patch.dict(os.environ,JOB_AGENT_DB=d+'/jobs.db'):
            Path(d,'data').mkdir()
            src=sqlite3.connect(d+'/data/jobs.db')
            src.execute("CREATE TABLE jobs(id TEXT PRIMARY KEY,url TEXT,title TEXT,company TEXT)")
            sample=[('Deloitte','jobs.smartrecruiters.com/deloittenordic/'),('Demant','careers.demant.com/demant/job/test/'),
                    ('Nordea','careers.nordea.com/job/test/'),('Nykredit','nykredit-career.talent-soft.com/job/print-job-form-x_'),('Trackman','careers.trackman.com/o/')]
            rows=[]
            for (ident,(ref,anchor)),(company,site) in zip(BATCH.items(),sample):
                src.execute("INSERT INTO jobs VALUES (?,?,?,?)",(ident,'test','Developer',company))
                rows.append(dict(id=ident,company=company,title='Developer',status='review',url='https://'+site+ref,description=anchor+' Python development '*110))
            src.commit()
            src.close()
            db=store.connect()
            path=Path(d)/'data.jsonl'
            path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
            self.assertEqual(len(pipeline.replay(db,path)),5)
            self.assertEqual(len(pipeline.replay(db,path)),0)
            j=db.execute('SELECT * FROM jobs LIMIT 1').fetchone()
            def ask(client,prompt,schema,data):
                if 'annuncio' in data:
                    return dict(requirements=[dict(type='tecnico',weight='obbligatorio',quote='Python',label='Python')],facts=dict.fromkeys(match.FIELDS,''))
                return dict(priority='alta',summary='ok',questions=[],highlights_ids=['C8'],scores=[dict(criterion_id='r1',proof_id='C8',esito='soddisfatto',origin='lavoro',assessment='ok')])
            with patch.object(match,'ask',ask),patch.object(match,'extract',ask):
                match.review(db,None,j,'altro',CV,'')
            db.close()
            db=store.connect()
            self.assertTrue(dashboard.cached(db,j,CV,''))
            self.assertFalse(dashboard.cached(db,j,CV+' changed',''))
            from job_agent.generation import cv as cv5
            _,_,ev,work=cv5.parse(CV)
            ref=next(k for k,x in ev.items() if x['entry']==work[0] and x['bullet'])
            claim={'text':'Python','sources':[ref]}
            plan={'profile':claim,'skills':[claim],'bullets':[claim]}
            with patch.object(letter,'ROOT',Path(d)),patch.object(cv5,'ROOT',Path(d)),patch.object(cv5,'ask',return_value=plan),patch.object(letter,'ask',return_value={'body':'I am applying to '+j['company']+'.'}):
                folder=apply.prepare(db,j['id'],CV,'',{},Path(d),True)
            for name in ('CV.pdf','Cover_letter.pdf'):
                self.assertTrue(next((folder/'current').glob('*'+name)).read_bytes().startswith(b'%PDF'))
            db.close()
            src=sqlite3.connect(d+'/data/jobs.db')
            self.assertEqual(src.execute("select count(*) from jobs").fetchone()[0],5)
            src.close()

if __name__=='__main__':
    unittest.main()
