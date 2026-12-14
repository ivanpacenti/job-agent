import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

import httpx
import numpy as np
from job_agent.ingestion import boards
from job_agent.services import recovery,refresh
from job_agent.providers.metrics import batch_client

URL='https://careers.nordea.com/job/Cockpit/123/'
AD='Python development and API testing. '*40


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
          CREATE TABLE jobs(id TEXT PRIMARY KEY,company,title,description,source_url,source_meta,
              checked_at,retry_at,fetch_error,fetch_status,email_location);
          INSERT INTO jobs(id,company,title,fetch_status,email_location)
          VALUES('7','Nordea','Engineer','pending','København, Denmark');
        """)
        self.job=dict(self.db.execute('SELECT * FROM jobs').fetchone())
        self.item=dict(id='7',company='Nordea',title='Engineer',url=URL,status='review',
                       cities=['Copenhagen'],description=AD)

    def test_strict_checks(self):
        self.assertTrue(recovery.trusted(self.job,self.item))
        for change in (dict(url=URL.replace('nordea.com','nordea.com.example.org')),
                       dict(id='8'),dict(title='Other'),dict(validThrough='2001-01-01'),
                       dict(cities=['Oslo']),dict(cities=[]),dict(cities=['Oslo','Copenhagen'])):
            self.assertFalse(recovery.trusted(self.job,dict(self.item,**change)))
        result=recovery.recover(self.db,self.root,{'7':(time.time(),self.item)},set())
        self.assertEqual(result['ufficiali'],1)

    def test_backup(self):
        folder=self.root/'backups-shortlist-test/data'
        folder.mkdir(parents=True)
        old=sqlite3.connect(folder/'jobs.db')
        self.db.backup(old)
        old.execute("""UPDATE jobs SET description=?,source_url=?,checked_at=?,
                        source_meta='{"method":"manual"}',fetch_status='retrieved'""",(AD,URL,int(time.time())))
        old.commit()
        old.close()
        self.assertEqual(recovery.recover(self.db,self.root,{},set())['da backup'],1)
        self.assertEqual(recovery.recover(self.db,self.root,{},set())['da backup'],0)

    def test_link(self):
        row=('10','Engineer','Nordea',AD,URL,json.dumps(dict(location='Copenhagen')))
        n=recovery.import_direct(self.db,[row],{'7':(1,self.item)},set())
        self.assertEqual(n,1)
        recovery.import_direct(self.db,[row],{},set())
        self.assertEqual(self.db.execute('SELECT count(*) FROM jobs').fetchone()[0],1)

    def test_semantics(self):
        job=dict(self.job,description=' '.join('token'+str(i) for i in range(100))+' alpha')
        second=dict(job,id='9',description=job['description'].replace('alpha','beta'))
        with patch('job_agent.nlp.runtime.paths',return_value=('model','','')),patch('job_agent.nlp.runtime.attempt',return_value=np.ones((2,1))):
            self.assertEqual(recovery.duplicates([job,second]),{'9':'7'})
            self.assertFalse(recovery.duplicates([job,dict(second,email_location='Oslo')]))

    def test_boards(self):
        def answer(request):
            url=str(request.url)
            if 'greenhouse' in url:
                data={'jobs':[dict(title='Engineer',location=dict(name='Copenhagen'),content=AD,absolute_url=URL)]}
            elif 'lever' in url:
                data=[dict(text='Developer',categories=dict(location='Lyngby'),descriptionPlain=AD,hostedUrl=URL)]
            elif '?' in url:
                data={'content':[dict(id='123',name='IT Consultant',location=dict(city='Copenhagen'))]}
            else:
                data=dict(name='IT Consultant',location=dict(city='Copenhagen'),postingUrl=URL,
                          jobAd=dict(sections=dict(jobDescription=dict(text=AD))))
            return httpx.Response(200,json=data)
        with httpx.Client(transport=httpx.MockTransport(answer)) as client:
            errors=[]
            self.assertEqual(len(boards.collect(client,errors)),6)
            self.assertFalse(errors)
        self.assertFalse(boards.suitable('Hardware Engineer','Copenhagen'))
        self.assertFalse(boards.suitable('Software Developer','Oslo'))

    def test_top(self):
        for i in range(10,18):
            self.db.execute("INSERT INTO jobs(id,company,title,description,fetch_status) VALUES(?,?,?,?,?)",
                            (str(i),'Example','Platform Engineer '+str(i),AD,'retrieved'))
        val=dict(priority='media',eligibility='compatibile',deadline_iso='',logistics='da confermare',requirements=[])
        (self.root/'profile').mkdir()
        (self.root/'profile/profile.json').write_text('{"phone":"123","email":"a@example.net"}')
        with patch.object(refresh,'ROOT',self.root),patch.object(refresh,'cached',return_value=val),patch('job_agent.services.applications.prepare') as prepare:
            counts={}
            refresh.generate_top(self.db,object(),{'10'},'cv','',lambda *args:None,counts,[])
            self.assertEqual(counts['bozze'],5)
            self.assertNotIn('10',[call.args[1] for call in prepare.call_args_list])
            self.assertIsNone(batch_client.get())
