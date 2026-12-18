"""The product intent: the project's first intent, which every later review builds on.

It lives at intent/<PREFIX>-000-<name>/product.md, one per project. It states the industry
category (from config/categories.json), the exact sector, the use cases, the need and the
technology choices. Its review is the product stage. Later reviews read its category to
choose the ethics checks, and rely on it for the need and technology questions.
"""
import json, os, re, sys
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[1]/'config'
OVERRIDE = Path('.claude/harness/categories.json')  # in the project; CI reads the base branch's copy
FIELDS = ('Owner', 'Status', 'Category', 'Sector')
SECTIONS = ('Use cases', 'Users', 'Need', 'Existing solutions', 'Technology choices')

def catalogue():
    """Return (checks {id: name}, categories {name: [check ids]}). A project may add or replace categories."""
    base = json.loads((CONFIG/'categories.json').read_text(encoding='utf-8'))
    checks, categories = base['checks'], dict(base['categories'])
    if OVERRIDE.is_file():
        try:
            own = json.loads(OVERRIDE.read_text(encoding='utf-8-sig'))
        except ValueError as e:
            sys.exit(f'{OVERRIDE.as_posix()} is not valid JSON: {e}')
        if not isinstance(own, dict) or set(own) - {'categories', '_about'} or not isinstance(own.get('categories'), dict):
            sys.exit(f'{OVERRIDE.as_posix()} must be {{"categories": {{"<name>": ["<check>", ...]}}}}.')
        categories.update(own['categories'])
    for name, ids in categories.items():
        if not isinstance(ids, list) or not all(i in checks for i in ids) or len(set(ids)) != len(ids):
            sys.exit(f'Category {name}: checks must be a list of different ids from: {", ".join(checks)}.')
    return checks, categories

def find(prefix):
    """The product intent in this checkout, or None. More than one is an error."""
    found = sorted(Path('intent').glob(f'{prefix}-000-*/product.md'))
    if len(found) > 1:
        sys.exit('More than one product intent: '+', '.join(p.as_posix() for p in found))
    return found[0] if found else None

def field(text, name):
    m = re.search(rf'^{re.escape(name)}:[ \t]*(.+?)[ \t]*$', text, re.M)
    return m.group(1) if m else ''

def missing(text):
    """Required fields and sections the document lacks."""
    gaps = [f'the {f} line' for f in FIELDS if not field(text, f)]
    headings = {h.strip().lower() for h in re.findall(r'^##[ \t]+(.+)$', text, re.M)}
    return gaps + [f'the "## {s}" section' for s in SECTIONS if s.lower() not in headings]

def ethics_scope(text):
    """(category or None, checks that apply, checks skipped), as display names."""
    checks, categories = catalogue()
    category = field(text, 'Category')
    if category not in categories:
        return None, list(checks.values()), []
    ids = categories[category]
    return category, [checks[i] for i in ids], [checks[i] for i in checks if i not in ids]

def listing(names):
    return '; '.join(names) if names else 'none'

def guidance(stage, document=None):
    """Extra prompt text per reviewer for this stage, and a reason the review cannot run (or '').

    document: for the product stage, the proposed product.md (untrusted). Later stages read the
    accepted one from this checkout. Only names from the harness list are echoed into prompts."""
    _, categories = catalogue()
    known = ', '.join(categories)
    if stage == 'product':
        category, applies, skipped = ethics_scope(document)
        gaps = missing(document)
        principal = ('Stage: product. This is the product intent, reviewed once for the whole product. Apply product-need: '
                     'need for new software, and architecture: technology choices, to it. ')
        if gaps:
            principal += 'The document lacks ' + ', '.join(gaps) + ': report each as a blocking finding. '
        if category is None:
            note = f'Its Category line is missing or not one of: {known}. Report that as a blocking finding. '
            return {'ethics-reviewer': note + 'Apply every prohibited-item check and the software-ethics checks.',
                    'principal-reviewer': principal + note}, ''
        ethics = (f'This is the product intent, category {category}. Apply these prohibited-item checks to everything the '
                  f'product will do: {listing(applies)}; and the software-ethics checks. Skip these, which cannot apply to '
                  f'{category}: {listing(skipped)}. If the document describes something a skipped check covers, the category '
                  'is wrong: report a blocking finding.')
        return {'ethics-reviewer': ethics, 'principal-reviewer': principal}, ''
    path = find(os.environ.get('HARNESS_CHANGE_PREFIX', ''))
    if path is None:
        return {}, ('No product intent. Add intent/<PREFIX>-000-<name>/product.md, and get it approved and merged, '
                    'before any other intent, spec, plan or build is reviewed.')
    category, applies, skipped = ethics_scope(path.read_text(encoding='utf-8'))
    if category is None:
        return {}, f'The Category line of {path.as_posix()} is missing or not one of: {known}. Fix the product intent first.'
    ethics = (f'The product intent is {path.as_posix()}, category {category}. Apply only these prohibited-item checks, to what '
              f'this change newly makes possible: {listing(applies)}; and the software-ethics checks. Skip: {listing(skipped)}. '
              'If this change moves the product outside its category, for example it adds something a skipped check covers, '
              'report a blocking finding: the move needs its own new intent that changes the product\'s category first. Never ask for the product intent to be edited.')
    principal = (f'The need for the product and its technology choices were settled in {path.as_posix()}: cite it and do not '
                 'ask them again. ')
    if stage == 'spec':
        principal += ('Apply architecture: technology choices only if this change is architecture-level: a new database, '
                      'framework, language, service or platform. Otherwise skip that section. ')
    return {'ethics-reviewer': ethics, 'principal-reviewer': principal}, ''
