"""Post the review summary and each agent report as PR comments, editing earlier ones.

Usage: comment.py STAGE REPORTS_DIR     run from the project folder, for its roster
Env:   GITHUB_TOKEN, GITHUB_REPOSITORY, PR_NUM, HEAD_SHA, RUN_URL
       CHECK_RESULT            build only: result of the project's own checks
       HARNESS_COMMENT_MARKER  hidden marker name, e.g. myproject-agent-report
       HARNESS_REVIEW_KEY      optional, when the PR gets more than one review (classify.py): a key
                               such as "spec" or "build", put before each role in the marker, so each
                               review keeps its own summary and report comments
Reports are REPORTS_DIR/<stage>/<persona>.json, as stage.py writes them. The summary lists
every reviewer on the roster, so it is posted even when no report was saved.
"""
import json, os, re, sys, urllib.request
import previous, summarize_reviews

LIMIT = 60000  # GitHub rejects comment bodies over 65536 characters
BOT = 'github-actions[bot]'
API = 'https://api.github.com'
# Kept per project so a project's existing comments are still found and edited.
MARKER = os.environ.get('HARNESS_COMMENT_MARKER', '')
if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', MARKER):
    sys.exit('Set HARNESS_COMMENT_MARKER, e.g. myproject-agent-report.')
KEY = os.environ.get('HARNESS_REVIEW_KEY', '')
if KEY and not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', KEY):
    sys.exit('HARNESS_REVIEW_KEY must be lowercase letters, digits and hyphens.')

def api(method, path, body=None):
    request = urllib.request.Request(API + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'],
                 'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'})
    with urllib.request.urlopen(request) as response:
        return json.loads(response.read() or 'null')

def marker(role):
    return f'<!-- {MARKER}:{KEY + "--" if KEY else ""}{role} -->'

def render(role, text, head, run_url, data=''):
    # Model text quotes untrusted documents: stop it from @-mentioning (notifying) anyone.
    text = text.replace('@', '@​')
    if len(text) > LIMIT:
        text = text[:LIMIT] + f'\n\n... Report truncated. The full report is in the run log.'
    # data: the report's findings in a hidden line, which the next round reads back (previous.py).
    return (f'{marker(role)}\n' + (data + '\n' if data else '') + f'{text}\n\n---\n'
            f'Automated agent review of `{head[:12]}`. Advisory evidence, not an approval. [Run log]({run_url})')

def existing_comments(repo, pr):
    found, page = {}, 1
    while True:
        batch = api('GET', f'/repos/{repo}/issues/{pr}/comments?per_page=100&page={page}')
        for c in batch:
            m = re.match(r'<!-- ' + re.escape(MARKER) + r':(?:([a-z0-9-]+)--)?([a-z-]+) -->', c.get('body') or '')
            if m and c['user']['login'] == BOT and (m.group(1) or '') == KEY:
                found[m.group(2)] = c['id']
        if len(batch) < 100:
            return found
        page += 1

def main(stage, folder):
    repo, pr, head = os.environ['GITHUB_REPOSITORY'], os.environ['PR_NUM'], os.environ['HEAD_SHA']
    if not re.fullmatch(r'[0-9]+', pr):
        sys.exit('Invalid PR number.')
    if api('GET', f'/repos/{repo}/pulls/{pr}')['head']['sha'] != head:
        print('The PR has a newer commit. Its own run posts the comments.')
        return
    reports = summarize_reviews.load_reports(stage, folder)
    note = summarize_reviews.load_note(stage, folder)
    rulings = summarize_reviews.load_rulings(stage, folder)
    result = os.environ.get('CHECK_RESULT', '')
    current = existing_comments(repo, pr)

    def post(role, text, data=''):
        body = render(role, text, head, os.environ['RUN_URL'], data)
        if role in current:
            done = api('PATCH', f'/repos/{repo}/issues/comments/{current[role]}', {'body': body})
        else:
            done = api('POST', f'/repos/{repo}/issues/{pr}/comments', {'body': body})
        print('Updated' if role in current else 'Posted', 'comment for', role)
        current[role] = done['id']
        return done['html_url']

    # The summary goes first, so it is above the reports. Its links are added at the end.
    post('summary', summarize_reviews.summary_markdown(stage, reports, result, note=note, rulings=rulings))
    links = {role: post(role, summarize_reviews.report_markdown(r), previous.data(MARKER, head, r)) for role, r in reports.items() if r}
    for role, r in reports.items():
        if r is None and role in current:
            # Otherwise the report on an earlier commit would still look current.
            links[role] = post(role, f'## {role} — missing\n\nNo valid report for this commit. The run log says why. '
                                     "An earlier report is in this comment's edit history.")
    if links:
        post('summary', summarize_reviews.summary_markdown(stage, reports, result, links, note, rulings))

if __name__ == '__main__':
    main(*sys.argv[1:])
