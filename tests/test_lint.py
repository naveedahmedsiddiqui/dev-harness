"""Deterministic checks before any reviewer: spec lint, the plan's SQL, the project checks and the Stop hook."""
import contextlib, io, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
sys.path.insert(0, str(ROOT / 'plugins/harness/hooks'))
sys.path.insert(0, str(ROOT / 'tests'))
import decisions, spec_doc, spec_lint, sql_check, stage
from test_reviews import report, write_product

CHANGE = 'CT-001-status'
SECTION = decisions.section([])

SPEC = f'''# Spec

## Requirements

### R1. Status lookup
- Looks up a claim. See R2 and A1.1.

Acceptance
- A1.1 Given a claim, then its status.
- A1.1 Again.

### R2. Errors
- Explains failures. See R9.

## Schema created by this step

`claims`: one row per claim.

| Column | Type | Null means | Default | Constraints |
|---|---|---|---|---|
| id | uuid | | | |
| owner | uuid | | | FK users(id) |
| owner | uuid | | | |

| Table | Column | Type | Constraints |
|---|---|---|---|
| links | a | uuid | PK part; FK claims(id) ON DELETE CASCADE |
| links | b | uuid | PK part |

The setting `NEW_THING` turns it on.

{SECTION}
'''

class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = os.getcwd()
        self.addCleanup(os.chdir, home)
        os.chdir(tmp.name)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {'HARNESS_CHANGE_PREFIX': 'CT', 'HARNESS_SELF_CHECK_ROUNDS': '0'})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('GITHUB_STEP_SUMMARY', None)
        write_product()
        Path('intent', CHANGE).mkdir(parents=True)

    def config(self, value):
        Path('.claude/harness').mkdir(parents=True, exist_ok=True)
        Path('.claude/harness/lint.json').write_text(json.dumps(value), encoding='utf-8')

