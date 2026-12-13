"""Owner rulings: which PR comments count, how reviewers get them, and how a finding cites one."""
import contextlib, io, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
sys.path.insert(0, str(ROOT / 'tests'))
import rulings, stage, summarize_reviews as sr
from test_reviews import Base, finding, report

URL = 'https://github.com/o/r/pull/33#issuecomment-1'

def comment(body, login='owner', kind='User', number=1):
    return {'body': body, 'user': {'login': login, 'type': kind},
            'html_url': f'https://github.com/o/r/pull/33#issuecomment-{number}', 'updated_at': '2026-12-13T22:00:00Z'}

def authors(pr_author='bot', levels=None, ignored=''):
    levels = levels or {'owner': 'admin', 'dev': 'write', 'reader': 'read', 'bot': 'write'}
    with mock.patch.dict(os.environ, {'HARNESS_IGNORED_AUTHORS': ignored}):
        return rulings.Authors(pr_author, lambda login: levels.get(login, 'none'))

class WhoMayRule(unittest.TestCase):
    def test_writers_other_than_the_pr_author_rule(self):
        a = authors()
        self.assertEqual(rulings.ruling(comment('Ruling: Cloud Run stays, the gates use it.'), a)['text'], 'Cloud Run stays, the gates use it.')
        self.assertIsNotNone(rulings.ruling(comment('  ruling:  keep it, because X', 'dev'), a))

    def test_others_do_not(self):
        a = authors(ignored='claudebot')
        for c in (comment('Ruling: yes', 'reader'), comment('Ruling: yes', 'stranger'), comment('Ruling: yes', 'bot'),
                  comment('Ruling: yes', 'claudebot'), comment('Ruling: yes', 'github-actions[bot]', 'Bot'),
                  comment('Ruling: yes', None, 'User') | {'user': None}):
            with self.subTest(c=c['user']):
                self.assertIsNone(rulings.ruling(c, a))

    def test_only_comments_that_start_with_the_prefix(self):
        a = authors()
        for body in ('I think a Ruling: is needed', 'Ruling:', 'Ruling:   ', 'Rule: keep it', '', None, 'Ruling - keep it'):
            with self.subTest(body=body):
                self.assertIsNone(rulings.ruling(comment(body), a))

    def test_long_text_is_cut(self):
        self.assertEqual(len(rulings.ruling(comment('Ruling: ' + 'x'*5000), authors())['text']), rulings.MAX_TEXT)

