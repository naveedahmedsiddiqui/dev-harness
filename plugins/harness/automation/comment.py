"""Post each agent report as a PR comment, editing the earlier comment from the same role.

Usage: comment.py REPORTS_DIR
Env:   GITHUB_TOKEN, GITHUB_REPOSITORY, PR_NUM, HEAD_SHA, RUN_URL
       HARNESS_COMMENT_MARKER  hidden marker name, e.g. myproject-agent-report
Each report file is named <n>-<role>.md, as stage.py writes them.
"""
import json, os, re, sys, urllib.request
from pathlib import Path

LIMIT = 60000  # GitHub rejects comment bodies over 65536 characters
BOT = 'github-actions[bot]'
API = 'https://api.github.com'
# Kept per project so a project's existing comments are still found and edited.
MARKER = os.environ.get('HARNESS_COMMENT_MARKER', '')
if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', MARKER):
    sys.exit('Set HARNESS_COMMENT_MARKER, e.g. myproject-agent-report.')

def api(method, path, body=None):
    request = urllib.request.Request(API + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'],
                 'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'})
    with urllib.request.urlopen(request) as response:
        return json.loads(response.read() or 'null')

def marker(role):
    return f'<!-- {MARKER}:{role} -->'

def render(role, text, head, run_url):
    # Model text quotes untrusted documents: stop it from @-mentioning (notifying) anyone.
    text = text.replace('@', '@​')
    if len(text) > LIMIT:
        text = text[:LIMIT] + f'\n\n... Report truncated. The full report is in the run log.'
    return (f'{marker(role)}\n{text}\n\n---\n'
            f'Automated agent review of `{head[:12]}`. Advisory evidence, not an approval. [Run log]({run_url})')

def existing_comments(repo, pr):
    found, page = {}, 1
    while True:
        batch = api('GET', f'/repos/{repo}/issues/{pr}/comments?per_page=100&page={page}')
        for c in batch:
            m = re.match(r'<!-- ' + re.escape(MARKER) + r':([a-z-]+) -->', c.get('body') or '')
            if m and c['user']['login'] == BOT:
                found[m.group(1)] = c['id']
        if len(batch) < 100:
            return found
        page += 1

def main(folder):
    files = sorted(Path(folder).glob('*.md'), key=lambda p: int(p.name.split('-', 1)[0]))
    if not files:
        print('No reports to post.')
        return
    repo, pr = os.environ['GITHUB_REPOSITORY'], os.environ['PR_NUM']
    if not re.fullmatch(r'[0-9]+', pr):
        sys.exit('Invalid PR number.')
    current = existing_comments(repo, pr)
    for path in files:
        role = path.stem.split('-', 1)[1]
        body = render(role, path.read_text(encoding='utf-8'), os.environ['HEAD_SHA'], os.environ['RUN_URL'])
        if role in current:
            api('PATCH', f'/repos/{repo}/issues/comments/{current[role]}', {'body': body})
            print('Updated comment for', role)
        else:
            api('POST', f'/repos/{repo}/issues/{pr}/comments', {'body': body})
            print('Posted comment for', role)

if __name__ == '__main__':
    main(sys.argv[1])
