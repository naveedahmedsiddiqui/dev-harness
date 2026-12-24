"""Owner hold: which PRs wait for the owner, which merge by themselves, and that doubt holds."""
import contextlib, io, json, os, sys, tempfile, unittest, urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
import owner_hold, rulings

SHA, OLD, T1, T2, T3 = 'a'*40, 'b'*40, '2026-12-24T10:00:00Z', '2026-12-24T11:00:00Z', '2026-12-24T12:00:00Z'
LABEL = 'needs owner'
QUESTION = {'ledger_id': '', 'question': 'Who may see it?', 'options': [], 'location': 'spec.md'}

class GitHub:
    """The few API answers owner_hold.py reads, and what it wrote."""
    def __init__(self, labels=(), events=(), files=('app/a.ts',), runs=(), jobs=(), graphql_errors=(), **pr):
        self.labels, self.events, self.files = list(labels), list(events), list(files)
        self.runs, self.jobs, self.graphql_errors, self.wrote = list(runs), list(jobs), list(graphql_errors), []
        self.pr = {'state': 'open', 'draft': False, 'auto_merge': None, 'node_id': 'PR_1',
                   'head': {'sha': SHA, 'repo': {'full_name': 'o/r'}}, **pr}

    def __call__(self, method, path, body=None):
        if method == 'POST':
            self.wrote.append((path, body))
            if path.endswith('/labels'):
                self.labels += body['labels']
            return {'errors': [{'message': m} for m in self.graphql_errors]} if path == '/graphql' and self.graphql_errors else {}
        first = path.endswith('&page=1')
        if '/collaborators/' in path:
            return {'permission': {'owner': 'admin', 'bot': 'write'}.get(path.split('/')[-2], 'read')}
        if '/labels?' in path:
            return [{'name': n} for n in self.labels] if first else []
        if '/events?' in path:
            return self.events if first else []
        if '/files?' in path:
            page = int(path.rsplit('=', 1)[1])
            return [f if isinstance(f, dict) else {'filename': f} for f in self.files[(page-1)*100:page*100]]
        if '/runs?' in path:
            return {'workflow_runs': self.runs}
        if '/jobs?' in path:
            return {'jobs': self.jobs}
        if path == '/repos/o/r/pulls/7':
            return self.pr
        raise AssertionError(path)

def off(who, when, name=LABEL, kind='User'):
    return {'event': 'unlabeled', 'label': {'name': name}, 'created_at': when, 'actor': {'login': who, 'type': kind}}

class Base(unittest.TestCase):
    def run_it(self, github, command, *args, **env):
        settings = {'GITHUB_REPOSITORY': 'o/r', 'HARNESS_OWNER_LABEL': LABEL, 'HARNESS_IGNORED_AUTHORS': 'bot',
                    'HARNESS_PROTECTED_PATHS': '.github/ CLAUDE.md', 'HEAD_SHA': SHA, 'REVIEWED': 'true',
                    'REPORTED_AT': T2, 'DECISIONS_RESULT': 'success', **env}
        out = io.StringIO()
        with mock.patch.dict(os.environ, settings), mock.patch.object(owner_hold, 'api', github), \
                mock.patch.object(rulings, 'api', github), mock.patch.object(owner_hold.time, 'sleep'), contextlib.redirect_stdout(out):
            try:
                getattr(owner_hold, command)('7', *args)
                return '', out.getvalue()
            except SystemExit as e:
                return str(e), out.getvalue()

