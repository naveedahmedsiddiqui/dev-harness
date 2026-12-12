"""Open the fix PR and reply in each thread. Runs no model and no PR code.

Usage: publish_answers.py THREADS_JSON ANSWERS_DIR     run from a clone, checked out at the PR's head
Env:   GITHUB_TOKEN (contents and pull requests: write), GITHUB_REPOSITORY, RUN_URL, RUN_ID
       HARNESS_BUILD_PATHS, HARNESS_BUILD_EXCLUDED_SUFFIXES, COMMIT_NAME, COMMIT_EMAIL
       HARNESS_COMMENT_MARKER, GITHUB_STEP_SUMMARY

THREADS_JSON comes from the scan. The answers come from the model job, so they are data:
only scanned threads get a reply, and the patch is checked against the allowed files again.
Exits 1 at the end if a thread got no answer, so the run shows it.
"""
import json, os, re, subprocess, sys
from pathlib import Path
import find_open_threads as scan
import scope
from address import ACTIONS, SCOPES, git
from summarize_reviews import cell

LIMIT = 20000
LABELS = {'fix': 'Fix', 'explain': 'Explain', 'push_back': 'Push back'}

def safe(text):
    """Model text must not notify anyone or carry a hidden marker."""
    return str(text).replace('@', '@​').replace('<!--', '&lt;!--').strip()[:LIMIT]

def load(folder, job):
    """The answers for scanned threads, in scan order."""
    value = json.loads(Path(folder, 'answers.json').read_text(encoding='utf-8'))
    if value['pr'] != job['pr'] or value['head'] != job['head']:
        sys.exit('The answers are for another PR or commit.')
    given = {a['id']: a for a in value['answers'] if a['action'] in ACTIONS and re.fullmatch(r'[a-z-]+', a['persona'])}
    return [{**given[t['id']], 'comment': t['comment'], 'top_comment': t['top_comment'], 'url': t['url'],
             'path': t['path'], 'line': t['line']} for t in job['threads'] if t['id'] in given]

def outcome(a):
    if a['action'] != 'fix':
        return LABELS[a['action']]
    return 'Fix' if a['fixed'] else 'Fix needed, not made'

def reply_body(a, fix_url):
    parts = [f"**{outcome(a)}** · {a['persona']}", safe(a['reply'])]
    if a['action'] == 'fix' and a['fixed']:
        parts.append(f'The change is in {fix_url}. Merge that PR to bring it into this one.')
    elif a['action'] == 'fix':
        parts.append(f"The harness could not make this change: {safe(a['note'])}. It needs a person.")
    if a['action'] == 'fix' and a['database_risk'].strip():
        parts.append('⚠️ **Database change:** '+safe(a['database_risk']))
    parts.append(f"---\nAutomated answer, not an approval. Resolve this thread yourself when you are satisfied. "
                 f"[Run log]({os.environ['RUN_URL']})\n<!-- harness:handled comment={a['comment']} -->")
    return '\n\n'.join(parts)

def pr_body(job, fixes):
    lines = [f"Fixes for review comments on #{job['pr']}. Merging this adds them to that PR, which then gets its normal review again. "
             'Nothing reaches main until that PR is merged.', '', '## Comments addressed', '']
    for a in fixes:
        lines.append(f"- [{cell(a['path'])}, line {a['line']}]({a['url']}) ({a['persona']}): {cell(a['reply'], 400)}")
    risks = [a for a in fixes if a['database_risk'].strip()]
    if risks:
        lines += ['', '## ⚠️ Database changes', ''] + [f"- {cell(a['path'])}: {cell(a['database_risk'], 400)}" for a in risks]
    return '\n'.join(lines+['', f"[Run log]({os.environ['RUN_URL']})", ''])

