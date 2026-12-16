import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from job_agent import editorial
from job_agent.generation import direct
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
        self.scores=[]
        self.edits=[]
        self.changes=[]
        self.bad_profile=False
        self.bad_repair=False
        self.asked=[]
        def ask(client,prompt,schema,data):
            self.asked.append((prompt,data))
            if prompt==editorial.STRATEGY:
                result=dict(percent='64',deadline='',band='Stretch opportunity',reason='Python',direct=[
                    dict(task='API',passage='V1',weight='primary',reason='Python',sources=['L7','L8'])],transferable=[],
                    distance='adjacent',screening='OK',gaps=[],questions=[],cv_angle='Backend',letter_angle='Testing')
            elif prompt==direct.PROMPT:
                claim=dict(text='Developed Python services.',sources=['L7'])
                result=dict(cv=dict(profile=claim,skills=[dict(text='Python',sources=['L7'])],bullets=[claim]),
                            letter='I am applying to Example. I automated testing using Playwright.')
                if getattr(self, 'heading_only', False):
                    result['cv']['bullets'] = [dict(text='Company – Software Developer | 2025 – Present', sources=['L5'])]
                if self.bad_profile and 'correction' not in data:
                    result['cv']['profile']=dict(text='Built production services.',sources=['L7'])
            elif prompt==editorial.revision_prompt:
                result=dict(ratings={k:dict(score='90',reason='ok') for k in ('writing','concision')},
                            verdict='pass',target='both',edits=self.edits.pop(0) if self.edits else [],notes=[])
            elif prompt==editorial.targeted.PROMPT:
                result=dict(changes=self.changes)
            elif prompt==editorial.cv.PROFILE_REPAIR:
                result=dict(text='Built production services.' if self.bad_repair else 'Developed Python services.',sources=['L7'])
            elif prompt.startswith(editorial.EDITOR):
                value=self.scores.pop(0) if self.scores else 90
                ratings={k:dict(score=str(value),reason='Test') for k in editorial.quality.CRITERIA}
                result=dict(ratings=ratings,edits=[],verdict=self.reviews.pop(0),target='letter',notes=['Check scope '*30+'final phrase'])
                if 'findings' in schema['properties']:
                    result['findings']=getattr(self,'findings',[])
            elif 'body' in schema['properties']:
                result=dict(body='I am applying to Example. I automated testing using Playwright.')
            else:
                claim=dict(text='Developed Python services.',sources=['L7'])
                result=dict(profile=claim,skills=[dict(text='Python',sources=['L7'])],bullets=[claim])
                if self.bad_profile:
                    result['profile']=dict(text='Built production services.',sources=['L7'])
            validate(result,schema)
            return result
        for mod in (editorial,editorial.cv,editorial.letter):
            p=patch.object(mod,'gateway',return_value=('openai','test',ask))
            p.start()
            self.addCleanup(p.stop)

    def plan(self):
        return editorial.plan(None,JOB,PROFILE,'',editorial.preferences())

    def test_independent_revisions(self):
        self.reviews=['pass']*3
        self.scores=[81,85,96]
        editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')
        q=json.loads((self.root/'Quality.json').read_text())
        self.assertEqual(q['chosen'],3)
        self.assertEqual(q['stop'],'Obiettivo raggiunto')
        for prompt,data in self.asked:
            if prompt in (editorial.EDITOR, editorial.revision_prompt):
                self.assertFalse({'previous','corrections','score'} & data.keys())
        self.assertTrue(any('corrections' in data.get('editorial',{}) for _,data in self.asked))

    def test_profile_revision_routed_even_on_pass(self):
        self.reviews=['pass']*3
        self.edits=[[dict(section='profile',quote='Developed Python services.',action='Specify the task')]]
        editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')
        q=json.loads((self.root/'Quality.json').read_text())
        self.assertEqual(q['edits'][1][0]['status'],'invariata')
        self.assertEqual(len(q['attempts']),3)
        self.assertIn('manuale',q['label'])
        self.assertTrue(any(data.get('editorial',{}).get('edits') and 'ad' not in data
                            for _,data in self.asked))
        for prompt,data in self.asked:
            self.assertEqual(data.get('as_of') or data['editorial']['as_of'],editorial.date.today().isoformat())

    def test_tracking_separates_sections(self):
        draft=dict(cv='## Profile\nA short profile\n## Experience\nA short profile',letter='Thank you')
        edits=[dict(section='profile',quote=q,action='Rewrite') for q in ('A short profile','absent')]
        first=editorial.revision.track([],draft,edits,1)
        self.assertEqual(len(first),1)
        draft['cv']=draft['cv'].replace('A short profile','A new summary',1)
        second=editorial.revision.track(first,draft,[],2)
        self.assertEqual(second[0]['status'],'testo modificato')
        self.assertEqual(first[0]['status'],'richiesta')
        self.assertEqual(first[0]['id'],second[0]['id'])

    def test_date_boundaries(self):
        today=editorial.date(2026,12,15)
        def issues(dates):
            cv='## Experience\n### A | Developer | '+dates+'\n## Education\nExpected December 2027'
            return list(editorial.revision.date_issues(cv,today))
        self.assertFalse(issues('October 2025 - Present'))
        self.assertFalse(issues('Sep 2026 to Dec 2026'))
        self.assertTrue(issues('January 2027 - Present'))
        self.assertTrue(issues('October 2025 - September 2025'))

    def test_targeted_experience_only(self):
        self.reviews=['pass']*2
        self.edits=[[dict(section='experience',quote='Developed Python services.',action='Mention testing')]]
        self.changes=[dict(id='R1-1',replacement='Developed Python services and automated testing.',sources=['L7','L8'])]
        md,name=editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')
        self.assertIn('## Profile\n\nDeveloped Python services.',md)
        self.assertIn('- Developed Python services and automated testing.',md)
        report=json.loads((self.root/'Quality.json').read_text())
        self.assertEqual(report['methods'][1]['applied'],['R1-1'])
        self.assertEqual(report['chosen'],2)
        self.assertEqual(sum('ad' in data for _,data in self.asked),1)
        audit=json.loads((self.root/'Evidence.json').read_text())
        self.assertTrue(any(set(a['evidence'])=={'L7','L8'} for a in audit))

    def test_targeted_letter_only(self):
        self.reviews=['pass']*2
        self.edits=[[dict(section='letter',quote='I am applying to Example.',action='Specify the role')]]
        self.changes=[dict(id='R1-1',replacement='I am applying to Example as a developer.',sources=[])]
        md,name=editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')
        body=(self.root/(name+'.txt')).read_text()
        self.assertIn('as a developer. I automated testing using Playwright.',body)
        self.assertEqual(body.count('Kind regards,'),1)
        self.assertEqual(body.count('Dear Hiring Team,'),1)
        self.assertEqual(sum('ad' in data for _,data in self.asked),1)

    def test_wrong_employer_and_isa(self):
        quote='Built the ISA tax application using React.'
        edit=dict(id='R1',section='experience',quote=quote,action='Show the user feature')
        ev={k:dict(entry=owner,context='work',kind='work',bullet=True,text=t)
            for k,owner,t in [('L1','A',quote),('L2','A','Users could save and resume tax forms.'),
                              ('L3','B','Automated documentation.')]}
        (self.root/'Evidence.json').write_text(json.dumps([dict(kind='bullets',text=quote,
                                                               evidence={'L1':quote})]))
        md='# Name\n## Experience\n### Company\n- '+quote+'\n- Unrelated bullet.\n'
        full=dict(title='Frontend',company='Example',as_of='2026-12-15',vacancy='React',evidence=ev)
        replacement='Built ISA in React so users could save and resume tax forms.'
        def ask(client,prompt,schema,data):
            self.assertNotIn('L3',data['evidence'])
            return dict(changes=[dict(id='R1',replacement=replacement,sources=sources)])
        sources=['L1','L3']
        with self.assertRaises(ValueError):
            editorial.targeted.apply(None,ask,self.root,md,'',full,[edit])
        sources=['L1','L2']
        with patch.object(editorial.targeted,'render'):
            revised,_,ids=editorial.targeted.apply(None,ask,self.root,md,'',full,[edit])
        self.assertEqual(revised,md.replace(quote,replacement))
        self.assertEqual(ids,['R1'])

    def test_ambiguous_quote(self):
        self.assertIsNone(editorial.targeted.locate('Repeated. Repeated.', 'letter', 'Repeated.'))

    def test_profile_only_repair(self):
        self.bad_profile=True
        md,_=editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')
        self.assertIn('## Profile',md)
        self.assertNotIn('production',md)
        self.assertEqual(sum(p==editorial.cv.PROFILE_REPAIR for p,d in self.asked),1)
        self.assertEqual(sum('required_employers' in d for p,d in self.asked),1)

    def test_missing_profile_manual_only(self):
        self.bad_profile=self.bad_repair=True
        self.reviews=['pass']*3
        md,_=editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')
        self.assertNotIn('## Profile',md)
        self.assertNotIn('production',md)
        report=json.loads((self.root/'Quality.json').read_text())
        self.assertTrue(report['profile_omitted'])
        self.assertIn('manuale',report['label'])
        self.reviews=['unsupported']*3
        with self.assertRaises(editorial.ReviewFailure):
            editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')

    def test_style_only_fallback(self):
        self.reviews=['revise']*3
        self.scores=[82]*3
        editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')
        q=json.loads((self.root/'Quality.json').read_text())
        self.assertFalse(q['blocked'])
        self.assertIn('manuale',q['label'])
        self.assertGreater(len(q['attempts']),1)

    def test_local_fact_veto(self):
        d=dict(ratings={k:dict(score=95,reason='test') for k in editorial.quality.WEIGHTS},
               verdict='revise',target='letter',notes=[])
        q=editorial.quality.evaluate(d,{},[('letter','credibility','chronology')])
        self.assertTrue(q['blocked'])
        self.assertEqual(q['reasons'],['chronology'])

    def test_repeated_profile_sentence(self):
        phrase='Also built CI/CD pipelines and automated tests.'
        p=dict(profile=dict(text='Built web interfaces. '+phrase+' '+phrase,sources=['L7']))
        result=editorial.cv.deduplicate_profile(p)['profile']
        self.assertEqual(result['text'],'Built web interfaces. '+phrase)
        self.assertEqual(result['sources'],['L7'])

    def test_keep_best(self):
        self.reviews=['pass','pass']
        self.scores=[85,80]
        editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')
        q=json.loads((self.root/'Quality.json').read_text())
        self.assertEqual(q['chosen'],1)
        self.assertEqual(q['score'],max(q['attempts']))
        self.assertIn('manuale',q['label'])

    def test_repeated_company_and_current_role(self):
        md='## Experience\n### Alpha Pharma A/S | Engineer | 2025 - Present\n'
        md+='- Built pipelines at Alpha.\n- Added logging at Alpha.\n'
        issues=editorial.revision.inspect(md,'Earlier at Alpha Pharma A/S, I worked on CI.')
        self.assertEqual([x[1] for x in issues],['concision','credibility'])
        self.assertFalse(editorial.revision.inspect(md.replace(' at Alpha',''),'I work at Alpha.'))
        self.assertFalse(editorial.revision.inspect(md.replace(' at Alpha','').replace('Present','2026'),'Earlier at Alpha, I worked on CI.'))
        d=dict(ratings={k:dict(score='99',reason='ok') for k in editorial.quality.CRITERIA},
               notes=[],target='cv',verdict='pass')
        editorial.revision.combine(d,dict(ratings={},notes=[],target='cv',verdict='pass'),issues)
        self.assertEqual(d['target'],'both')
        self.assertNotEqual(d['verdict'],'pass')

    def test_repeated_closing(self):
        text = "My experience fits where reproducible releases and reliability matter. "
        repeated = "I would value the chance to work on reproducible releases, reliability and the infrastructure behind Pandektes."
        self.assertTrue(editorial.revision.inspect('',text+repeated))
        self.assertFalse(editorial.revision.inspect('',text+'I would welcome a conversation about the team.'))

    def test_trailing_employer(self):
        titles={'A':dict(kind='work',title='MedTrace Pharma A/S | Developer')}
        evidence={'L1':dict(entry='A')}
        texts=['Extended existing pipelines at MedTrace.', 'Built documentation automation at MedTrace Pharma A/S.',
               'Worked at MedTrace on automation.', 'Built services at Another Company.']
        plan=dict(bullets=[dict(text=t,sources=['L1']) for t in texts])
        clean=editorial.revision.clean_employers(plan,evidence,titles)
        self.assertEqual([x['text'] for x in clean['bullets']],
                         ['Extended existing pipelines.', 'Built documentation automation.',*texts[2:]])
        self.assertEqual(plan['bullets'][0]['text'],texts[0])

    def test_repetition_is_advisory_only(self):
        for verdict in ('pass','unsupported','revise'):
            d=dict(verdict=verdict,target='letter',ratings={k:dict(score='95',reason='ok')
                   for k in editorial.quality.CRITERIA},notes=[])
            soft=editorial.revision.combine(d,dict(verdict='pass',ratings={},notes=[],target='cv'),
                                            [('cv','concision','Duplicate employer')])
            self.assertTrue(soft)
            self.assertEqual(d['verdict'],verdict)
            self.assertEqual(d['target'],'cv' if verdict=='pass' else 'both')

    def test_order_bias(self):
        for answers,expected in [(('A','A'),None),(('B','A'),1),(('A','B'),0)]:
            it=iter(answers)
            def ask(*args):
                return dict(winner=next(it))
            votes=[]
            self.assertEqual(editorial.revision.prefer(ask,None,{},'old','new',votes),expected)
            self.assertEqual(len(votes),2)

    def test_budget(self):
        from job_agent.providers.metrics import Meter, draft_calls, DraftBudgetExceeded
        from unittest.mock import Mock
        client=Mock()
        client.post.return_value.json.return_value=dict(usage=dict(prompt_tokens=100,completion_tokens=50))
        token=draft_calls.set(dict(count=0,limit=.0001,spent=0.,unknown=False))
        try:
            meter=Meter(client,'editorial','openai','gpt-5.4-mini')
            meter.post()
            with self.assertRaises(DraftBudgetExceeded):
                meter.post()
            client.post.assert_called_once()
        finally:
            draft_calls.reset(token)

    def test_original_passage(self):
        ad = 'Udvikl API’er til sundhedsvæsenet. ' * 35
        result = editorial.plan(None,dict(JOB,description=ad),PROFILE,'','')
        self.assertIn(result['direct'][0]['quote'],ad)
        self.assertGreater(len(self.asked[0][1]['vacancy']),1)
        self.assertIn('select the most relevant vacancy passage ID',editorial.STRATEGY)

    def test_previous_cache(self):
        path = editorial.location(JOB,PROFILE,'',editorial.preferences(),editorial.PREVIOUS_STRATEGY)
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(dict(match=75)))
        self.assertEqual(self.plan()['match'],75)
        self.assertFalse(self.asked)

    def test_flat_ad(self):
        ad = 'Python. ' * 10000
        parts = editorial.passages(ad)
        self.assertEqual(' '.join(parts.values()),ad.strip())
        self.assertLess(len(parts),250)

    def test_strategy_cache_and_style(self):
        self.assertEqual(self.plan()['match'],64)
        self.plan()
        self.assertEqual(len(self.asked),1)
        self.assertEqual(self.asked[0][1]['vacancy']['V1'],JOB['description'])
        editorial.feedback('Use short paragraphs.')
        self.plan()
        self.assertEqual(len(self.asked),2)
        with self.assertRaises(ValueError):
            editorial.feedback(' ')

    def test_rewrite_and_full_evidence(self):
        self.reviews=['revise','pass']
        md,name=editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')
        self.assertEqual(sum('editorial' in data and 'letter' not in data and 'ad' not in data for _,data in self.asked),1)
        self.assertNotIn('Playwright',md)
        self.assertIn('Playwright',(self.root/(name+'.txt')).read_text())
        self.assertTrue((self.root/'CV.pdf').read_bytes().startswith(b'%PDF'))
        self.assertEqual(len(json.loads((self.root/'Editorial.json').read_text())['reviews']),2)

    def test_restore_recent_role_before_render(self):
        profile=PROFILE.replace('EDUCATION','Previous | Developer\n2023 - 2024\n- Built React interfaces.\nEDUCATION')
        cv=editorial.cv
        _,_,ev,work=cv.parse(profile)
        claim=dict(text='Built React interfaces.',sources=['L11'])
        plan=dict(profile=claim,skills=[dict(text='React',sources=['L11'])],bullets=[claim])
        with patch.object(cv,'gateway',return_value=('openai','test',unittest.mock.Mock(return_value=plan))) as gw:
            md,pdf=cv.generate(profile,JOB,V,{},self.root,fresh=True,editorial={})
            self.assertEqual(gw.return_value[2].call_count,1)
        self.assertIn('Built React interfaces.',md)
        self.assertIn('Developed Python services.',md)
        self.assertTrue(pdf.startswith(b'%PDF'))
        self.assertEqual(len(plan['bullets']),1)

    def test_quality_boundaries(self):
        quality=editorial.quality
        for score,label in [(90,'Pronta'),(89,'Buona'),(80,'Buona'),(79,'Revisione mirata'),(70,'Revisione mirata')]:
            values={k:dict(score=score,reason='test') for k in quality.WEIGHTS}
            q=quality.evaluate(dict(ratings=values,verdict='pass',notes=[],target='cv'),{})
            self.assertEqual(q['score'],score)
            self.assertTrue(q['label'].startswith(label))
        values={k:dict(score=100,reason='test') for k in quality.WEIGHTS}
        q=quality.evaluate(dict(ratings=values,verdict='unsupported',notes=[],target='cv'),{})
        self.assertTrue(q['blocked'])
        self.assertEqual(sum(quality.WEIGHTS.values()),100)

    def test_quality_targeted_revision(self):
        self.reviews=['pass','pass']
        self.scores=[72,95]
        editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')
        q=json.loads((self.root/'Quality.json').read_text())
        self.assertEqual(len(q['metrics']),7)
        self.assertTrue(70<=q['attempts'][0]<80)
        self.assertGreaterEqual(q['score'],90)
        self.assertEqual(sum('editorial' in data and 'ad' not in data for _,data in self.asked),1)

    def test_low_score_capped(self):
        self.reviews=['pass','pass']
        self.scores=[40,40]
        with self.assertRaises(editorial.ReviewFailure):
            editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')
        q=json.loads((self.root/'Quality.json').read_text())
        self.assertEqual(q['target'],'both')
        self.assertEqual(len(q['attempts']),2)
        self.assertEqual(sum('editorial' in data and 'ad' not in data for _,data in self.asked),2)

    def direct_run(self):
        with patch('job_agent.persistence.reviews.cached',return_value=None),patch('job_agent.generation.dossier.audits'):
            editorial.run(None,JOB,PROFILE,'',{},direct_mode=True)
        return json.loads(next(self.root.glob('applications/*/history/*/internal/Quality.json')).read_text())

    def test_direct_one_pair_and_review(self):
        q=self.direct_run()
        self.assertEqual(q['mode'],'direct')
        self.assertEqual([p for p,d in self.asked],[editorial.STRATEGY,direct.PROMPT,editorial.EDITOR+direct.assurance.GUIDANCE])
        self.assertEqual(self.asked[1][1]['vacancy'],JOB['description'])
        self.assertIn('L8',self.asked[1][1]['evidence'])

    def test_direct_manual_style(self):
        self.reviews=['revise']
        self.assertTrue(self.direct_run()['manual'])
        self.assertEqual(len(self.asked),3)

    def test_direct_factual_review(self):
        self.reviews=['unsupported','pass']
        with self.assertRaises(editorial.ReviewFailure):
            self.direct_run()
        self.assertEqual(len(self.asked),3)  # matching, generation and review
        run=json.loads(next(self.root.rglob('Run.json')).read_text())
        self.assertEqual(run['state'],'HUMAN_REVIEW')

    def test_direct_patch(self):
        self.findings=[dict(id='A',severity='MAJOR',document='letter',section='letter',
            quote='I automated testing using Playwright.',problem='wording',basis='L8',
            action='be precise',blocks='no')]
        self.changes=[dict(id='A',replacement='I used Playwright to automate testing.',sources=['L8'])]
        q=self.direct_run()
        self.assertEqual(q['methods'][0]['applied'],['A'])
        self.assertTrue(q['manual'])
        self.assertEqual(len(self.asked),4)
        folder=next(self.root.rglob('Before.json')).parent
        before=json.loads((folder/'Before.json').read_text())
        self.assertEqual(before['cv'],(folder/'CV.md').read_text())
        self.assertEqual(before['letter'].replace(self.findings[0]['quote'],self.changes[0]['replacement']),
                         (folder/'Cover_letter.txt').read_text())

    def test_direct_invalid_patch(self):
        self.findings=[dict(id='A',severity='BLOCKER',document='letter',section='letter',
            quote='I automated testing using Playwright.',problem='scope',basis='L8',
            action='be precise',blocks='yes')]
        self.changes=[dict(id='A',replacement='I owned production Kubernetes.',sources=['L8'])]
        with self.assertRaises(editorial.ReviewFailure):
            self.direct_run()
        self.assertNotIn('Kubernetes',next(self.root.rglob('Cover_letter.txt')).read_text())

    def test_direct_render_resume(self):
        with patch.object(direct.cv,'pdf_bytes',side_effect=OverflowError('overflow')):
            with self.assertRaises(editorial.ReviewFailure):
                self.direct_run()
        self.assertTrue(next(self.root.rglob('Run.json')).exists())
        self.direct_run()
        self.assertEqual([p for p,d in self.asked].count(direct.PROMPT),1)

    def test_direct_no_unsafe_publish(self):
        self.reviews=['unsupported','unsupported']
        with self.assertRaises(editorial.ReviewFailure):
            self.direct_run()
        self.assertFalse(list(self.root.glob('applications/*/current/*pdf')))

    def test_direct_heading_only(self):
        self.heading_only = True
        q = self.direct_run()
        self.assertEqual(self.asked[1][1]['required_employers'], {'L5': ['L7', 'L8']})
        self.assertEqual([p for p,d in self.asked].count(direct.PROMPT), 1)
        self.assertFalse(q['local_errors'])
        md = self.asked[-1][1]['cv']
        self.assertEqual(md.count('Software Developer'), 1)
        self.assertRegex(md, r'- (Developed Python services|Automated testing using Playwright)')

    def test_direct_mixed_sources(self):
        _, groups, ev, _ = direct.cv.parse(PROFILE)
        item = dict(text='Developed Python services.', sources=['L5','L6','L7'])
        plan = direct._activities(dict(bullets=[item]), ev, groups, {}, '')
        self.assertEqual(plan['bullets'][0]['sources'], ['L7'])
        self.assertEqual(item['sources'], ['L5','L6','L7'])

    def test_direct_local_correction(self):
        self.bad_profile=True
        q=self.direct_run()
        self.assertEqual(len(self.asked),4)
        self.assertIn('production',q['local_errors'][0])

    def test_direct_comparison_previous(self):
        with patch('job_agent.persistence.reviews.cached',return_value=None),patch('job_agent.generation.dossier.audits'):
            editorial.run(None,JOB,PROFILE,'',{})
            self.reviews=['pass']
            editorial.run(None,JOB,PROFILE,'',{},direct_mode=True)
        path=next(self.root.glob('applications/*/.active/internal/Quality.json'))
        report=json.loads(path.read_text())
        self.assertEqual(report['mode'],'direct')
        self.assertIn('score',report['previous'])
        self.assertEqual(len(list(self.root.glob('applications/*/history/*/internal/Quality.json'))),2)

    def test_quality_archive(self):
        from job_agent.web_dashboard import version_info
        with patch('job_agent.persistence.reviews.cached',return_value=None),patch('job_agent.generation.dossier.audits'):
            editorial.run(None,JOB,PROFILE,'',{})
        pdf=next(self.root.glob('applications/*/current/*_CV.pdf')).resolve()
        result=version_info({'test':pdf},PROFILE)
        self.assertIn('quality',result)
        self.assertFalse(result['stale'])
        self.assertTrue((pdf.parents[1]/'review/Verification_Quality.md').is_file())

    def test_unresolved(self):
        self.reviews=['unsupported']*2
        with self.assertRaisesRegex(editorial.ReviewFailure,'Lettera.*final phrase.*Editorial.json'):
            editorial.write(None,self.root,JOB,PROFILE,'',{},V,self.plan(),'simple')

    def test_v7_manual_without_current_review(self):
        with patch('job_agent.persistence.reviews.cached',return_value=None),patch('job_agent.generation.dossier.audits'):
            editorial.run(None,JOB,PROFILE,'',{})
        self.assertEqual(len(list(self.root.glob('applications/*/current/*_CV.pdf'))),1)


