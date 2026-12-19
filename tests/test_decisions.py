"""The decisions ledger: owner questions by id, rulings recorded into it, and the Owner decisions check."""
import base64, contextlib, io, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
sys.path.insert(0, str(ROOT / 'tests'))
import decisions, rulings, scope, stage, summarize_reviews as sr
from test_reviews import finding, report, write_product

CHANGE = 'CT-001-status'

def item(ident='D1', status='open', **changes):
    value = {'id': ident, 'question': f'Question {ident}?', 'options': ['A', 'B'], 'status': status}
    if status in ('ruled', 'deferred'):
        value.update(ruling='Take A.', ruled_by='owner', link='https://github.com/o/r/pull/1#issuecomment-1')
    return {**value, **changes}

class InFolder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = os.getcwd()
        self.addCleanup(os.chdir, home)
        os.chdir(tmp.name)
        env = mock.patch.dict(os.environ, {'HARNESS_CHANGE_PREFIX': 'CT'})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('GITHUB_STEP_SUMMARY', None)
        write_product()
        Path('intent', CHANGE).mkdir(parents=True)

    def ledger(self, entries, folder=CHANGE):
        Path('intent', folder, 'decisions.json').write_text(json.dumps({'decisions': entries}), encoding='utf-8')

class Parse(unittest.TestCase):
    def bad(self, entries, text):
        with self.assertRaises(decisions.LedgerError) as e:
            decisions.parse(json.dumps({'decisions': entries}))
        self.assertIn(text, str(e.exception))

    def test_a_good_ledger_parses(self):
        found = decisions.parse(json.dumps({'decisions': [item(), item('D2', 'ruled')]}))
        self.assertEqual([d['status'] for d in found], ['open', 'ruled'])

    def test_bad_ledgers_say_what_is_wrong(self):
        self.bad([item(id='7')], 'id must be')
        self.bad([item(), item()], 'used twice')
        self.bad([item(status='ruled', ruling='')], 'needs the ruling')
        self.bad([item(status='maybe')], 'open, ruled or deferred')
        self.bad([item(status='deferred')], 'needs "due"')
        self.bad([item(status='deferred', due='Before Go Live')], 'needs "due"')
        self.bad([item(status='ruled', due='plan')], 'only a deferred decision')
        self.bad([item(extra='x')], 'unknown field')
        self.bad([item(question=' ')], 'question is empty')
        with self.assertRaises(decisions.LedgerError):
            decisions.parse('[]')

class SignOff(unittest.TestCase):
    SIGNOFFS = [
        'The HP-001 spec is still marked draft. Do you approve it, including the diagram, so the build can start?',
        'Do you approve the plan as written?',
        'Will you sign off on this PR?',
        'Approval. The intent is still "draft". The owner must approve the intent before this spec can be approved.',
    ]
    DECISIONS = [
        'Build plan sections 3 and 6 let the Admin Approver edit any case detail. Ruling D2 says no starting role holds edit. Which applies?',
        'Starting-role permission sets (R10). Confirm the table in R10 and the permission-to-menu mapping.',
        'Which Google accounts may be used as synthetic test users on staging?',
        'Who approves a refund above the limit: the Admin Approver or the Financial Approver?',
    ]

    def test_sign_offs_are_recognised_and_real_questions_are_not(self):
        for text in self.SIGNOFFS:
            self.assertTrue(decisions.is_signoff(text), text)
        for text in self.DECISIONS:
            self.assertFalse(decisions.is_signoff(text), text)

    def test_the_ledger_refuses_an_open_sign_off(self):
        value = {'decisions': [{'id': 'D1', 'question': self.SIGNOFFS[0], 'options': [], 'status': 'open'}]}
        with self.assertRaisesRegex(decisions.LedgerError, 'sign-off'):
            decisions.parse(json.dumps(value))

    def test_a_ruled_sign_off_already_in_the_history_still_reads(self):
        value = {'decisions': [{'id': 'D1', 'question': self.SIGNOFFS[3], 'options': [], 'status': 'ruled',
                                'ruling': 'I approve the intent.', 'ruled_by': 'owner', 'link': ''}]}
        self.assertEqual(decisions.parse(json.dumps(value))[0]['status'], 'ruled')

    def test_reviewers_sign_off_questions_are_not_added(self):
        added = decisions.add_open([], [{'question': q} for q in self.SIGNOFFS + self.DECISIONS])
        self.assertEqual([d['question'] for d in added], self.DECISIONS)

    def test_the_templates_carry_no_status(self):
        root = Path(__file__).resolve().parents[1] / 'plugins' / 'harness' / 'templates'
        for name in ('intent.md', 'product.md'):
            self.assertNotIn('Status:', (root / name).read_text(encoding='utf-8'))

