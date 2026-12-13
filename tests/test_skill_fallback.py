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
