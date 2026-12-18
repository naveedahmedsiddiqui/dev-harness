"""Decide which review a pull request to main needs.

Usage: classify.py BASE HEAD BRANCH SAME_REPO

Writes change=, kind=, doc=, path= and reason= to GITHUB_OUTPUT:
  kind=build    generated implementation branch automation/<change>/build-<sha12>
  kind=gate     the PR proposes exactly one stage document: it adds intent/<change>/{intent,plan}.md
                or the product intent intent/<PREFIX>-000-<name>/product.md (doc=product), or it
                changes the product spec spec/spec.md so that its "Intents applied" list gains one
                change (doc=spec, that change). With none of those, a PR that corrects the spec
                (reviewed under the latest change it lists) or one existing plan gets that stage's
                review. path= is the document's path.
  kind=invalid  reason=append-only: the PR changes or deletes an intent or the product intent
                that is already on main, or drops a change from the spec's "Intents applied".
                Intents are an append-only history: a later change, even one that reverses an
                earlier intent, is a new intent.
                reason=one-spec: the PR adds or changes a per-change intent/<change>/spec.md. The
                whole product has one spec, spec/spec.md.
                reason=plan-amend: the PR changes the reference plan (HARNESS_REFERENCE_PLAN) other
                than by appending to it. Changes are added as dated amendments at its end.
                reason=split: the PR proposes documents for more than one stage or change, or
                corrects more than one document
  (empty)       nothing to review, including every PR from a fork
"""
import os, re, subprocess, sys
import spec_doc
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
    def invalid(reason):
        return {'change': 'invalid', 'kind': 'invalid', 'reason': reason}
    # Intents are history: once on main, an intent or the product intent never changes.
    if [d for d in changed('MD') if d[1] in ('intent', 'product')]:
        return invalid('append-only')
    # One spec for the whole product. A per-change spec may only be removed, when it moves there.
    if [d for d in changed('AM') if d[1] == 'spec']:
        return invalid('one-spec')
    plan = spec_doc.reference_plan()
    if plan and show(base, plan) and not spec_doc.appended_only(show(base, plan), show(head, plan)):
        return invalid('plan-amend')
    proposed, corrected = changed('A'), [d for d in changed('M') if d[1] == 'plan']
    if subprocess.check_output(['git', 'diff', '--name-only', f'{base}...{head}', '--', spec_doc.PATH]).strip():
        added, removed = spec_doc.compare(show(base, spec_doc.PATH), show(head, spec_doc.PATH))
        if removed:
            return invalid('append-only')
        if added:
            proposed += [(c, 'spec') for c in added]
        elif spec_doc.applied(show(head, spec_doc.PATH)):
            corrected.append((spec_doc.applied(show(head, spec_doc.PATH))[-1], 'spec'))
        else:
            return invalid('split')  # a spec with no change listed cannot be reviewed against an intent
    # A document the PR proposes decides the review. With none, a correction gets the review that
    # document had when it was proposed.
    docs = proposed or corrected
    if not docs:
        return {}
    if len(docs) > 1:
        return invalid('split')
    change, doc = docs[0]
    return {'change': change, 'kind': 'gate', 'doc': doc, 'path': spec_doc.document_path(change, doc)}

def show(commit, path):
    """The file at a commit, or '' when it is not there."""
    result = subprocess.run(['git', 'show', f'{commit}:{path}'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return result.stdout.decode('utf-8') if result.returncode == 0 else ''

if __name__ == '__main__':
    result = classify(*sys.argv[1:])
    with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
        for key in ('change', 'kind', 'doc', 'path', 'reason'):
            print(f'{key}={result.get(key, "")}', file=f)
    print(result)
