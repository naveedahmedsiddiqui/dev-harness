"""Coverage gate: run the service instrumented, run the project's integration tests against
it, and fail when line or branch coverage is below the project's minimums.

Usage: coverage_gate.py SETTINGS_JSON OUT_DIR     run from the project folder
Env:   GITHUB_STEP_SUMMARY (optional)

The service runs on this machine at 127.0.0.1, under coverage.py (Python) or c8 (Node),
with branch coverage on. It is stopped with SIGTERM so it writes its coverage data:
coverage.py does that with sigterm = true; a Node service must exit cleanly on SIGTERM.
Settings (.claude/harness/coverage.json):
  language     "python" or "node"
  start        the service's arguments after the interpreter, e.g. ["app/server.py"]; it reads PORT
  ready_path   a path that answers once the service is up, e.g. "/health"
  tests        the test command, e.g. ["python3", "scripts/test_stack.py"]
  url_env      the variable the tests read the service's URL from
  env          optional: more variables for the tests, e.g. a placeholder token
  source       folders to measure, e.g. ["services/api"]
  omit         optional: file patterns not to measure, e.g. ["*/tests/*"]
  minimum      {"lines": 80, "branches": 70}, in percent
  ready_seconds, test_seconds   optional time limits, default 30 and 1200
  postgres     optional: {"url_env": "DATABASE_URL", "setup": ["node", "db/migrate.js"]}. The workflow
               starts an empty Postgres on the runner and passes its address in HARNESS_DATABASE_URL;
               the gate gives it to the setup command, the service and the tests in url_env. setup
               (optional) runs once before the service starts, for example to apply migrations.
"""
import json, os, re, shutil, signal, socket, subprocess, sys, time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

LANGUAGES = ('python', 'node')
NAME = re.compile(r'[A-Z][A-Z0-9_]*')

class GateError(Exception):
    pass

def strings(value, key, allow_empty=False):
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value) or (not value and not allow_empty):
        raise GateError(f'{key} must be a list of non-empty strings.')
    return value

def load(path):
    """Read and check the settings. Anything missing or odd stops the gate."""
    try:
        s = json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise GateError(f'No coverage settings at {path}.')
    except ValueError as e:
        raise GateError(f'{path} is not valid JSON: {e}')
    if not isinstance(s, dict):
        raise GateError('The settings must be a JSON object.')
    known = {'language', 'start', 'ready_path', 'tests', 'url_env', 'env', 'source', 'omit', 'minimum', 'ready_seconds', 'test_seconds', 'postgres'}
    if set(s) - known:
        raise GateError(f"Unknown settings: {', '.join(sorted(set(s) - known))}.")
    if s.get('language') not in LANGUAGES:
        raise GateError('language must be "python" or "node".')
    strings(s.get('start'), 'start')
    strings(s.get('tests'), 'tests')
    for folder in strings(s.get('source'), 'source'):
        if Path(folder).is_absolute() or '..' in Path(folder).parts:
            raise GateError(f'source folder {folder} must be inside the project.')
    strings(s.setdefault('omit', []), 'omit', allow_empty=True)
    if not isinstance(s.get('ready_path'), str) or not s['ready_path'].startswith('/'):
        raise GateError('ready_path must start with /.')
    if not isinstance(s.get('url_env'), str) or not NAME.fullmatch(s['url_env']):
        raise GateError('url_env must be a variable name such as SERVICE_URL.')
    env = s.setdefault('env', {})
    if not isinstance(env, dict) or not all(NAME.fullmatch(k) and isinstance(v, str) for k, v in env.items()):
        raise GateError('env must map variable names to strings.')
    if 'PORT' in env or s['url_env'] in env:
        raise GateError('env must not set PORT or url_env; the gate sets them.')
    m = s.get('minimum')
    if not isinstance(m, dict) or set(m) != {'lines', 'branches'} or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100 for v in m.values()):
        raise GateError('minimum must be {"lines": N, "branches": N}, each from 0 to 100.')
    if 'postgres' in s:
        pg = s['postgres']
        if not isinstance(pg, dict) or set(pg) - {'url_env', 'setup'}:
            raise GateError('postgres must be {"url_env": NAME} with an optional "setup" command.')
        if not isinstance(pg.get('url_env'), str) or not NAME.fullmatch(pg['url_env']):
            raise GateError('postgres url_env must be a variable name such as DATABASE_URL.')
        if pg['url_env'] in ('PORT', s['url_env']) or pg['url_env'] in env:
            raise GateError('postgres url_env must differ from PORT, url_env and the names in env.')
        strings(pg.setdefault('setup', []), 'postgres setup', allow_empty=True)
    for key, default in (('ready_seconds', 30), ('test_seconds', 1200)):
        v = s.setdefault(key, default)
        if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 3600:
            raise GateError(f'{key} must be a whole number of seconds from 1 to 3600.')
    return s

