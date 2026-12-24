"""Decide which reviews a pull request to main needs, from what it changes.

Usage: classify.py BASE HEAD BRANCH SAME_REPO [TITLE]
Env:   HARNESS_CHANGE_PREFIX, HARNESS_REFERENCE_PLAN (optional),
       HARNESS_BUILD_PATHS (optional: space-separated folders, each ending in /, whose changes are code)

Writes reviews= (a JSON list, one entry per review, in order) and, for the first entry,
change=, kind=, doc=, path= and reason= to GITHUB_OUTPUT. Reviews are picked by content, not by
the PR's branch name or stated purpose, and a PR that mixes stages gets every review that applies:
  kind=gate     one per stage document the PR proposes or corrects: an added
                intent/<change>/{intent,plan}.md or product intent intent/<PREFIX>-000-<name>/product.md
                (doc=product), each change the product spec spec/spec.md newly lists under
                "Intents applied" (doc=spec), a correction to the spec with no new change (reviewed
                under the latest change it lists), and a corrected plan. path= is the document's path.
  kind=build    the PR changes code: it comes from a generated build branch
                automation/<change>/build-<sha12>, or it changes a file under HARNESS_BUILD_PATHS.
                The change is the branch's; else the change ID or number in TITLE (HP-003 or
                HP-003-cases); else the latest change the PR's spec lists under "Intents applied".
  kind=invalid  (a single entry) reason=append-only: the PR changes or deletes an intent or the
                product intent that is already on main, or drops a change from the spec's
                "Intents applied". Intents are an append-only history: a later change, even one that
                reverses an earlier intent, is a new intent.
                reason=one-spec: the PR adds or changes a per-change intent/<change>/spec.md. The
                whole product has one spec, spec/spec.md.
                reason=plan-amend: the PR changes the reference plan (HARNESS_REFERENCE_PLAN) other
                than by appending to it. Changes are added as dated amendments at its end.
                reason=no-change: the PR changes code, but no change could be found to review it
                against: name the change in the PR title, for example HP-003.
  (empty list)  nothing to review, including every PR from a fork

classify.py rows    reads REVIEWS (the JSON list) and prints one tab-separated line per review:
                    index, change, kind, doc, path, the stage it is reviewed as, and its comment key
                    (- for a single review; an empty doc or path is also -).
"""
import json, os, re, subprocess, sys
import spec_doc
# The project sets its change-ID prefix, e.g. HARNESS_CHANGE_PREFIX=CT for CT-002-some-change.
prefix = os.environ.get('HARNESS_CHANGE_PREFIX', '')
if not re.fullmatch(r'[A-Z][A-Z0-9]*', prefix):
    sys.exit('Set HARNESS_CHANGE_PREFIX to the project change-ID prefix, e.g. CT.')
change_id = prefix + r'-[0-9]+-[a-z0-9]+(?:-[a-z0-9]+)*'
build_branch = re.compile(r'automation/(' + change_id + r')/build-[a-f0-9]{12}')
document = re.compile(r'intent/(' + change_id + r')/(intent|spec|plan)\.md|intent/(' + prefix + r'-000-[a-z0-9]+(?:-[a-z0-9]+)*)/(product)\.md')

def build_paths():
    paths = os.environ.get('HARNESS_BUILD_PATHS', '').split()
    for path in paths:
        if not re.fullmatch(r'[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*/', path) or path.startswith(('intent/', '.')):
            sys.exit(f'HARNESS_BUILD_PATHS: {path!r} must be a folder ending in /, outside intent/ and dot folders.')
    return paths

def change_named(title, head):
    """The change a PR title names, as HP-003-cases or HP-003, when its intent folder is in the PR."""
    folders = subprocess.check_output(['git', 'ls-tree', '-d', '--name-only', f'{head}:intent']).decode().split() \
        if subprocess.run(['git', 'cat-file', '-e', f'{head}:intent'], stderr=subprocess.DEVNULL).returncode == 0 else []
    for m in re.finditer(r'\b(' + prefix + r'-[0-9]+)(-[a-z0-9]+(?:-[a-z0-9]+)*)?\b', title or ''):
        named = [f for f in folders if f == m.group(0) or (f.startswith(m.group(1) + '-') and re.fullmatch(change_id, f))]
        exact = [f for f in named if f == m.group(0)]
        if exact or len(named) == 1:
            return (exact or named)[0]
    return ''

