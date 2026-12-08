"""Compile the special judges (output checkers / interactors) of a contest.

The sources come with the judge data (validator.source in contest.json,
relative to data/).  They are compiled when the judge starts, into
CHECKER_DIR/<contest>/<label>, and kept there until the source (or a header
next to it) changes, so only the first start after `./icpc fetch` takes time.
"""
import hashlib
import logging
import os
import subprocess
from typing import Dict

from contest import CHECKER_DIR, Contest

log = logging.getLogger('checkers')

COMPILE = ['g++', '-O2', '-std=gnu++17']
HEADER_EXTS = ('.h', '.hh', '.hpp', '.hxx')
COMPILE_TIMEOUT = 300


def _digest(src: str) -> str:
    h = hashlib.sha256(' '.join(COMPILE).encode() + b'\0')
    d = os.path.dirname(src)
    files = [src] + sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(HEADER_EXTS))
    for path in files:
        h.update(os.path.basename(path).encode() + b'\0')
        with open(path, 'rb') as f:
            h.update(f.read())
    return h.hexdigest()


def compile_all(contest: Contest) -> Dict[str, str]:
    """Compile what is out of date.  Returns {label: error} for the special
    judges that are not usable (their submissions get a judging error)."""
    errors = {}
    for p in contest.problems:
        source = p.validator.get('source')
        if not source:
            continue
        src = os.path.join(contest.data_root, source)
        if not os.path.isfile(src):
            errors[p.label] = f'source {source} not found (run ./icpc fetch {contest.id})'
            continue
        os.makedirs(os.path.dirname(p.checker), mode=0o700, exist_ok=True)
        stamp = p.checker + '.sha256'
        digest = _digest(src)
        try:
            with open(stamp) as f:
                if f.read().strip() == digest and os.path.isfile(p.checker):
                    continue
        except FileNotFoundError:
            pass
        tmp = p.checker + '.tmp'
        cmd = COMPILE + ['-o', tmp, src]
        log.info('compiling the special judge of %s: %s', p.label, source)
        try:
            r = subprocess.run(cmd, cwd=os.path.dirname(src), stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, timeout=COMPILE_TIMEOUT)
        except subprocess.TimeoutExpired:
            errors[p.label] = 'compilation timed out'
            continue
        if r.returncode != 0:
            errors[p.label] = 'compilation failed: ' + r.stdout[-2000:].decode('utf-8', 'replace')
            continue
        os.replace(tmp, p.checker)
        with open(stamp, 'w') as f:
            f.write(digest + '\n')
    for label, err in errors.items():
        log.error('special judge of %s is not usable: %s', label, err)
    return errors
