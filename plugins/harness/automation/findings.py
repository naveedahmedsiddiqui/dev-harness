"""The self-check's findings file: intent/<change>/review/<stage>-findings.json. Runs no model.

Usage: findings.py body FILE     print the PR-body section: open blockers, advisories, owner questions

stage.py writes the file with the proposal: each finding the self-check reviewers raised, with its
check ID, status (open, fixed or advisory) and the rounds it was raised and closed in, and the
questions they said only the owner can settle. Its text comes from models: it is data, shown as
plain text, and the PR review checks it again.
"""
import json, sys
from pathlib import Path
import summarize_reviews

STATUSES = ('open', 'fixed', 'advisory')
TEXT = ('id', 'reviewer', 'check', 'severity', 'title', 'location', 'detail', 'fix', 'status')

def parse(text):
    """The record, or raise ValueError. Unknown fields are dropped."""
    value = json.loads(text)
    if not isinstance(value, dict) or not isinstance(value.get('findings'), list) or not isinstance(value.get('decisions_needed', []), list):
        raise ValueError('not a findings record')
    items = []
    for f in value['findings']:
        if not isinstance(f, dict) or not all(isinstance(f.get(k, ''), str) for k in TEXT) or f.get('status') not in STATUSES:
            raise ValueError('a finding is incomplete')
        items.append({**{k: f.get(k, '') for k in TEXT}, 'new_check': bool(f.get('new_check')),
                      'raised': f.get('raised') if isinstance(f.get('raised'), int) else 0,
                      'closed': f.get('closed') if isinstance(f.get('closed'), int) else None})
    asked = [{'question': str(d.get('question', '')), 'reviewer': str(d.get('reviewer', '')), 'ledger_id': str(d.get('ledger_id', ''))}
             for d in value.get('decisions_needed', []) if isinstance(d, dict) and str(d.get('question', '')).strip()]
    return {'stage': str(value.get('stage', '')), 'rounds': value.get('rounds') if isinstance(value.get('rounds'), int) else 0,
            'findings': items, 'decisions_needed': asked}

def load(path):
    """The record at path, or None when there is no file or it is not valid."""
    try:
        return parse(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None

def body(record):
    """Markdown for the PR body. Every value is model text, so each is put through the summary's cell()."""
    cell = summarize_reviews.cell
    items = record['findings']
    blockers = [f for f in items if f['status'] == 'open']
    fixed = [f for f in items if f['status'] == 'fixed']
    advisories = [f for f in items if f['status'] == 'advisory']
    lines = [f"## Self-check ({record['rounds']} round(s))", '',
             f'{len(fixed)} blocker(s) fixed before this PR opened, {len(blockers)} still open, {len(advisories)} advisory.', '']
    def row(f):
        check = f"{cell(f['check'], 12)}, " if f['check'] else ''
        return f"- {check}{cell(f['reviewer'], 40)}: {cell(f['title'], 160)} ({cell(f['location'], 80)})"
    if blockers:
        lines += ['Still open (the PR review checks these first):'] + [row(f) for f in blockers] + ['']
    if advisories:
        lines += ['Advisory, for the owner (not sent back to the writer):'] + [row(f) for f in advisories] + ['']
    if record['decisions_needed']:
        lines += ['Questions the reviewers say only the owner can settle (new ones are in the decisions ledger):']
        lines += [f"- {cell(d['ledger_id'] + ' ', 8) if d['ledger_id'] else ''}{cell(d['question'], 200)}" for d in record['decisions_needed']] + ['']
    lines.append(f"The full record is `intent/<change>/review/{cell(record['stage'], 10)}-findings.json`.")
    return '\n'.join(lines) + '\n'

def main(argv):
    if len(argv) == 2 and argv[0] == 'body':
        record = load(argv[1])
        if record:
            print(body(record))
    else:
        sys.exit(__doc__)

if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1:])