def reviews(base, head, branch, same_repo, title=''):
    """Every review the PR needs, by what it changes. A list of dicts; see the module docstring."""
    if same_repo != 'true':
        return []
    def changed(kinds):
        paths = subprocess.check_output(['git','diff','--no-renames',f'--diff-filter={kinds}','--name-only','-z',
                                         f'{base}...{head}','--','intent/']).decode().split('\0')
        return [tuple(g for g in m.groups() if g) for m in map(document.fullmatch, paths) if m]
    def invalid(reason):
        return [{'change': 'invalid', 'kind': 'invalid', 'reason': reason}]
    # Intents are history: once on main, an intent or the product intent never changes.
    if [d for d in changed('MD') if d[1] in ('intent', 'product')]:
        return invalid('append-only')
    # One spec for the whole product. A per-change spec may only be removed, when it moves there.
    if [d for d in changed('AM') if d[1] == 'spec']:
        return invalid('one-spec')
    plan = spec_doc.reference_plan()
    if plan and show(base, plan) and not spec_doc.appended_only(show(base, plan), show(head, plan)):
        return invalid('plan-amend')
    docs = changed('A') + [d for d in changed('M') if d[1] == 'plan']
    if subprocess.check_output(['git', 'diff', '--name-only', f'{base}...{head}', '--', spec_doc.PATH]).strip():
        added, removed = spec_doc.compare(show(base, spec_doc.PATH), show(head, spec_doc.PATH))
        if removed:
            return invalid('append-only')
        if added:
            docs += [(c, 'spec') for c in added]
        elif spec_doc.applied(show(head, spec_doc.PATH)):
            docs.append((spec_doc.applied(show(head, spec_doc.PATH))[-1], 'spec'))
        else:
            # A spec that lists no change cannot be reviewed against an intent.
            return invalid('no-change')
    # Stage order, so the earlier stage's review comes first; each document once.
    order = {'product': 0, 'intent': 1, 'spec': 2, 'plan': 3}
    found = []
    for change, doc in sorted(dict.fromkeys(docs), key=lambda d: (order[d[1]], d[0])):
        found.append({'change': change, 'kind': 'gate', 'doc': doc, 'path': spec_doc.document_path(change, doc)})
    m = build_branch.fullmatch(branch)
    code = build_paths()
    touched = code and subprocess.check_output(['git', 'diff', '--name-only', f'{base}...{head}', '--', *code]).strip()
    if m or touched:
        change = m.group(1) if m else change_named(title, head)
        if not change:
            listed = spec_doc.applied(show(head, spec_doc.PATH))
            change = listed[-1] if listed else ''
        if not change:
            return invalid('no-change')
        found.append({'change': change, 'kind': 'build'})
    return found

def classify(base, head, branch, same_repo, title=''):
    """The first review the PR needs, or {}: the single-review view other scripts read."""
    found = reviews(base, head, branch, same_repo, title)
    return found[0] if found else {}

def stage_of(review):
    return review.get('doc') or review['kind']

def show(commit, path):
    """The file at a commit, or '' when it is not there."""
    result = subprocess.run(['git', 'show', f'{commit}:{path}'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return result.stdout.decode('utf-8') if result.returncode == 0 else ''

if __name__ == '__main__':
    if sys.argv[1:] == ['rows']:
        rows = [r for r in json.loads(os.environ.get('REVIEWS') or '[]') if r.get('kind') in ('gate', 'build')]
        stages = [stage_of(r) for r in rows]
        for i, r in enumerate(rows):
            for value in (r['change'], r.get('path', '')):
                if not re.fullmatch(r'[A-Za-z0-9._/-]*', value):
                    sys.exit('Unexpected characters in a review row.')
            # The comment key: none for a single review, so its comments keep their old markers.
            key = '' if len(rows) == 1 else stages[i] if stages.count(stages[i]) == 1 else f'{stages[i]}-{i + 1}'
            print('\t'.join([str(i), r['change'], r['kind'], r.get('doc', '') or '-', r.get('path', '') or '-', stages[i], key or '-']))
        sys.exit(0)
    found = reviews(*sys.argv[1:6])
    first = found[0] if found else {}
    with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
        print('reviews=' + json.dumps(found, separators=(',', ':')), file=f)
        for key in ('change', 'kind', 'doc', 'path', 'reason'):
            print(f'{key}={first.get(key, "")}', file=f)
    print(found)
