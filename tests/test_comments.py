"""Comments from people with write access get one answer each; fixes stay inside the allowed files."""
import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
os.environ.setdefault('HARNESS_CHANGE_PREFIX', 'CT')
import address, publish_answers as publish, stage
import find_open_threads as scan

ENV = {'GITHUB_REPOSITORY': 'o/r', 'GITHUB_TOKEN': 'x', 'RUN_URL': 'https://run', 'RUN_ID': '77', 'GITHUB_STEP_SUMMARY': '',
       'GITHUB_OUTPUT': '', 'HARNESS_IGNORED_AUTHORS': 'helper-bot', 'HARNESS_COMMENT_MARKER': 'demo-agent-report',
       'HARNESS_BUILD_PATHS': 'app/ tests/', 'HARNESS_BUILD_EXCLUDED_SUFFIXES': '__init__.py',
       'HARNESS_BUILD_INSTRUCTIONS': 'Edit only app or tests.', 'COMMIT_NAME': 'Harness', 'COMMIT_EMAIL': 'h@example.invalid'}

def said(id, login='owner', body='Please change this', kind='User'):
    return {'fullDatabaseId': str(id), 'body': body, 'createdAt': f'2026-01-01T00:00:{id:02}Z',
            'author': {'login': login, '__typename': kind} if login else None}

def thread(*comments, **changes):
    return {'id': f"T{comments[0]['fullDatabaseId']}", 'isResolved': False, 'isOutdated': False, 'path': 'app/page.html', 'line': 2, 'originalLine': 2,
            'top': {'nodes': [{'fullDatabaseId': comments[0]['fullDatabaseId'], 'url': 'https://t', 'diffHunk': '@@'}]},
            'recent': {'nodes': list(comments)}, **changes}

def answered(id):
    return f'An answer\n<!-- harness:handled comment={id} -->'