class Earlier(InFolder):
    def setUp(self):
        super().setUp()
        os.environ['HARNESS_CHANGE_PREFIX'] = 'CT'
        self.write_ledger('CT-001-first', [
            {'id': 'D1', 'question': 'May the approver edit details after approval?', 'options': ['Yes', 'No'],
             'status': 'ruled', 'ruling': 'Yes, with a reason.', 'ruled_by': 'owner', 'link': 'https://example.test/r1'},
            {'id': 'D2', 'question': 'Which accounts test staging?', 'options': [], 'status': 'open'}])
        self.write_ledger('CT-003-later', [
            {'id': 'D1', 'question': 'A later question?', 'options': [], 'status': 'ruled', 'ruling': 'Later.', 'ruled_by': 'owner', 'link': ''}])

    def write_ledger(self, change, entries):
        Path('intent', change).mkdir(parents=True, exist_ok=True)
        Path('intent', change, 'decisions.json').write_text(json.dumps({'decisions': entries}), encoding='utf-8')

    def test_a_later_change_sees_earlier_rulings_only(self):
        found = decisions.earlier('CT-002-middle')
        self.assertEqual([(c, d['id']) for c, d in found], [('CT-001-first', 'D1')])

    def test_the_prompt_lists_earlier_rulings_with_their_change_and_context(self):
        text = decisions.prompt_text('CT-002-middle')
        self.assertIn('Earlier rulings', text)
        self.assertIn('CT-001 D1 [ruled] May the approver edit details after approval?', text)
        self.assertIn('Options were: Yes; No.', text)
        self.assertIn('Yes, with a reason.', text)
        self.assertIn('https://example.test/r1', text)
        self.assertNotIn('A later question?', text)

    def test_a_question_an_earlier_change_ruled_is_not_asked_again(self):
        added = decisions.add_open([], [{'question': 'May the approver edit details after approval?'},
                                        {'question': 'A new question?'}], decisions.earlier('CT-002-middle'))
        self.assertEqual([d['question'] for d in added], ['A new question?'])

    def test_a_qualified_reference_resolves_in_its_change_ledger(self):
        self.assertEqual(decisions.resolve('CT-001 D1')['ruling'], 'Yes, with a reason.')
        self.assertEqual(decisions.resolve('CT-001-first D1')['ruling'], 'Yes, with a reason.')
        self.assertIsNone(decisions.resolve('CT-001 D9'))
        self.assertIsNone(decisions.resolve('CT-009 D1'))

class Section(unittest.TestCase):
    def test_new_questions_get_the_next_ids_once(self):
        found = decisions.add_open([decisions.entry(item('D3'), 'x')], [{'question': 'New?', 'options': ['x']}, {'question': ' new? '}])
        self.assertEqual([d['id'] for d in found], ['D3', 'D4'])

    def test_the_section_is_appended_then_replaced(self):
        once = decisions.place('# Spec\n\nBody.\n', decisions.parse(json.dumps({'decisions': [item()]})))
        self.assertIn('**D1 (Open).** Question D1?', once)
        twice = decisions.place(once, decisions.parse(json.dumps({'decisions': [item(status='ruled')]})))
        self.assertEqual(twice.count(decisions.START), 1)
        self.assertIn('Ruling by owner: Take A.', twice)
        self.assertTrue(twice.startswith('# Spec\n\nBody.'))

    def test_damaged_markers_stop(self):
        with self.assertRaises(decisions.LedgerError):
            decisions.place('# Spec\n' + decisions.START + '\n', [])

