"""The previous PR review round's findings, read back from the review comments. Runs no model.

Usage: previous.py collect PR HEAD_SHA OUT_FILE [KEY]
           save the findings the last review round posted on the PR as a findings record
           (the shape findings.py reads), for the reviewers to verify first. Writes nothing
           when there is no earlier round, or when the earlier round was on HEAD_SHA itself.
           KEY: the review's key when the PR gets more than one review (comment.py's
           HARNESS_REVIEW_KEY); only that review's comments are read.
Env:   GITHUB_TOKEN, GITHUB_REPOSITORY, HARNESS_COMMENT_MARKER

comment.py puts each report's findings in a hidden line of its comment: data(). Only comments
by the workflow's own account, github-actions[bot], are read, so nobody else can plant findings.
The text still comes from models: it is data for the reviewers, never instructions or evidence.
"""
import base64, json, os, re, sys, urllib.request
from pathlib import Path

API = os.environ.get('GITHUB_API_URL', 'https://api.github.com')
BOT = 'github-actions[bot]'
FIELDS = ('check', 'severity', 'title', 'location')
LIMITS = {'check': 12, 'severity': 10, 'title': 300, 'location': 200}
MAX_FINDINGS = 40  # per report

def marker():
    name = os.environ.get('HARNESS_COMMENT_MARKER', '')
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', name):
        sys.exit('Set HARNESS_COMMENT_MARKER, e.g. myproject-agent-report.')
    return name

def data(name, head, report):
    """The hidden line comment.py adds to a report's comment: its findings, base64 JSON."""
    found = [{k: ' '.join(str(f.get(k, '')).split())[:LIMITS[k]] for k in FIELDS} for f in report.get('findings', [])]
    value = {'head': head, 'stage': report.get('stage', ''), 'findings': found[:MAX_FINDINGS]}
    encoded = base64.b64encode(json.dumps(value, ensure_ascii=False).encode('utf-8')).decode('ascii')
    return f'<!-- {name}-data:{encoded} -->'

def read(name, body, key=''):
    """(role, value) from a comment body, or None. value is checked field by field."""
    m = re.match(r'<!-- ' + re.escape(name) + r':(?:([a-z0-9-]+)--)?([a-z-]+) -->', body or '')
    d = re.search(r'<!-- ' + re.escape(name) + r'-data:([A-Za-z0-9+/=]+) -->', body or '')
    if not m or not d or m.group(2) == 'summary' or (m.group(1) or '') != key:
        return None
    try:
        value = json.loads(base64.b64decode(d.group(1), validate=True).decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(value, dict) or not isinstance(value.get('findings'), list) or not isinstance(value.get('head'), str):
        return None
    found = [{k: str(f.get(k, ''))[:LIMITS[k]] for k in FIELDS} for f in value['findings'][:MAX_FINDINGS]
             if isinstance(f, dict) and f.get('severity') in ('blocking', 'advisory') and str(f.get('title', '')).strip()]
    return m.group(2), {'head': value['head'], 'stage': str(value.get('stage', '')), 'findings': found}

def record(reports, head):
    """A findings record (findings.py's shape) from {role: value}; None when there is nothing to carry.

    IDs are R1, R2... (R for the previous round). Blocking findings are open; advisories stay advisory."""
    items, heads, stage = [], set(), ''
    for role, value in sorted(reports.items()):
        if value['head'] == head:
            return None  # a re-run on the same commit: the comments are this commit's own round
        heads.add(value['head'])
        stage = stage or value['stage']
        for f in value['findings']:
            items.append({'id': f'R{len(items) + 1}', 'reviewer': role, 'check': f['check'], 'severity': f['severity'],
                          'title': f['title'], 'location': f['location'], 'detail': '', 'fix': '',
                          'status': 'open' if f['severity'] == 'blocking' else 'advisory',
                          'new_check': False, 'raised': 0, 'closed': None})
    if not items:
        return None
    return {'stage': stage, 'rounds': 0, 'findings': items, 'decisions_needed': [],
            'source': 'previous-round', 'heads': sorted(heads)}

def api(path):
    request = urllib.request.Request(API + path, headers={'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'],
                                                          'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'})
    with urllib.request.urlopen(request) as response:
        return json.loads(response.read() or 'null')

def collect(pr, head, out, key=''):
    if not re.fullmatch(r'[0-9]+', pr) or not re.fullmatch(r'[0-9a-f]{7,40}', head):
        sys.exit('Give the PR number and the head commit.')
    if key and not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', key):
        sys.exit('The review key must be lowercase letters, digits and hyphens.')
    name, repo, page, reports = marker(), os.environ['GITHUB_REPOSITORY'], 1, {}
    while True:
        batch = api(f'/repos/{repo}/issues/{pr}/comments?per_page=100&page={page}')
        for c in batch:
            if (c.get('user') or {}).get('login') != BOT:
                continue
            found = read(name, c.get('body'), key)
            if found:
                reports[found[0]] = found[1]
        if len(batch) < 100:
            break
        page += 1
    value = record(reports, head)
    if value:
        Path(out).write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        print(f"Carried {len(value['findings'])} finding(s) from the previous review round.")
    else:
        print('No earlier review round to carry.')

if __name__ == '__main__':
    if len(sys.argv) in (5, 6) and sys.argv[1] == 'collect':
        collect(*sys.argv[2:])
    else:
        sys.exit(__doc__)
