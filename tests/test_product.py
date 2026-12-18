"""The product intent sets the category, the ethics checks follow it, and later reviews rely on it."""
import json, os, subprocess, sys, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
sys.path.insert(0, str(ROOT / 'tests'))
os.environ.setdefault('HARNESS_COMMENT_MARKER', 'demo-agent-report')
os.environ.setdefault('HARNESS_CHANGE_PREFIX', 'CT')
import classify, product, stage, summarize_reviews as sr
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
        self.assertIn('update the product intent first', intent['ethics-reviewer'])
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
                         {'change': 'CT-000-claimtrack', 'kind': 'gate', 'doc': 'product'})

    def commit(self, files):
        for name, text in files.items():
            Path(name).parent.mkdir(parents=True, exist_ok=True)
            Path(name).write_text(text, encoding='utf-8')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'change')
        return self.git('rev-parse', 'HEAD')

    def test_an_edit_to_an_existing_document_is_reviewed_as_its_stage(self):
        self.git('init', '-q')
        spec, intent = 'intent/CT-001-status/spec.md', 'intent/CT-001-status/intent.md'
        base = self.commit({spec: '# spec\n', intent: '# intent\n', 'README.md': 'x'})
        self.commit({spec: '# spec, fixed\n', 'README.md': 'y'})
        self.assertEqual(classify.classify(base, 'HEAD', 'feature', 'true'),
                         {'change': 'CT-001-status', 'kind': 'gate', 'doc': 'spec'})

    def test_an_added_document_wins_over_edits(self):
        self.git('init', '-q')
        base = self.commit({'intent/CT-001-status/intent.md': '# intent\n'})
        self.commit({'intent/CT-001-status/intent.md': '# intent, ruled\n', 'intent/CT-001-status/spec.md': '# spec\n'})
        self.assertEqual(classify.classify(base, 'HEAD', 'feature', 'true'),
                         {'change': 'CT-001-status', 'kind': 'gate', 'doc': 'spec'})

    def test_edits_to_two_documents_must_be_split(self):
        self.git('init', '-q')
        base = self.commit({'intent/CT-001-status/intent.md': '# i\n', 'intent/CT-001-status/spec.md': '# s\n'})
        self.commit({'intent/CT-001-status/intent.md': '# i2\n', 'intent/CT-001-status/spec.md': '# s2\n'})
        self.assertEqual(classify.classify(base, 'HEAD', 'feature', 'true'), {'change': 'invalid', 'kind': 'invalid'})

    def test_other_files_alone_still_get_no_review(self):
        self.git('init', '-q')
        base = self.commit({'intent/CT-001-status/intent.md': '# i\n', 'intent/CT-001-status/build-notes.md': 'a'})
        self.commit({'intent/CT-001-status/build-notes.md': 'b', 'CLAUDE.md': 'rules'})
        self.assertEqual(classify.classify(base, 'HEAD', 'feature', 'true'), {})

if __name__ == '__main__':
    unittest.main()
