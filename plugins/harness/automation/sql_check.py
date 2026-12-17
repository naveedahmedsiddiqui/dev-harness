"""The plan's migration draft: extract it, lint it, and apply it to a scratch Postgres. Runs no model.

Usage: sql_check.py extract PLAN OUT    write the plan's ```sql blocks, in order, to OUT
       sql_check.py lint SQL            exit 1 on problems: duplicate columns, unindexed foreign keys
       sql_check.py apply SQL           apply SQL in one transaction to DATABASE_URL with psql

apply is for a throwaway database only, such as the service container CI starts: it runs the
plan's SQL as written. The SQL is untrusted text from a PR, so CI runs it with no secrets.
"""
import os, re, subprocess, sys
from pathlib import Path

def extract(text):
    blocks = re.findall(r'^```sql[ \t]*\n(.*?)^```[ \t]*$', text, re.M | re.S)
    return '\n'.join(b.rstrip() + '\n' for b in blocks)

def statements(sql):
    """Split on semicolons outside quotes, dollar quotes and comments."""
    out, buf, i, n = [], [], 0, len(sql)
    while i < n:
        c = sql[i]
        if sql.startswith('--', i):
            j = sql.find('\n', i)
            i = n if j == -1 else j
            continue
        if sql.startswith('/*', i):
            j = sql.find('*/', i + 2)
            i = n if j == -1 else j + 2
            continue
        m = re.match(r'\$[A-Za-z_]*\$', sql[i:]) if c == '$' else None
        if m:
            j = sql.find(m.group(0), i + len(m.group(0)))
            j = n if j == -1 else j + len(m.group(0))
            buf.append(sql[i:j]); i = j
            continue
        if c == "'":
            j = i + 1
            while j < n and not (sql[j] == "'" and not sql.startswith("''", j)):
                j += 2 if sql.startswith("''", j) else 1
            buf.append(sql[i:j + 1]); i = j + 1
            continue
        if c == ';':
            out.append(''.join(buf).strip()); buf = []
        else:
            buf.append(c)
        i += 1
    if ''.join(buf).strip():
        out.append(''.join(buf).strip())
    return [s for s in out if s]

def split_top(body):
    """Split a parenthesised list on commas at depth 0."""
    parts, depth, buf = [], 0, []
    for c in body:
        if c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
        if c == ',' and depth == 0:
            parts.append(''.join(buf).strip()); buf = []
        else:
            buf.append(c)
    if ''.join(buf).strip():
        parts.append(''.join(buf).strip())
    return parts

NAME = r'"?([A-Za-z_][A-Za-z0-9_]*)"?'

def cols(text):
    return [c.strip().strip('"').lower() for c in text.split(',') if c.strip()]

def lint(sql):
    """Return the problems, one sentence each."""
    problems = []
    tables = {}      # table -> {'columns': [...], 'fks': [(cols, line)], 'leading': set of tuples covered}
    indexed = {}     # table -> list of column tuples with an index, PK or UNIQUE leading on them
    for st in statements(sql):
        flat = ' '.join(st.split())
        m = re.match(r'(?i)create table (?:if not exists )?(?:' + NAME + r'\.)?' + NAME + r'\s*\((.*)\)\s*$', flat)
        if m:
            table = m.group(2).lower()
            seen, fks = [], []
            for part in split_top(m.group(3)):
                head = part.split()[0].lower() if part.split() else ''
                if head in ('constraint', 'primary', 'unique', 'foreign', 'check', 'exclude'):
                    body = re.sub(r'(?i)^constraint\s+\S+\s+', '', part)
                    k = re.match(r'(?i)(primary key|unique)\s*\(([^)]*)\)', body)
                    if k:
                        indexed.setdefault(table, []).append(tuple(cols(k.group(2))))
                    f = re.match(r'(?i)foreign key\s*\(([^)]*)\)\s*references', body)
                    if f:
                        fks.append(tuple(cols(f.group(1))))
                    continue
                name = part.split()[0].strip('"').lower()
                if name in seen:
                    problems.append(f'table {table} lists column {name} twice.')
                seen.append(name)
                if re.search(r'(?i)\bprimary key\b|\bunique\b', part):
                    indexed.setdefault(table, []).append((name,))
                if re.search(r'(?i)\breferences\b', part):
                    fks.append((name,))
            tables[table] = {'fks': fks}
            continue
        m = re.match(r'(?i)create (?:unique )?index (?:concurrently )?(?:if not exists )?(?:\S+ )?on (?:only )?(?:' + NAME + r'\.)?' + NAME + r'(?: using \w+)?\s*\(([^)]*)\)', flat)
        if m:
            indexed.setdefault(m.group(2).lower(), []).append(tuple(c.split()[0] for c in cols(m.group(3)) if c.split()))
            continue
        m = re.match(r'(?i)alter table (?:only )?(?:if exists )?(?:' + NAME + r'\.)?' + NAME + r' (.*)$', flat)
        if m:
            table, rest = m.group(2).lower(), m.group(3)
            for f in re.findall(r'(?i)foreign key\s*\(([^)]*)\)\s*references', rest):
                tables.setdefault(table, {'fks': []})['fks'].append(tuple(cols(f)))
            for f in re.findall(r'(?i)add column (?:if not exists )?' + NAME + r'[^,]*?\breferences\b', rest):
                tables.setdefault(table, {'fks': []})['fks'].append((f.lower(),))
            for k in re.findall(r'(?i)(?:primary key|unique)\s*\(([^)]*)\)', rest):
                indexed.setdefault(table, []).append(tuple(cols(k)))
    for table, info in tables.items():
        for fk in info['fks']:
            if not any(ix[:len(fk)] == fk for ix in indexed.get(table, [])):
                problems.append(f'table {table}: the foreign key on ({", ".join(fk)}) has no index that starts with it.')
    return problems

def apply(path):
    url = os.environ.get('DATABASE_URL', '')
    if not url:
        sys.exit('Set DATABASE_URL to a throwaway Postgres database.')
    result = subprocess.run(['psql', url, '-v', 'ON_ERROR_STOP=1', '--single-transaction', '-q', '-f', str(path)],
                            text=True, capture_output=True)
    print(result.stdout + result.stderr)
    if result.returncode:
        sys.exit('The plan\'s migration did not apply to PostgreSQL.')
    print('The plan\'s migration applies to PostgreSQL.')

def main(argv):
    if len(argv) == 3 and argv[0] == 'extract':
        sql = extract(Path(argv[1]).read_text(encoding='utf-8'))
        Path(argv[2]).write_text(sql, encoding='utf-8')
        print(f'{len(statements(sql))} SQL statement(s) in the plan.')
    elif len(argv) == 2 and argv[0] == 'lint':
        problems = lint(Path(argv[1]).read_text(encoding='utf-8'))
        print('\n'.join(f'- {p}' for p in problems) or 'The migration draft passes the SQL lint.')
        if problems:
            sys.exit(1)
    elif len(argv) == 2 and argv[0] == 'apply':
        apply(argv[1])
    else:
        sys.exit(__doc__)

if __name__ == '__main__':
    main(sys.argv[1:])
