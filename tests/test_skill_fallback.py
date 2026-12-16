from unittest import TestCase
from job_agent.generation.cv import check


def claim(text):
    return dict(text=text,sources=['L7'])


class SkillFallback(TestCase):
    def setUp(self):
        self.ev={'L7':dict(kind='work',entry='A',bullet=True,context='work',
                           text='Built Python tools using GitHub Actions.')}
        self.plan=dict(profile=claim('Python developer.'),skills=[claim('Git'),claim('Python')],
                       bullets=[claim('Built Python tools.')])

    def test_only_unsupported_skill_removed(self):
        with self.assertRaises(ValueError):
            check(self.plan,self.ev,['A'])
        summary,skills,_,audit=check(self.plan,self.ev,['A'],drop_skills=True)
        self.assertEqual(summary,'Python developer.')
        self.assertEqual(skills,['Python'])
        self.assertNotIn('Git',[x['text'] for x in audit])

    def test_still_requires_skills_and_evidence(self):
        for change in (dict(skills=[claim('Git')]),dict(bullets=[claim('Built React tools.')])):
            with self.assertRaises(ValueError):
                check(dict(self.plan,**change),self.ev,['A'],drop_skills=True,omit_profile=True)

    def test_grouped_frontend_skills(self):
        names = ['TypeScript', 'React', 'Vite', 'Tailwind CSS', 'Headless UI']
        self.ev['L7']['text'] += ' React with TypeScript and Vite. Headless UI with Tailwind CSS.'
        self.plan['skills'] = [claim(', '.join(names))]
        _, skills, _, audit = check(self.plan, self.ev, ['A'])
        self.assertEqual(skills, names)
        self.assertEqual([a['text'] for a in audit if a['kind']=='skills'], names)

    def test_grouped_partial_evidence(self):
        self.plan['skills'] = [claim('Python, Vite; GitHub Actions')]
        with self.assertRaises(ValueError):
            check(self.plan, self.ev, ['A'])
        _, skills, _, audit = check(self.plan, self.ev, ['A'], drop_skills=True)
        self.assertEqual(skills, ['Python', 'GitHub Actions'])
        self.assertNotIn('Vite', [a['text'] for a in audit])

    def test_preserve_compound_names(self):
        self.ev['L7']['text'] += ' CI/CD and Cloud (AWS, Azure).'
        self.plan['skills'] = [claim('CI/CD, Cloud (AWS, Azure)')]
        self.assertEqual(check(self.plan, self.ev, ['A'])[1], ['CI/CD', 'Cloud (AWS, Azure)'])