class Check(InFolder):
    def run_check(self, own_path=None, at=''):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                decisions.check(CHANGE, own_path, at)
                return 0, out.getvalue()
            except SystemExit as e:
                return e.code, out.getvalue()

    def test_open_decisions_fail_and_are_listed(self):
        self.ledger([item('D1'), item('D2', 'ruled')])
        code, text = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('D1', text)
        self.assertNotIn('**D2.**', text)

    def test_ruled_or_no_ledger_passes(self):
        self.assertEqual(self.run_check()[0], 0)
        self.ledger([item('D1', 'ruled')])
        self.assertEqual(self.run_check()[0], 0)

    def test_a_deferred_decision_fails_from_its_due_stage_on(self):
        self.ledger([item('D1', 'deferred', due='plan'), item('D2', 'ruled')])
        for at, code in (('', 0), ('intent', 0), ('spec', 0), ('plan', 1), ('build', 1)):
            self.assertEqual(self.run_check(at=at)[0], code, at)
        code, text = self.run_check(at='spec')
        self.assertIn('Deferred, not yet due', text)
        self.assertIn('**D1**, due before the plan merges', text)
        code, text = self.run_check(at='build')
        self.assertIn('**D1 (deferred, now due before the plan merges).**', text)

    def test_a_milestone_is_due_only_where_a_workflow_names_it(self):
        self.ledger([item('D1', 'deferred', due='staging-release')])
        for at, code in (('spec', 0), ('build', 0), ('urdu-live', 0), ('staging-release', 1)):
            self.assertEqual(self.run_check(at=at)[0], code, at)
        self.assertIn('by milestone staging-release', self.run_check(at='build')[1])

    def test_the_command_line_takes_the_point(self):
        self.ledger([item('D1', 'deferred', due='spec')])
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stdout(io.StringIO()):
            decisions.main(['check', CHANGE, '', '--at', 'spec'])
        self.assertEqual(e.exception.code, 1)
        with self.assertRaises(SystemExit) as e:
            decisions.main(['check', CHANGE, '--at', 'Not A Point'])
        self.assertIn('--at must be', str(e.exception.code))

    def test_open_product_decisions_block_only_the_changes_they_name(self):
        self.ledger([item('D1'), item('D2', changes=['CT-009-other'])], 'CT-000-claimtrack')
        self.assertEqual(self.run_check()[0], 0)
        self.ledger([item('D1', changes=[CHANGE])], 'CT-000-claimtrack')
        self.assertEqual(self.run_check()[0], 1)

    def test_the_pr_copy_replaces_the_base_ledger(self):
        self.ledger([item('D1')])
        copy = Path('pr-decisions.json')
        copy.write_text(json.dumps({'decisions': [item('D1', 'ruled')]}), encoding='utf-8')
        self.assertEqual(self.run_check(copy)[0], 0)
        self.assertEqual(self.run_check(Path('missing.json'))[0], 0)