class SpecLint(Folder):
    def codes(self, text, entries=(), kind='spec'):
        return [p.split(' line ')[0] for p in spec_lint.lint(kind, text, CHANGE, list(entries))]

    def test_each_rule_reports_with_its_line(self):
        self.config({'spec': {'required_sections': ['Requirements', 'UX and error states']},
                     'entities': ['claims', 'payments'], 'settings': {'contract': 'CLAUDE.md'}})
        Path('CLAUDE.md').write_text('Settings: DATABASE_URL.\n', encoding='utf-8')
        found = spec_lint.lint('spec', SPEC, CHANGE, [])
        text = '\n'.join(found)
        self.assertIn('no "UX and error states" section', text)
        self.assertIn('LINT-2 line 12: requirement R2 has no acceptance case.', found)
        self.assertIn('acceptance case A1.1 is defined twice (also line 9)', text)
        self.assertIn('LINT-4 line 13: R9 is referred to but not defined.', found)
        self.assertIn('table claims lists column owner twice', text)
        self.assertIn('table claims has no primary key', text)
        self.assertIn('column owner: a foreign key with no ON DELETE', text)
        self.assertNotIn('table links', text)
        self.assertIn('entity payments is not defined', text)
        self.assertNotIn('entity claims', text)
        self.assertIn('NEW_THING is not in the release contract', text)

    def test_an_entity_in_the_erd_counts(self):
        self.config({'entities': ['payment', 'ledger_entry']})
        text = SPEC.replace('The setting', '```mermaid\nerDiagram\n    PAYMENT ||--o{ CLAIMS : pays\n```\n\nThe setting')
        found = '\n'.join(spec_lint.lint('spec', text, CHANGE, []))
        self.assertNotIn('entity payment ', found)
        self.assertIn('entity ledger_entry ', found)

    def test_the_product_spec_lists_the_intents_it_carries(self):
        self.assertIn('LINT-12', self.codes(SPEC, []))
        self.assertNotIn('LINT-12', self.codes(SPEC + '\n' + spec_doc.section([CHANGE]) + '\n', []))
        self.assertNotIn('LINT-5', self.codes(SPEC.replace(SECTION, ''), []))  # no decisions section in the spec

    def test_a_ledger_decision_that_names_a_setting_allows_it(self):
        self.config({'settings': {'contract': 'CLAUDE.md'}})
        Path('CLAUDE.md').write_text('', encoding='utf-8')
        entries = [decisions.entry({'id': 'D1', 'question': 'Add NEW_THING?', 'status': 'open'}, 'x')]
        text = SPEC.replace(SECTION, decisions.section(entries))
        self.assertNotIn('LINT-11', self.codes(text, entries))

    def test_the_plans_generated_section_must_match_the_ledger(self):
        self.assertIn('LINT-5', self.codes('# Plan\n', [], kind='plan'))
        entries = [decisions.entry({'id': 'D1', 'question': 'Q?', 'status': 'open'}, 'x')]
        self.assertIn('LINT-5', self.codes('# Plan\n\n' + SECTION + '\n', entries, kind='plan'))
        self.assertNotIn('LINT-5', self.codes('# Plan\n\n' + decisions.section(entries) + '\n', entries, kind='plan'))
        self.assertIn('LINT-4', self.codes(SPEC.replace('See R9.', 'See decision D4.'), []))

    def test_references_to_earlier_rulings_name_their_change_and_resolve(self):
        Path('intent', CHANGE, 'decisions.json').write_text(json.dumps({'decisions': [
            {'id': 'D3', 'question': 'Q?', 'status': 'ruled', 'ruling': 'R.', 'ruled_by': 'owner', 'link': ''}]}), encoding='utf-8')
        own = [decisions.entry({'id': 'D3', 'question': 'Q?', 'status': 'ruled', 'ruling': 'R.', 'ruled_by': 'owner'}, 'x')]
        one = SPEC + '\n' + spec_doc.section([CHANGE]) + '\n'
        self.assertNotIn('LINT-4', self.codes(one.replace('See R9.', 'See R1; per CT-001 D3.'), own))
        self.assertIn('LINT-4', self.codes(one.replace('See R9.', 'See R1; per CT-001 D8.'), own))
        two = SPEC + '\n' + spec_doc.section([CHANGE, 'CT-002-more']) + '\n'
        found = spec_lint.lint('spec', two.replace('See R9.', 'See R1; per ruling D3.'), CHANGE, own)
        self.assertTrue(any('D3 does not say whose decision it is' in f for f in found), found)
        self.assertNotIn('LINT-4', self.codes(two.replace('See R9.', 'See R1; per CT-001 D3.'), own))

    def test_the_changes_own_references_resolve_in_the_ledger_given_to_lint(self):
        # In CI the working tree is the base branch; the PR's ledger, with its new entries, is passed in.
        text = SPEC.replace('See R9.', 'See R1; per CT-001 D7.') + '\n' + spec_doc.section([CHANGE]) + '\n'
        new = [decisions.entry({'id': 'D7', 'question': 'Q?', 'status': 'ruled', 'ruling': 'R.', 'ruled_by': 'owner'}, 'x')]
        self.assertNotIn('LINT-4', self.codes(text, new))
        self.assertIn('LINT-4', self.codes(text, []))

    def test_a_plan_may_be_required_to_carry_sql(self):
        self.config({'plan': {'require_sql': True}})
        plan = '# Plan\n\n' + SECTION + '\n'
        self.assertEqual(self.codes(plan, kind='plan'), ['LINT-10'])
        self.assertEqual(self.codes(plan.replace('# Plan\n', '# Plan\n\n```sql\nselect 1;\n```\n'), kind='plan'), [])

    def test_the_command_line_reads_a_pr_copy(self):
        copy = self.root/'copy.md'
        copy.write_text(SPEC, encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit):
            spec_lint.main(['spec', CHANGE, str(copy), str(self.root/'none.json')])
        self.assertIn('problem(s)', out.getvalue())

class Sql(unittest.TestCase):
    def test_unindexed_foreign_keys_and_duplicate_columns(self):
        sql = '''
        CREATE TABLE users (id uuid PRIMARY KEY, email text UNIQUE);
        CREATE TABLE roles (id uuid PRIMARY KEY, name text, name text);
        CREATE TABLE user_roles (user_id uuid REFERENCES users(id) ON DELETE CASCADE,
                                 role_id uuid REFERENCES roles(id), PRIMARY KEY (user_id, role_id));
        CREATE FUNCTION f() RETURNS trigger AS $$ BEGIN RETURN NEW; END; $$ LANGUAGE plpgsql;
        CREATE TABLE notes (id uuid PRIMARY KEY, author uuid);
        ALTER TABLE notes ADD CONSTRAINT notes_author FOREIGN KEY (author) REFERENCES users(id);
        CREATE INDEX notes_author_idx ON notes (author);
        '''
        self.assertEqual(sql_check.lint(sql), ['table roles lists column name twice.',
                                               'table user_roles: the foreign key on (role_id) has no index that starts with it.'])

    def test_extract_joins_the_sql_blocks(self):
        plan = 'x\n```sql\nselect 1;\n```\ny\n```\nnot sql\n```\n```sql\nselect 2;\n```\n'
        self.assertEqual(sql_check.extract(plan), 'select 1;\n\nselect 2;\n')
        self.assertEqual(len(sql_check.statements("select ';'; select $q$;$q$; -- ;\nselect 3")), 3)

