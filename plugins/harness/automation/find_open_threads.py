"""List the PR line comments that still need an answer. Runs no model.

Usage: find_open_threads.py PR_OR_EMPTY OUT_DIR     run from a full clone of the project
Env:   GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_OUTPUT, HARNESS_CHANGE_PREFIX
       HARNESS_IGNORED_AUTHORS  space-separated logins whose comments are never answered
       HARNESS_MAX_THREADS      most threads to answer per PR in one run, default 10

A thread needs an answer when it is unresolved, its latest comment from a person is from
someone with write access, and the harness has not answered that comment yet. Draft PRs count.
PRs from forks and PRs that do not target main are skipped, so fix PRs are never scanned.

Writes OUT_DIR/<pr>.json per PR with open threads, and rows=[...] to GITHUB_OUTPUT.
"""
import json, os, re, subprocess, sys, urllib.error, urllib.request
from pathlib import Path
import classify

API = os.environ.get('GITHUB_API_URL', 'https://api.github.com')
BASE = 'main'
HANDLED = re.compile(r'<!-- harness:handled comment=([0-9]+) -->')

PRS = '''query($owner:String!,$name:String!,$base:String!,$after:String){repository(owner:$owner,name:$name){
  pullRequests(states:OPEN,baseRefName:$base,first:50,after:$after){pageInfo{hasNextPage endCursor} nodes{number}}}}'''
THREADS = '''query($owner:String!,$name:String!,$pr:Int!,$after:String){repository(owner:$owner,name:$name){
  pullRequest(number:$pr){number title state baseRefName baseRefOid headRefName headRefOid isCrossRepository
    reviewThreads(first:50,after:$after){pageInfo{hasNextPage endCursor} nodes{
      id isResolved isOutdated path line originalLine
      top:comments(first:1){nodes{fullDatabaseId url diffHunk}}
      recent:comments(last:50){nodes{fullDatabaseId body createdAt author{login __typename}}}}}}}}'''

def api(method, path, body=None):
    request = urllib.request.Request(API+path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Authorization': 'Bearer '+os.environ['GITHUB_TOKEN'],
                 'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'})
    with urllib.request.urlopen(request) as response:
        return json.loads(response.read() or 'null')

def graphql(query, **variables):
    owner, name = os.environ['GITHUB_REPOSITORY'].split('/')
    result = api('POST', '/graphql', {'query': query, 'variables': {'owner': owner, 'name': name, **variables}})
    if result.get('errors'):
        sys.exit('GitHub refused the query: '+'; '.join(e.get('message', '?') for e in result['errors']))
    return result['data']['repository']

def open_prs():
    numbers, after = [], None
    while True:
        page = graphql(PRS, base=BASE, after=after)['pullRequests']
        numbers += [n['number'] for n in page['nodes']]
        if not page['pageInfo']['hasNextPage']:
            return numbers
        after = page['pageInfo']['endCursor']

def fetch(pr):
    """Return (PR details, all its review threads)."""
    threads, after = [], None
    while True:
        found = graphql(THREADS, pr=pr, after=after)['pullRequest']
        if not found:
            sys.exit(f'PR {pr} does not exist.')
        page = found.pop('reviewThreads')
        threads += page['nodes']
        if not page['pageInfo']['hasNextPage']:
            return found, threads
        after = page['pageInfo']['endCursor']

class Writers:
    """Who may be answered: people with write access who are not on the ignore list."""
    def __init__(self):
        self.ignored = {x.lower() for x in os.environ.get('HARNESS_IGNORED_AUTHORS', '').split()}
        self.known = {}

    def counts(self, author):
        """A person whose comments the scan looks at. A deleted account has no author."""
        return bool(author) and author['__typename'] == 'User' and author['login'].lower() not in self.ignored

    def can_write(self, login):
        if login not in self.known:
            try:
                level = api('GET', f"/repos/{os.environ['GITHUB_REPOSITORY']}/collaborators/{login}/permission")['permission']
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                level = 'none'
            self.known[login] = level in ('admin', 'write')
        return self.known[login]

def needs_answer(thread, writers):
    """Return the thread as the answering step needs it, or None."""
    if thread['isResolved']:
        return None
    comments = thread['recent']['nodes']
    people = [c for c in comments if writers.counts(c['author'])]
    if not people or not writers.can_write(people[-1]['author']['login']):
        return None
    latest = str(people[-1]['fullDatabaseId'])
    # Only a bot's marker counts, so a person who quotes a reply does not hide the thread.
    handled = {m for c in comments if c['author'] and c['author']['__typename'] == 'Bot' for m in HANDLED.findall(c['body'])}
    if latest in handled:
        return None
    talk = []
    for c in comments:
        if writers.counts(c['author']) and writers.can_write(c['author']['login']):
            talk.append({'from': c['author']['login'], 'body': c['body']})
        elif c['author'] and c['author']['__typename'] == 'Bot' and HANDLED.search(c['body']):
            talk.append({'from': 'an earlier answer from this harness', 'body': HANDLED.sub('', c['body']).strip()})
    top = thread['top']['nodes'][0]
    return {'id': thread['id'], 'top_comment': str(top['fullDatabaseId']), 'comment': latest, 'url': top['url'],
            'path': thread['path'], 'line': thread['line'] or thread['originalLine'], 'outdated': thread['isOutdated'],
            'hunk': top['diffHunk'], 'asked': people[-1]['createdAt'], 'talk': talk}

def open_threads(threads, writers):
    """Threads that need an answer, longest-waiting first."""
    return sorted((t for t in (needs_answer(x, writers) for x in threads) if t), key=lambda t: t['asked'])

def main(pr, out):
    if pr and not re.fullmatch(r'[0-9]{1,9}', pr):
        sys.exit('The PR must be a number, or empty for every open PR.')
    limit = int(os.environ.get('HARNESS_MAX_THREADS') or 10)
    Path(out).mkdir(parents=True, exist_ok=True)
    writers, rows = Writers(), []
    for number in [int(pr)] if pr else open_prs():
        info, threads = fetch(number)
        why = ('is not open' if info['state'] != 'OPEN' else 'is from a fork' if info['isCrossRepository']
               else f'does not target {BASE}' if info['baseRefName'] != BASE else '')
        if why:
            print(f'PR {number}: skipped, because it {why}.')
            continue
        found = open_threads(threads, writers)
        print(f'PR {number}: {len(threads)} threads, {len(found)} need an answer.')
        if not found:
            continue
        head = info['headRefOid']
        subprocess.run(['git', 'fetch', '--quiet', '--no-tags', 'origin', f'refs/pull/{number}/head'], check=True)
        subprocess.run(['git', 'cat-file', '-e', head+'^{commit}'], check=True)
        kind = classify.classify(info['baseRefOid'], head, info['headRefName'], 'true')
        if kind.get('kind') == 'invalid':
            kind = {}
        Path(out, f'{number}.json').write_text(json.dumps({
            'pr': number, 'title': info['title'], 'head': head, 'base': info['baseRefOid'], 'branch': info['headRefName'],
            'kind': kind.get('kind', ''), 'change': kind.get('change', ''), 'doc': kind.get('doc', ''),
            'threads': found[:limit], 'left_over': len(found[limit:])}, indent=2), encoding='utf-8')
        rows.append({'pr': number, 'head': head})
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as f:
            f.write('rows='+json.dumps(rows)+'\n')
    if not rows:
        print('Nothing to answer. No model runs.')
    return rows

if __name__ == '__main__':
    main(*sys.argv[1:])
