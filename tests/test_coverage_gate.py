"""The coverage gate checks its settings, measures lines and branches, and fails below either minimum."""
import contextlib, importlib.util, io, json, os, shutil, sys, tempfile, unittest, unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugins/harness/automation'))
import coverage_gate as gate

def settings(**changes):
    s = {'language': 'python', 'start': ['server.py'], 'ready_path': '/health', 'tests': [sys.executable, 'check.py'],
         'url_env': 'SERVICE_URL', 'source': ['.'], 'omit': ['check.py'], 'minimum': {'lines': 50, 'branches': 50}}
    s.update(changes)
    return {k: v for k, v in s.items() if v is not None}

class InFolder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        home = os.getcwd()
        self.addCleanup(os.chdir, home)
        self.dir = Path(tmp.name)
        os.chdir(self.dir)

    def write(self, name, value):
        Path(name).write_text(value if isinstance(value, str) else json.dumps(value), encoding='utf-8')
        return name

    def gate(self, s):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = gate.main(self.write('coverage.json', s), str(self.dir / 'out'))
        return code, out.getvalue()

class SettingsTests(InFolder):
    def test_good_settings_get_defaults(self):
        s = gate.load(self.write('c.json', settings()))
        self.assertEqual((s['env'], s['ready_seconds'], s['test_seconds']), ({}, 30, 1200))

    def test_bad_settings_stop_the_gate(self):
        cases = {
            'language': settings(language='ruby'),
            'minimum': settings(minimum={'lines': 80}),
            'from 0 to 100': settings(minimum={'lines': 80, 'branches': 101}),
            'inside the project': settings(source=['../other']),
            'must not set PORT': settings(env={'PORT': '1'}),
            'Unknown settings: shell': {**settings(), 'shell': 'x'},
            'ready_path': settings(ready_path='health'),
            'start': settings(start='server.py'),
            'url_env': settings(url_env='lower'),
            'postgres must be': settings(postgres={'url_env': 'DATABASE_URL', 'image': 'x'}),
            'postgres url_env must be': settings(postgres={'url_env': 'db'}),
            'must differ': settings(postgres={'url_env': 'SERVICE_URL'}),
            'postgres setup': settings(postgres={'url_env': 'DATABASE_URL', 'setup': 'migrate.py'}),
        }
        for message, s in cases.items():
            with self.subTest(message), self.assertRaises(gate.GateError) as e:
                gate.load(self.write('c.json', s))
            self.assertIn(message, str(e.exception))

    def test_postgres_settings_get_an_empty_setup(self):
        s = gate.load(self.write('c.json', settings(postgres={'url_env': 'DATABASE_URL'})))
        self.assertEqual(s['postgres'], {'url_env': 'DATABASE_URL', 'setup': []})

    def test_postgres_asked_for_but_not_started_fails(self):
        with unittest.mock.patch.dict(os.environ, {'HARNESS_DATABASE_URL': ''}):
            code, text = self.gate(settings(postgres={'url_env': 'DATABASE_URL'}))
        self.assertEqual(code, 1)
        self.assertIn('HARNESS_DATABASE_URL is unset', text)

    def test_missing_or_broken_settings_fail_with_a_reason(self):
        for content, reason in (('{', 'not valid JSON'), ('[]', 'JSON object')):
            with self.subTest(reason):
                self.write('broken.json', content)
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(gate.main('broken.json', str(self.dir / 'out')), 1)
                self.assertIn(reason, out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(gate.main('missing.json', str(self.dir / 'out')), 1)
        self.assertIn('No coverage settings', out.getvalue())

class JudgeTests(unittest.TestCase):
    S = settings(minimum={'lines': 80, 'branches': 60})

    def test_both_minimums_must_be_met(self):
        for totals, passed in (((10, 8, 10, 6), True), ((10, 7, 10, 9), False), ((10, 9, 10, 5), False)):
            with self.subTest(totals):
                ok, text = gate.judge(self.S, totals, [])
                self.assertEqual(ok, passed)
                self.assertIn('passed' if passed else 'FAILED', text)

    def test_no_branches_counts_as_full_and_says_so(self):
        ok, text = gate.judge(self.S, (10, 9, 0, 0), [])
        self.assertTrue(ok)
        self.assertIn('No branches were found', text)

    def test_nothing_measured_fails(self):
        ok, text = gate.judge(settings(minimum={'lines': 0, 'branches': 0}), (0, 0, 0, 0), [])
        self.assertFalse(ok)
        self.assertIn('No lines were measured', text)

    def test_coverage_py_report(self):
        report = {'totals': {'num_statements': 10, 'covered_lines': 7, 'num_branches': 4, 'covered_branches': 1},
                  'files': {'app.py': {'summary': {'num_statements': 10, 'covered_lines': 7, 'num_branches': 4, 'covered_branches': 1},
                                       'missing_lines': [3, 4, 5, 9]}}}
        totals, files = gate.from_coverage_py(report)
        self.assertEqual(totals, (10, 7, 4, 1))
        self.assertEqual(files, [('app.py', 10, 7, 4, 1, '3-5, 9')])
        self.assertIn('| `app.py` | 70.0% | 25.0% | 3-5, 9 |', gate.judge(self.S, totals, files)[1])

    def test_c8_report(self):
        entry = lambda l, lc, b, bc: {'lines': {'total': l, 'covered': lc}, 'branches': {'total': b, 'covered': bc}}
        totals, files = gate.from_c8({'total': entry(20, 18, 6, 3), '/p/app.js': entry(20, 18, 6, 3)})
        self.assertEqual((totals, files), ((20, 18, 6, 3), [('/p/app.js', 20, 18, 6, 3, '')]))

SERVER_PY = '''
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            code = 200
        elif self.path == "/a":
            code = 200
        else:
            code = 404
        self.send_response(code)
        self.end_headers()
    def log_message(self, *args):
        pass

HTTPServer(("127.0.0.1", int(os.environ["PORT"])), Handler).serve_forever()
'''

CHECK = '''
import os, sys
from urllib.request import urlopen
assert os.environ["EXTRA"] == "yes"
urlopen(os.environ["SERVICE_URL"] + "/a").close()
sys.exit(int(os.environ.get("FAIL", "0")))
'''

@unittest.skipUnless(importlib.util.find_spec('coverage') and os.name == 'posix', 'needs coverage.py and SIGTERM')
class PythonServiceTests(InFolder):
    def setUp(self):
        super().setUp()
        self.write('server.py', SERVER_PY)
        self.write('check.py', CHECK)

    def test_the_service_is_measured_with_branches(self):
        code, text = self.gate(settings(env={'EXTRA': 'yes'}, minimum={'lines': 50, 'branches': 40}))
        self.assertEqual(code, 0, text)
        self.assertIn('Coverage gate: passed', text)
        self.assertIn('`server.py`', text)
        self.assertNotIn('check.py', text.split('| File |')[1])

    def test_a_branch_minimum_above_what_ran_fails(self):
        code, text = self.gate(settings(env={'EXTRA': 'yes'}, minimum={'lines': 0, 'branches': 100}))
        self.assertEqual(code, 1)
        self.assertIn('Branches |', text)
        self.assertIn('**below minimum**', text)

    def test_failing_tests_fail_the_gate(self):
        code, text = self.gate(settings(env={'EXTRA': 'yes', 'FAIL': '3'}))
        self.assertEqual(code, 1)
        self.assertIn('integration tests failed (exit 3)', text)

    def test_a_service_that_never_answers_fails(self):
        self.write('server.py', 'import time\ntime.sleep(60)\n')
        code, text = self.gate(settings(env={'EXTRA': 'yes'}, ready_seconds=2))
        self.assertEqual(code, 1)
        self.assertIn('did not answer', text)

    def test_the_database_reaches_setup_service_and_tests(self):
        # No real Postgres is needed: the gate only passes the address on, and runs setup first.
        self.write('setup.py', 'import os\nopen("setup-ran", "w").write(os.environ["DATABASE_URL"])\n')
        self.write('check.py', CHECK + '\nassert open("setup-ran").read() == os.environ["DATABASE_URL"] == "postgresql://x"\n')
        pg = {'url_env': 'DATABASE_URL', 'setup': [sys.executable, 'setup.py']}
        with unittest.mock.patch.dict(os.environ, {'HARNESS_DATABASE_URL': 'postgresql://x'}):
            code, text = self.gate(settings(env={'EXTRA': 'yes'}, postgres=pg, omit=['check.py', 'setup.py']))
        self.assertEqual(code, 0, text)

    def test_a_failing_database_setup_stops_the_gate(self):
        self.write('setup.py', 'raise SystemExit(5)\n')
        pg = {'url_env': 'DATABASE_URL', 'setup': [sys.executable, 'setup.py']}
        with unittest.mock.patch.dict(os.environ, {'HARNESS_DATABASE_URL': 'postgresql://x'}):
            code, text = self.gate(settings(env={'EXTRA': 'yes'}, postgres=pg))
        self.assertEqual(code, 1)
        self.assertIn('database setup failed (exit 5)', text)

    def test_a_service_that_crashes_fails(self):
        self.write('server.py', 'raise SystemExit(4)\n')
        code, text = self.gate(settings(env={'EXTRA': 'yes'}))
        self.assertEqual(code, 1)
        self.assertIn('stopped before it was ready (exit 4)', text)

SERVER_JS = '''
const http = require("http");
const server = http.createServer((req, res) => {
  res.statusCode = req.url === "/health" || req.url === "/a" ? 200 : 404;
  res.end();
});
server.listen(Number(process.env.PORT), "127.0.0.1");
process.on("SIGTERM", () => server.close(() => process.exit(0)));
'''

@unittest.skipUnless(shutil.which('c8') and os.name == 'posix', 'needs c8 and SIGTERM')
class NodeServiceTests(InFolder):
    def test_a_node_service_is_measured(self):
        Path('src').mkdir()
        self.write('src/server.js', SERVER_JS)
        self.write('check.py', CHECK)
        code, text = self.gate(settings(language='node', start=['src/server.js'], source=['src'], env={'EXTRA': 'yes'},
                                        omit=[], minimum={'lines': 50, 'branches': 10}))
        self.assertEqual(code, 0, text)
        self.assertIn('server.js', text)

class ToolTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('HARNESS_REQUIRE_COVERAGE_TOOLS'), 'only in CI')
    def test_ci_has_both_tools_so_nothing_above_is_skipped(self):
        self.assertTrue(importlib.util.find_spec('coverage'), 'coverage.py is not installed')
        self.assertTrue(shutil.which('c8'), 'c8 is not installed')
        self.assertEqual(os.name, 'posix')

if __name__ == '__main__':
    unittest.main()
