"""Compare the saved review reports with the roster and show one row per reviewer.

Usage: summarize_reviews.py STAGE [REPORTS_DIR]     run from the project folder
Env:   REPORTS              folder to read when REPORTS_DIR is not given
       CHECK_RESULT         build only: result of the project's own checks
       GITHUB_STEP_SUMMARY  if set, the table and the full reports are added to it

Reads REPORTS_DIR/<stage>/<persona>.json, as stage.py writes them. Exits 1 when a reviewer
blocks, when a reviewer on the roster has no valid report, or when the project checks failed.
"""
import json, os, re, sys
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[1]/'config'
OVERRIDE = Path('.claude/harness/roster.json')  # in the project; CI reads the base branch's copy
WRITERS_OVERRIDE = Path('.claude/harness/writers.json')
WRITERS = ('researcher', 'designer', 'planner', 'implementer')
STAGES = ('product', 'intent', 'spec', 'plan', 'build')
EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')
VERDICTS = ('pass', 'concerns', 'block')        # mildest first
SCHEMA = json.loads((CONFIG/'review-report.schema.json').read_text(encoding='utf-8'))
TEXT_FIELDS = ('reviewed', 'no_findings_reason', 'notes')
FINDING_FIELDS = ('severity', 'title', 'location', 'detail', 'fix')
OPTIONAL_FIELDS = ('proposed', 'ruling', 'check', 'self_check')  # may be missing or empty
RULING_URL = re.compile(r'https://[A-Za-z0-9.-]+/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/[0-9]+#issuecomment-[0-9]+')

def reviewer(entry, stage):
    """(name, options) from a roster entry: a name, or {"role", "model", "effort", "budget_usd", "verify"}.

    verify: the options for the self-check's verify-only rounds, {"model", "effort", "budget_usd"}."""
    bad = (f'Each {stage} roster entry must be a reviewer name, or {{"role": name}} with optional "model", '
           f'"effort" ({", ".join(EFFORTS)}), "budget_usd" (over 0, at most 50) and "verify" '
           '(an object with the same three, for verify-only rounds).')
    if isinstance(entry, str):
        entry = {'role': entry}
    if not isinstance(entry, dict) or set(entry) - {'role', 'model', 'effort', 'budget_usd', 'verify'}:
        sys.exit(bad)
    verify = entry.get('verify')
    if verify is not None:
        if not isinstance(verify, dict) or 'role' in verify or 'verify' in verify:
            sys.exit(bad)
        verify = reviewer({'role': entry.get('role'), **verify}, stage)[1]
    name, model, effort, budget = entry.get('role'), entry.get('model'), entry.get('effort'), entry.get('budget_usd')
    if (not isinstance(name, str) or not re.fullmatch(r'[a-z]+(?:-[a-z]+)*', name) or name == 'summary'
            or (model is not None and not (isinstance(model, str) and re.fullmatch(r'[a-z0-9][a-z0-9.\[\]-]*', model)))
            or (effort is not None and effort not in EFFORTS)
            or (budget is not None and not (isinstance(budget, (int, float)) and not isinstance(budget, bool) and 0 < budget <= 50))):
        sys.exit(bad)
    return name, {k: v for k, v in (('model', model), ('effort', effort), ('budget_usd', budget), ('verify', verify)) if v is not None}

def load_reviewers(stage):
    """Return [(name, options)] for the stage. A project may replace the list for any stage."""
    if stage not in STAGES:
        sys.exit('Unknown review stage: '+stage)
    roster = json.loads((CONFIG/'roster.json').read_text(encoding='utf-8'))
    if OVERRIDE.is_file():
        try:
            own = json.loads(OVERRIDE.read_text(encoding='utf-8-sig'))
        except ValueError as e:
            sys.exit(f'{OVERRIDE.as_posix()} is not valid JSON: {e}')
        if not isinstance(own, dict) or set(own) - set(STAGES):
            sys.exit(f'{OVERRIDE.as_posix()} must map stages ({", ".join(STAGES)}) to lists of reviewers.')
        roster.update(own)
    entries = roster[stage]
    if not isinstance(entries, list) or not entries:
        sys.exit(f'The {stage} roster must be a list of one or more different reviewers.')
    reviewers = [reviewer(e, stage) for e in entries]
    if len({n for n, _ in reviewers}) != len(reviewers):
        sys.exit(f'The {stage} roster must be a list of one or more different reviewers.')
    return reviewers

