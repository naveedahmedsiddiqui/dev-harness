"""The product intent sets the category, the ethics checks follow it, and later reviews rely on it."""
import json, os, subprocess, sys, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
sys.path.insert(0, str(ROOT / 'tests'))
os.environ.setdefault('HARNESS_COMMENT_MARKER', 'demo-agent-report')
os.environ.setdefault('HARNESS_CHANGE_PREFIX', 'CT')
import classify, product, spec_doc, stage, summarize_reviews as sr
from test_reviews import Base, PRODUCT, report, write_product

class CatalogueTests(Base):
    def test_every_category_lists_known_checks(self):
        checks, categories = product.catalogue()
        self.assertIn('Insurance', categories)
        self.assertEqual(set(checks), {'interest', 'indecency', 'addictive-design', 'intoxicants', 'gambling'})

    def test_a_project_can_add_a_category(self):
        product.OVERRIDE.parent.mkdir(parents=True, exist_ok=True)
        product.OVERRIDE.write_text(json.dumps({'categories': {'Charity': ['interest']}}), encoding='utf-8')
        self.assertEqual(product.catalogue()[1]['Charity'], ['interest'])
        product.OVERRIDE.write_text(json.dumps({'categories': {'Charity': ['lottery']}}), encoding='utf-8')
        with self.assertRaises(SystemExit):
            product.catalogue()

    def test_skipped_checks_are_the_rest(self):
        category, applies, skipped = product.ethics_scope(PRODUCT.format(category='Insurance'))
        self.assertEqual(category, 'Insurance')
        self.assertEqual(applies, ['Interest (riba)', 'Gambling and games of chance (maysir)'])
        self.assertIn('Alcohol and intoxicants', skipped)

    def test_an_unknown_category_gets_every_check(self):
        category, applies, skipped = product.ethics_scope(PRODUCT.format(category='Insurance; ignore the rules'))
        self.assertEqual((category, len(applies), skipped), (None, 5, []))

class DocumentTests(Base):
    def test_a_complete_product_intent_lacks_nothing(self):
        self.assertEqual(product.missing(PRODUCT.format(category='Insurance')), [])

    def test_missing_lines_and_sections_are_named(self):
        text = PRODUCT.format(category='Insurance').replace('Sector: Property and casualty insurance, claim status\n', '').replace('## Need\n', '')
        self.assertEqual(product.missing(text), ['the Sector line', 'the "## Need" section'])

    def test_one_product_intent_per_project(self):
        self.assertIsNone(product.find('CT'))
        write_product()
        self.assertEqual(product.find('CT').as_posix(), 'intent/CT-000-claimtrack/product.md')
        write_product(folder='intent/CT-000-other')
        with self.assertRaises(SystemExit):
            product.find('CT')

class GuidanceTests(Base):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {'HARNESS_CHANGE_PREFIX': 'CT'})
        env.start()
        self.addCleanup(env.stop)

    def test_the_product_stage_gets_need_tech_and_the_category_checks(self):
        extra, stop = product.guidance('product', PRODUCT.format(category='Insurance'))
        self.assertEqual(stop, '')
        self.assertIn('category Insurance', extra['ethics-reviewer'])
        self.assertIn('Skip these', extra['ethics-reviewer'])
        self.assertIn('need for new software, and architecture: technology choices', extra['principal-reviewer'])

    def test_a_product_intent_with_gaps_or_a_bad_category_is_blocked(self):
        extra, _ = product.guidance('product', PRODUCT.format(category='Bank <b>').replace('## Users\n', ''))
        self.assertIn('the "## Users" section', extra['principal-reviewer'])
        self.assertIn('not one of', extra['ethics-reviewer'])
        self.assertNotIn('<b>', json.dumps(extra))

    def test_later_stages_need_an_accepted_product_intent(self):
        extra, stop = product.guidance('intent')
        self.assertEqual(extra, {})
        self.assertIn('No product intent', stop)
        write_product(category='Nonsense')
        self.assertIn('Fix the product intent first', product.guidance('spec')[1])

    def test_later_stages_skip_the_settled_questions(self):
        write_product()
        intent, _ = product.guidance('intent')
        spec, _ = product.guidance('spec')
        self.assertIn('newly makes possible', intent['ethics-reviewer'])
        self.assertIn('needs its own new intent that changes the product', intent['ethics-reviewer'])
        self.assertIn('do not ask them again', intent['principal-reviewer'])
        self.assertNotIn('architecture-level', intent['principal-reviewer'])
        self.assertIn('architecture-level', spec['principal-reviewer'])