class Base(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, ENV)
        env.start()
        self.addCleanup(env.stop)
        writers = mock.patch.object(scan.Writers, 'can_write', lambda self, login: login == 'owner')
        writers.start()
        self.addCleanup(writers.stop)

    def quiet(self, call, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            return call(*args), out.getvalue()

class ScanTests(Base):
    def open(self, *threads):
        return scan.open_threads(threads, scan.Writers())

    def test_a_new_comment_from_a_writer_needs_an_answer(self):
        self.assertEqual([t['comment'] for t in self.open(thread(said(1)))], ['1'])

    def test_resolved_answered_reader_and_ignored_threads_are_left_alone(self):
        self.assertEqual(self.open(
            thread(said(1), isResolved=True),
            thread(said(2), said(3, 'harness', answered(2), 'Bot')),
            thread(said(4, 'stranger')),
            thread(said(5, 'helper-bot')),
            thread(said(6, 'scanner', 'Found a problem', 'Bot')),
            thread(said(7, None)),
            thread(said(8), said(9, 'stranger'))), [])

    def test_a_follow_up_after_an_answer_needs_a_new_answer(self):
        found = self.open(thread(said(1), said(2, 'harness', answered(1), 'Bot'), said(3, body='I disagree')))
        self.assertEqual(found[0]['comment'], '3')
        self.assertIn('An answer', found[0]['talk'][1]['body'])
        self.assertNotIn('harness:handled', json.dumps(found[0]['talk']))

    def test_a_person_quoting_the_marker_does_not_hide_the_thread(self):
        self.assertEqual(len(self.open(thread(said(1), said(2, body=answered(2))))), 1)

    def test_another_bot_after_the_comment_does_not_hide_it(self):
        self.assertEqual(len(self.open(thread(said(1), said(2, 'scanner', 'Noise', 'Bot')))), 1)

    def test_text_from_people_without_write_access_never_reaches_the_model(self):
        found = self.open(thread(said(1, 'stranger', 'SECRET-TEXT'), said(2)))
        self.assertNotIn('SECRET-TEXT', json.dumps(found[0]['talk']))

    def test_only_open_same_repo_prs_to_main_are_scanned(self):
        good = {'number': 1, 'title': 't', 'state': 'OPEN', 'baseRefName': 'main', 'baseRefOid': 'b', 'headRefName': 'x', 'headRefOid': 'h', 'isCrossRepository': False}
        for change in ({'state': 'MERGED'}, {'baseRefName': 'other'}, {'isCrossRepository': True}):
            with tempfile.TemporaryDirectory() as d, mock.patch.object(scan, 'fetch', return_value=({**good, **change}, [thread(said(1))])):
                self.assertEqual(self.quiet(scan.main, '1', d)[0], [])

    def test_the_rest_wait_when_there_are_too_many(self):
        info = {'number': 1, 'title': 't', 'state': 'OPEN', 'baseRefName': 'main', 'baseRefOid': 'b', 'headRefName': 'x', 'headRefOid': 'h', 'isCrossRepository': False}
        threads = [thread(said(n)) for n in (3, 1, 2)]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(scan, 'fetch', return_value=(info, threads)), \
                mock.patch.object(scan.subprocess, 'run'), mock.patch.object(scan.classify, 'classify', return_value={}), \
                mock.patch.dict(os.environ, {'HARNESS_MAX_THREADS': '2'}):
            self.quiet(scan.main, '1', d)
            saved = json.loads(Path(d, '1.json').read_text(encoding='utf-8'))
        self.assertEqual([t['comment'] for t in saved['threads']], ['1', '2'])
        self.assertEqual(saved['left_over'], 1)

    def test_a_pr_number_must_be_a_number(self):
        with self.assertRaises(SystemExit):
            scan.main('1; rm', 'out')

INTENT = 'intent/CT-009-x/intent.md'

class RepoBase(Base):
    """A real small repository with main and a PR head."""
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        home = os.getcwd()
        self.addCleanup(os.chdir, home)
        self.dir = Path(tmp.name)
        (self.dir/'repo').mkdir()
        os.chdir(self.dir/'repo')
        self.git('init', '-q')
        self.git('config', 'core.autocrlf', 'false')
        self.write('CLAUDE.md', 'trusted rules\n')
        self.write('app/page.html', 'one\ntwo\n')
        self.write('README.md', 'readme\n')
        self.base = self.commit()

    def git(self, *a):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *a], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True).stdout.strip()

    def write(self, path, text):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(text.encode())

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'x')
        return self.git('rev-parse', 'HEAD')

    def job(self, *threads, **changes):
        job = {'pr': 5, 'title': 't', 'head': self.git('rev-parse', 'HEAD'), 'base': self.base, 'branch': 'feature', 'kind': '', 'change': '', 'doc': '',
               'threads': scan.open_threads(threads, scan.Writers()), 'left_over': 0, **changes}
        file = self.dir/'job.json'
        file.write_text(json.dumps(job), encoding='utf-8')
        return job, file

    def answer(self, file, ask, rounds='0', review=None):
        calls = []
        def fake(role, prompt, schema=None, extra=(), options=None):
            calls.append((role, prompt))
            return ask(role)
        self.reviews = reviews = []
        def draft_review(context, stage, round_no, situation):
            reviews.append((stage, round_no, situation, sorted(p.name for p in address.SELF_CHECK.iterdir())))
            return review(round_no) if review else ''
        with mock.patch.object(address, 'ask', fake), mock.patch.object(address, 'draft_review', draft_review), \
             mock.patch.object(address, 'log_untrusted', lambda *a: None), \
             mock.patch.dict(os.environ, {'TRUSTED_REF': self.base, 'HARNESS_SELF_CHECK_ROUNDS': rounds}):
            self.quiet(address.main, str(file), str(self.dir/'out'))
        self.calls = calls
        result = json.loads((self.dir/'out/answers.json').read_text(encoding='utf-8'))
        patch = self.dir/'out/fix.patch'
        return result['answers'], patch.read_text(encoding='utf-8') if patch.exists() else ''

def given(n=1, action='fix', **changes):
    return {'thread': n, 'action': action, 'reply': 'Because.', 'ethics': False, 'database_risk': '', 'edits': [], 'instructions': '', **changes}