class TransferTest(unittest.TestCase):
    def setUp(self):
        self.ad = 'Build mobile features in React Native. Maintain backend services. Improve tooling.'
        self.proofs = {k:dict(kind='work',bullet=True,text=v) for k,v in
                       [('L7','Developed Flutter helpdesk app'),('L8','Built REST services')]}
        self.value = dict(distance='adjacent',band='Weak match',gaps=['React Native'],
                          direct=[dict(weight='core',quote='backend services',sources=['L8'])],
                          transferable=[dict(weight='primary',quote='mobile features',sources=['L7'])])

    def check(self):
        return editorial.calibrate(self.value,self.ad,self.proofs)['band']

    def test_mobile_bridge_preserves_gaps(self):
        self.assertEqual(self.check(),'Stretch opportunity')
        self.assertEqual(self.value['gaps'],['React Native'])
        self.assertEqual(self.value['model_band'],'Weak match')

    def test_no_upgrade(self):
        for distance in ('distant','blocked'):
            self.value.update(distance=distance,band='Not recommended')
            self.assertEqual(self.check(),'Not recommended')
        self.value.update(distance='adjacent',band='Weak match')
        point=self.value['direct'][0]
        for edit in (dict(weight='supporting'),dict(sources=['L7']),dict(quote='mobile features')):
            self.value['direct']=[dict(point,**edit)]
            self.assertEqual(self.check(),'Weak match')

    def test_partial(self):
        self.value['direct'][0]['quote']='Swift'
        self.assertEqual(self.check(),'Weak match')
        self.assertEqual(self.value['direct'],[])
        self.assertTrue(self.value['questions'])

    def test_typography(self):
        self.ad=self.ad.replace('backend services','backend–services')
        self.value['direct'][0]['quote']='backend-services'
        self.assertEqual(self.check(),'Stretch opportunity')

    def test_error_detail(self):
        from job_agent.services.refresh import batch_error
        self.assertEqual(batch_error('7','Matching',ValueError('Fonte assente')),
                         '7 · Matching · ValueError · Fonte assente')

    def test_invalid_reference(self):
        self.value['transferable']=[]
        for edit in (dict(quote='Swift'),dict(sources=['L99'])):
            self.value['direct']=[dict(weight='core',quote='backend services',sources=['L8']) | edit]
            with self.assertRaises(ValueError):
                self.check()


