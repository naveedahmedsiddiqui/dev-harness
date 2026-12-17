"""The PR review starts from the self-check's findings file and counts blockers first raised at PR time."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
sys.path.insert(0, str(ROOT / 'tests'))
import stage, summarize_reviews as sr
from test_reviews import finding, report, write_product

CHANGE = 'CT-001-status'
RECORD = {'stage': 'spec', 'rounds': 2, 'decisions_needed': [],
          'findings': [{'id': 'F1', 'reviewer': 'principal-reviewer', 'check': 'PR-3', 'severity': 'blocking',
                        'title': 'No error case', 'location': 'R1', 'detail': 'd', 'fix': 'f', 'status': 'open', 'raised': 1, 'closed': None},
                       {'id': 'F2', 'reviewer': 'data-model-reviewer', 'check': 'DM-6', 'severity': 'blocking',
                        'title': 'No unique email', 'location': 'users', 'detail': 'd', 'fix': 'f', 'status': 'fixed', 'raised': 1, 'closed': 2}]}

class PrReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = os.getcwd()
        self.addCleanup(os.chdir, home)
        os.chdir(tmp.name)
        env = mock.patch.dict(os.environ, {'HARNESS_CHANGE_PREFIX': 'CT', 'REPORTS': 'out', 'EVIDENCE': 'ev', 'CHANGE': CHANGE})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('GITHUB_STEP_SUMMARY', None)
        write_product()
        Path('ev').mkdir()
        for name in ('security', 'brand'):
            Path('.claude/skills', name).mkdir(parents=True)
            Path('.claude/skills', name, 'SKILL.md').write_text('# x\n', encoding='utf-8')
        self.prompts = {}
        self.answers = {}

    def ask(self, role, prompt, schema=None, extra_skills=(), options=None):
        self.prompts[role] = prompt
        return self.answers.get(role, report())

    def review(self):
        with mock.patch.object(stage, 'ask', self.ask), mock.patch.object(stage, 'log_untrusted', lambda *a: None):
            try:
                stage.review('Review. ', 'spec')
            except SystemExit:
                pass
        return sr.load_reports('spec', 'out')

    def test_reviewers_start_from_the_findings_and_new_blockers_are_counted(self):
        Path('ev', 'findings.json').write_text(json.dumps(RECORD), encoding='utf-8')
        self.answers['principal-reviewer'] = report('block', [finding('blocking', check='PR-3', self_check='F1', title='Still no error case'),
                                                              finding('blocking', check='PR-1', self_check='F9', title='New scope')])
        reports = self.review()
        self.assertIn('F1 [open] principal-reviewer, PR-3: No error case', self.prompts['ethics-reviewer'])
        self.assertIn('not evidence', self.prompts['ethics-reviewer'])
        titles = {f['title']: f['self_check'] for f in reports['principal-reviewer']['findings']}
        self.assertEqual(titles, {'Still no error case': 'F1', 'New scope': ''})  # F9 was never listed
        self.assertEqual(sr.first_at_pr(reports), {'PR-1': 1})
        summary = sr.summary_markdown('spec', reports, self_check=sr.load_self_check('spec', 'out'))
        self.assertIn('1 finding(s) continue a self-check finding', summary)
        self.assertIn('PR-1 ×1', summary)
        self.assertIn('**Self-check:** continues F1.', sr.report_markdown(reports['principal-reviewer']))

    def test_without_a_findings_file_nothing_changes(self):
        reports = self.review()
        self.assertNotIn('self-check-findings', self.prompts['ethics-reviewer'])
        self.assertFalse(sr.load_self_check('spec', 'out'))
        self.assertNotIn('Self-check:', sr.summary_markdown('spec', reports))

if __name__ == '__main__':
    unittest.main()