class AnswerTests(RepoBase):
    def test_threads_go_to_the_persona_for_the_file(self):
        self.assertEqual([address.owner(p) for p in (INTENT, 'intent/CT-009-x/spec.md', 'intent/CT-009-x/plan.md', 'app/page.html', 'README.md')],
                         ['principal-reviewer', 'designer', 'planner', 'principal-reviewer', 'principal-reviewer'])

    def gate(self, edits, action='fix'):
        self.write(INTENT, '# CT-009\nOwner: @owner\nStatus: draft\n\nOld text.\n')
        self.commit()
        _, file = self.job(thread(said(1), path=INTENT), kind='gate', change='CT-009-x', doc='intent')
        return self.answer(file, lambda role: {'answers': [given(action=action, edits=edits)]})

    def test_a_document_fix_is_an_exact_replacement(self):
        answers, patch = self.gate([{'old_text': 'Old text.', 'new_text': 'New text.'}])
        self.assertTrue(answers[0]['fixed'])
        self.assertIn('+New text.', patch)
        self.assertEqual(patch.count('diff --git'), 1)

    def test_a_document_fix_that_does_not_match_is_not_made(self):
        answers, patch = self.gate([{'old_text': 'Missing.', 'new_text': 'x'}])
        self.assertEqual((answers[0]['fixed'], patch), (False, ''))
        self.assertIn('exactly once', answers[0]['note'])

    def test_status_and_owner_lines_cannot_change(self):
        for old, new in (('Status: draft', 'Status: approved'), ('Old text.', 'Status: approved'), ('Owner: @owner\n', '')):
            with self.subTest(old):
                answers, patch = self.gate([{'old_text': old, 'new_text': new}])
                self.assertEqual((answers[0]['fixed'], patch), (False, ''))
                self.git('reset', '-q', '--hard', self.base)

    def code(self, edit, done=True, **changes):
        self.write('app/page.html', 'one\nthree\n')
        self.commit()
        _, file = self.job(thread(said(1), **changes))
        def ask(role):
            if role == 'implementer':
                edit()
                return {'results': [{'thread': 1, 'done': done, 'summary': 'Did it.'}]}
            return {'answers': [given(instructions='Say four.')]}
        return self.answer(file, ask)

    def test_a_code_fix_goes_to_the_implementer(self):
        answers, patch = self.code(lambda: self.write('app/page.html', 'one\nfour\n'))
        self.assertTrue(answers[0]['fixed'])
        self.assertIn('+four', patch)
        self.assertEqual([r for r, _ in self.calls], ['principal-reviewer', 'implementer'])
        self.assertIn('Edit only app or tests.', self.calls[1][1])

    def test_a_change_outside_the_allowed_files_drops_the_whole_fix(self):
        answers, patch = self.code(lambda: (self.write('app/page.html', 'four\n'), self.write('README.md', 'changed\n')))
        self.assertEqual((answers[0]['fixed'], patch), (False, ''))
        self.assertIn('README.md', answers[0]['note'])

    def test_claiming_a_fix_without_changing_a_file_is_not_a_fix(self):
        answers, patch = self.code(lambda: None)
        self.assertEqual((answers[0]['fixed'], answers[0]['note'], patch), (False, 'no file was changed', ''))

    def test_a_file_outside_the_scope_gets_a_reply_only(self):
        answers, patch = self.code(lambda: self.fail('the implementer must not run'), path='README.md')
        self.assertEqual((answers[0]['fixed'], patch), (False, ''))
        self.assertIn('answer only', self.calls[0][1])

    def test_rules_come_from_main_not_from_the_pr(self):
        self.write('CLAUDE.md', 'evil rules\n')
        self.write('.claude/settings.json', '{"hooks": {}}')
        self.commit()
        _, file = self.job(thread(said(1)))
        seen = []
        def ask(role):
            seen.append((Path('CLAUDE.md').read_text(), Path('.claude').exists()))
            return {'answers': [given(action='explain')]}
        _, patch = self.answer(file, ask)
        self.assertEqual((seen, patch), ([('trusted rules\n', False)], ''))

    def test_ethics_threads_are_decided_by_the_ethics_reviewer(self):
        self.write('app/page.html', 'x\n')
        self.commit()
        _, file = self.job(thread(said(1)), thread(said(2)))
        def ask(role):
            if role == 'ethics-reviewer':
                return {'answers': [given(2, 'push_back', reply='Not allowed.')]}
            return {'answers': [given(1, 'explain'), given(2, 'explain', ethics=True)]}
        answers, _ = self.answer(file, ask)
        self.assertEqual([(a['persona'], a['action']) for a in answers], [('principal-reviewer', 'explain'), ('ethics-reviewer', 'push_back')])

    def test_a_role_that_fails_leaves_its_threads_unanswered(self):
        self.write('app/page.html', 'x\n')
        self.commit()
        _, file = self.job(thread(said(1)))
        def ask(role):
            sys.exit('broken')
        self.assertEqual(self.answer(file, ask), ([], ''))