def load_writers():
    """{role: options} for the agents that write: model, effort and budget_usd from config/writers.json,
    with a project's .claude/harness/writers.json replacing any role it names."""
    writers = json.loads((CONFIG/'writers.json').read_text(encoding='utf-8'))
    if WRITERS_OVERRIDE.is_file():
        try:
            own = json.loads(WRITERS_OVERRIDE.read_text(encoding='utf-8-sig'))
        except ValueError as e:
            sys.exit(f'{WRITERS_OVERRIDE.as_posix()} is not valid JSON: {e}')
        if not isinstance(own, dict) or set(own) - set(WRITERS):
            sys.exit(f'{WRITERS_OVERRIDE.as_posix()} must map writers ({", ".join(WRITERS)}) to their options.')
        writers.update(own)
    found = {}
    for role, options in writers.items():
        if not isinstance(options, dict) or 'role' in options:
            sys.exit(f'The options for {role} must be an object with "model", "effort" or "budget_usd".')
        found[role] = reviewer({'role': role, **options}, 'writers')[1]
    return found

def load_roster(stage):
    """Return the names of the reviewers the stage needs."""
    return [name for name, _ in load_reviewers(stage)]

def model_schema():
    """The report schema without the fields stage.py fills in itself."""
    schema = json.loads(json.dumps(SCHEMA))
    for name in ('persona', 'stage'):
        del schema['properties'][name]
        schema['required'].remove(name)
    return schema

def check_report(value, persona, stage, rulings=None, checks=None, self_check=None):
    """Return the complete report, or raise ValueError. A verdict milder than its findings is raised.

    rulings: the URLs of the owner rulings the reviewer was given. A finding may cite only one
    of them, and a finding that cites a ruling must be advisory. None skips the URL check,
    for a report stage.py has already checked.
    checks: the check IDs the reviewer was given. A blocking finding that names none of them
    becomes advisory, marked new_check: a proposed new check for the owner. None keeps the
    findings as they are, for a report stage.py has already checked.
    self_check: the IDs of the self-check's findings the reviewer was given; a self_check value that
    is not one of them is cleared, so the finding counts as new. None keeps the value."""
    if not isinstance(value, dict):
        raise ValueError('the report is not an object')
    if value.get('persona', persona) != persona or value.get('stage', stage) != stage:
        raise ValueError('the report is for another reviewer or stage')
    for name in TEXT_FIELDS:
        if not isinstance(value.get(name), str):
            raise ValueError(f'{name} is missing')
    if not value['reviewed'].strip():
        raise ValueError('reviewed is empty')
    if value.get('verdict') not in VERDICTS:
        raise ValueError('the verdict is not one of '+', '.join(VERDICTS))
    findings = value.get('findings')
    if not isinstance(findings, list):
        raise ValueError('findings is missing')
    for f in findings:
        if not isinstance(f, dict) or not all(isinstance(f.get(k), str) and f[k].strip() for k in FINDING_FIELDS):
            raise ValueError('a finding is incomplete')
        if f['severity'] not in ('blocking', 'advisory'):
            raise ValueError('a finding has an unknown severity')
        if not all(isinstance(f.get(k, ''), str) for k in OPTIONAL_FIELDS):
            raise ValueError('a finding has a proposed or ruling that is not text')
        cited = f.get('ruling', '').strip()
        if cited and not RULING_URL.fullmatch(cited):
            raise ValueError('a finding cites a ruling that is not a PR comment link')
        if cited and rulings is not None and cited not in rulings:
            raise ValueError('a finding cites a ruling that is not on the PR')
        if cited and f['severity'] != 'advisory':
            raise ValueError('a finding that cites an owner ruling must be advisory')
    needed = value.get('decisions_needed', [])  # missing in reports saved before the ledger
    if not isinstance(needed, list):
        raise ValueError('decisions_needed is not a list')
    for d in needed:
        if (not isinstance(d, dict) or not all(isinstance(d.get(k), str) for k in ('ledger_id', 'question', 'location'))
                or not d['question'].strip() or not isinstance(d.get('options', []), list)
                or not all(isinstance(o, str) for o in d.get('options', []))
                or (d['ledger_id'].strip() and not re.fullmatch(r'D[1-9][0-9]{0,3}', d['ledger_id'].strip()))):
            raise ValueError('a decision needed is incomplete')
    if not findings and not needed and not value['no_findings_reason'].strip():
        raise ValueError('there are no findings and no reason why')
    kept = []
    for f in findings:
        f = {**{k: f[k] for k in FINDING_FIELDS}, **{k: f.get(k, '').strip() for k in OPTIONAL_FIELDS},
             'new_check': bool(f.get('new_check'))}
        if checks is not None and f['severity'] == 'blocking' and f['check'] not in checks:
            f.update(severity='advisory', new_check=True)
        if self_check is not None and f['self_check'] not in self_check:
            f['self_check'] = ''
        kept.append(f)
    findings = kept
    verdict = value['verdict']
    if checks is not None and verdict == 'block' and not any(f['severity'] == 'blocking' for f in findings):
        verdict = 'concerns'  # every blocker named no check the reviewer was given
    implied = 'block' if any(f['severity'] == 'blocking' for f in findings) else 'concerns' if findings else 'pass'
    return {'persona': persona, 'stage': stage, 'reviewed': value['reviewed'],
            'verdict': max(verdict, implied, key=VERDICTS.index),
            'findings': findings,
            'decisions_needed': [{'ledger_id': d['ledger_id'].strip(), 'question': d['question'].strip(),
                                  'options': [o.strip() for o in d.get('options', []) if o.strip()], 'location': d['location'].strip()} for d in needed],
            'no_findings_reason': value['no_findings_reason'], 'notes': value['notes']}

