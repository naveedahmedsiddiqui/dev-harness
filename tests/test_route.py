"""The router starts the next stage from what merged: intents and plans by file, the spec by its "Intents applied" list."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

AUTOMATION = Path(__file__).resolve().parents[1]/'plugins'/'harness'/'automation'
sys.path.insert(0, str(AUTOMATION))
import spec_doc

def spec(body, *changes):
    return body + '\n\n' + spec_doc.section(list(changes)) + '\n'

class RouteTests(unittest.TestCase):
    def setUp(self):
        self.old = os.getcwd()
        self.dir = tempfile.TemporaryDirectory()
        os.chdir(self.dir.name)
        self.git('init', '-q')

    def tearDown(self):
        os.chdir(self.old)
        self.dir.cleanup()

    def git(self, *a):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *a], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True).stdout.strip()

    def commit(self, files):
        for name, text in files.items():
            Path(name).parent.mkdir(parents=True, exist_ok=True)
            Path(name).write_text(text, encoding='utf-8')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'change')
        return self.git('rev-parse', 'HEAD')

    def route(self, *args, build_stage=None, design_stage=None):
        out = Path('out.txt')
        env = {**os.environ, 'HARNESS_CHANGE_PREFIX': 'CT', 'GITHUB_OUTPUT': str(out.resolve()), 'PYTHONPATH': str(AUTOMATION)}
        for name, value in (('HARNESS_BUILD_STAGE', build_stage), ('HARNESS_DESIGN_STAGE', design_stage)):
            env.pop(name, None)
            if value is not None:
                env[name] = value
        result = subprocess.run([sys.executable, str(AUTOMATION/'route.py'), *args], env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        rows = json.loads(out.read_text().split('rows=', 1)[1]) if out.exists() else None
        if out.exists():
            out.unlink()
        return result.returncode, rows, result.stderr

    def test_a_merged_intent_starts_the_design(self):
        before = self.commit({'README.md': 'x'})
        after = self.commit({'intent/CT-001-status/intent.md': '# i\n'})
        self.assertEqual(self.route(before, after)[1], [{'change': 'CT-001-status', 'stage': 'design'}])

    def test_a_change_the_spec_newly_carries_starts_its_build(self):
        before = self.commit({'intent/CT-001-status/intent.md': '# i\n', 'intent/CT-002-more/intent.md': '# m\n',
                              spec_doc.PATH: spec('# Spec', 'CT-001-status')})
        after = self.commit({spec_doc.PATH: spec('# Spec, more', 'CT-001-status', 'CT-002-more')})
        self.assertEqual(self.route(before, after)[1], [{'change': 'CT-002-more', 'stage': 'build'}])

    def test_with_the_build_stage_off_a_merged_spec_starts_nothing_and_a_design_still_starts(self):
        before = self.commit({'intent/CT-001-status/intent.md': '# i\n', spec_doc.PATH: spec('# Spec')})
        after = self.commit({spec_doc.PATH: spec('# Spec', 'CT-001-status'), 'intent/CT-002-more/intent.md': '# m\n'})
        code, rows, err = self.route(before, after, build_stage='false')
        self.assertEqual((code, rows), (0, [{'change': 'CT-002-more', 'stage': 'design'}]))
        self.assertIn('build stage is turned off', err)
        self.assertEqual(self.route(before, after, build_stage='true')[1],
                         [{'change': 'CT-002-more', 'stage': 'design'}, {'change': 'CT-001-status', 'stage': 'build'}])

    def test_with_the_build_stage_off_a_build_retry_is_refused(self):
        self.commit({'intent/CT-001-status/intent.md': '# i\n', spec_doc.PATH: spec('# Spec', 'CT-001-status')})
        code, rows, err = self.route('--retry', 'CT-001-status', build_stage='false')
        self.assertNotEqual(code, 0)
        self.assertIn('build stage is turned off', err)
        self.assertEqual(self.route('--retry', 'CT-001-status')[1], [{'change': 'CT-001-status', 'stage': 'build'}])

    def test_with_the_design_stage_off_a_merged_intent_starts_nothing_and_a_build_still_starts(self):
        before = self.commit({'intent/CT-001-status/intent.md': '# i\n', spec_doc.PATH: spec('# Spec')})
        after = self.commit({spec_doc.PATH: spec('# Spec', 'CT-001-status'), 'intent/CT-002-more/intent.md': '# m\n'})
        code, rows, err = self.route(before, after, design_stage='false')
        self.assertEqual((code, rows), (0, [{'change': 'CT-001-status', 'stage': 'build'}]))
        self.assertIn('design stage is turned off', err)
        self.assertEqual(self.route(before, after, design_stage='false', build_stage='false')[:2], (0, []))

    def test_with_the_design_stage_off_a_design_retry_is_refused(self):
        self.commit({'intent/CT-001-status/intent.md': '# i\n'})
        code, rows, err = self.route('--retry', 'CT-001-status', design_stage='false')
        self.assertNotEqual(code, 0)
        self.assertIsNone(rows)
        self.assertIn('design stage is turned off', err)

    def test_a_design_stage_value_other_than_true_or_false_fails(self):
        self.commit({'intent/CT-001-status/intent.md': '# i\n'})
        self.assertNotEqual(self.route('--retry', 'CT-001-status', design_stage='no')[0], 0)

    def test_a_build_stage_value_other_than_true_or_false_fails(self):
        self.commit({'README.md': 'x'})
        self.assertNotEqual(self.route('--retry', 'CT-001-status', build_stage='no')[0], 0)

    def test_a_spec_correction_starts_nothing(self):
        before = self.commit({'intent/CT-001-status/intent.md': '# i\n', spec_doc.PATH: spec('# Spec', 'CT-001-status')})
        after = self.commit({spec_doc.PATH: spec('# Spec, fixed', 'CT-001-status')})
        self.assertEqual(self.route(before, after)[1], [])

    def test_a_merged_plan_starts_the_build_once_the_spec_carries_the_change(self):
        before = self.commit({'intent/CT-001-status/intent.md': '# i\n', spec_doc.PATH: spec('# Spec', 'CT-001-status')})
        after = self.commit({'intent/CT-001-status/plan.md': '# p\n'})
        self.assertEqual(self.route(before, after)[1], [{'change': 'CT-001-status', 'stage': 'build'}])

    def test_a_change_designed_before_the_one_spec_still_reaches_its_build(self):
        before = self.commit({'intent/CT-001-status/intent.md': '# i\n', 'intent/CT-001-status/spec.md': '# old\n'})
        after = self.commit({'intent/CT-001-status/plan.md': '# p\n'})
        self.assertEqual(self.route(before, after)[1], [{'change': 'CT-001-status', 'stage': 'build'}])

    def test_a_plan_without_the_spec_is_refused(self):
        before = self.commit({'intent/CT-001-status/intent.md': '# i\n'})
        after = self.commit({'intent/CT-001-status/plan.md': '# p\n'})
        code, _, err = self.route(before, after)
        self.assertNotEqual(code, 0)
        self.assertIn('Intents applied', err)

    def test_a_retry_runs_the_stage_after_the_latest_document(self):
        self.commit({'intent/CT-001-status/intent.md': '# i\n'})
        self.assertEqual(self.route('--retry', 'CT-001-status')[1], [{'change': 'CT-001-status', 'stage': 'design'}])
        self.commit({spec_doc.PATH: spec('# Spec', 'CT-001-status')})
        self.assertEqual(self.route('--retry', 'CT-001-status')[1], [{'change': 'CT-001-status', 'stage': 'build'}])

if __name__ == '__main__':
    unittest.main()
