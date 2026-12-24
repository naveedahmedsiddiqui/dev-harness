"""Hold a PR for the owner with a label, and let the others merge by themselves. Runs no model and no PR code.

Usage: owner_hold.py check PR [REPORTS_DIR]   the "Owner hold" check: adds the label when a reviewer put a
                                             question in decisions_needed or a ledger decision is open,
                                             then fails while the label is on the PR
       owner_hold.py recheck PR WORKFLOW_FILE run that check again after the label was added or removed
       owner_hold.py automerge PR             turn on GitHub's auto-merge, or, when the PR changes a
                                             protected path, turn it off and add the label
Env:   GITHUB_TOKEN, GITHUB_REPOSITORY
       HARNESS_OWNER_LABEL      the label's name, e.g. "needs owner"
       HARNESS_IGNORED_AUTHORS  logins that never count as the owner, e.g. a bot account
       check: HEAD_SHA; REVIEWED (true when the PR gets a review), REPORTED_AT (when its reports were
       finished, ISO 8601, UTC) and DECISIONS_RESULT (the Owner decisions job's result)
       check and automerge: HARNESS_PROTECTED_PATHS, space-separated files, or folders ending in /

Only the owner (a person with write access who is not an ignored login) takes the label off; when
anyone else does, the check puts it back. Taking it off answers the questions of the reports written
before that moment: the check adds it again only for a later review's questions.
Everything it cannot tell fails the check, so the PR waits.
"""
import json, os, re, sys, time, urllib.error, urllib.parse
from pathlib import Path
import rulings
from rulings import api, repo

JOB = 'Owner hold'
WAIT_SECONDS, WAIT_STEP = 180, 10

def label():
    name = os.environ.get('HARNESS_OWNER_LABEL', '')
    if not name.strip() or name != name.strip() or len(name) > 50 or ',' in name:
        sys.exit('Set HARNESS_OWNER_LABEL to a label name of at most 50 characters, without commas.')
    return name

def pr_number(pr):
    if not re.fullmatch(r'[0-9]+', pr):
        sys.exit('Invalid PR number.')
    return pr

def pages(path):
    found, page = [], 1
    while True:
        batch = api('GET', f'{path}?per_page=100&page={page}')
        found += batch
        if len(batch) < 100:
            return found
        page += 1

def labelled(pr):
    """Whether the label is on the PR now. GitHub label names ignore case."""
    return label().lower() in {x['name'].lower() for x in pages(f'/repos/{repo()}/issues/{pr}/labels')}

def add_label(pr):
    api('POST', f'/repos/{repo()}/issues/{pr}/labels', {'labels': [label()]})

def questions(folder):
    """Every question in the saved reports, as "reviewer: question". None when there are no reports."""
    reports = [p for p in Path(folder).glob('*/*/*.json') if not p.name.startswith('_') and not p.name.endswith('.usage.json')]
    if not reports:
        return None
    found = []
    for path in sorted(reports):
        value = json.loads(path.read_text(encoding='utf-8'))
        found += [f"{path.stem}: {d['question']}" for d in value.get('decisions_needed', [])]
    return found

def last_removal(pr):
    """(when, by the owner) of the label's latest removal, or None when it was never taken off."""
    found = [e for e in pages(f'/repos/{repo()}/issues/{pr}/events')
             if e['event'] == 'unlabeled' and (e.get('label') or {}).get('name', '').lower() == label().lower()]
    if not found:
        return None
    last = max(found, key=lambda e: e['created_at'])
    return last['created_at'], rulings.Authors('').may_rule(last.get('actor'))

def check(pr, folder='agent-reports'):
    details = api('GET', f'/repos/{repo()}/pulls/{pr_number(pr)}')
    if details['head']['sha'] != os.environ['HEAD_SHA']:
        sys.exit('The PR has a newer commit. Its own run decides.')
    if details.get('auto_merge') and protected(changed_files(pr)):
        sys.exit('Auto-merge is on, but the PR changes the pipeline or its rules. The owner merges it by hand.')
    removed, reasons = last_removal(pr), []
    if os.environ.get('REVIEWED') == 'true':
        asked = questions(folder)
        since = os.environ.get('REPORTED_AT', '')
        if asked is None or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', since):
            sys.exit('The review left no reports, so whether it has a question for the owner is not known. Re-run the review.')
        if os.environ.get('DECISIONS_RESULT') not in ('success', 'skipped'):
            asked.append('The Owner decisions check did not pass.')
        if asked and removed and removed[1] and removed[0] >= since:
            print(f'{len(asked)} question(s), and the owner has taken the label off since the reports.')
        else:
            reasons = asked
    if not reasons and removed and not removed[1] and not labelled(pr):
        reasons = ['The label was taken off by an account that may not do so.']
    if reasons:
        add_label(pr)
        # Questions quote untrusted documents: one line each, never a workflow command.
        for r in reasons:
            print('- ' + ' '.join(r.split())[:300])
        sys.exit(f'For the owner: {len(reasons)} point(s), listed above. The PR has the label "{label()}" and waits until the owner takes it off.')
    if labelled(pr):
        sys.exit(f'The PR has the label "{label()}". It waits until the owner takes it off.')
    print('No question for the owner, and no label.')