def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]

def rcfile(s, out):
    """coverage.py settings: branches, one data file per process, and data written on SIGTERM."""
    lines = ['[run]', 'branch = true', 'parallel = true', 'sigterm = true', f"data_file = {out / 'data' / '.coverage'}",
             'source =', *[f'    {f}' for f in s['source']]]
    if s['omit']:
        lines += ['omit =', *[f'    {o}' for o in s['omit']]]
    path = out / 'coveragerc'
    path.write_text('\n'.join(lines)+'\n', encoding='utf-8')
    return path

def command(s, out):
    if s['language'] == 'python':
        return [sys.executable, '-m', 'coverage', 'run', f'--rcfile={rcfile(s, out)}', *s['start']]
    c8 = shutil.which('c8')
    if not c8:
        raise GateError('c8 is not installed.')
    return [c8, '--reporter=json-summary', '--reporter=text', f"--reports-dir={out / 'report'}",
            f"--temp-directory={out / 'data'}", *[f'--include={f}/**' for f in s['source']],
            *[f'--exclude={o}' for o in s['omit']], 'node', *s['start']]

def wait_ready(url, process, seconds):
    end = time.monotonic()+seconds
    while time.monotonic() < end:
        if process.poll() is not None:
            raise GateError(f'The service stopped before it was ready (exit {process.returncode}).')
        try:
            urlopen(url, timeout=2).close()
            return
        except HTTPError as e:
            e.close()
            if e.code < 500:
                return
        except (URLError, OSError):
            pass
        time.sleep(0.5)
    raise GateError(f'The service did not answer {url} within {seconds} seconds.')

def stop(process):
    """SIGTERM, so the service writes its coverage data. Killing it would lose the data."""
    if process.poll() is None:
        process.send_signal(signal.SIGTERM)
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise GateError('The service did not stop within 30 seconds of SIGTERM, so its coverage data is incomplete.')

def database(s):
    """The database variable for the setup, the service and the tests, or {} when none is asked for."""
    if 'postgres' not in s:
        return {}
    url = os.environ.get('HARNESS_DATABASE_URL', '')
    if not url:
        raise GateError('The settings ask for Postgres, but none was started (HARNESS_DATABASE_URL is unset). '
                        'Run the gate through coverage-gate.yml, which starts it.')
    return {s['postgres']['url_env']: url}

def setup_database(s, db, out):
    """Run the project's setup command, such as its migrations, once before the service starts."""
    if not s.get('postgres', {}).get('setup'):
        return
    with open(out / 'setup.log', 'w', encoding='utf-8') as log:
        try:
            code = subprocess.run(s['postgres']['setup'], env={**os.environ, **db}, stdout=log, stderr=subprocess.STDOUT,
                                  timeout=s['test_seconds']).returncode
        except subprocess.TimeoutExpired:
            raise GateError(f"The database setup did not finish within {s['test_seconds']} seconds.")
    if code != 0:
        raise GateError(f'The database setup failed (exit {code}); see setup.log in the coverage report.')

def run(s, out):
    """Start the service, run the tests, stop the service. Returns the test command's exit code."""
    (out / 'data').mkdir(parents=True, exist_ok=True)
    db = database(s)
    setup_database(s, db, out)
    port = free_port()
    url = f'http://127.0.0.1:{port}'
    log = open(out / 'service.log', 'w', encoding='utf-8')
    process = subprocess.Popen(command(s, out), env={**os.environ, **db, 'PORT': str(port)}, stdout=log, stderr=subprocess.STDOUT)
    try:
        wait_ready(url+s['ready_path'], process, s['ready_seconds'])
        env = {**os.environ, **s['env'], **db, s['url_env']: url}
        try:
            tests = subprocess.run(s['tests'], env=env, timeout=s['test_seconds']).returncode
        except subprocess.TimeoutExpired:
            raise GateError(f"The tests did not finish within {s['test_seconds']} seconds.")
    finally:
        try:
            stop(process)
        finally:
            log.close()
    return tests