class DirectRanking(unittest.TestCase):
    def test_frontend_render_and_scan(self):
        profile = """Example Person
Developer
Professional base: Copenhagen
PROFESSIONAL EXPERIENCE
Company | Developer
2025 - Present
- Built a mobile app in Flutter.
- Created React components with TypeScript.
- Maintained Docker containers.
- Developed React forms.
PERSONAL PROJECTS
Shop | Developer
- Built an Angular frontend with TypeScript.
EDUCATION
University | MSc
"""
        job = dict(title='Software Engineer (Frontend)', company='Example',
                   description='Build web applications with React and TypeScript. Docker helpful.')
        _, _, ev, work = direct.cv.parse(profile)
        guide = direct._focus(job, ev, work)
        self.assertEqual(guide['project'], 'L13')
        def claim(k):
            return dict(text=ev[k]['text'], sources=[k])
        plan = dict(profile=dict(text='React developer.', sources=['L8']),
                    skills=[dict(text='React', sources=['L8'])],
                    bullets=[claim(k) for k in ['L7','L9','L8','L10']])
        with tempfile.TemporaryDirectory() as folder:
            md, _ = direct.cv.generate(profile, job, dict(requirements=[]), {}, Path(folder),
                                       fresh=True, supplied=plan, role_guide=guide)
        scan = direct._scan(md, guide)
        self.assertIn('React', scan['first_three_by_employer'][0][0])
        self.assertIn('React', scan['first_three_by_employer'][0][1])
        self.assertEqual(len(scan['first_three_by_employer'][0]), 3)
        self.assertIn('Angular frontend', md)
        self.assertEqual(direct._scan('React', guide)['omitted_terms'], ['docker','typescript'])
        mobile = direct._focus(dict(job, title='Mobile Developer', description='Flutter'), ev, work)
        self.assertEqual(mobile['lead'], 'L7')
