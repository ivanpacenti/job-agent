import unittest

from job_agent.generation.cv import check


class ProfileEvidence(unittest.TestCase):
    def setUp(self):
        self.ev = {
            'L1': dict(text='Built React components.', context='work', entry='a', kind='work', bullet=True),
            'L2': dict(text='Maintained CI/CD pipelines.', context='work', entry='a', kind='work', bullet=True),
        }
        self.plan = dict(profile=dict(text='Engineer with React and CI/CD experience.', sources=['L1']),
                         skills=[dict(text='React', sources=['L1'])],
                         bullets=[dict(text='Built React components.', sources=['L1'])])

    def test_recovers_audited_source(self):
        for phrase in ('CI/CD', 'CI-CD', 'CI / CD', 'continuous integration and continuous delivery'):
            self.ev['L2']['text'] = 'Maintained ' + phrase + ' pipelines.'
            audit = check(self.plan, self.ev, ['a'])[3]
            self.assertIn('L2', audit[0]['evidence'])
            self.assertEqual(self.plan['profile']['sources'], ['L1'])

    def test_no_inference(self):
        for change in (dict(entry='b'), dict(context='theory'), dict(context='aspiration'),
                       dict(text='Used GitHub Actions.'), dict(text='No CI/CD experience.')):
            with self.assertRaisesRegex(ValueError, 'CI/CD'):
                check(self.plan, {**self.ev, 'L2': dict(self.ev['L2'], **change)}, ['a'])

    def test_does_not_authorize_other_claims(self):
        self.plan['profile']['text'] += ' Production experience.'
        with self.assertRaisesRegex(ValueError, 'production'):
            check(self.plan, self.ev, ['a'])

    def test_bullet_still_requires_own_proof(self):
        self.plan['bullets'][0]['text'] = 'Maintained CI/CD.'
        with self.assertRaisesRegex(ValueError, 'ci/cd'):
            check(self.plan, self.ev, ['a'])
