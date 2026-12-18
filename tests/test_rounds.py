"""Bounded self-check: one full review, blocker-only edits, then verify-only rounds on the verify model."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
sys.path.insert(0, str(ROOT / 'tests'))
import findings, scope, stage
from test_reviews import finding, report, write_product

CHANGE = 'CT-001-status'
SPEC = '# Spec\n\n### R1. Lookup\n- Looks up a claim.\n\n- A1.1 Given a claim, then its status.\n'

class Rounds(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = os.getcwd()
        self.addCleanup(os.chdir, home)
        os.chdir(tmp.name)
        env = mock.patch.dict(os.environ, {'HARNESS_CHANGE_PREFIX': 'CT', 'HARNESS_SELF_CHECK_ROUNDS': '3',
                                           'HARNESS_BUILD_INSTRUCTIONS': 'Edit only app/.'})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('GITHUB_STEP_SUMMARY', None)
        write_product()
        for name in ('security', 'brand'):
            Path('.claude/skills', name).mkdir(parents=True)
            Path('.claude/skills', name, 'SKILL.md').write_text('# x\n', encoding='utf-8')
        Path('intent', CHANGE).mkdir(parents=True)
        Path('intent', CHANGE, 'intent.md').write_text('# Intent\n', encoding='utf-8')
        self.calls = []
        self.writer = []     # designer answers after the first draft
        self.reviews = {}    # role -> list of answers (reports or verify answers), in order

    def ask(self, role, prompt, schema=None, extra_skills=(), options=None):
        self.calls.append((role, prompt, schema, options))
        if role == 'researcher':
            return 'notes'
        if role == 'designer':
            return self.writer.pop(0) if schema is stage.EDIT_SCHEMA else {'document': SPEC, 'decisions': [], 'checks': []}
        if role == 'implementer':
            Path('app').mkdir(exist_ok=True)
            Path('app', 'main.py').write_text(f'print({len(self.calls)})\n', encoding='utf-8')
            return 'done'
        queue = self.reviews.get(role)
        answer = queue.pop(0) if queue else report()
        if isinstance(answer, Exception):
            raise answer
        return answer

    def run_stage(self, name='design'):
        with mock.patch.object(stage, 'ask', self.ask), mock.patch.object(stage, 'log_untrusted', lambda *a: None):
            stage.main(name, CHANGE)

    def of(self, role):
        return [c for c in self.calls if c[0] == role]

    def record(self, name='spec'):
        return json.loads(Path('intent', CHANGE, 'review', f'{name}-findings.json').read_text(encoding='utf-8'))

    def test_round_one_is_full_and_chained_then_verify_rounds_use_the_verify_model(self):
        self.reviews['ethics-reviewer'] = [report('concerns', [finding(title='Wording could be kinder')])]
        self.reviews['principal-reviewer'] = [report('block', [finding('blocking', check='PR-3', title='No error case')]),
                                              {'results': [{'id': 'F2', 'status': 'fixed', 'note': 'A1.2 added'}], 'new_findings': []}]
        self.writer = [{'edits': [{'old_text': '- A1.1 Given a claim, then its status.\n',
                                   'new_text': '- A1.1 Given a claim, then its status.\n- A1.2 Given no claim, then 404.\n'}], 'decisions': []}]
        self.run_stage()
        principal = self.of('principal-reviewer')
        self.assertIn('ethics-reviewer report:', principal[0][1])          # chained, as in CI
        self.assertIn('Wording could be kinder', principal[0][1])
        self.assertEqual(principal[1][2], stage.VERIFY_SCHEMA)
        self.assertEqual(principal[1][3], {'model': 'sonnet', 'effort': 'medium'})
        self.assertIn('F2 (PR-3): No error case', principal[1][1])
        self.assertEqual(len(self.of('ethics-reviewer')), 1)               # nothing open: not asked again
        self.assertNotIn('Wording could be kinder', self.of('designer')[1][1])  # advisories never go to the writer
        self.assertIn('A1.2 Given no claim', Path('spec', 'spec.md').read_text(encoding='utf-8'))
        statuses = {f['id']: (f['status'], f['raised'], f['closed']) for f in self.record()['findings']}
        self.assertEqual(statuses, {'F1': ('advisory', 1, None), 'F2': ('fixed', 1, 2)})

    def test_a_round_that_fixes_nothing_stops_the_loop(self):
        self.reviews['principal-reviewer'] = [report('block', [finding('blocking', check='PR-3')]),
                                              {'results': [{'id': 'F1', 'status': 'not_fixed', 'note': 'still missing'}], 'new_findings': []}]
        self.writer = [{'edits': [{'old_text': 'Looks up', 'new_text': 'Finds'}], 'decisions': []}]
        self.run_stage()
        self.assertEqual(len(self.of('designer')), 2)  # the draft and one revision; no second revision
        self.assertEqual(self.record()['findings'][0]['status'], 'open')

    def test_the_verify_round_falls_back_to_the_reviewers_own_model(self):
        self.reviews['principal-reviewer'] = [report('block', [finding('blocking', check='PR-3')]), ValueError('bad answer'),
                                              {'results': [{'id': 'F1', 'status': 'fixed', 'note': 'ok'}], 'new_findings': []}]
        self.writer = [{'edits': [{'old_text': 'Looks up', 'new_text': 'Finds'}], 'decisions': []}]
        self.run_stage()
        models = [c[3].get('model') for c in self.of('principal-reviewer')]
        self.assertEqual(models, ['opus', 'sonnet', 'opus'])
        self.assertEqual(self.record()['findings'][0]['status'], 'fixed')

    def test_a_new_blocker_in_a_verify_round_must_cite_a_check(self):
        self.reviews['principal-reviewer'] = [report('block', [finding('blocking', check='PR-3')]),
                                              {'results': [{'id': 'F1', 'status': 'fixed', 'note': 'ok'}],
                                               'new_findings': [finding('blocking', title='Feels off'), finding('blocking', check='PR-1', title='New scope')]},
                                              {'results': [{'id': 'F3', 'status': 'fixed', 'note': 'ok'}], 'new_findings': []}]
        self.writer = [{'edits': [{'old_text': 'Looks up', 'new_text': 'Finds'}], 'decisions': []},
                       {'edits': [{'old_text': 'Finds', 'new_text': 'Fetches'}], 'decisions': []}]
        self.run_stage()
        found = {f['title']: (f['status'], f['new_check']) for f in self.record()['findings']}
        self.assertEqual(found['Feels off'], ('advisory', True))
        self.assertEqual(found['New scope'], ('fixed', False))

    def test_owner_questions_go_to_the_ledger_not_the_writer(self):
        question = {'ledger_id': '', 'question': 'How long to keep logs?', 'options': ['30 days'], 'location': 'R1'}
        self.reviews['ethics-reviewer'] = [report(decisions_needed=[question], reason='')]
        self.run_stage()
        self.assertEqual(self.of('designer')[1:], [])
        ledger = json.loads(Path('intent', CHANGE, 'decisions.json').read_text(encoding='utf-8'))['decisions']
        self.assertEqual([(d['id'], d['question']) for d in ledger], [('D1', 'How long to keep logs?')])
        saved = json.loads(Path('intent', CHANGE, 'decisions.json').read_text(encoding='utf-8'))['decisions']
        self.assertEqual([(d['id'], d['status'], d['question']) for d in saved], [('D1', 'open', 'How long to keep logs?')])
        self.assertNotIn('How long to keep logs?', Path('spec', 'spec.md').read_text(encoding='utf-8'))
        self.assertEqual(self.record()['decisions_needed'][0]['reviewer'], 'ethics-reviewer')

    def test_a_build_saves_its_findings_and_scope_allows_them(self):
        subprocess.run(['git', 'init', '-q'], check=True)
        self.reviews['reviewer'] = [report('block', [finding('blocking', check='SEC-1', title='Unescaped')]),
                                    {'results': [{'id': 'F1', 'status': 'fixed', 'note': 'ok'}], 'new_findings': []}]
        self.run_stage('build')
        self.assertEqual(self.record('build')['findings'][0]['status'], 'fixed')
        self.assertIn('changes.diff', self.of('reviewer')[1][1])
        with mock.patch.dict(os.environ, {'HARNESS_BUILD_PATHS': 'app/'}):
            scope.check('build', CHANGE, ['app/main.py', f'intent/{CHANGE}/review/build-findings.json'], b'')
            with self.assertRaises(SystemExit):
                scope.check('build', CHANGE, ['app/main.py', f'intent/{CHANGE}/review/spec-findings.json'], b'')
        scope.check('design', CHANGE, ['spec/spec.md', f'intent/{CHANGE}/review/spec-findings.json'], b'')

class Body(unittest.TestCase):
    def test_the_pr_body_lists_open_blockers_advisories_and_questions_as_plain_text(self):
        record = {'stage': 'spec', 'rounds': 2, 'decisions_needed': [{'question': 'Keep <b>logs</b>?', 'ledger_id': 'D1'}],
                  'findings': [{'id': 'F1', 'reviewer': 'principal-reviewer', 'check': 'PR-3', 'severity': 'blocking', 'title': 'Open | one',
                                'location': 'R1', 'detail': 'd', 'fix': 'f', 'status': 'open', 'raised': 1, 'closed': None},
                               {'id': 'F2', 'reviewer': 'ethics-reviewer', 'check': '', 'severity': 'advisory', 'title': 'Advice',
                                'location': 'R2', 'detail': 'd', 'fix': 'f', 'status': 'advisory', 'raised': 1, 'closed': None}]}
        text = findings.body(findings.parse(json.dumps(record)))
        self.assertIn('0 blocker(s) fixed before this PR opened, 1 still open, 1 advisory.', text)
        self.assertIn('Open \\| one', text)
        self.assertIn('&lt;b>logs', text)
        self.assertIsNone(findings.load('missing.json'))
        with self.assertRaises(ValueError):
            findings.parse(json.dumps({'findings': [{'status': 'maybe'}]}))

if __name__ == '__main__':
    unittest.main()
