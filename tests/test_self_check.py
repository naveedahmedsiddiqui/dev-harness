"""Before a proposal is published, the stage's reviewers read the draft and the author revises it once if one blocks."""
import os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
sys.path.insert(0, str(ROOT / 'tests'))
import stage
from test_reviews import finding, report, write_product
import decisions, spec_doc

CHANGE = 'CT-001-status'

def published(body):
    """The product spec as written: the draft, then the generated "Intents applied" section."""
    return body + '\n\n' + spec_doc.section([CHANGE]) + '\n'

class SelfCheckTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = os.getcwd()
        self.addCleanup(os.chdir, home)  # runs before tmp.cleanup, which Windows needs
        os.chdir(tmp.name)
        env = mock.patch.dict(os.environ, {'HARNESS_CHANGE_PREFIX': 'CT', 'HARNESS_SELF_CHECK_ROUNDS': '1',
                                           'HARNESS_BUILD_INSTRUCTIONS': 'Edit only app/.'})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('GITHUB_STEP_SUMMARY', None)
        write_product()
        for name in ('security', 'brand'):  # project skills the agents list
            Path('.claude/skills', name).mkdir(parents=True)
            Path('.claude/skills', name, 'SKILL.md').write_text(f'# {name}\n\n- **XS-1 A project check.** Blocks: x.\n', encoding='utf-8')
        Path('intent', CHANGE).mkdir(parents=True)
        Path('intent', CHANGE, 'intent.md').write_text('# Intent\n', encoding='utf-8')
        self.calls = []
        self.verdicts = {}   # role -> list of reports to return, in order
        self.drafts = []     # designer documents to return, in order
        self.seen_drafts = []

    def ask(self, role, prompt, schema=None, extra_skills=(), options=None):
        self.calls.append((role, prompt))
        if stage.SELF_CHECK.joinpath('document.md').is_file():
            self.seen_drafts.append(stage.SELF_CHECK.joinpath('document.md').read_text(encoding='utf-8'))
        if role == 'researcher':
            return 'notes'
        if role in ('designer', 'planner'):
            draft = self.drafts.pop(0)  # a document, or a revision's exact edits
            return {'document': draft} if isinstance(draft, str) else draft
        if role == 'implementer':
            Path('app').mkdir(exist_ok=True)
            Path('app', 'main.py').write_text(f'print({len(self.calls)})\n', encoding='utf-8')
            return 'done'
        queue = self.verdicts.get(role)
        return queue.pop(0) if queue else report()

    def run_stage(self, name):
        with mock.patch.object(stage, 'ask', self.ask), mock.patch.object(stage, 'log_untrusted', lambda *a: None):
            stage.main(name, CHANGE)

    def roles(self):
        return [r for r, _ in self.calls]

    def test_a_clean_draft_is_published_as_written(self):
        self.drafts = ['# Spec\nfirst']
        self.run_stage('design')
        spec_roster = [r for r, _ in stage.summarize_reviews.load_reviewers('spec')]
        self.assertEqual(self.roles(), ['researcher', 'designer'] + spec_roster)
        self.assertEqual(Path(spec_doc.PATH).read_text(encoding='utf-8'), published('# Spec\nfirst'))
        self.assertIn(published('# Spec\nfirst'), self.seen_drafts)
        self.assertFalse(stage.SELF_CHECK.exists())

    def test_the_design_appends_a_dated_amendment_to_the_reference_plan(self):
        Path('docs').mkdir()
        Path('docs', 'plan.md').write_text('# Original plan\nKeep this.\n', encoding='utf-8')
        self.drafts = [{'document': '# Spec\nfirst', 'plan_amendment': 'Section 4: adds a status field.'}]
        with mock.patch.dict(os.environ, {'HARNESS_REFERENCE_PLAN': 'docs/plan.md'}):
            self.run_stage('design')
        designer = [p for r, p in self.calls if r == 'designer'][0]
        self.assertIn('plan_amendment', designer)
        plan = Path('docs', 'plan.md').read_text(encoding='utf-8')
        self.assertTrue(plan.startswith('# Original plan\nKeep this.\n'))
        self.assertIn('## Amendments', plan)
        self.assertRegex(plan, r'### \d{4}-\d{2}-\d{2}: ' + CHANGE + r'\n\nSection 4: adds a status field.')
        self.assertEqual(Path(spec_doc.PATH).read_text(encoding='utf-8'), published('# Spec\nfirst'))

    def test_a_blocking_reviewer_gets_one_revision(self):
        self.drafts = ['# Spec\nfirst', {'edits': [{'old_text': 'first', 'new_text': 'revised'}], 'decisions': []}]
        self.verdicts['principal-reviewer'] = [report('block', [finding('blocking', check='DP-2', title='No index on audit')])]
        self.run_stage('design')
        designer = [p for r, p in self.calls if r == 'designer']
        self.assertEqual(len(designer), 2)
        self.assertIn('No index on audit', designer[1])
        self.assertIn('do not decide it', designer[1])
        self.assertEqual(Path(spec_doc.PATH).read_text(encoding='utf-8'), published('# Spec\nrevised'))
        self.assertFalse(stage.SELF_CHECK.exists())

    def test_the_plan_is_checked_by_the_plan_roster(self):
        Path('intent', CHANGE, 'spec.md').write_text('# Spec\n', encoding='utf-8')
        self.drafts = ['# Plan\none']
        self.run_stage('plan')
        reviewers = [r for r in self.roles() if r.endswith('reviewer')]
        self.assertEqual(reviewers, [r for r, _ in stage.summarize_reviews.load_reviewers('plan')])
        self.assertTrue(all('Stage: plan.' in p for r, p in self.calls if r.endswith('reviewer')))

    def test_a_revision_whose_edit_does_not_match_keeps_the_previous_draft(self):
        self.drafts = ['# Spec\nfirst', {'edits': [{'old_text': 'not in the draft', 'new_text': 'x'}], 'decisions': []}]
        self.verdicts['ethics-reviewer'] = [report('block', [finding('blocking')])]
        self.run_stage('design')
        self.assertEqual(Path(spec_doc.PATH).read_text(encoding='utf-8'), published('# Spec\nfirst'))

    def test_zero_rounds_turns_it_off_and_bad_values_stop(self):
        os.environ['HARNESS_SELF_CHECK_ROUNDS'] = '0'
        self.drafts = ['# Spec\nfirst']
        self.run_stage('design')
        self.assertEqual(self.roles(), ['researcher', 'designer'])
        for value in ('4', '-1', 'two', ''):
            with self.subTest(value=value):
                os.environ['HARNESS_SELF_CHECK_ROUNDS'] = value
                with self.assertRaises(SystemExit):
                    stage.self_check_rounds()

    def test_a_build_is_checked_without_the_verifier_and_revised_in_place(self):
        subprocess.run(['git', 'init', '-q'], check=True)
        self.verdicts['reviewer'] = [report('block', [finding('blocking', check='SEC-1', title='Unescaped output')])]
        self.run_stage('build')
        roles = self.roles()
        self.assertNotIn('verifier', roles)
        self.assertEqual(roles.count('implementer'), 2)
        self.assertIn('Unescaped output', [p for r, p in self.calls if r == 'implementer'][1])
        self.assertFalse(stage.SELF_CHECK.exists())
        staged = subprocess.run(['git', 'diff', '--cached', '--name-only'], check=True, text=True, stdout=subprocess.PIPE).stdout
        self.assertNotIn('.self-check', staged)

    def test_a_build_follows_the_spec_and_leaves_a_change_summary_outside_the_project(self):
        subprocess.run(['git', 'init', '-q'], check=True)
        Path('spec').mkdir()
        Path(spec_doc.PATH).write_text(published('# Spec'), encoding='utf-8')
        out = Path(tempfile.mkdtemp()) / 'change-summary.md'
        with mock.patch.dict(os.environ, {'HARNESS_CHANGE_SUMMARY': str(out)}):
            self.run_stage('build')
        first = [p for r, p in self.calls if r == 'implementer'][0]
        self.assertIn(spec_doc.PATH, first)
        self.assertNotIn('plan.md', first)
        self.assertTrue(out.read_text(encoding='utf-8').strip())
        self.assertFalse(Path('change-summary.md').exists())

if __name__ == '__main__':
    unittest.main()
