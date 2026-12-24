"""From the second PR review round on, the reviewers start from the previous round's findings."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
sys.path.insert(0, str(ROOT / 'tests'))
os.environ.setdefault('HARNESS_COMMENT_MARKER', 'demo-agent-report')
import previous, stage, summarize_reviews as sr
from test_reviews import finding, report, write_product
from test_review_from_findings import CHANGE, RECORD

MARK = 'demo-agent-report'
OLD, NEW = 'a' * 40, 'b' * 40

def body(role, head, findings, name=MARK):
    return f'<!-- {name}:{role} -->\n' + previous.data(name, head, report('block', findings)) + '\nreport text'

class Data(unittest.TestCase):
    def test_a_report_round_trips_through_its_comment(self):
        role, value = previous.read(MARK, body('principal-reviewer', OLD, [finding('blocking', check='PR-3', title='No  error\ncase')]))
        self.assertEqual(role, 'principal-reviewer')
        self.assertEqual(value['head'], OLD)
        self.assertEqual(value['findings'], [{'check': 'PR-3', 'severity': 'blocking', 'title': 'No error case', 'location': 'spec.md, Scope'}])

    def test_the_summary_and_other_markers_are_not_read(self):
        self.assertIsNone(previous.read(MARK, body('summary', OLD, [finding('blocking')])))
        self.assertIsNone(previous.read(MARK, body('principal-reviewer', OLD, [finding('blocking')], name='other-report')))
        self.assertIsNone(previous.read(MARK, f'<!-- {MARK}:principal-reviewer -->\n<!-- {MARK}-data:!!! -->'))

    def test_a_pr_with_several_reviews_reads_back_only_its_own_reviews_comments(self):
        keyed = body('spec--principal-reviewer', OLD, [finding('blocking')])
        self.assertEqual(previous.read(MARK, keyed, 'spec')[0], 'principal-reviewer')
        self.assertIsNone(previous.read(MARK, keyed, 'build'))
        self.assertIsNone(previous.read(MARK, keyed))
        self.assertIsNone(previous.read(MARK, body('data-model-reviewer', OLD, [finding('blocking')]), 'spec'))
        self.assertEqual(previous.read(MARK, body('data-model-reviewer', OLD, [finding('blocking')]))[0], 'data-model-reviewer')

    def test_blockers_are_open_and_advisories_stay_advisory(self):
        reports = dict([previous.read(MARK, body('principal-reviewer', OLD, [finding('blocking', check='PR-3'), finding('advisory')])),
                        previous.read(MARK, body('ethics-reviewer', OLD, []))])
        record = previous.record(reports, NEW)
        self.assertEqual([(f['id'], f['status'], f['reviewer']) for f in record['findings']],
                         [('R1', 'open', 'principal-reviewer'), ('R2', 'advisory', 'principal-reviewer')])
        self.assertEqual(record['heads'], [OLD])

    def test_nothing_is_carried_on_a_rerun_of_the_same_commit_or_with_no_findings(self):
        reports = dict([previous.read(MARK, body('principal-reviewer', NEW, [finding('blocking')]))])
        self.assertIsNone(previous.record(reports, NEW))
        self.assertIsNone(previous.record(dict([previous.read(MARK, body('principal-reviewer', OLD, []))]), NEW))

    def test_only_the_workflow_account_is_read(self):
        comments = [{'user': {'login': 'someone'}, 'body': body('principal-reviewer', OLD, [finding('blocking', title='Planted')])},
                    {'user': {'login': 'github-actions[bot]'}, 'body': body('ethics-reviewer', OLD, [finding('blocking', title='Real')])}]
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {'GITHUB_REPOSITORY': 'o/r', 'GITHUB_TOKEN': 'x', 'HARNESS_COMMENT_MARKER': MARK}), \
                mock.patch.object(previous, 'api', lambda path: comments):
            out = Path(tmp, 'previous.json')
            previous.collect('8', NEW, str(out))
            titles = [f['title'] for f in json.loads(out.read_text(encoding='utf-8'))['findings']]
        self.assertEqual(titles, ['Real'])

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
        self.prompts, self.answers = {}, {}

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

    def carried(self):
        reports = dict([previous.read(MARK, body('principal-reviewer', OLD, [finding('blocking', check='PR-3', title='No error case')]))])
        Path('ev', 'previous.json').write_text(json.dumps(previous.record(reports, NEW)), encoding='utf-8')

    def test_reviewers_start_from_the_previous_round(self):
        self.carried()
        self.answers['principal-reviewer'] = report('block', [finding('blocking', check='PR-3', self_check='R1', title='Still no error case'),
                                                              finding('blocking', check='PR-1', title='New scope')])
        reports = self.review()
        self.assertIn("previous review round raised these", self.prompts['ethics-reviewer'])
        self.assertIn('R1 [open] principal-reviewer, PR-3: No error case', self.prompts['ethics-reviewer'])
        self.assertEqual(sr.load_self_check('spec', 'out'), 'previous-round')
        summary = sr.summary_markdown('spec', reports, self_check=sr.load_self_check('spec', 'out'))
        self.assertIn('Previous round: the reviewers checked its findings first. 1 finding(s) continue one', summary)
        self.assertIn('PR-1 ×1', summary)
        self.assertIn('**Previous round:** continues R1.', sr.report_markdown(reports['principal-reviewer']))

    def test_the_self_check_file_wins_over_the_previous_round(self):
        self.carried()
        Path('ev', 'findings.json').write_text(json.dumps(RECORD), encoding='utf-8')
        self.review()
        self.assertIn('F1 [open]', self.prompts['ethics-reviewer'])
        self.assertNotIn('R1 [open]', self.prompts['ethics-reviewer'])
        self.assertEqual(sr.load_self_check('spec', 'out'), 'self-check')

if __name__ == '__main__':
    unittest.main()
