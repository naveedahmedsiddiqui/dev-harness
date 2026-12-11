"""Validate the staged patch in a clean checkout before publishing a branch.

Env: HARNESS_BUILD_PATHS        space-separated path prefixes a build may change, e.g. "src/ tests/"
     HARNESS_BUILD_EXCLUDED_SUFFIXES  space-separated file-name endings a build may not add or change
"""
import os, re, subprocess, sys
from pathlib import PurePosixPath
stage, change = sys.argv[1:]
paths = subprocess.check_output(['git','diff','--cached','--name-only','--no-renames','-z']).decode().strip('\0').split('\0')
if not all(paths): sys.exit('No proposed change.')
if stage!='build':
    doc = 'spec' if stage=='design' else 'plan'
    if paths != [f'intent/{change}/{doc}.md']: sys.exit('Unexpected document patch.')
else:
    prefixes=tuple(os.environ.get('HARNESS_BUILD_PATHS','').split())
    if not prefixes or not all(x.endswith('/') and not x.startswith(('/','.')) for x in prefixes):
        sys.exit('Set HARNESS_BUILD_PATHS to the folders a build may change, each ending in /.')
    excluded=tuple(os.environ.get('HARNESS_BUILD_EXCLUDED_SUFFIXES','').split())
    for p in paths:
        if not p.startswith(prefixes) or any(i.startswith('.') for i in PurePosixPath(p).parts) or not re.fullmatch(r'[a-zA-Z0-9_./-]+',p) or (excluded and p.endswith(excluded)):
            sys.exit('Out-of-scope path: '+p)
for item in subprocess.check_output(['git','diff','--cached','--raw','--no-renames','-z']).split(b'\0')[::2]:
    if item and any(m not in (b'100644',b'000000') for m in item[1:].split()[:2]):
        sys.exit('Unexpected file mode.')
