"""Validate the staged patch in a clean checkout before publishing a branch.

Usage: scope.py STAGE CHANGE     STAGE is product, intent, design (the spec), plan or build
Env: HARNESS_BUILD_PATHS        space-separated path prefixes a build may change, e.g. "src/ tests/"
     HARNESS_BUILD_EXCLUDED_SUFFIXES  space-separated file-name endings a build may not add or change
"""
import os, re, subprocess, sys
from pathlib import PurePosixPath
import spec_doc

DOCUMENTS = {'product': 'product', 'intent': 'intent', 'design': 'spec', 'plan': 'plan'}
LEDGER_STAGES = ('design', 'plan')
REVIEW_STAGES = {'design': 'spec', 'plan': 'plan', 'build': 'build'}

def findings(stage, change):
    """Where the self-check saves its findings, as stage.py writes them."""
    return f'intent/{change}/review/{REVIEW_STAGES[stage]}-findings.json'

def staged():
    """Return (paths, raw modes) of the staged change."""
    paths = subprocess.check_output(['git','diff','--cached','--name-only','--no-renames','-z']).decode().strip('\0').split('\0')
    return paths, subprocess.check_output(['git','diff','--cached','--raw','--no-renames','-z'])

def check(stage, change, paths, raw):
    """Exit with the reason if the change touches anything this stage may not."""
    if not paths or not all(paths): sys.exit('No proposed change.')
    if stage in DOCUMENTS:
        document = spec_doc.document_path(change, DOCUMENTS[stage])
        # A spec or plan may also add to its change's decisions ledger.
        allowed = {document} | ({f'intent/{change}/decisions.json', findings(stage, change)} if stage in LEDGER_STAGES else set())
        if stage == 'design' and spec_doc.reference_plan():
            allowed.add(spec_doc.reference_plan())  # its dated amendment
        if document not in paths or set(paths) - allowed: sys.exit('Unexpected document patch.')
    elif stage == 'build':
        prefixes=tuple(os.environ.get('HARNESS_BUILD_PATHS','').split())
        if not prefixes or not all(x.endswith('/') and not x.startswith(('/','.')) for x in prefixes):
            sys.exit('Set HARNESS_BUILD_PATHS to the folders a build may change, each ending in /.')
        excluded=tuple(os.environ.get('HARNESS_BUILD_EXCLUDED_SUFFIXES','').split())
        for p in paths:
            if p == findings(stage, change):
                continue  # the self-check's findings, saved with the proposal
            if not p.startswith(prefixes) or any(i.startswith('.') for i in PurePosixPath(p).parts) or not re.fullmatch(r'[a-zA-Z0-9_./-]+',p) or (excluded and p.endswith(excluded)):
                sys.exit('Out-of-scope path: '+p)
    else:
        sys.exit('Unknown stage: '+stage)
    for item in raw.split(b'\0')[::2]:
        if item and any(m not in (b'100644',b'000000') for m in item[1:].split()[:2]):
            sys.exit('Unexpected file mode.')

if __name__ == '__main__':
    stage, change = sys.argv[1:]
    check(stage, change, *staged())
