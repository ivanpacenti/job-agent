from unittest import TestCase
from job_agent.generation.cv import check, public_text


class DraftValidation(TestCase):
    def test_internal_ids(self):
        self.assertEqual(public_text('Built tools. [L14] [L15, L19]'), 'Built tools.')
        with self.assertRaises(ValueError):
            public_text('Internal L72')

    def test_skip_only_profile(self):
        ev={'L7':dict(kind='work',entry='A',bullet=True,context='work',text='Built Python tools.')}
        def claim(text):
            return dict(text=text,sources=['L7'])
        plan=dict(profile=claim('Production systems.'),skills=[claim('Python')],
                  bullets=[claim('Built Python tools. [L7]')])
        with self.assertRaises(ValueError):
            check(plan,ev,['A'])
        summary,_,selected,_=check(plan,ev,['A'],omit_profile=True)
        self.assertEqual(summary,'')
        self.assertEqual(selected['A'],['Built Python tools.'])
        plan['bullets']=[claim('Built real-time Python tools.')]
        with self.assertRaises(ValueError):
            check(plan,ev,['A'],omit_profile=True)
