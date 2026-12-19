"""Deterministic checks on a spec or plan, run before any reviewer. Runs no model.

Usage: spec_lint.py spec|plan CHANGE [FILE [LEDGER]]
         FILE: the document, when it is not the product spec spec/spec.md or intent/<change>/plan.md
               (a PR's copy, a draft)
         LEDGER: the change's decisions.json, when it is not intent/<change>/decisions.json
Env:   HARNESS_CHANGE_PREFIX   finds the product ledger
       GITHUB_STEP_SUMMARY     if set, the result is added to it

Prints one line per problem, "LINT-ID line N: what is wrong", and exits 1 when there is any.
The rules come from config/lint.json; a project may replace any key in .claude/harness/lint.json:

  spec.required_sections   headings (## or ###, text before any parenthesis) the spec must have
  spec.requirement         regex; group 1 is a requirement ID, matched on heading lines
  spec.acceptance          regex; group 1 is an acceptance case ID, such as A4.6, matched on list lines
  spec.schema_heading      text in the heading of the section that defines tables
  plan.required_sections   headings the plan must have
  spec.require_sql         true: the spec must carry its schema as one or more ```sql blocks
  plan.require_sql         the same, for a plan written before plans were dropped
  entities                 names each spec must define, as `name` in backticks or in a mermaid diagram, such as the build plan's tables
  settings.contract        file listing the settings the release allows, such as CLAUDE.md
  settings.pattern         regex; group 1 is a setting name, matched in the document
  settings.context         regex; only lines it matches are searched for settings (default: lines that say "setting")
  settings.allow           names that are not settings of the app, such as platform variables
  stop.command             for the local Stop hook only: the project's own checks, run when code changed
"""
import json, os, re, sys
from pathlib import Path
import decisions as ledger, spec_doc

CONFIG = Path(__file__).resolve().parents[1]/'config'/'lint.json'
OVERRIDE = Path('.claude/harness/lint.json')

def config():
    rules = json.loads(CONFIG.read_text(encoding='utf-8'))
    if OVERRIDE.is_file():
        try:
            own = json.loads(OVERRIDE.read_text(encoding='utf-8-sig'))
        except ValueError as e:
            sys.exit(f'{OVERRIDE.as_posix()} is not valid JSON: {e}')
        if not isinstance(own, dict) or set(own) - set(rules):
            sys.exit(f'{OVERRIDE.as_posix()} may set only: {", ".join(rules)}.')
        for key, value in own.items():
            rules[key] = {**rules[key], **value} if isinstance(rules[key], dict) and isinstance(value, dict) else value
    return rules

def headings(lines):
    """[(line number, level, text)] outside code blocks."""
    found, fence = [], False
    for n, line in enumerate(lines, 1):
        if line.lstrip().startswith('```'):
            fence = not fence
            continue
        m = re.match(r'(#{1,6}) +(.*?)\s*$', line)
        if m and not fence:
            found.append((n, len(m.group(1)), m.group(2)))
    return found

def section_title(text):
    """A heading's name: before any parenthesis or "(**", without emphasis."""
    return re.split(r'\s*\(', text.replace('**', ''), maxsplit=1)[0].strip().rstrip('.').casefold()

def ids(lines, pattern, where):
    """[(line number, id)] for every line that defines an ID. where: 'heading' or 'item'."""
    rx = re.compile(pattern)
    found = []
    for n, line in enumerate(lines, 1):
        if (where == 'heading') != line.lstrip().startswith('#'):
            continue
        m = rx.match(line)
        if m:
            found.append((n, m.group(1)))
    return found

def tables(lines, start, end):
    """Markdown tables defined in lines[start:end] as (name, line, header, rows): the table follows a line naming it in backticks."""
    found, n = [], start
    while n < end:
        if lines[n].lstrip().startswith('|') and n + 1 < end and re.match(r'\s*\|[\s:|-]+\|\s*$', lines[n + 1]):
            name, k = '', n - 1
            while k >= start and not lines[k].lstrip().startswith('|') and not name:
                m = re.match(r'\s*`([a-z_][a-z0-9_]*)`', lines[k])
                name = m.group(1) if m else ''
                if lines[k].lstrip().startswith('#'):
                    break
                k -= 1
            header = [c.strip().casefold() for c in lines[n].strip().strip('|').split('|')]
            rows, m = [], n + 2
            while m < end and lines[m].lstrip().startswith('|'):
                rows.append((m + 1, [c.strip() for c in lines[m].strip().strip('|').split('|')]))
                m += 1
            found.append((name, n + 1, header, rows))
            n = m
        else:
            n += 1
    return found