def python_totals(s, out):
    rc = out / 'coveragerc'
    if not list((out / 'data').glob('.coverage*')):
        raise GateError('The service wrote no coverage data. It must stop on SIGTERM.')
    for step in (['combine'], ['json', '-o', str(out / 'coverage.json')]):
        subprocess.run([sys.executable, '-m', 'coverage', *step, f'--rcfile={rc}'], check=True, stdout=subprocess.DEVNULL)
    return from_coverage_py(json.loads((out / 'coverage.json').read_text(encoding='utf-8')))

def ranges(numbers):
    out, numbers = [], sorted(numbers)
    for n in numbers:
        if out and n == out[-1][1]+1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ', '.join(f'{a}' if a == b else f'{a}-{b}' for a, b in out)

def from_coverage_py(report):
    t = report['totals']
    files = [(name, f['summary']['num_statements'], f['summary']['covered_lines'], f['summary'].get('num_branches', 0),
              f['summary'].get('covered_branches', 0), ranges(f['missing_lines'])) for name, f in sorted(report['files'].items())]
    return (t['num_statements'], t['covered_lines'], t.get('num_branches', 0), t.get('covered_branches', 0)), files

def node_totals(out):
    summary = out / 'report' / 'coverage-summary.json'
    if not summary.exists():
        raise GateError('c8 wrote no coverage summary. The service must exit cleanly on SIGTERM.')
    return from_c8(json.loads(summary.read_text(encoding='utf-8')))

def from_c8(report):
    def counts(entry):
        return entry['lines']['total'], entry['lines']['covered'], entry['branches']['total'], entry['branches']['covered']
    files = [(name, *counts(entry), '') for name, entry in sorted(report.items()) if name != 'total']
    return counts(report['total']), files

def percent(covered, total):
    return 100.0 if total == 0 else 100.0*covered/total

def judge(s, totals, files):
    """Returns (passed, markdown)."""
    lines, lines_hit, branches, branches_hit = totals
    rows = [('Lines', lines_hit, lines, s['minimum']['lines']), ('Branches', branches_hit, branches, s['minimum']['branches'])]
    passed = all(percent(hit, total) >= floor for _, hit, total, floor in rows)
    if lines == 0:
        passed = False
    md = [f"## Coverage gate: {'passed' if passed else 'FAILED'}", '', '| Measure | Covered | Minimum | Result |', '|---|---|---|---|']
    for name, hit, total, floor in rows:
        ok = percent(hit, total) >= floor
        md.append(f'| {name} | {percent(hit, total):.1f}% ({hit} of {total}) | {floor}% | {"pass" if ok else "**below minimum**"} |')
    if lines == 0:
        md += ['', 'No lines were measured. Check `source` in the coverage settings.']
    if branches == 0 and lines:
        md += ['', 'No branches were found in the measured code, so branch coverage counts as 100%.']
    md += ['', 'Coverage shows which code the integration tests ran, not what they checked.', '',
           '| File | Lines | Branches | Lines not run |', '|---|---|---|---|']
    for name, n, hit, b, bhit, missing in files:
        md.append(f'| `{name}` | {percent(hit, n):.1f}% | {percent(bhit, b):.1f}% | {missing or "-"} |')
    return passed, '\n'.join(md)+'\n'

def report(text):
    print(text)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(text)

def main(settings, out_dir):
    out = Path(out_dir).resolve()
    try:
        s = load(settings)
        out.mkdir(parents=True, exist_ok=True)
        tests = run(s, out)
        if tests != 0:
            raise GateError(f'The integration tests failed (exit {tests}), so coverage was not judged.')
        totals, files = python_totals(s, out) if s['language'] == 'python' else node_totals(out)
    except GateError as e:
        report(f'## Coverage gate: FAILED\n\n{e}\n')
        return 1
    passed, text = judge(s, totals, files)
    report(text)
    return 0 if passed else 1

if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