def load_reports(stage, folder):
    """Return {persona: report or None}, in roster order. None means missing or not valid.

    A report carries '_usage' when stage.py saved the reviewer's run figures beside it."""
    reports = {}
    for persona in load_roster(stage):
        try:
            value = json.loads((Path(folder)/stage/(persona+'.json')).read_text(encoding='utf-8'))
            reports[persona] = check_report(value, persona, stage)
        except (OSError, ValueError):
            reports[persona] = None
            continue
        try:
            reports[persona]['_usage'] = usage_of(json.loads((Path(folder)/stage/(persona+'.usage.json')).read_text(encoding='utf-8')))
        except (OSError, ValueError, TypeError):
            pass
    return reports

def usage_of(result):
    """The run figures from claude's JSON result: seconds, turns, tokens, cost estimate. Numbers only."""
    def number(value):
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else 0
    tokens = result.get('usage') if isinstance(result.get('usage'), dict) else {}
    return {'seconds': round(number(result.get('duration_ms'))/1000), 'turns': int(number(result.get('num_turns'))),
            'tokens': int(sum(number(tokens.get(k)) for k in ('input_tokens', 'output_tokens',
                                                             'cache_creation_input_tokens', 'cache_read_input_tokens'))),
            'cost_usd': round(float(number(result.get('total_cost_usd'))), 2)}

def usage_cell(usage):
    if not usage:
        return '-'
    minutes, seconds = divmod(usage['seconds'], 60)
    return f"{minutes}m {seconds:02}s, {usage['turns']} turns, {usage['tokens']:,} tokens, ~${usage['cost_usd']:.2f}"