class WriterFixesLint(Folder):
    def test_lint_problems_go_back_to_the_writer_before_any_reviewer(self):
        calls, drafts = [], ['# Spec\n\n### R1. Thing\n- x\n', '# Spec\n\n### R1. Thing\n- x\n\n- A1.1 Given x, then y.\n']
        def ask(role, prompt, schema=None, extra_skills=(), options=None):
            calls.append((role, prompt))
            if role == 'researcher':
                return 'notes'
            if role == 'designer':
                return {'document': drafts.pop(0), 'decisions': [], 'checks': []}
            return report()
        with mock.patch.object(stage, 'ask', ask), mock.patch.object(stage, 'log_untrusted', lambda *a: None), \
             mock.patch.dict(os.environ, {'HARNESS_SELF_CHECK_ROUNDS': '1'}):
            for name in ('security', 'brand'):
                Path('.claude/skills', name).mkdir(parents=True, exist_ok=True)
                Path('.claude/skills', name, 'SKILL.md').write_text('# x\n', encoding='utf-8')
            stage.main('design', CHANGE)
        roles = [r for r, _ in calls]
        self.assertEqual(roles[:3], ['researcher', 'designer', 'designer'])
        self.assertIn('requirement R1 has no acceptance case', calls[2][1])
        self.assertIn('A1.1 Given x', Path('spec', 'spec.md').read_text(encoding='utf-8'))

class Gates(Folder):
    def test_no_reviewer_runs_after_failed_lint_or_project_checks(self):
        for env, stage_name in (({'LINT_RESULT': 'failure'}, 'spec'), ({'CHECK_RESULT': 'failure'}, 'build')):
            asked = []
            with mock.patch.object(stage, 'ask', lambda *a, **k: asked.append(a)), \
                 mock.patch.dict(os.environ, {'REPORTS': 'out', **env}), self.assertRaises(SystemExit):
                stage.review('ctx', stage_name)
            self.assertEqual(asked, [])
            self.assertIn('no reviewer ran', Path('out', stage_name, '_harness.json').read_text(encoding='utf-8'))

    @unittest.skipUnless(shutil.which('bash'), 'needs bash')
    def test_failing_project_checks_go_back_to_the_implementer_without_secrets(self):
        Path('flag').write_text('fail', encoding='utf-8')
        command = 'echo "token=${CLAUDE_CODE_OAUTH_TOKEN:-none}"; grep -q ok flag'
        replies = []
        def ask(role, prompt, schema=None, extra_skills=(), options=None):
            replies.append(prompt)
            Path('flag').write_text('ok', encoding='utf-8')
            return 'fixed'
        with mock.patch.object(stage, 'ask', ask), mock.patch.object(stage, 'log_untrusted', lambda *a: None), \
             mock.patch.dict(os.environ, {'HARNESS_BUILD_CHECK_COMMAND': command, 'CLAUDE_CODE_OAUTH_TOKEN': 'secret'}):
            stage.check_build('Implement.')
        self.assertEqual(len(replies), 1)
        self.assertIn('token=none', replies[0])
        self.assertNotIn('secret', replies[0])

@unittest.skipUnless(shutil.which('git'), 'needs git')
class StopHook(Folder):
    def run_hook(self, active=False):
        import stop_checks
        payload = json.dumps({'cwd': str(self.root), 'stop_hook_active': active})
        with mock.patch('sys.stdin', io.StringIO(payload)), contextlib.redirect_stderr(io.StringIO()) as err:
            code = stop_checks.main()
        os.chdir(self.root)
        return code, err.getvalue()

    def setUp(self):
        super().setUp()
        os.environ.pop('GITHUB_ACTIONS', None)  # the hook stays off in Actions; these tests run it as a local session
        subprocess.run(['git', 'init', '-q'], check=True)
        Path('spec').mkdir(exist_ok=True)
        Path('spec', 'spec.md').write_text('# Spec\n\n### R1. Thing\n\n' + spec_doc.section([CHANGE]) + '\n', encoding='utf-8')

    def test_it_does_nothing_without_the_projects_lint_config_or_in_ci(self):
        self.assertEqual(self.run_hook()[0], 0)
        self.config({})
        with mock.patch.dict(os.environ, {'GITHUB_ACTIONS': 'true'}):
            self.assertEqual(self.run_hook()[0], 0)

    def test_it_blocks_once_then_lets_an_unchanged_session_stop(self):
        self.config({})
        code, err = self.run_hook()
        self.assertEqual(code, 2)
        self.assertIn('requirement R1 has no acceptance case', err)
        self.assertEqual(self.run_hook(active=True)[0], 0)
        Path('spec', 'spec.md').write_text('# Spec\n\n### R1. Thing\n\n- A1.1 x\n\n' + spec_doc.section([CHANGE]) + '\n', encoding='utf-8')
        self.assertEqual(self.run_hook()[0], 0)

if __name__ == '__main__':
    unittest.main()
