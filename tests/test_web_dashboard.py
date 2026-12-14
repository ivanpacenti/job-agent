import json
from http.client import HTTPConnection
from pathlib import Path
import sqlite3
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from job_agent import web_dashboard as web
from job_agent.persistence.archive import publish
from job_agent.matching.analyzer import review_key


class Dashboard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name).resolve()
        (root/'data').mkdir()
        db = sqlite3.connect(root/'data/jobs.db')
        db.row_factory = sqlite3.Row
        db.executescript("""
        CREATE TABLE jobs(id TEXT,company TEXT,title TEXT,description TEXT,fetch_status TEXT,url TEXT,source_url TEXT);
        CREATE TABLE reviews(job_id TEXT,input_hash TEXT,result_json TEXT);
        INSERT INTO jobs VALUES('1','Example','Platform Engineer','Docker <script>alert(1)</script>','retrieved','https://example.org',NULL);
        INSERT INTO jobs VALUES('2','Nord','Student Assistant',NULL,'pending',NULL,NULL);
        INSERT INTO jobs VALUES('3','Archive','Backend','Python','closed',NULL,NULL);
        """)
        job = db.execute('SELECT * FROM jobs WHERE id="1"').fetchone()
        key = review_key(job,'altro','sample','')
        review = dict(priority='alta',deadline_iso='2099-01-01',technical_count='3/4',
                      eligibility='compatibile',logistics='da verificare',summary='Esperienza con Docker',
                      flags=['Controllare la sede'])
        db.execute('INSERT INTO reviews VALUES(?,?,?)',('1',key,json.dumps(review)))
        db.commit()
        db.close()
        stage = root/'stage'
        stage.mkdir()
        (stage/'Sample.pdf').write_bytes(b'private')
        for version in ('first','second'):
            (stage/'CV.pdf').write_bytes(version.encode())
            publish(root/'applications',stage,job,'Candidate',review,stamp=version)
        for name,value in [('ROOT',root),('profile',lambda:('sample',''))]:
            p = patch.object(web,name,value)
            p.start()
            self.addCleanup(p.stop)

    def test_listing(self):
        rows = web.listing(self.root,web.bundles(self.root/'applications'))
        self.assertEqual([r['priority'] for r in rows],['alta','in attesa','chiusa'])
        self.assertEqual(rows[0]['review']['technical_count'],'3/4')
        with patch.object(web,'profile',return_value=('changed','')):
            self.assertEqual(web.listing(self.root,{})[0]['priority'],'da valutare')

    def test_no_external_file(self):
        dest = next((self.root/'applications').iterdir())
        (dest/'current/Hidden_CV.pdf').symlink_to(self.root/'data/jobs.db')
        self.assertEqual(len(web.bundles(self.root/'applications')['1'][0]),1)

    def test_server(self):
        with web.ThreadingHTTPServer(('127.0.0.1',0),web.Handler) as server:
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                def get(path, **headers):
                    client = HTTPConnection(*server.server_address,timeout=4)
                    client.request('GET',path,headers=headers)
                    response = client.getresponse()
                    result = response.status,response.read()
                    client.close()
                    return result
                self.assertEqual(get('/')[0],200)
                rows = json.loads(get('/jobs')[1])
                token, = rows[0]['docs']
                self.assertEqual(get('/pdf/'+token),(200,b'second'))
                self.assertEqual(get('/pdf/../../data/jobs.db')[0],404)
                self.assertEqual(get('/jobs',Host='example.org')[0],403)
                self.assertEqual(get('/jobs',**{'Sec-Fetch-Site':'cross-site'})[0],403)
            finally:
                server.shutdown()
