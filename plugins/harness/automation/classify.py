"""Decide which review a pull request to main needs.

Usage: classify.py BASE HEAD BRANCH SAME_REPO

Writes change=, kind=, doc= and reason= to GITHUB_OUTPUT:
  kind=build    generated implementation branch automation/<change>/build-<sha12>
  kind=gate     the PR adds exactly one stage document intent/<change>/{intent,spec,plan}.md,
                or the product intent intent/<PREFIX>-000-<name>/product.md (doc=product);
                or it adds none and changes exactly one existing spec or plan
  kind=invalid  reason=append-only: the PR changes or deletes an intent or the product intent
                that is already on main. Intents are an append-only history: a later change,
                even one that reverses an earlier intent, is a new intent.
                reason=split: the PR adds stage documents for more than one stage or change,
                or changes more than one existing spec or plan
  (empty)       nothing to review, including every PR from a fork
"""
import os, re, subprocess, sys
# The project sets its change-ID prefix, e.g. HARNESS_CHANGE_PREFIX=CT for CT-002-some-change.
prefix = os.environ.get('HARNESS_CHANGE_PREFIX', '')
if not re.fullmatch(r'[A-Z][A-Z0-9]*', prefix):
    sys.exit('Set HARNESS_CHANGE_PREFIX to the project change-ID prefix, e.g. CT.')
change_id = prefix + r'-[0-9]+-[a-z0-9]+(?:-[a-z0-9]+)*'
build_branch = re.compile(r'automation/(' + change_id + r')/build-[a-f0-9]{12}')
document = re.compile(r'intent/(' + change_id + r')/(intent|spec|plan)\.md|intent/(' + prefix + r'-000-[a-z0-9]+(?:-[a-z0-9]+)*)/(product)\.md')

def classify(base, head, branch, same_repo):
    if same_repo != 'true':
        return {}
    m = build_branch.fullmatch(branch)
    if m:
        return {'change': m.group(1), 'kind': 'build'}
    def changed(kinds):
        paths = subprocess.check_output(['git','diff','--no-renames',f'--diff-filter={kinds}','--name-only','-z',
                                         f'{base}...{head}','--','intent/']).decode().split('\0')
        return [tuple(g for g in m.groups() if g) for m in map(document.fullmatch, paths) if m]
    # Intents are history: once on main, an intent or the product intent never changes.
    if [d for d in changed('MD') if d[1] in ('intent', 'product')]:
        return {'change': 'invalid', 'kind': 'invalid', 'reason': 'append-only'}
    # A document the PR adds decides the review. With none added, a correction to an existing
    # spec or plan gets the same review that document had when it was added.
    docs = changed('A') or changed('M')
    if not docs:
        return {}
    if len(docs) > 1:
        return {'change': 'invalid', 'kind': 'invalid', 'reason': 'split'}
    return {'change': docs[0][0], 'kind': 'gate', 'doc': docs[0][1]}

if __name__ == '__main__':
    result = classify(*sys.argv[1:])
    with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
        for key in ('change', 'kind', 'doc', 'reason'):
            print(f'{key}={result.get(key, "")}', file=f)
    print(result)
