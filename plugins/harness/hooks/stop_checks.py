"""Stop hook: run the deterministic checks on what the session changed before Claude stops.

Opt-in and local: it does nothing in GitHub Actions, where the workflows run the same checks, or
unless the project has .claude/harness/lint.json. It lints the product spec spec/spec.md and every
spec.md and plan.md under intent/ that git shows as changed, and, when lint.json sets stop.command and
files outside intent/ changed, runs that command too (for example the project's type check and tests).

Exit 2 with the problems on stderr: Claude Code shows them to Claude, which keeps working.
It cannot loop: when Claude Code says the stop hook is already active and the problems are the
same as the last time this hook blocked, it lets the session stop and says what is left.
"""
import hashlib, json, os, re, subprocess, sys, tempfile
from pathlib import Path

AUTOMATION = Path(__file__).resolve().parents[1]/'automation'
COMMAND_TIMEOUT = 600

def changed(root):
    """Paths git reports as changed or new, relative to root."""
    try:
        out = subprocess.run(['git', 'status', '--porcelain', '-z', '--untracked-files=all'], cwd=root,
                             text=True, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    paths, items = [], out.split('\0')
    i = 0
    while i < len(items):
        item = items[i]
        if len(item) > 3:
            paths.append(item[3:])
            if item[0] in 'RC':
                i += 1  # the old name follows a rename or copy
        i += 1
    return paths

def problems(root, paths):
    sys.path.insert(0, str(AUTOMATION))
    os.chdir(root)
    import decisions, spec_doc, spec_lint
    found = []
    for path in paths:
        m = re.fullmatch(r'intent/([^/]+)/(spec|plan)\.md', path)
        if not Path(path).is_file():
            continue
        if path == spec_doc.PATH:
            carried = spec_doc.applied(Path(path).read_text(encoding='utf-8'))
            change, kind = (carried[-1] if carried else 'unknown'), 'spec'
        elif m:
            change, kind = m.groups()
        else:
            continue
        product, own = decisions.load(change)
        found += [f'{path}: {p}' for p in spec_lint.lint(kind, Path(path).read_text(encoding='utf-8'), change, own, product=product)]
    rules = spec_lint.config()
    command = (rules.get('stop') or {}).get('command', '').strip()
    if command and any(not p.startswith('intent/') for p in paths):
        try:
            env = {k: v for k, v in os.environ.items() if not re.search(r'TOKEN|KEY|SECRET|PASSWORD|CREDENTIAL', k, re.I)}
            result = subprocess.run(['bash', '-c', command], cwd=root, text=True, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=COMMAND_TIMEOUT, env=env)
            if result.returncode:
                found.append(f'{command} failed:\n' + '\n'.join(result.stdout.splitlines()[-60:]))
        except subprocess.TimeoutExpired:
            found.append(f'{command} took longer than {COMMAND_TIMEOUT} seconds.')
    return found

def state_file(root):
    key = hashlib.sha256(str(Path(root).resolve()).encode()).hexdigest()[:16]
    return Path(tempfile.gettempdir())/f'harness-stop-{key}.txt'

def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = {}
    root = payload.get('cwd') or os.getcwd()
    if os.environ.get('GITHUB_ACTIONS') == 'true' or not Path(root, '.claude/harness/lint.json').is_file():
        return 0
    found = problems(root, changed(root))
    state = state_file(root)
    digest = hashlib.sha256('\n'.join(found).encode()).hexdigest()
    if not found:
        state.unlink(missing_ok=True)
        return 0
    if payload.get('stop_hook_active') and state.is_file() and state.read_text(encoding='utf-8') == digest:
        # Nothing changed since the last block: stop, and leave the list for the person.
        print('The deterministic checks still fail; stopping anyway:\n' + '\n'.join(found), file=sys.stderr)
        state.unlink(missing_ok=True)
        return 0
    state.write_text(digest, encoding='utf-8')
    print('The deterministic checks fail. Fix these before stopping:\n' + '\n'.join(found), file=sys.stderr)
    return 2

if __name__ == '__main__':
    sys.exit(main())