class Collect(unittest.TestCase):
    def test_saves_only_rulings(self):
        pages = {'/repos/o/r/pulls/33': {'user': {'login': 'bot'}},
                 '/repos/o/r/issues/33/comments?per_page=100&page=1': [comment('Ruling: keep Cloud Run, because the gates use it.'),
                                                                    comment('Looks good'), comment('Ruling: mine', 'bot', number=2)],
                 '/repos/o/r/collaborators/owner/permission': {'permission': 'admin'},
                 '/repos/o/r/collaborators/bot/permission': {'permission': 'write'}}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {'GITHUB_REPOSITORY': 'o/r'}), \
                mock.patch.object(rulings, 'api', lambda method, path, body=None: pages[path]), contextlib.redirect_stdout(io.StringIO()):
            out = Path(d, 'rulings.json')
            rulings.collect('33', out)
            saved = rulings.load(out)
        self.assertEqual([(r['author'], r['url']) for r in saved], [('owner', URL)])

    def test_missing_file_means_none_and_bad_file_stops(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(rulings.load(Path(d, 'none.json')), [])
            Path(d, 'bad.json').write_text('{"url": 1}', encoding='utf-8')
            with self.assertRaises(SystemExit):
                rulings.load(Path(d, 'bad.json'))

class Rerun(unittest.TestCase):
    def run_it(self, comment_body, runs, state='open'):
        calls = []
        def api(method, path, body=None):
            calls.append((method, path))
            if path == '/repos/o/r/pulls/33':
                return {'user': {'login': 'bot'}, 'state': state, 'head': {'sha': 'abc123'}}
            if path == '/repos/o/r/issues/comments/7':
                return comment(comment_body)
            if path.endswith('/permission'):
                return {'permission': 'admin'}
            if '/runs?' in path:
                return {'workflow_runs': runs.pop(0) if len(runs) > 1 else runs[0]}
            return None
        with mock.patch.dict(os.environ, {'GITHUB_REPOSITORY': 'o/r', 'HARNESS_IGNORED_AUTHORS': ''}), \
                mock.patch.object(rulings, 'api', api), mock.patch.object(rulings.time, 'sleep', lambda s: None), \
                contextlib.redirect_stdout(io.StringIO()):
            rulings.rerun('33', '7', 'intent-review.yml')
        return calls

    def test_reruns_the_latest_review_once_it_finishes(self):
        running = [{'id': 9, 'status': 'in_progress', 'html_url': 'u'}]
        done = [{'id': 9, 'status': 'completed', 'html_url': 'u'}]
        calls = self.run_it('Ruling: keep it, because X', [running, done])
        self.assertIn(('POST', '/repos/o/r/actions/runs/9/rerun'), calls)
        self.assertIn('head_sha=abc123', [p for m, p in calls if '/runs?' in p][0])

    def test_nothing_for_other_comments_or_closed_prs(self):
        done = [{'id': 9, 'status': 'completed', 'html_url': 'u'}]
        for body, state in (('Thanks', 'open'), ('Ruling: keep it', 'closed')):
            with self.subTest(body=body, state=state):
                calls = self.run_it(body, [done], state)
                self.assertFalse([c for c in calls if c[0] == 'POST'])

    def test_bad_workflow_name_stops(self):
        with self.assertRaises(SystemExit):
            rulings.rerun('33', '7', '../evil.yml')

class Reports(Base):
    def test_a_cited_ruling_must_be_listed_linked_and_advisory(self):
        ok = sr.check_report(report('concerns', [finding(ruling=URL, proposed='Cloud Run, because of the gates.')]), 'reviewer', 'product', {URL})
        self.assertEqual((ok['findings'][0]['ruling'], ok['findings'][0]['proposed']), (URL, 'Cloud Run, because of the gates.'))
        for bad, known in ((finding(ruling='https://github.com/o/r/pull/33#issuecomment-2'), {URL}),
                           (finding(ruling='javascript:alert(1)'), None),
                           (finding('blocking', ruling=URL), {URL}),
                           (finding(proposed=3), None)):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    sr.check_report(report('concerns', [bad]), 'reviewer', 'product', known)

    def test_old_reports_without_the_fields_still_load(self):
        self.assertEqual(sr.check_report(report('concerns', [finding()]), 'reviewer', 'build')['findings'][0]['proposed'], '')

    def test_report_and_summary_show_the_proposal_and_ruling(self):
        self.save('product', 'ethics-reviewer', report())
        self.save('product', 'principal-reviewer', report('concerns', [finding(title='Hosting has no alternatives', ruling=URL, proposed='Keep Cloud Run.')]))
        reports = sr.load_reports('product', 'out')
        text = sr.report_markdown(reports['principal-reviewer'])
        self.assertIn('**Proposed:** Keep Cloud Run.', text)
        self.assertIn(f'**Owner ruling:** {URL}', text)
        summary = sr.summary_markdown('product', reports)
        self.assertIn('check passes', summary)
        self.assertIn(f'- principal-reviewer: Hosting has no alternatives, cleared by [this ruling]({URL})', summary)

class RulingRecord(Base):
    def test_every_ruling_read_is_listed_even_when_no_finding_cites_it(self):
        self.save('product', 'ethics-reviewer', report())
        self.save('product', 'principal-reviewer', report())
        Path('out/product/_rulings.json').write_text(json.dumps([{'url': URL, 'author': 'owner'}]), encoding='utf-8')
        failure, _ = self.run_quiet(sr.main, 'product', 'out')
        self.assertIsNone(failure)
        text = self.summary.read_text(encoding='utf-8')
        self.assertIn(f'- [Ruling by owner]({URL}): no finding cites it.', text)

    def test_a_cited_ruling_names_what_it_clears(self):
        reports = {'principal-reviewer': sr.check_report(report('concerns', [finding(title='Hosting has no alternatives', ruling=URL)]), 'principal-reviewer', 'product')}
        text = sr.summary_markdown('product', reports, rulings=[{'url': URL, 'author': 'owner'}])
        self.assertIn(f'- [Ruling by owner]({URL}): clears principal-reviewer: Hosting has no alternatives', text)
        self.assertNotIn('Owner rulings applied', text)

    def test_bad_saved_rulings_are_ignored(self):
        Path('out/product').mkdir(parents=True)
        for value in ('{', '{}', json.dumps([{'url': 'javascript:x', 'author': 'a'}, {'url': URL}])):
            with self.subTest(value=value):
                Path('out/product/_rulings.json').write_text(value, encoding='utf-8')
                self.assertEqual(sr.load_rulings('product', 'out'), [])

class StageReview(Base):
    def test_reviewers_get_the_rulings_and_may_cite_only_those(self):
        Path('ev').mkdir()
        Path('ev/rulings.json').write_text(json.dumps([{'url': URL, 'author': 'owner', 'text': 'Keep Cloud Run, because the gates use it.'}]), encoding='utf-8')
        from test_reviews import write_product
        write_product()
        seen = []
        replies = {'ethics-reviewer': report(),
                   'principal-reviewer': report('concerns', [finding(ruling='https://github.com/o/r/pull/33#issuecomment-99')])}
        def ask(role, prompt, schema, options=None):
            seen.append(prompt)
            return replies[role]
        with mock.patch.object(stage, 'ask', ask), mock.patch.dict(os.environ, {'HARNESS_CHANGE_PREFIX': 'CT', 'EVIDENCE': 'ev'}):
            failure, _ = self.run_quiet(stage.review, 'Context. ', 'intent')
        self.assertIn(f'<ruling url="{URL}" author="owner">', seen[0])
        self.assertIn('Keep Cloud Run', seen[1])
        self.assertIn('No report from principal-reviewer', failure)
        self.assertEqual(json.loads(Path('out/intent/_rulings.json').read_text(encoding='utf-8')), [{'url': URL, 'author': 'owner'}])

if __name__ == '__main__':
    unittest.main()