class Check(Base):
    def check(self, github, *questions, reports=True, **env):
        with tempfile.TemporaryDirectory() as d:
            if reports:
                folder = Path(d, '0', 'build')
                folder.mkdir(parents=True)
                (folder/'reviewer.json').write_text(json.dumps({'decisions_needed': list(questions)}), encoding='utf-8')
                # Neither is a reviewer's report.
                (folder/'reviewer.usage.json').write_text('{}', encoding='utf-8')
                (folder/'_rulings.json').write_text('[]', encoding='utf-8')
            return self.run_it(github, 'check', d, **env)

    def test_nothing_for_the_owner_passes(self):
        g = GitHub(labels=['bug'])
        self.assertEqual(self.check(g)[0], '')
        self.assertEqual(g.wrote, [])

    def test_a_question_adds_the_label_and_fails(self):
        g = GitHub()
        why, out = self.check(g, QUESTION)
        self.assertIn('waits until the owner', why)
        self.assertIn('reviewer: Who may see it?', out)
        self.assertEqual(g.labels, [LABEL])

    def test_an_open_ledger_decision_adds_the_label(self):
        for result in ('failure', 'cancelled', ''):
            g = GitHub()
            self.assertTrue(self.check(g, DECISIONS_RESULT=result)[0])
            self.assertEqual(g.labels, [LABEL])
        self.assertEqual(self.check(GitHub(), DECISIONS_RESULT='skipped')[0], '')

    def test_the_label_alone_fails_whatever_its_case_and_without_a_review(self):
        self.assertTrue(self.check(GitHub(labels=['Needs Owner']))[0])
        self.assertTrue(self.check(GitHub(labels=[LABEL]), REVIEWED='false', reports=False)[0])

    def test_an_unreviewed_pr_without_the_label_passes(self):
        self.assertEqual(self.check(GitHub(), REVIEWED='false', reports=False)[0], '')

    def test_doubt_fails(self):
        self.assertIn('no reports', self.check(GitHub(), reports=False)[0])
        self.assertIn('no reports', self.check(GitHub(), REPORTED_AT='')[0])
        self.assertIn('newer commit', self.check(GitHub(), HEAD_SHA=OLD)[0])
        for bad in ('', ' ', 'a,b', 'x'*51):
            self.assertIn('HARNESS_OWNER_LABEL', self.check(GitHub(), HARNESS_OWNER_LABEL=bad)[0])

    def test_an_api_error_is_not_a_pass(self):
        def broken(*_):
            raise urllib.error.URLError('down')
        with self.assertRaises(urllib.error.URLError):
            self.check(broken)

    def test_the_owner_taking_the_label_off_answers_this_reviews_questions_only(self):
        self.assertEqual(self.check(GitHub(events=[off('owner', T3)]), QUESTION)[0], '')
        g = GitHub(events=[off('owner', T1)])  # before this review's reports
        self.assertTrue(self.check(g, QUESTION)[0])
        self.assertEqual(g.labels, [LABEL])

    def test_the_owner_adding_it_again_still_holds(self):
        self.assertTrue(self.check(GitHub(labels=[LABEL], events=[off('owner', T3)]), QUESTION)[0])

    def test_anyone_else_taking_it_off_puts_it_back(self):
        for event in (off('bot', T3), off('reader', T3), off('github-actions[bot]', T3, kind='Bot'), off('owner', T3) | {'actor': None}):
            for questions in ((), (QUESTION,)):
                g = GitHub(events=[off('owner', T1), event])
                self.assertTrue(self.check(g, *questions)[0])
                self.assertEqual(g.labels, [LABEL])
        self.assertEqual(self.check(GitHub(events=[off('bot', T1), off('owner', T3)]))[0], '')
        self.assertEqual(self.check(GitHub(events=[off('bot', T3, name='bug')]))[0], '')

    def test_auto_merge_on_a_protected_change_fails(self):
        self.assertIn('Auto-merge is on', self.check(GitHub(files=['.github/x.yml'], auto_merge={'merge_method': 'merge'}))[0])
        self.assertEqual(self.check(GitHub(files=['.github/x.yml']))[0], '')

    def test_a_question_cannot_print_a_workflow_command(self):
        _, out = self.check(GitHub(), {**QUESTION, 'question': 'x\n::error::y'})
        self.assertFalse([line for line in out.splitlines() if line.startswith('::')])