def publish_fix(job, folder, fixes):
    """Commit the patch on a new branch and open one PR into the original PR's branch. Safe to rerun."""
    repo = os.environ['GITHUB_REPOSITORY']
    branch = f"harness/address-{job['pr']}-{int(os.environ['RUN_ID'])}"
    owner = repo.split('/')[0]
    if not git('ls-remote', '--heads', 'origin', f'refs/heads/{branch}').strip():
        git('apply', '--cached', '--binary', str(Path(folder, 'fix.patch').resolve()))
        paths, raw = scope.staged()
        scope.check(SCOPES[job['doc']] if job['kind'] == 'gate' else 'build', job['change'], paths, raw)
        git('-c', 'user.name='+os.environ['COMMIT_NAME'], '-c', 'user.email='+os.environ['COMMIT_EMAIL'],
            'commit', '-q', '-m', f"Address review comments on PR {job['pr']}")
        git('push', '-q', 'origin', f'HEAD:refs/heads/{branch}')
    found = scan.api('GET', f'/repos/{repo}/pulls?state=all&head={owner}:{branch}')
    if found:
        return found[0]['html_url']
    return scan.api('POST', f'/repos/{repo}/pulls', {'title': f"Address review comments on PR {job['pr']}",
        'head': branch, 'base': job['branch'], 'body': pr_body(job, fixes)})['html_url']

def table(job, rows, fix_url):
    """rows: (thread, outcome, persona, reply, link)"""
    lines = [f"## Comment answers: PR {job['pr']}", '', f'Fixes: {fix_url}' if fix_url else 'No fix PR was needed.', '',
             '| Comment | Action | Role | Answer |', '|---|---|---|---|']
    for t, did, persona, reply, link in rows:
        lines.append(f"| [{cell(t['path'])}, line {t['line']}]({link}) | {did} | {persona} | {cell(reply)} |")
    if job['left_over']:
        lines += ['', f"{job['left_over']} more threads are waiting. Run it again to answer them."]
    return '\n'.join(lines)+'\n'

def post_table(job, text):
    """One comment on the PR, edited by later runs. The run summary keeps each run's own table."""
    repo, name = os.environ['GITHUB_REPOSITORY'], os.environ['HARNESS_COMMENT_MARKER']
    marker = f'<!-- {name}:comment-answers -->'
    body = f"{marker}\n{text}\n---\nAutomated answers, not an approval. Latest run only. [Run log]({os.environ['RUN_URL']})"
    page = 1
    while True:
        batch = scan.api('GET', f"/repos/{repo}/issues/{job['pr']}/comments?per_page=100&page={page}")
        for c in batch:
            if c['user']['type'] == 'Bot' and (c['body'] or '').startswith(marker):
                return scan.api('PATCH', f"/repos/{repo}/issues/comments/{c['id']}", {'body': body})
        if len(batch) < 100:
            return scan.api('POST', f"/repos/{repo}/issues/{job['pr']}/comments", {'body': body})
        page += 1

def main(threads_file, folder):
    job = json.loads(Path(threads_file).read_text(encoding='utf-8'))
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', os.environ.get('HARNESS_COMMENT_MARKER', '')):
        sys.exit('Set HARNESS_COMMENT_MARKER, e.g. myproject-agent-report.')
    answers = load(folder, job)
    # Look again: a person may have resolved or added to a thread, or an earlier attempt answered it.
    _, now = scan.fetch(job['pr'])
    waiting = {(t['id'], t['comment']) for t in scan.open_threads(now, scan.Writers())}
    current = [a for a in answers if (a['id'], a['comment']) in waiting]
    fixes = [a for a in current if a['action'] == 'fix' and a['fixed']]
    fix_url = publish_fix(job, folder, fixes) if fixes else ''
    repo = os.environ['GITHUB_REPOSITORY']
    links = {}
    for a in current:
        done = scan.api('POST', f"/repos/{repo}/pulls/{job['pr']}/comments/{a['top_comment']}/replies", {'body': reply_body(a, fix_url)})
        links[a['id']] = done['html_url']
        print('Replied in', a['url'])
    given = {a['id']: a for a in answers}
    rows, missing = [], 0
    for t in job['threads']:
        a = given.get(t['id'])
        if a is None:
            missing += 1
            rows.append((t, '**no answer**', '-', 'The role did not finish. The run log says why. Run it again to retry.', t['url']))
        elif t['id'] in links:
            rows.append((t, outcome(a), a['persona'], a['reply'], links[t['id']]))
        else:
            rows.append((t, 'no reply posted', a['persona'], 'The thread was resolved, answered or added to during this run.', t['url']))
    text = table(job, rows, fix_url)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(text)
    post_table(job, text)
    if missing:
        sys.exit(f'{missing} of {len(job["threads"])} threads got no answer. See the answer job.')

if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main(*sys.argv[1:])