def lint(kind, text, change, ledger_entries=None, rules=None, product=()):
    """Return the problems as "LINT-ID line N: text" lines, in document order."""
    rules = rules or config()
    own = rules[kind]
    lines = text.splitlines()
    problems = []
    def add(code, line, message):
        problems.append((line, f'{code} line {line}: {message}'))
    heads = headings(lines)
    names = {section_title(h) for _, level, h in heads if level >= 2}
    for wanted in own.get('required_sections', []):
        if section_title(wanted) not in names:
            add('LINT-1', 1, f'the {kind} has no "{wanted}" section.')
    # Decisions: the generated section matches the ledger.
    entries = ledger_entries if ledger_entries is not None else ledger.read(ledger.ledger_path(change))
    # The product spec has no decisions section; it lists the intents it carries instead.
    current = ledger.generated(text)
    if kind == 'spec':
        if spec_doc.generated(text) is None or not spec_doc.applied(text):
            add('LINT-12', len(lines), 'the spec has no generated "Intents applied" section listing the changes it carries.')
    elif current is None:
        add('LINT-5', len(lines), 'the generated decisions section is missing; run decisions.py sync.')
    elif current != ledger.section(entries):
        line = text[:text.find(ledger.START)].count('\n') + 1
        add('LINT-5', line, 'the generated decisions section does not match decisions.json; run decisions.py sync.')
    known_decisions = {d['id'] for d in list(entries) + list(product)}
    if kind == 'spec':
        reqs = ids(lines, own['requirement'], 'heading')
        cases = ids(lines, own['acceptance'], 'item')
        for group, label in ((reqs, 'requirement'), (cases, 'acceptance case')):
            seen = {}
            for n, i in group:
                if i in seen:
                    add('LINT-3', n, f'{label} {i} is defined twice (also line {seen[i]}).')
                seen.setdefault(i, n)
        defined = {i for _, i in reqs} | {i for _, i in cases}
        numbers = {re.sub(r'\D', '', i.split('.')[0]) for _, i in cases}
        for n, i in reqs:
            if re.sub(r'\D', '', i) not in numbers:
                add('LINT-2', n, f'requirement {i} has no acceptance case.')
        rx_ref = re.compile(r'(?<![\w.`/-])((?:R[1-9][0-9]{0,2})|(?:A[1-9][0-9]{0,2}\.[1-9][0-9]{0,2}))(?![\w.]?[\w])')
        fence = False
        for n, line in enumerate(lines, 1):
            if line.lstrip().startswith('```'):
                fence = not fence
            if fence:
                continue
            for i in rx_ref.findall(line):
                if i not in defined:
                    add('LINT-4', n, f'{i} is referred to but not defined.')
        # Schema tables.
        start = next((n for n, level, h in heads if own.get('schema_heading', '').casefold() in h.casefold() and level >= 2), None)
        if start is not None and own.get('schema_heading'):
            level = next(level for n, level, h in heads if n == start)
            end = next((n - 1 for n, l, h in heads if n > start and l <= level), len(lines))
            for name, line, header, rows in tables(lines, start, end):
                if 'column' not in header or 'type' not in header:
                    continue
                col, cons = header.index('column'), header.index('constraints') if 'constraints' in header else None
                # A table may define several tables, one per row, in a "Table" column.
                which = header.index('table') if 'table' in header else None
                groups = {}
                for n, r in rows:
                    if len(r) > col:
                        groups.setdefault(r[which].strip('` ') if which is not None and len(r) > which else name, []).append((n, r))
                for table, members in groups.items():
                    label = f'table {table}' if table else 'a table'
                    columns = [r[col].strip('` ') for _, r in members]
                    for c in sorted({c for c in columns if columns.count(c) > 1}):
                        add('LINT-8', line, f'{label} lists column {c} twice.')
                    if cons is None:
                        continue
                    if not any(re.search(r'\bPK\b|PRIMARY KEY', r[cons]) for _, r in members if len(r) > cons):
                        add('LINT-7', line, f'{label} has no primary key.')
                    for n, r in members:
                        if len(r) > cons and re.search(r'\bFK\b|REFERENCES', r[cons]) and 'ON DELETE' not in r[cons].upper():
                            add('LINT-9', n, f'{label}, column {r[col].strip("` ")}: a foreign key with no ON DELETE.')
        # An entity counts as named in backticks, or in a mermaid diagram (any case), such as the whole-product ERD.
        diagrams = ' '.join(re.findall(r'^```mermaid[ \t]*\n(.*?)^```', text, re.M | re.S))
        for entity in rules.get('entities', []):
            if f'`{entity}`' not in text and not re.search(r'(?<![\w-])' + re.escape(entity) + r'(?![\w-])', diagrams, re.I):
                add('LINT-6', 1, f'the build plan\'s entity {entity} is not defined in the spec (name it as `{entity}` or in the ERD, with its table or the change that creates it).')
    if own.get('require_sql') and not re.search(r'^```sql\s*$', text, re.M):
        add('LINT-10', 1, f'the {kind} has no ```sql block with its schema.')
    # Decision references. A reference to an earlier change's ruling names its change ("HP-001 D34")
    # and must resolve in that change's ledger. Once the product spec carries more than one change,
    # every reference names its change, because each change numbers its decisions from D1.
    qualified = re.compile(r'\b([A-Z][A-Z0-9]*-[0-9]{3})(?:-[a-z0-9]+)*\s+(D[1-9][0-9]{0,3})\b')
    carried = spec_doc.applied(text) if kind == 'spec' else []
    for n, line in enumerate(lines, 1):
        for c, i in qualified.findall(line):
            # The change's own references resolve in the ledger given to lint: in CI that is the PR's
            # copy, while the working tree holds the base branch, which may not have the new entries.
            if c == ledger.short(change):
                if i not in {d['id'] for d in entries}:
                    add('LINT-4', n, f'{c} {i} is referred to but not in {c}\'s ledger.')
            elif ledger.resolve(f'{c} {i}') is None:
                add('LINT-4', n, f'{c} {i} is referred to but not in {c}\'s ledger.')
        bare = qualified.sub('', line)
        if len(carried) > 1:
            for i in re.findall(r'(?<![\w-])(D[1-9][0-9]{0,3})\b', bare):
                add('LINT-4', n, f'{i} does not say whose decision it is; write it with its change, such as "{ledger.short(carried[-1])} {i}".')
        else:
            for i in re.findall(r'\bdecision (D[1-9][0-9]{0,3})\b', bare):
                if i not in known_decisions:
                    add('LINT-4', n, f'decision {i} is referred to but not in the ledger.')
    settings = rules.get('settings') or {}
    if settings.get('contract'):
        contract_file = Path(settings['contract'])
        contract = contract_file.read_text(encoding='utf-8') if contract_file.is_file() else ''
        asked = ' '.join(d['question'] + ' ' + d['ruling'] for d in list(entries) + list(product))
        seen = set()
        context = re.compile(settings.get('context', r'(?i)\bsettings?\b|\benvironment variables?\b'))
        for n, line in enumerate(lines, 1):
            if not context.search(line):
                continue
            for name in re.findall(settings.get('pattern', r'`([A-Z][A-Z0-9]*_[A-Z0-9_]+)`'), line):
                if name in seen or name in settings.get('allow', []) or name in contract or name in asked:
                    continue
                seen.add(name)
                add('LINT-11', n, f'{name} is not in the release contract ({contract_file.as_posix()}) and no ledger decision names it.')
    return [p for _, p in sorted(problems, key=lambda p: p[0])]

