"""Emit one GitHub matrix row per newly accepted artifact on protected main.

Usage: route.py BEFORE AFTER      (push: the design for each newly added intent, and the build for each
                                   change the product spec newly lists under "Intents applied")
       route.py --retry CHANGE    (manual retry: the stage after CHANGE's latest document)

HARNESS_DESIGN_STAGE=false and HARNESS_BUILD_STAGE=false (intent-flow's design-stage and build-stage
inputs) each turn one stage off without removing it, for a project whose sessions write the spec or the
code: a merged intent starts no design, a merged spec starts no build, and a retry of that stage is refused.

There is no plan stage: the spec is detailed enough to build from, and the build PR carries a change
summary for its reviewers. A plan.md merged before this (a change already in flight) still starts its build.
"""
import json, os, re, subprocess, sys
from pathlib import Path
import spec_doc
# The project sets its change-ID prefix, e.g. HARNESS_CHANGE_PREFIX=CT for CT-002-some-change.
prefix = os.environ.get('HARNESS_CHANGE_PREFIX', '')
if not re.fullmatch(r'[A-Z][A-Z0-9]*', prefix):
    sys.exit('Set HARNESS_CHANGE_PREFIX to the project change-ID prefix, e.g. CT.')
change_id = prefix + r'-[0-9]+-[a-z0-9]+(?:-[a-z0-9]+)*'
pattern = re.compile(r'intent/(' + change_id + r')/(intent|plan)\.md')
order = ['intent', 'spec', 'plan']
next_stage = {'intent': 'design', 'spec': 'build', 'plan': 'build'}
not_run = {'design': 'no spec is generated for {change}', 'build': '{change} is not built'}

def stage_on(stage):
    name = f'HARNESS_{stage.upper()}_STAGE'
    value = os.environ.get(name, 'true').strip().lower()
    if value not in ('true', 'false'):
        sys.exit(f'{name} must be true or false, not {value!r}')
    return value == 'true'

on = {stage: stage_on(stage) for stage in ('design', 'build')}

def turned_off(stage, change):
    return f'The {stage} stage is turned off for this project ({stage}-stage: false); {not_run[stage].format(change=change)}.'

def spec_at(commit=None):
    """The product spec in the working tree, or at a commit; '' when there is none."""
    if commit is None:
        path = Path(spec_doc.PATH)
        return path.read_text(encoding='utf-8') if path.is_file() else ''
    result = subprocess.run(['git', 'show', f'{commit}:{spec_doc.PATH}'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return result.stdout.decode('utf-8') if result.returncode == 0 else ''

def present(change, artifact):
    folder = Path('intent', change)
    if artifact == 'spec':
        # The product spec carries the change. A change designed before the one spec keeps its own.
        return change in spec_doc.applied(spec_at()) or (folder / 'spec.md').is_file()
    return (folder / (artifact + '.md')).is_file()

def require_upstream(change, artifact):
    for required in order[:order.index(artifact) + 1]:
        if not present(change, required):
            where = (f'{spec_doc.PATH} does not list it under "Intents applied"' if required == 'spec'
                     else f'intent/{change}/{required}.md')
            sys.exit(f'Missing upstream document for {change}: {where}')

rows = {}
if sys.argv[1] == '--retry':
    change = sys.argv[2]
    if not re.fullmatch(change_id, change):
        sys.exit('Invalid change ID: ' + change)
    accepted = [a for a in order if present(change, a) and (a != 'plan' or present(change, 'spec'))]
    if not accepted:
        sys.exit('No accepted documents for ' + change)
    require_upstream(change, accepted[-1])
    stage = next_stage[accepted[-1]]
    if not on[stage]:
        sys.exit(turned_off(stage, change))
    rows[change] = {'change': change, 'stage': stage}
else:
    before, after = sys.argv[1:]
    found = []
    if before != '0' * 40:  # a bootstrap push does not replay historical examples
        paths = subprocess.check_output(['git','diff','--no-renames','--diff-filter=A','--name-only','-z',before,after,'--','intent/']).decode().split('\0')
        found = [m.groups() for m in map(pattern.fullmatch, paths) if m]
        found += [(change, 'spec') for change in spec_doc.compare(spec_at(before), spec_at(after))[0]]
    for change, artifact in found:
        if change in rows:
            sys.exit('Merge intent, spec and plan in separate reviewed PRs: ' + change)
        require_upstream(change, artifact)
        stage = next_stage[artifact]
        if not on[stage]:
            print(turned_off(stage, change), file=sys.stderr)
            continue
        rows[change] = {'change': change, 'stage': stage}
with open(os.environ['GITHUB_OUTPUT'],'a') as f:
    print('rows='+json.dumps(list(rows.values())),file=f)