def load_rulings(stage, folder):
    """The owner rulings stage.py gave the reviewers, as [{url, author}]; [] when none or unreadable."""
    try:
        value = json.loads((Path(folder)/stage/'_rulings.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    if not isinstance(value, list):
        return []
    return [r for r in value if isinstance(r, dict) and isinstance(r.get('url'), str) and RULING_URL.fullmatch(r['url'])
            and isinstance(r.get('author'), str)]

def load_self_check(stage, folder):
    """Which findings the reviewers verified first, as stage.py recorded it: 'self-check' (the PR's
    findings file), 'previous-round' (the previous PR review round's), or '' for none."""
    try:
        value = json.loads((Path(folder)/stage/'_self_check.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ''
    if not isinstance(value, dict) or not value.get('present'):
        return ''
    return 'previous-round' if value.get('source') == 'previous-round' else 'self-check'

def first_at_pr(reports):
    """Blocking findings that no self-check finding led to, grouped by check ID: {check: count}."""
    counts = {}
    for r in reports.values():
        for f in (r or {}).get('findings', []):
            if f['severity'] == 'blocking' and not f.get('self_check'):
                key = f.get('check') or 'no check'
                counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items()))

def load_note(stage, folder):
    """Why stage.py ran no reviewer, if it said so."""
    try:
        return str(json.loads((Path(folder)/stage/'_harness.json').read_text(encoding='utf-8'))['reason'])
    except (OSError, ValueError, KeyError, TypeError):
        return ''

def report_markdown(report):
    """One reviewer's full report."""
    parts = [f"## {report['persona']} — {report['verdict']}", '**Reviewed:** '+report['reviewed'].strip()]
    if report['findings']:
        parts.append('### Findings')
        for n, f in enumerate(report['findings'], 1):
            label = f"{f['check']}, " if f.get('check') else ''
            label += 'proposed new check, advisory' if f.get('new_check') else f['severity']
            text = (f"**{n}. {f['title'].strip()}** ({label})\n\n"
                    f"Where: {f['location'].strip()}\n\n{f['detail'].strip()}\n\n**Fix:** {f['fix'].strip()}")
            if f.get('proposed'):
                text += f"\n\n**Proposed:** {f['proposed']}"
            if f.get('ruling'):
                text += f"\n\n**Owner ruling:** {f['ruling']} covers this, so it does not block."
            if f.get('self_check'):
                earlier = 'Previous round' if f['self_check'].startswith('R') else 'Self-check'
                text += f"\n\n**{earlier}:** continues {f['self_check']}."
            parts.append(text)
    else:
        parts.append('**Nothing to raise:** '+report['no_findings_reason'].strip())
    if report.get('decisions_needed'):
        parts.append('### Decisions for the owner\n\n' + '\n'.join(
            f"- {(d['ledger_id'] + ': ') if d['ledger_id'] else ''}{d['question']} ({d['location']})"
            + (f" Options: {'; '.join(d['options'])}." if d['options'] else '') for d in report['decisions_needed']))
    if report['notes'].strip():
        parts.append('### Notes\n\n'+report['notes'].strip())
    return '\n\n'.join(parts)+'\n'

def cell(text, limit=220):
    """Model text quotes untrusted documents: keep it on one line, inside its cell, as plain text."""
    text = ' '.join(text.split())
    if len(text) > limit:
        text = text[:limit].rstrip()+'...'
    for char, safe in (('\\', '\\\\'), ('&', '&amp;'), ('<', '&lt;'), ('|', '\\|'), ('[', '\\['), ('@', '@​')):
        text = text.replace(char, safe)
    return text

def problems(stage, reports, check_result='', note=''):
    """Return why the check must fail, as a list of sentences. Empty means it passes."""
    found = [note] if note else []
    missing = [p for p, r in reports.items() if r is None]
    blocked = [p for p, r in reports.items() if r and r['verdict'] == 'block']
    if missing:
        found.append('No report from '+', '.join(missing)+'.')
    if blocked:
        found.append('Blocking findings from '+', '.join(blocked)+'.')
    if stage == 'build' and check_result and check_result != 'success':
        found.append('The project checks did not pass.')
    return found

def summary_markdown(stage, reports, check_result='', links=None, note='', rulings=None, self_check=False):
    """The table: one row per reviewer on the roster, with each one's run figures when known.

    rulings: the owner rulings the reviewers read. Each is listed with the findings that cite it,
    so the record does not depend on a reviewer keeping the finding it cleared."""
    links = links or {}
    failing = problems(stage, reports, check_result, note)
    lines = [f"## Review summary: {stage} — {'check fails' if failing else 'check passes'}", '']
    lines += [' '.join(failing) or 'Every reviewer on the roster reported, and none is blocking.', '']
    lines += ['| Reviewer | Verdict | Findings | What they said | Run |', '|---|---|---|---|---|']
    for persona, report in reports.items():
        name = f'[{persona}]({links[persona]})' if persona in links else persona
        if report is None:
            lines.append(f'| {name} | **missing** | - | {"Not run." if note else "No valid report for this run. The run log says why."} | - |')
            continue
        findings = report['findings']
        if findings:
            ordered = sorted(findings, key=lambda f: f['severity'] != 'blocking')
            said = '<br>'.join(f"{f['severity']}: {cell(f['title'], 160)}" for f in ordered[:5])
            if len(ordered) > 5:
                said += f'<br>and {len(ordered)-5} more'
        else:
            said = cell(report['no_findings_reason'])
        verdict = '**block**' if report['verdict'] == 'block' else report['verdict']
        lines.append(f"| {name} | {verdict} | {len(findings)} | {said} | {usage_cell(report.get('_usage'))} |")
    if stage == 'build' and check_result:
        lines += ['', f'Project checks: {check_result}.']
    applied = [(p, f) for p, r in reports.items() if r for f in r['findings'] if f.get('ruling')]
    listed = [r['url'] for r in rulings or []]
    if rulings:
        lines += ['', 'Owner rulings the reviewers read:']
        for r in rulings:
            cited = [f"{p}: {cell(f['title'], 160)}" for p, f in applied if f['ruling'] == r['url']]
            lines.append(f"- [Ruling by {cell(r['author'], 40)}]({r['url']}): "
                         + ('clears ' + '; '.join(cited) if cited else 'no finding cites it. See the reports for how it was applied.'))
    unlisted = [(p, f) for p, f in applied if f['ruling'] not in listed]
    if unlisted:
        lines += ['', 'Owner rulings applied:']
        lines += [f"- {p}: {cell(f['title'], 160)}, cleared by [this ruling]({f['ruling']})" for p, f in unlisted]
    if self_check:
        first = first_at_pr(reports)
        carried = sum(1 for r in reports.values() if r for f in r['findings'] if f.get('self_check'))
        if self_check == 'previous-round':
            lines += ['', f"Previous round: the reviewers checked its findings first. {carried} finding(s) continue one; "
                      + (f"new blockers this round, by check: {', '.join(f'{cell(k, 12)} ×{n}' for k, n in first.items())}."
                         if first else 'no new blocker this round.')]
        else:
            lines += ['', f"Self-check: the reviewers read its findings file first. {carried} finding(s) continue a self-check finding; "
                      + (f"blockers first raised at PR time, by check: {', '.join(f'{cell(k, 12)} ×{n}' for k, n in first.items())}."
                         if first else 'no blocker was first raised at PR time.')]
    proposed = [(p, f) for p, r in reports.items() if r for f in r['findings'] if f.get('new_check')]
    if proposed:
        lines += ['', 'Proposed new checks: blockers that named no check the reviewer was given, so they count as advisory. '
                  'To make one block in future, add it as a check to the skill:']
        lines += [f"- {p}: {cell(f['title'], 160)}" for p, f in proposed]
    asked = [(p, d) for p, r in reports.items() if r for d in r.get('decisions_needed', [])]
    if asked:
        lines += ['', 'Decisions the reviewers say only the owner can make (they do not fail this check; the Owner decisions check tracks the ledger):']
        lines += [f"- {p}: {cell(d['ledger_id'] + ' ' if d['ledger_id'] else '', 8)}{cell(d['question'], 200)}" for p, d in asked]
    if any(r and r.get('_usage') for r in reports.values()):
        lines += ['', 'Run figures come from Claude Code. On a plan token the cost is an estimate, not a charge.']
    return '\n'.join(lines)+'\n'

def main(stage, folder=None):
    folder = folder or os.environ.get('REPORTS')
    if not folder:
        sys.exit('Give the reports folder, or set REPORTS.')
    result = os.environ.get('CHECK_RESULT', '')
    reports = load_reports(stage, folder)
    note = load_note(stage, folder)
    table = summary_markdown(stage, reports, result, note=note, rulings=load_rulings(stage, folder),
                             self_check=load_self_check(stage, folder))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as out:
            out.write(table+'\n'+'\n'.join(report_markdown(r) for r in reports.values() if r))
    # Import here: stage.py imports this module.
    from stage import log_untrusted
    log_untrusted('review summary', table)
    failing = problems(stage, reports, result, note)
    if failing:
        sys.exit(' '.join(failing))

if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main(*sys.argv[1:])
