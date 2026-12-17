"""Shared check IDs: writers and reviewers work from the same numbered checks, and a blocker must cite one."""
import os, re, sys, tempfile, unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
sys.path.insert(0, str(ROOT / 'tests'))
import stage, summarize_reviews as sr
from test_reviews import finding, report, write_product

SKILLS = ROOT / 'plugins/harness/skills'

class CheckLists(unittest.TestCase):
    def test_every_check_id_is_defined_once(self):
        ids = Counter()
        for skill in SKILLS.glob('*/SKILL.md'):
            ids.update(stage.CHECK_ID.findall(skill.read_text(encoding='utf-8')))
        self.assertGreater(len(ids), 40)
        self.assertEqual([i for i, n in ids.items() if n > 1], [])

    def test_each_review_skill_has_checks_with_a_blocking_rule(self):
        for name in ('ethics', 'architecture', 'data-model', 'data-performance', 'delivery-operations',
                     'product-need', 'principal', 'security-standards', 'ui-standards', 'compliance'):
            text = (SKILLS / name / 'SKILL.md').read_text(encoding='utf-8')
            checks = [l for l in text.splitlines() if stage.CHECK_ID.match(l[2:])]
            self.assertTrue(checks, name)
            self.assertTrue(all(' Blocks: ' in l and ' Verify: ' in l for l in checks), name)

    def test_uncertain_ethics_items_go_to_the_owner_not_a_blocker(self):
        text = (SKILLS / 'ethics' / 'reference.md').read_text(encoding='utf-8')
        self.assertNotIn('block with "needs owner ruling"', text)
        self.assertIn('decisions_needed', text)

class InProject(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = os.getcwd()
        self.addCleanup(os.chdir, home)
        os.chdir(tmp.name)
        for name in ('security', 'brand'):
            Path('.claude/skills', name).mkdir(parents=True)
            Path('.claude/skills', name, 'SKILL.md').write_text(f'# {name}\n\n- **HS-{len(name)} Project rule.** Blocks: x.\n', encoding='utf-8')

    def test_reviewers_get_the_reasoning_and_writers_do_not(self):
        self.assertIn('<skill-reference name="harness:data-model">', stage.skills_text('data-model-reviewer'))
        self.assertNotIn('<skill-reference', stage.skills_text('designer'))

    def test_project_skills_add_their_own_ids(self):
        found = stage.checks_of('reviewer')
        self.assertIn('HS-8', found)   # the project's security skill
        self.assertIn('SEC-1', found)
        self.assertNotIn('DM-1', found)  # not a skill the reviewer has

class Demotion(unittest.TestCase):
    def test_a_blocker_without_a_known_check_becomes_a_proposed_check(self):
        value = report('block', [finding('blocking', title='Feels wrong'), finding('blocking', check='DM-6', title='No unique')])
        checked = sr.check_report(value, 'data-model-reviewer', 'spec', checks={'DM-6'})
        self.assertEqual([(f['severity'], f['new_check']) for f in checked['findings']], [('advisory', True), ('blocking', False)])
        self.assertEqual(checked['verdict'], 'block')
        only = sr.check_report(report('block', [finding('blocking', check='XX-9')]), 'data-model-reviewer', 'spec', checks={'DM-6'})
        self.assertEqual(only['verdict'], 'concerns')
        summary = sr.summary_markdown('spec', {'data-model-reviewer': checked})
        self.assertIn('Proposed new checks', summary)
        self.assertIn('Feels wrong', summary)
        self.assertIn('(DM-6, blocking)', sr.report_markdown(checked))

    def test_a_ledger_id_counts_as_a_check(self):
        checked = sr.check_report(report('block', [finding('blocking', check='D3')]), 'principal-reviewer', 'spec', checks={'PR-2', 'D3'})
        self.assertEqual(checked['verdict'], 'block')

    def test_saved_reports_keep_what_was_decided(self):
        saved = sr.check_report(report('block', [finding('blocking')]), 'ethics-reviewer', 'spec')
        self.assertEqual(saved['verdict'], 'block')

class WriterTable(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = os.getcwd()
        self.addCleanup(os.chdir, home)
        os.chdir(tmp.name)
        env = mock.patch.dict(os.environ, {'HARNESS_CHANGE_PREFIX': 'CT', 'HARNESS_SELF_CHECK_ROUNDS': '1'})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('GITHUB_STEP_SUMMARY', None)
        write_product()
        Path('intent', 'CT-001-status').mkdir(parents=True)
        for name in ('security', 'brand'):
            Path('.claude/skills', name).mkdir(parents=True)
            Path('.claude/skills', name, 'SKILL.md').write_text('# x\n', encoding='utf-8')

    def test_the_reviewers_read_the_writers_check_table(self):
        prompts = {}
        def ask(role, prompt, schema=None, extra_skills=(), options=None):
            prompts.setdefault(role, prompt)
            if role == 'researcher':
                return 'notes'
            if role == 'designer':
                return {'document': '# Spec\n', 'decisions': [], 'checks': [{'id': 'DM-6', 'status': 'met', 'where': 'Tables | users'}]}
            return report()
        with mock.patch.object(stage, 'ask', ask), mock.patch.object(stage, 'log_untrusted', lambda *a: None):
            stage.main('design', 'CT-001-status')
        self.assertIn('| DM-6 | met | Tables \\| users |', prompts['data-model-reviewer'])
        self.assertIn('claims to verify, not evidence', prompts['data-model-reviewer'])

if __name__ == '__main__':
    unittest.main()