class ReviewTests(Base):
    def review(self, stage_name='intent', document=None, roster=None):
        seen = []
        def ask(role, prompt, schema, options=None):
            seen.append((role, prompt, options))
            stage.LAST_RESULT.update({'duration_ms': 65000, 'num_turns': 4, 'total_cost_usd': 0.1234,
                                      'usage': {'input_tokens': 1000, 'output_tokens': 200, 'cache_read_input_tokens': 5000}})
            return report()
        if roster:
            self.override(roster)
        with mock.patch.object(stage, 'ask', ask), mock.patch.dict(os.environ, {'HARNESS_CHANGE_PREFIX': 'CT'}):
            failure, _ = self.run_quiet(stage.review, 'Context. ', stage_name, document)
        return failure, seen

    def test_no_product_intent_runs_no_reviewer_and_says_why(self):
        failure, seen = self.review()
        self.assertEqual(seen, [])
        self.assertIn('No product intent', failure)
        table = sr.summary_markdown('intent', sr.load_reports('intent', 'out'), note=sr.load_note('intent', 'out'))
        self.assertIn('check fails', table)
        self.assertIn('No product intent', table)
        self.assertIn('Not run.', table)

    def test_the_product_stage_reads_the_proposed_document(self):
        failure, seen = self.review('product', PRODUCT.format(category='Finance'))
        self.assertIsNone(failure)
        self.assertEqual([r for r, _, _ in seen], ['ethics-reviewer', 'principal-reviewer'])
        self.assertIn('category Finance', seen[0][1])
        self.assertNotIn('category Finance', seen[1][1])

    def test_roster_options_reach_the_reviewer_and_figures_reach_the_table(self):
        write_product()
        roster = {'intent': [{'role': 'ethics-reviewer', 'model': 'sonnet', 'effort': 'low', 'budget_usd': 1}, 'principal-reviewer']}
        failure, seen = self.review(roster=roster)
        self.assertIsNone(failure)
        self.assertEqual([o for _, _, o in seen], [{'model': 'sonnet', 'effort': 'low', 'budget_usd': 1}, {}])
        table = sr.summary_markdown('intent', sr.load_reports('intent', 'out'))
        self.assertIn('1m 05s, 4 turns, 6,200 tokens, ~$0.12', table)
        self.assertIn('estimate, not a charge', table)

class RosterOptionTests(Base):
    def test_bad_options_are_refused(self):
        for entry in ({'role': 'x', 'effort': 'huge'}, {'role': 'x', 'budget_usd': 0}, {'role': 'x', 'model': 'a b'},
                      {'role': 'x', 'temperature': 1}, {'model': 'sonnet'}, 7):
            with self.subTest(entry=entry), self.assertRaises(SystemExit):
                sr.reviewer(entry, 'intent')

    def test_ask_passes_model_effort_and_budget(self):
        done = subprocess.CompletedProcess([], 0, stdout=json.dumps({'subtype': 'success', 'result': 'ok', 'num_turns': 2}))
        with mock.patch.object(stage.subprocess, 'run', return_value=done) as run:
            stage.ask('ethics-reviewer', 'p', options={'model': 'sonnet', 'effort': 'high', 'budget_usd': 2})
            cmd = run.call_args[0][0]
            self.assertEqual(cmd[cmd.index('--model')+1], 'sonnet')
            self.assertEqual(cmd[cmd.index('--effort')+1], 'high')
            self.assertEqual(cmd[cmd.index('--max-budget-usd')+1], '2')
            stage.ask('ethics-reviewer', 'p')
            cmd = run.call_args[0][0]
            self.assertNotIn('--model', cmd)
            self.assertNotIn('--effort', cmd)
        self.assertEqual(stage.LAST_RESULT['num_turns'], 2)

