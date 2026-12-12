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
STAGES = ('intent', 'spec', 'plan', 'build')
VERDICTS = ('pass', 'concerns', 'block')        # mildest first
SCHEMA = json.loads((CONFIG/'review-report.schema.json').read_text(encoding='utf-8'))
TEXT_FIELDS = ('reviewed', 'no_findings_reason', 'notes')
FINDING_FIELDS = ('severity', 'title', 'location', 'detail', 'fix')

def load_roster(stage):
    """Return the reviewers the stage needs. A project may replace the list for any stage."""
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
    names = roster[stage]
    if (not isinstance(names, list) or not names
            or not all(isinstance(n, str) and re.fullmatch(r'[a-z]+(?:-[a-z]+)*', n) and n != 'summary' for n in names)
            or len(set(names)) != len(names)):
        sys.exit(f'The {stage} roster must be a list of one or more different reviewer names.')
    return names

def model_schema():
    """The report schema without the fields stage.py fills in itself."""
    schema = json.loads(json.dumps(SCHEMA))
    for name in ('persona', 'stage'):
        del schema['properties'][name]
        schema['required'].remove(name)
    return schema

def check_report(value, persona, stage):
    """Return the complete report, or raise ValueError. A verdict milder than its findings is raised."""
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
    if not findings and not value['no_findings_reason'].strip():
        raise ValueError('there are no findings and no reason why')
    implied = 'block' if any(f['severity'] == 'blocking' for f in findings) else 'concerns' if findings else 'pass'
    return {'persona': persona, 'stage': stage, 'reviewed': value['reviewed'],
            'verdict': max(value['verdict'], implied, key=VERDICTS.index),
            'findings': [{k: f[k] for k in FINDING_FIELDS} for f in findings],
            'no_findings_reason': value['no_findings_reason'], 'notes': value['notes']}

def load_reports(stage, folder):
    """Return {persona: report or None}, in roster order. None means missing or not valid."""
    reports = {}
    for persona in load_roster(stage):
        try:
            value = json.loads((Path(folder)/stage/(persona+'.json')).read_text(encoding='utf-8'))
            reports[persona] = check_report(value, persona, stage)
        except (OSError, ValueError):
            reports[persona] = None
    return reports

def report_markdown(report):
    """One reviewer's full report."""
    parts = [f"## {report['persona']} — {report['verdict']}", '**Reviewed:** '+report['reviewed'].strip()]
    if report['findings']:
        parts.append('### Findings')
        for n, f in enumerate(report['findings'], 1):
            parts.append(f"**{n}. {f['title'].strip()}** ({f['severity']})\n\n"
                         f"Where: {f['location'].strip()}\n\n{f['detail'].strip()}\n\n**Fix:** {f['fix'].strip()}")
    else:
        parts.append('**Nothing to raise:** '+report['no_findings_reason'].strip())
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

def problems(stage, reports, check_result=''):
    """Return why the check must fail, as a list of sentences. Empty means it passes."""
    found = []
    missing = [p for p, r in reports.items() if r is None]
    blocked = [p for p, r in reports.items() if r and r['verdict'] == 'block']
    if missing:
        found.append('No report from '+', '.join(missing)+'.')
    if blocked:
        found.append('Blocking findings from '+', '.join(blocked)+'.')
    if stage == 'build' and check_result and check_result != 'success':
        found.append('The project checks did not pass.')
    return found

def summary_markdown(stage, reports, check_result='', links=None):
    """The table: one row per reviewer on the roster."""
    links = links or {}
    failing = problems(stage, reports, check_result)
    lines = [f"## Review summary: {stage} — {'check fails' if failing else 'check passes'}", '']
    lines += [' '.join(failing) or 'Every reviewer on the roster reported, and none is blocking.', '']
    lines += ['| Reviewer | Verdict | Findings | What they said |', '|---|---|---|---|']
    for persona, report in reports.items():
        name = f'[{persona}]({links[persona]})' if persona in links else persona
        if report is None:
            lines.append(f'| {name} | **missing** | - | No valid report for this run. The run log says why. |')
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
        lines.append(f'| {name} | {verdict} | {len(findings)} | {said} |')
    if stage == 'build' and check_result:
        lines += ['', f'Project checks: {check_result}.']
    return '\n'.join(lines)+'\n'

def main(stage, folder=None):
    folder = folder or os.environ.get('REPORTS')
    if not folder:
        sys.exit('Give the reports folder, or set REPORTS.')
    result = os.environ.get('CHECK_RESULT', '')
    reports = load_reports(stage, folder)
    table = summary_markdown(stage, reports, result)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as out:
            out.write(table+'\n'+'\n'.join(report_markdown(r) for r in reports.values() if r))
    # Import here: stage.py imports this module.
    from stage import log_untrusted
    log_untrusted('review summary', table)
    failing = problems(stage, reports, result)
    if failing:
        sys.exit(' '.join(failing))

if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main(*sys.argv[1:])