def recheck(pr, workflow):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+\.ya?ml', workflow):
        sys.exit('Give the review workflow as a file name, e.g. intent-review.yml.')
    details = api('GET', f'/repos/{repo()}/pulls/{pr_number(pr)}')
    if details['state'] != 'open':
        print('The PR is not open. Nothing to do.')
        return
    sha, deadline = details['head']['sha'], time.time() + WAIT_SECONDS
    while True:
        runs = api('GET', f'/repos/{repo()}/actions/workflows/{workflow}/runs?event=pull_request&head_sha={sha}&per_page=1')['workflow_runs']
        if not runs:
            print('No review run yet. Its own check reads the label.')
            return
        run = runs[0]
        jobs = api('GET', f"/repos/{repo()}/actions/runs/{run['id']}/jobs?filter=latest&per_page=100")['jobs']
        job = next((j for j in jobs if j['name'].split(' / ')[-1] == JOB), None)
        if run['status'] == 'completed':
            break
        if job is None or job['status'] in ('queued', 'waiting', 'pending', 'requested'):
            print('The review is still running. Its own check, at the end, reads the label.')
            return
        if time.time() > deadline:
            sys.exit(f"The review run {run['html_url']} has not finished. Re-run its {JOB} job once it has.")
        time.sleep(WAIT_STEP)
    if job is None:
        sys.exit(f"The review run {run['html_url']} has no {JOB} job. Push a commit, or re-run the review.")
    if job['conclusion'] == ('failure' if labelled(pr) else 'success'):
        print(f'The {JOB} check already matches the label.')
        return
    api('POST', f"/repos/{repo()}/actions/jobs/{job['id']}/rerun")
    print(f"Checking again: {job['html_url']}")

def changed_files(pr):
    return pages(f'/repos/{repo()}/pulls/{pr}/files')

def protected(files):
    """The changed files under a protected path. A renamed file counts under both names."""
    paths = os.environ.get('HARNESS_PROTECTED_PATHS', '').split()
    # GitHub lists at most 3000 files; past that, a protected one could be missing from the list.
    if paths and len(files) >= 3000:
        return ['more files than GitHub lists']
    names = {n for f in files for n in (f['filename'], f.get('previous_filename')) if n}
    return sorted(n for n in names if any(n.startswith(p) if p.endswith('/') else n == p for p in paths))

def graphql(query, variables):
    answer = api('POST', '/graphql', {'query': query, 'variables': variables})
    if answer.get('errors'):
        return ' '.join(e.get('message', '') for e in answer['errors'])
    return ''

def automerge(pr):
    details = api('GET', f'/repos/{repo()}/pulls/{pr_number(pr)}')
    if details['state'] != 'open' or details['draft'] or (details['head']['repo'] or {}).get('full_name') != repo():
        print('Not an open, ready PR from this repository. Nothing to do.')
        return
    kept = protected(changed_files(pr))
    if kept:
        if details.get('auto_merge'):
            problem = graphql('mutation($id: ID!) { disablePullRequestAutoMerge(input: {pullRequestId: $id}) { clientMutationId } }',
                              {'id': details['node_id']})
            if problem:
                sys.exit('Auto-merge could not be turned off: ' + problem)
        add_label(pr)
        print('Changes the pipeline or its rules, so the owner merges it: ' + ', '.join(kept[:10]))
        return
    if details.get('auto_merge'):
        print('Auto-merge is already on.')
        return
    problem = graphql('mutation($id: ID!) { enablePullRequestAutoMerge(input: {pullRequestId: $id, mergeMethod: MERGE}) { clientMutationId } }',
                      {'id': details['node_id']})
    if problem:
        sys.exit('Auto-merge could not be turned on, so the PR waits for a person to merge it: ' + problem)
    print('Auto-merge is on: GitHub merges the PR once every required check passes.')

if __name__ == '__main__':
    commands = {'check': (check, (1, 2)), 'recheck': (recheck, (2,)), 'automerge': (automerge, (1,))}
    name, args = (sys.argv[1] if len(sys.argv) > 1 else ''), sys.argv[2:]
    if name not in commands or len(args) not in commands[name][1]:
        sys.exit(__doc__)
    commands[name][0](*args)
