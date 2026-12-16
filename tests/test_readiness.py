import unittest
from job_agent.generation import accomplishments as ac, direct, cv, composition


class Evidence(unittest.TestCase):
    def test_mobile(self):
        rows = {str(i):dict(kind='work',entry='x',bullet=True,context='work',text=t)
                for i,t in enumerate(['Fixed native iOS issues using Swift.',
                                      'Built the Flutter helpdesk app from scratch.',
                                      'Implemented push notifications.'])}
        guide=direct._focus(dict(title='Mobile Engineer',description='Swift, iOS and React Native'),rows,['x'])
        self.assertEqual(guide['lead'],'1')
        self.assertGreater(guide['priority']['2'],guide['priority']['0'])
        self.assertIn('transferable',ac.graph(rows,'React Native')['skills']['react native'])
        self.assertEqual(ac.graph(rows,'Terraform')['skills']['terraform'],'missing')

    def test_scope(self):
        for text,proof in [('Owned Kubernetes in production','Troubleshot Kubernetes in staging'),
                           ('Commercially launched the site','Partial deployment to Amazon S3'),
                           ('Built React Native app','Built a Flutter app and React web UI')]:
            with self.assertRaises(ValueError):
                ac.scope(text,proof)
        ac.scope('Debugged Kubernetes in staging','Troubleshot Kubernetes in staging')

    def test_platform(self):
        rows={str(i):dict(kind='work',entry='x',bullet=True,context='work',text=t)
              for i,t in enumerate(['Debugged pipelines.', 'Automated manual documentation using GitHub Actions.'])}
        guide=direct._focus(dict(title='DevSecOps',description='CI/CD pipelines'),rows,['x'])
        self.assertEqual(guide['lead'],'1')
        self.assertIn('Browser automation: Playwright',composition.skill_lines(
            ['Playwright','Python','React','SQL','Docker'],{}))