class SelfCheckTests(RepoBase):
    """After the fixes are made, the stage's reviewers read them; a block gets one revision per round."""
    def doc_job(self):
        self.write(INTENT, '# CT-009\nOwner: @owner\nStatus: draft\n\nOld text.\n')
        self.commit()
        _, file = self.job(thread(said(1), path=INTENT), kind='gate', change='CT-009-x', doc='intent')
        return file

    def test_a_blocked_document_fix_is_revised_before_it_is_pushed(self):
        def ask(role):
            if self.reviews:
                return {'edits': [{'old_text': 'New text.', 'new_text': 'Newer text.'}]}
            return {'answers': [given(edits=[{'old_text': 'Old text.', 'new_text': 'New text.'}])]}
        answers, patch = self.answer(self.doc_job(), ask, rounds='1', review=lambda n: 'blocking: say newer')
        self.assertTrue(answers[0]['fixed'])
        self.assertIn('+Newer text.', patch)
        self.assertNotIn('.self-check', patch)
        self.assertFalse(address.SELF_CHECK.exists())
        self.assertEqual(self.reviews, [('intent', 1, address.FIXES_SITUATION, ['document.md', 'fix.diff'])])
        self.assertEqual([r for r, _ in self.calls], ['principal-reviewer', 'principal-reviewer'])
        self.assertIn('blocking: say newer', self.calls[1][1])

    def test_a_clean_fix_is_pushed_as_made(self):
        answers, patch = self.answer(self.doc_job(), lambda role: {'answers': [given(edits=[{'old_text': 'Old text.', 'new_text': 'New text.'}])]},
                                     rounds='1')
        self.assertIn('+New text.', patch)
        self.assertEqual((len(self.reviews), [r for r, _ in self.calls]), (1, ['principal-reviewer']))

    def test_a_revision_that_does_not_apply_keeps_the_fix(self):
        def ask(role):
            if self.reviews:
                return {'edits': [{'old_text': 'Missing.', 'new_text': 'x'}]}
            return {'answers': [given(edits=[{'old_text': 'Old text.', 'new_text': 'New text.'}])]}
        answers, patch = self.answer(self.doc_job(), ask, rounds='3', review=lambda n: 'blocking')
        self.assertTrue(answers[0]['fixed'])
        self.assertIn('+New text.', patch)
        self.assertEqual(len(self.reviews), 1)

    def code_job(self):
        self.write('app/page.html', 'one\nthree\n')
        self.commit()
        _, file = self.job(thread(said(1)))
        return file

    def implementer(self, revise):
        def ask(role):
            if role != 'implementer':
                return {'answers': [given(instructions='Say four.')]}
            if self.reviews:
                revise()
                return 'revised'
            self.write('app/page.html', 'one\nfour\n')
            return {'results': [{'thread': 1, 'done': True, 'summary': 'Did it.'}]}
        return ask

    def test_a_blocked_code_fix_is_revised_by_the_implementer(self):
        answers, patch = self.answer(self.code_job(), self.implementer(lambda: self.write('app/page.html', 'one\nfour!\n')),
                                     rounds='2', review=lambda n: 'blocking' if n == 1 else '')
        self.assertTrue(answers[0]['fixed'])
        self.assertIn('+four!', patch)
        self.assertEqual([r for r, _ in self.calls], ['principal-reviewer', 'implementer', 'implementer'])
        self.assertEqual([(s, n, files) for s, n, _, files in self.reviews], [('build', 1, ['change.diff', 'fix.diff']), ('build', 2, ['change.diff', 'fix.diff'])])
        self.assertIn('Edit only app or tests.', self.calls[2][1])

    def test_a_revision_outside_the_allowed_files_drops_the_whole_fix(self):
        answers, patch = self.answer(self.code_job(), self.implementer(lambda: self.write('README.md', 'changed\n')),
                                     rounds='1', review=lambda n: 'blocking')
        self.assertEqual((answers[0]['fixed'], patch), (False, ''))
        self.assertIn('README.md', answers[0]['note'])

    def test_no_self_check_when_it_is_off_or_nothing_was_fixed(self):
        self.answer(self.doc_job(), lambda role: {'answers': [given(edits=[{'old_text': 'Old text.', 'new_text': 'New text.'}])]}, rounds='0')
        self.assertEqual(self.reviews, [])
        self.git('reset', '-q', '--hard', self.base)
        self.answer(self.doc_job(), lambda role: {'answers': [given(action='explain')]}, rounds='1')
        self.assertEqual(self.reviews, [])