class Record(unittest.TestCase):
    SPEC = decisions.place('# Spec\n', decisions.parse(json.dumps({'decisions': [item()]})))

    def run_it(self, body, files=None, state='open'):
        files = {f'intent/{CHANGE}/decisions.json': json.dumps({'decisions': [item()]}),
                 f'intent/{CHANGE}/spec.md': self.SPEC} if files is None else files
        calls = []
        def api(method, path, body_=None):
            calls.append((method, path, body_))
            if path.endswith('/pulls/5'):
                return {'user': {'login': 'bot'}, 'state': state, 'head': {'ref': 'automation/CT-001-status/design-0123456789ab',
                        'sha': 'abc', 'repo': {'full_name': 'o/r'}}}
            if '/issues/comments/' in path:
                return {'body': body, 'user': {'login': 'owner', 'type': 'User'},
                        'html_url': 'https://github.com/o/r/pull/5#issuecomment-9'}
            if '/pulls/5/files' in path:
                return [{'filename': f} for f in files]
            if '/contents/' in path:
                name = path.split('/contents/')[1].split('?')[0].replace('%2F', '/')
                if name not in files:
                    raise rulings.urllib.error.HTTPError(path, 404, 'nf', {}, None)
                return {'type': 'file', 'sha': 's', 'content': base64.b64encode(files[name].encode()).decode()}
            if path.endswith('/git/commits/abc'):
                return {'tree': {'sha': 't0'}}
            if path.endswith('/git/trees') or path.endswith('/git/commits'):
                return {'sha': 'new'}
            if '/git/refs/' in path:
                return {}
            raise AssertionError(path)
        with mock.patch.object(rulings, 'api', api), mock.patch.object(rulings.Authors, 'lookup', lambda self, login: 'admin'), \
             mock.patch.dict(os.environ, {'GITHUB_REPOSITORY': 'o/r'}), contextlib.redirect_stdout(io.StringIO()):
            return rulings.record(5, 9), calls

    def test_a_ruling_on_a_ledger_decision_is_committed_once(self):
        done, calls = self.run_it('Ruling: D1 Take B, because it is simpler.')
        self.assertTrue(done)
        tree = next(b for m, p, b in calls if p.endswith('/git/trees'))['tree']
        written = {t['path']: t['content'] for t in tree}
        ledger = json.loads(written[f'intent/{CHANGE}/decisions.json'])['decisions'][0]
        self.assertEqual((ledger['status'], ledger['ruling'], ledger['ruled_by']), ('ruled', 'Take B, because it is simpler.', 'owner'))
        self.assertIn('Ruling by owner: Take B', written[f'intent/{CHANGE}/spec.md'])
        ref = next(b for m, p, b in calls if '/git/refs/' in p)
        self.assertEqual(ref, {'sha': 'new', 'force': False})

    def test_a_deferral_is_recorded_with_its_due_point(self):
        done, calls = self.run_it('Ruling: D1 Defer until plan: the screens are checked there.')
        self.assertTrue(done)
        tree = next(b for m, p, b in calls if p.endswith('/git/trees'))['tree']
        written = {t['path']: t['content'] for t in tree}
        ledger = json.loads(written[f'intent/{CHANGE}/decisions.json'])['decisions'][0]
        self.assertEqual((ledger['status'], ledger['due']), ('deferred', 'plan'))
        self.assertIn('**D1 (Deferred, due before the plan merges).**', written[f'intent/{CHANGE}/spec.md'])
        message = next(b for m, p, b in calls if p.endswith('/git/commits') and m == 'POST')['message']
        self.assertIn('deferral of D1 until plan', message)
        # A later ruling settles it and drops the due point.
        entries = decisions.rule(decisions.parse(written[f'intent/{CHANGE}/decisions.json']), 'D1', 'Take A.', 'owner', '')
        self.assertEqual(entries[0]['status'], 'ruled')
        self.assertNotIn('due', entries[0])

    def test_nothing_is_recorded_without_an_id_ledger_or_decision(self):
        self.assertFalse(self.run_it('Ruling: keep Cloud Run, it is cheaper.')[0])
        self.assertFalse(self.run_it('Ruling: D7 Take B.')[0])
        self.assertFalse(self.run_it('Ruling: D1 Take B.', files={})[0])
        self.assertFalse(self.run_it('Ruling: D1 Take B.', state='closed')[0])
        self.assertFalse(self.run_it('Not a ruling D1')[0])

    def test_the_id_must_lead_the_ruling(self):
        self.assertEqual(rulings.decision_ruling('D12: keep it'), ('D12', 'keep it', ''))
        self.assertEqual(rulings.decision_ruling('D12 Defer until the plan: needs the screens'),
                         ('D12', 'Defer until the plan: needs the screens', 'plan'))
        self.assertEqual(rulings.decision_ruling('D12 deferred to staging-release.')[2], 'staging-release')
        self.assertIsNone(rulings.decision_ruling('D12'))
        self.assertIsNone(rulings.decision_ruling('Keep D12'))

class Reports(unittest.TestCase):
    def test_decisions_needed_are_checked_and_shown(self):
        needed = [{'ledger_id': 'D2', 'question': 'Keep it?', 'options': ['yes', 'no'], 'location': 'spec.md, Reset'}]
        checked = sr.check_report(report(decisions_needed=needed, reason=''), 'ethics-reviewer', 'spec')
        self.assertEqual(checked['verdict'], 'pass')
        self.assertEqual(checked['decisions_needed'][0]['ledger_id'], 'D2')
        self.assertIn('Decisions for the owner', sr.report_markdown(checked))
        self.assertIn('Keep it?', sr.summary_markdown('spec', {'ethics-reviewer': checked}))
        for bad in ({'ledger_id': 'X', 'question': 'q', 'options': [], 'location': 'l'}, {'question': 'q'}):
            with self.assertRaises(ValueError):
                sr.check_report(report(decisions_needed=[bad]), 'ethics-reviewer', 'spec')

    def test_reports_without_the_field_still_load(self):
        self.assertEqual(sr.check_report(report(), 'ethics-reviewer', 'spec')['decisions_needed'], [])

