"""Emit one GitHub matrix row per newly accepted artifact on protected main.

Usage: route.py BEFORE AFTER      (push: stages for newly added documents)
       route.py --retry CHANGE    (manual retry: the stage after CHANGE's latest document)
"""
import json, os, re, subprocess, sys
from pathlib import Path
# The project sets its change-ID prefix, e.g. HARNESS_CHANGE_PREFIX=CT for CT-002-some-change.
prefix = os.environ.get('HARNESS_CHANGE_PREFIX', '')
if not re.fullmatch(r'[A-Z][A-Z0-9]*', prefix):
    sys.exit('Set HARNESS_CHANGE_PREFIX to the project change-ID prefix, e.g. CT.')
change_id = prefix + r'-[0-9]+-[a-z0-9]+(?:-[a-z0-9]+)*'
pattern = re.compile(r'intent/(' + change_id + r')/(intent|spec|plan)\.md')
order = ['intent', 'spec', 'plan']
next_stage = {'intent': 'design', 'spec': 'plan', 'plan': 'build'}

def require_upstream(change, artifact):
    folder = Path('intent', change)
    for required in order[:order.index(artifact) + 1]:
        if not (folder / (required + '.md')).is_file():
            sys.exit('Missing upstream document: ' + str(folder / required))

rows = {}
if sys.argv[1] == '--retry':
    change = sys.argv[2]
    if not re.fullmatch(change_id, change):
        sys.exit('Invalid change ID: ' + change)
    present = [a for a in order if (Path('intent', change) / (a + '.md')).is_file()]
    if not present:
        sys.exit('No accepted documents for ' + change)
    require_upstream(change, present[-1])
    rows[change] = {'change': change, 'stage': next_stage[present[-1]]}
else:
    before, after = sys.argv[1:]
    if before == '0' * 40:
        paths = []  # bootstrap push; do not replay historical examples
    else:
        paths = subprocess.check_output(['git','diff','--no-renames','--diff-filter=A','--name-only','-z',before,after,'--','intent/']).decode().split('\0')
    for path in paths:
        m = pattern.fullmatch(path)
        if not m:
            continue
        change, artifact = m.groups()
        if change in rows:
            sys.exit('Merge intent, spec and plan in separate reviewed PRs: ' + change)
        require_upstream(change, artifact)
        rows[change] = {'change': change, 'stage': next_stage[artifact]}
with open(os.environ['GITHUB_OUTPUT'],'a') as f:
    print('rows='+json.dumps(list(rows.values())),file=f)