CODES = {'LINT-1': 'required sections', 'LINT-2': 'every requirement has an acceptance case',
         'LINT-3': 'no ID defined twice', 'LINT-4': 'references resolve', 'LINT-5': 'decisions section matches the ledger',
         'LINT-6': 'build-plan entities defined', 'LINT-7': 'tables have a primary key', 'LINT-8': 'no duplicate columns',
         'LINT-9': 'foreign keys say ON DELETE', 'LINT-10': 'the spec carries its SQL schema',
         'LINT-11': 'settings are in the release contract', 'LINT-12': 'the spec lists the intents it carries'}

def report(kind, change, problems):
    head = f'## Lint: {kind} for {change} — ' + (f'{len(problems)} problem(s)' if problems else 'passes')
    return head + '\n\n' + ('\n'.join(f'- {p}' for p in problems) if problems else 'Every deterministic check passes.') + '\n'

def main(argv):
    if len(argv) not in (2, 3, 4) or argv[0] not in ('spec', 'plan'):
        sys.exit(__doc__)
    kind, change = argv[0], argv[1]
    file = Path(argv[2]) if len(argv) > 2 else Path(spec_doc.document_path(change, kind))
    if not file.is_file():
        sys.exit(f'No {kind} at {file.as_posix()}.')
    own_path = Path(argv[3]) if len(argv) > 3 else Path('intent', change, ledger.FILE)
    product, own = ledger.load(change, own_path=own_path)
    problems = lint(kind, file.read_text(encoding='utf-8'), change, own, product=product)
    text = report(kind, change, problems)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as out:
            out.write(text)
    print(text)
    if problems:
        sys.exit(1)

if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1:])