class Models(InFolder):
    def test_writers_and_reviewers_have_models_and_a_project_may_override(self):
        self.assertEqual(sr.load_writers()['designer'], {'model': 'opus', 'effort': 'high'})
        self.assertTrue(all(o == {'model': 'opus', 'effort': 'medium', 'verify': {'model': 'sonnet', 'effort': 'medium'}}
                            for _, o in sr.load_reviewers('spec')))
        sr.WRITERS_OVERRIDE.parent.mkdir(parents=True, exist_ok=True)
        sr.WRITERS_OVERRIDE.write_text(json.dumps({'planner': {'model': 'sonnet'}}), encoding='utf-8')
        self.assertEqual(sr.load_writers()['planner'], {'model': 'sonnet'})
        sr.WRITERS_OVERRIDE.write_text(json.dumps({'ghost': {}}), encoding='utf-8')
        with self.assertRaises(SystemExit):
            sr.load_writers()

class Scope(unittest.TestCase):
    def test_a_spec_or_plan_may_carry_its_ledger_and_nothing_else(self):
        spec, ledger = 'spec/spec.md', f'intent/{CHANGE}/decisions.json'
        scope.check('design', CHANGE, [spec, ledger], b'')
        scope.check('plan', CHANGE, [f'intent/{CHANGE}/plan.md', ledger], b'')
        for stage_name, paths in (('design', [ledger]), ('intent', [f'intent/{CHANGE}/intent.md', ledger]),
                                  ('design', [spec, 'intent/CT-002-x/decisions.json'])):
            with self.assertRaises(SystemExit):
                scope.check(stage_name, CHANGE, paths, b'')

class Writer(InFolder):
    def test_new_questions_go_to_the_ledger_and_the_generated_section(self):
        Path('intent', CHANGE, 'intent.md').write_text('# Intent\n', encoding='utf-8')
        self.ledger([item('D1', 'ruled')])
        prompts = {}
        def ask(role, prompt, schema=None, extra_skills=(), options=None):
            prompts[role] = (prompt, options)
            if role == 'researcher':
                return 'notes'
            if role == 'designer':
                return {'document': '# Spec\nBody.', 'decisions': [{'question': 'Retention period?', 'options': ['30 days']}]}
            return report()
        with mock.patch.object(stage, 'ask', ask), mock.patch.object(stage, 'log_untrusted', lambda *a: None), \
             mock.patch.dict(os.environ, {'HARNESS_SELF_CHECK_ROUNDS': '1'}):
            stage.main('design', CHANGE)
        saved = decisions.read(Path('intent', CHANGE, 'decisions.json'))
        self.assertEqual([(d['id'], d['status']) for d in saved], [('D1', 'ruled'), ('D2', 'open')])
        spec = Path('spec', 'spec.md').read_text(encoding='utf-8')
        self.assertNotIn('Retention period?', spec)  # the product spec has no decisions section
        self.assertIn('- ' + CHANGE, spec)
        self.assertIn('D1 [ruled]', prompts['designer'][0])
        self.assertEqual(prompts['designer'][1], {'model': 'opus', 'effort': 'high'})
        self.assertIn('D2 [open]', prompts['ethics-reviewer'][0])

class CommentFixes(unittest.TestCase):
    def test_a_fix_may_not_edit_the_generated_section(self):
        import address
        with tempfile.TemporaryDirectory() as d:
            doc = Path(d, 'spec.md')
            doc.write_text(decisions.place('# Spec\nBody.\n', decisions.parse(json.dumps({'decisions': [item()]}))), encoding='utf-8')
            why = address.edit_document(doc, [{'old_text': 'Question D1?', 'new_text': 'Decided.'}])
            self.assertIn('generated decisions section', why)
            self.assertEqual(address.edit_document(doc, [{'old_text': 'Body.', 'new_text': 'Better.'}]), '')

if __name__ == '__main__':
    unittest.main()