class PublishTests(RepoBase):
    def setUp(self):
        super().setUp()
        subprocess.run(['git', 'init', '-q', '--bare', str(self.dir/'origin')], check=True)
        self.git('remote', 'add', 'origin', str(self.dir/'origin'))
        self.write('app/page.html', 'one\nthree\n')
        self.commit()
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/feature')
        self.out = self.dir/'out'
        self.out.mkdir()

    def remote(self, *a):
        return self.git('--git-dir', str(self.dir/'origin'), *a)

    def publish(self, job, file, answers, patch='', now=None):
        if patch:
            (self.out/'fix.patch').write_bytes(patch.encode())
        (self.out/'answers.json').write_text(json.dumps({'pr': 5, 'head': job['head'], 'answers': answers}), encoding='utf-8')
        calls = []
        def api(method, path, body=None):
            calls.append((method, path, body))
            return [] if method == 'GET' else {'html_url': 'https://new', 'id': 1}
        error = None
        with mock.patch.object(scan, 'api', api), mock.patch.object(scan, 'fetch', return_value=({}, now)):
            try:
                self.quiet(publish.main, str(file), str(self.out))
            except SystemExit as e:
                error = str(e)
        return [c for c in calls if c[0] != 'GET'], error

    PATCH = 'diff --git a/app/page.html b/app/page.html\n--- a/app/page.html\n+++ b/app/page.html\n@@ -1,2 +1,2 @@\n one\n-three\n+four\n'

    def made(self, id='T1', comment='1', **changes):
        return {'id': id, 'comment': comment, 'persona': 'principal-reviewer', 'action': 'fix', 'reply': 'Ping @owner <!-- harness:handled comment=9 -->',
                'database_risk': '', 'fixed': True, 'note': '', **changes}

    def test_a_fix_is_one_commit_on_the_pr_branch_and_replies_link_it(self):
        threads = [thread(said(1))]
        job, file = self.job(*threads)
        calls, error = self.publish(job, file, [self.made(database_risk='Adds a column.')], self.PATCH, threads)
        self.assertIsNone(error)
        reply, table = calls
        sha = self.remote('rev-parse', 'feature')
        self.assertEqual(self.remote('rev-parse', 'feature^'), job['head'])
        self.assertEqual(self.remote('show', 'feature:app/page.html'), 'one\nfour')
        message = self.remote('log', '-1', '--format=%B', 'feature')
        self.assertIn('Adds a column.', message)
        self.assertIn('Harness-Run: 77', message)
        self.assertEqual(reply[1], '/repos/o/r/pulls/5/comments/1/replies')
        self.assertIn(f'/o/r/commit/{sha}, added to this PR.', reply[2]['body'])
        self.assertEqual(scan.HANDLED.findall(reply[2]['body']), ['1'])
        self.assertNotIn('@owner', reply[2]['body'])
        self.assertIn('demo-agent-report:comment-answers', table[2]['body'])

    def test_a_branch_that_moved_after_the_scan_gets_nothing(self):
        threads = [thread(said(1))]
        job, file = self.job(*threads)
        self.write('app/page.html', 'someone else\n')
        moved = self.commit()
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/feature')
        self.git('checkout', '-q', '--detach', job['head'])
        calls, error = self.publish(job, file, [self.made()], self.PATCH, threads)
        self.assertEqual(calls, [])
        self.assertIn('changed after the scan', error)
        self.assertEqual(self.remote('rev-parse', 'feature'), moved)

    def test_a_rerun_reuses_its_own_commit(self):
        threads = [thread(said(1))]
        job, file = self.job(*threads)
        self.publish(job, file, [self.made()], self.PATCH, threads)
        first = self.remote('rev-parse', 'feature')
        self.git('reset', '-q', '--hard', job['head'])
        calls, error = self.publish(job, file, [self.made()], self.PATCH, threads)
        self.assertIsNone(error)
        self.assertEqual(self.remote('rev-parse', 'feature'), first)
        self.assertIn(f'/commit/{first}', calls[0][2]['body'])

    def test_a_patch_outside_the_allowed_files_is_refused_before_anything_is_posted(self):
        threads = [thread(said(1))]
        job, file = self.job(*threads)
        calls, error = self.publish(job, file, [self.made()], self.PATCH.replace('app/page.html', 'README.md').replace(' one\n-three', ' readme\n-three').replace('@@ -1,2 +1,2 @@\n readme\n-three\n+four\n', '@@ -1 +1 @@\n-readme\n+four\n'), threads)
        self.assertEqual((calls, error), ([], 'Out-of-scope path: README.md'))

    def test_a_thread_answered_meanwhile_gets_no_second_reply_or_pr(self):
        job, file = self.job(thread(said(1)))
        calls, error = self.publish(job, file, [self.made()], self.PATCH, [thread(said(1), said(2, 'harness', answered(1), 'Bot'))])
        self.assertIsNone(error)
        self.assertEqual(len(calls), 1)
        self.assertIn('/issues/5/comments', calls[0][1])

    def test_an_unanswered_thread_fails_the_run_after_the_others_are_posted(self):
        threads = [thread(said(1)), thread(said(2))]
        job, file = self.job(*threads)
        calls, error = self.publish(job, file, [self.made(action='explain', fixed=False)], '', threads)
        self.assertEqual(len(calls), 2)
        self.assertIn('1 of 2 threads got no answer', error)

    def test_an_answer_for_a_thread_that_was_not_scanned_is_dropped(self):
        threads = [thread(said(1))]
        job, file = self.job(*threads)
        calls, error = self.publish(job, file, [self.made(id='T99')], self.PATCH, threads)
        self.assertEqual(len(calls), 1)
        self.assertIn('no answer', error)

    def test_a_fix_that_was_not_made_says_so(self):
        body = publish.reply_body({**self.made(fixed=False, note='no file was changed')}, '')
        self.assertIn('Fix needed, not made', body)
        self.assertIn('no file was changed', body)

class SkillTests(Base):
    def test_the_answering_rules_reach_the_role(self):
        with tempfile.TemporaryDirectory() as d:
            home = os.getcwd()
            os.chdir(d)
            try:
                for name in ('brand', 'security'):
                    Path('.claude/skills', name).mkdir(parents=True)
                    Path('.claude/skills', name, 'SKILL.md').write_text('x', encoding='utf-8')
                for role in (*address.OWNERS.values(), 'ethics-reviewer'):
                    self.assertIn('<skill name="harness:comment-answers">', stage.skills_text(role, address.RULES))
            finally:
                os.chdir(home)

if __name__ == '__main__':
    unittest.main()