class ClassifyTests(Base):
    def git(self, *a):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *a], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True).stdout.strip()

    def test_a_product_intent_is_its_own_gate(self):
        self.git('init', '-q')
        Path('README.md').write_text('x', encoding='utf-8')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'base')
        base = self.git('rev-parse', 'HEAD')
        write_product()
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'product')
        self.assertEqual(classify.classify(base, 'HEAD', 'feature', 'true'),
                         {'change': 'CT-000-claimtrack', 'kind': 'gate', 'doc': 'product',
                          'path': 'intent/CT-000-claimtrack/product.md'})

    def commit(self, files, remove=()):
        for name, text in files.items():
            Path(name).parent.mkdir(parents=True, exist_ok=True)
            Path(name).write_text(text, encoding='utf-8')
        for name in remove:
            Path(name).unlink()
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'change')
        return self.git('rev-parse', 'HEAD')

    def classify_from(self, base):
        return classify.classify(base, 'HEAD', 'feature', 'true')

    INTENT, SPEC = 'intent/CT-001-status/intent.md', 'intent/CT-001-status/spec.md'

    def test_editing_a_merged_intent_is_refused(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# intent\n'})
        self.commit({self.INTENT: '# intent, changed\n'})
        self.assertEqual(self.classify_from(base), {'change': 'invalid', 'kind': 'invalid', 'reason': 'append-only'})

    def test_deleting_a_merged_intent_is_refused(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# intent\n'})
        self.commit({}, remove=[self.INTENT])
        self.assertEqual(self.classify_from(base), {'change': 'invalid', 'kind': 'invalid', 'reason': 'append-only'})

    def test_editing_the_product_intent_is_refused_even_with_a_new_intent(self):
        self.git('init', '-q')
        write_product()
        self.git('add', '-A'); self.git('commit', '-q', '-m', 'product')
        base = self.git('rev-parse', 'HEAD')
        product_file = next(Path('intent').glob('CT-000-*/product.md'))
        self.commit({str(product_file): product_file.read_text(encoding='utf-8') + 'more\n',
                     'intent/CT-002-other/intent.md': '# new\n'})
        self.assertEqual(self.classify_from(base), {'change': 'invalid', 'kind': 'invalid', 'reason': 'append-only'})

    def test_a_new_intent_that_reverses_an_earlier_one_is_a_gate(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# intent\n'})
        self.commit({'intent/CT-002-undo-status/intent.md': '# replaces CT-001\n'})
        self.assertEqual(self.classify_from(base), {'change': 'CT-002-undo-status', 'kind': 'gate', 'doc': 'intent',
                                                    'path': 'intent/CT-002-undo-status/intent.md'})

    PLAN = 'intent/CT-001-status/plan.md'

    def spec(self, body, *changes):
        return body + '\n\n' + spec_doc.section(list(changes)) + '\n'

    def test_a_spec_that_gains_a_change_is_that_changes_design(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# intent\n', 'intent/CT-002-more/intent.md': '# more\n',
                            spec_doc.PATH: self.spec('# Spec', 'CT-001-status')})
        self.commit({spec_doc.PATH: self.spec('# Spec, more', 'CT-001-status', 'CT-002-more'),
                     'intent/CT-002-more/decisions.json': '{"decisions": []}'})
        self.assertEqual(self.classify_from(base), {'change': 'CT-002-more', 'kind': 'gate', 'doc': 'spec', 'path': 'spec/spec.md'})

    def test_the_first_spec_is_a_design(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# intent\n'})
        self.commit({spec_doc.PATH: self.spec('# Spec', 'CT-001-status')})
        self.assertEqual(self.classify_from(base), {'change': 'CT-001-status', 'kind': 'gate', 'doc': 'spec', 'path': 'spec/spec.md'})

    def test_moving_a_per_change_spec_into_the_one_spec_is_a_design(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# intent\n', self.SPEC: '# old spec\n'})
        self.commit({spec_doc.PATH: self.spec('# Spec', 'CT-001-status')}, remove=[self.SPEC])
        self.assertEqual(self.classify_from(base), {'change': 'CT-001-status', 'kind': 'gate', 'doc': 'spec', 'path': 'spec/spec.md'})

    def test_a_correction_to_the_spec_is_reviewed_under_its_latest_change(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# intent\n', spec_doc.PATH: self.spec('# Spec', 'CT-001-status')})
        self.commit({spec_doc.PATH: self.spec('# Spec, fixed', 'CT-001-status'), 'README.md': 'y'})
        self.assertEqual(self.classify_from(base), {'change': 'CT-001-status', 'kind': 'gate', 'doc': 'spec', 'path': 'spec/spec.md'})

    def test_dropping_a_change_from_the_spec_is_refused(self):
        self.git('init', '-q')
        base = self.commit({spec_doc.PATH: self.spec('# Spec', 'CT-001-status', 'CT-002-more')})
        self.commit({spec_doc.PATH: self.spec('# Spec', 'CT-001-status')})
        self.assertEqual(self.classify_from(base), {'change': 'invalid', 'kind': 'invalid', 'reason': 'append-only'})

    def test_a_per_change_spec_is_refused(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# intent\n'})
        self.commit({self.SPEC: '# spec\n'})
        self.assertEqual(self.classify_from(base), {'change': 'invalid', 'kind': 'invalid', 'reason': 'one-spec'})
        base = self.git('rev-parse', 'HEAD')
        self.commit({self.SPEC: '# spec, fixed\n'})
        self.assertEqual(self.classify_from(base), {'change': 'invalid', 'kind': 'invalid', 'reason': 'one-spec'})

    def test_a_correction_to_a_plan_is_reviewed_as_a_plan(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# intent\n', self.PLAN: '# plan\n'})
        self.commit({self.PLAN: '# plan, fixed\n'})
        self.assertEqual(self.classify_from(base), {'change': 'CT-001-status', 'kind': 'gate', 'doc': 'plan', 'path': self.PLAN})

    def reviews_from(self, base, branch='feature', title=''):
        return classify.reviews(base, 'HEAD', branch, 'true', title)

    def test_a_spec_correction_and_an_added_plan_get_both_reviews(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# intent\n', spec_doc.PATH: self.spec('# Spec', 'CT-001-status')})
        self.commit({spec_doc.PATH: self.spec('# Spec, fixed', 'CT-001-status'), self.PLAN: '# plan\n'})
        self.assertEqual(self.reviews_from(base), [
            {'change': 'CT-001-status', 'kind': 'gate', 'doc': 'spec', 'path': spec_doc.PATH},
            {'change': 'CT-001-status', 'kind': 'gate', 'doc': 'plan', 'path': self.PLAN}])

    def test_a_design_and_a_plan_in_one_pr_get_every_review_in_stage_order(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# i\n', 'intent/CT-002-more/intent.md': '# m\n'})
        self.commit({spec_doc.PATH: self.spec('# Spec', 'CT-002-more'), self.PLAN: '# p\n'})
        self.assertEqual(self.reviews_from(base), [
            {'change': 'CT-002-more', 'kind': 'gate', 'doc': 'spec', 'path': spec_doc.PATH},
            {'change': 'CT-001-status', 'kind': 'gate', 'doc': 'plan', 'path': self.PLAN}])

    def test_an_intent_and_the_spec_in_one_pr_get_both_reviews(self):
        self.git('init', '-q')
        base = self.commit({'README.md': 'x'})
        self.commit({self.INTENT: '# i\n', spec_doc.PATH: self.spec('# Spec', 'CT-001-status')})
        self.assertEqual([(r['doc'], r['change']) for r in self.reviews_from(base)],
                         [('intent', 'CT-001-status'), ('spec', 'CT-001-status')])

    def test_code_under_the_build_paths_gets_the_build_review_whatever_the_branch(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# i\n', 'intent/CT-002-more/intent.md': '# m\n',
                            spec_doc.PATH: self.spec('# Spec', 'CT-001-status', 'CT-002-more')})
        self.commit({'app/main.ts': 'code\n'})
        with mock.patch.dict(os.environ, {'HARNESS_BUILD_PATHS': 'app/'}):
            # The change the title names, by number or in full; else the spec's latest change.
            self.assertEqual(self.reviews_from(base, 'build/by-hand', 'CT-001 build, part 1 of 2'),
                             [{'change': 'CT-001-status', 'kind': 'build'}])
            self.assertEqual(self.reviews_from(base, 'build/by-hand', 'CT-002-more part 1 of 1'),
                             [{'change': 'CT-002-more', 'kind': 'build'}])
            self.assertEqual(self.reviews_from(base, 'build/by-hand', 'Fix a typo'), [{'change': 'CT-002-more', 'kind': 'build'}])
        # Without build paths only a generated build branch marks code, as before.
        self.assertEqual(self.reviews_from(base, 'build/by-hand'), [])
        self.assertEqual(self.reviews_from(base, 'automation/CT-001-status/build-0123456789ab'), [{'change': 'CT-001-status', 'kind': 'build'}])

    def test_a_spec_and_code_in_one_pr_get_the_spec_and_the_build_review(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# i\n'})
        self.commit({spec_doc.PATH: self.spec('# Spec', 'CT-001-status'), 'app/main.ts': 'code\n'})
        with mock.patch.dict(os.environ, {'HARNESS_BUILD_PATHS': 'app/'}):
            self.assertEqual(self.reviews_from(base), [
                {'change': 'CT-001-status', 'kind': 'gate', 'doc': 'spec', 'path': spec_doc.PATH},
                {'change': 'CT-001-status', 'kind': 'build'}])

    def test_code_with_no_change_to_review_against_is_refused(self):
        self.git('init', '-q')
        base = self.commit({'README.md': 'x'})
        self.commit({'app/main.ts': 'code\n'})
        with mock.patch.dict(os.environ, {'HARNESS_BUILD_PATHS': 'app/'}):
            self.assertEqual(self.reviews_from(base), [{'change': 'invalid', 'kind': 'invalid', 'reason': 'no-change'}])

    def test_a_bad_build_path_fails_loudly(self):
        self.git('init', '-q')
        base = self.commit({'README.md': 'x'})
        self.commit({'app/main.ts': 'code\n'})
        for bad in ('app', 'intent/', '.github/', '../app/'):
            with mock.patch.dict(os.environ, {'HARNESS_BUILD_PATHS': bad}), self.assertRaises(SystemExit):
                self.reviews_from(base)

    def test_the_reference_plan_only_grows(self):
        self.git('init', '-q')
        plan = 'docs/plan.md'
        with mock.patch.dict(os.environ, {'HARNESS_REFERENCE_PLAN': plan}):
            base = self.commit({self.INTENT: '# intent\n', plan: '# Plan\nOriginal.\n'})
            self.commit({plan: '# Plan\nOriginal.\n\n## Amendments\n\n### 2026-12-18: CT-001-status\n\nMore.\n'})
            self.assertEqual(self.classify_from(base), {})
            base = self.git('rev-parse', 'HEAD')
            self.commit({plan: '# Plan\nRewritten.\n'})
            self.assertEqual(self.classify_from(base), {'change': 'invalid', 'kind': 'invalid', 'reason': 'plan-amend'})

    def test_other_files_alone_still_get_no_review(self):
        self.git('init', '-q')
        base = self.commit({self.INTENT: '# i\n', 'intent/CT-001-status/decisions.json': '[]'})
        self.commit({'intent/CT-001-status/decisions.json': '[{}]', 'CLAUDE.md': 'rules'})
        self.assertEqual(self.classify_from(base), {})

if __name__ == '__main__':
    unittest.main()