class Recheck(Base):
    def recheck(self, github):
        return self.run_it(github, 'recheck', 'intent-review.yml')

    def github(self, conclusion='success', labels=(LABEL,), run='completed', job='completed', **more):
        return GitHub(labels=labels, runs=[{'id': 5, 'status': run, 'html_url': 'u'}],
                      jobs=[{'id': 8, 'name': 'review / assess', 'status': 'completed', 'conclusion': 'success', 'html_url': 'u'},
                            {'id': 9, 'name': 'review / Owner hold', 'status': job, 'conclusion': conclusion, 'html_url': 'u'}], **more)

    def test_runs_the_check_again_when_it_no_longer_matches(self):
        for conclusion, labels in (('success', [LABEL]), ('failure', []), ('cancelled', [])):
            g = self.github(conclusion, labels)
            self.assertEqual(self.recheck(g)[0], '')
            self.assertEqual([p for p, _ in g.wrote], ['/repos/o/r/actions/jobs/9/rerun'])

    def test_leaves_a_matching_or_coming_check_alone(self):
        for g in (self.github('failure'), self.github('success', []), self.github(run='in_progress', job='queued'),
                  self.github(state='closed'), GitHub(labels=[LABEL])):
            self.assertEqual(self.recheck(g)[0], '')
            self.assertEqual(g.wrote, [])

    def test_a_run_that_does_not_end_or_has_no_such_job_fails(self):
        with mock.patch.object(owner_hold, 'WAIT_SECONDS', -1):
            self.assertIn('has not finished', self.recheck(self.github(run='in_progress'))[0])
        g = self.github()
        g.jobs = g.jobs[:1]
        self.assertIn('has no Owner hold job', self.recheck(g)[0])

class Automerge(Base):
    def wrote(self, github, error=''):
        why, _ = self.run_it(github, 'automerge')
        self.assertIn(error, why)
        self.assertEqual(bool(why), bool(error))
        return [b['query'].split('{ ')[1].split('(')[0] if p == '/graphql' else p for p, b in github.wrote]

    def test_turns_it_on_once(self):
        self.assertEqual(self.wrote(GitHub()), ['enablePullRequestAutoMerge'])
        self.assertEqual(self.wrote(GitHub(auto_merge={'merge_method': 'merge'})), [])

    def test_not_for_drafts_forks_or_closed_prs(self):
        for pr in ({'draft': True}, {'state': 'closed'}, {'head': {'sha': SHA, 'repo': {'full_name': 'x/r'}}}, {'head': {'sha': SHA, 'repo': None}}):
            self.assertEqual(self.wrote(GitHub(**pr)), [])

    def test_a_protected_path_gets_the_label_instead(self):
        for files in (['app/a.ts', '.github/workflows/x.yml'], ['CLAUDE.md'], [{'filename': 'x', 'previous_filename': '.github/x'}],
                      ['app/a.ts']*100 + ['CLAUDE.md'], ['app/a.ts']*3000):
            self.assertEqual(self.wrote(GitHub(files=files)), ['/repos/o/r/issues/7/labels'])
        self.assertEqual(self.wrote(GitHub(files=['app/CLAUDE.md', 'CLAUDE.md.txt', 'x/.github/y'])), ['enablePullRequestAutoMerge'])

    def test_a_later_push_to_a_protected_path_turns_it_off(self):
        self.assertEqual(self.wrote(GitHub(files=['CLAUDE.md'], auto_merge={'merge_method': 'merge'})),
                         ['disablePullRequestAutoMerge', '/repos/o/r/issues/7/labels'])

    def test_a_refusal_from_github_is_loud(self):
        self.wrote(GitHub(graphql_errors=['Auto merge is not allowed']), 'Auto merge is not allowed')

class Workflows(unittest.TestCase):
    review = (ROOT / '.github/workflows/intent-review.yml').read_text(encoding='utf-8')
    hold = (ROOT / '.github/workflows/owner-hold.yml').read_text(encoding='utf-8')

    def test_the_job_name_is_the_one_recheck_looks_for(self):
        self.assertIn(f'\n    name: {owner_hold.JOB}\n', self.review)

    def test_it_is_off_unless_the_project_names_a_label(self):
        self.assertIn("if: always() && inputs.owner-label != ''", self.review)
        self.assertRegex(self.review, r"owner-label:\n.*\n        type: string\n        default: ''")

    def test_the_privileged_workflow_never_checks_out_the_pr(self):
        self.assertNotIn('pull_request.head.sha', self.hold)
        self.assertEqual(self.hold.count('actions/checkout@v4'), self.hold.count('repository: ${{ inputs.harness-repository }}'))

if __name__ == '__main__':
    unittest.main()
