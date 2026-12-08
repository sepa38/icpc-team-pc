#!/usr/bin/env python3
"""Get the problem set of a contest: contests/<id>/problems.pdf and data/.

    fetch.py CONTEST_DIR [--force]

Run by `./icpc fetch` in a throwaway judge container (as the host user, with
the contests directory mounted read-write).

contest.json says where the files come from:

  "download": {"problems.pdf": {"url": ..., "sha256": ..., "size": ...},
               "data":         {"url": ..., "sha256": ..., "size": ...,
                                "strip_components": 1}}
      Download from the official site, check size and sha256, and unpack the
      zip into data/.  Nothing from these files is stored in the repository.
  "generate": "tools/gen.py"
      Run the generator (it writes data/ itself).

Already fetched files are kept (data/.fetched records the archive's sha256)
unless --force is given.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

USER_AGENT = 'icpc-team-pc-fetch/1.0'
MARKER = '.fetched'


def human(n):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f'{n:.0f} {unit}' if unit == 'B' else f'{n:.1f} {unit}'
        n /= 1024


def download(url, dest, size=None):
    """Download url to dest and return its sha256."""
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    h = hashlib.sha256()
    got = 0
    step = 10
    with urllib.request.urlopen(req, timeout=60) as res, open(dest, 'wb') as out:
        total = size or int(res.headers.get('Content-Length') or 0)
        while True:
            chunk = res.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            h.update(chunk)
            got += len(chunk)
            if total and got * 100 // total >= step:
                print(f'    {got * 100 // total:3d}%  {human(got)} / {human(total)}', flush=True)
                step = got * 100 // total // 10 * 10 + 10
    if size is not None and got != size:
        raise SystemExit(f'error: {url}: got {got} bytes, expected {size}')
    return h.hexdigest()


def check(url, digest, spec):
    if digest != spec['sha256']:
        raise SystemExit(f'error: {url}: sha256 mismatch\n  expected {spec["sha256"]}\n  got      {digest}\n'
                         'The file on the official site has changed; contest.json needs an update.')


def safe_members(zf, strip):
    """(member, relative path) for the regular files of the archive, with the
    first `strip` path components removed.  Refuses unsafe names."""
    for info in zf.infolist():
        name = info.filename.replace('\\', '/')
        if info.is_dir():
            continue
        parts = [p for p in name.split('/') if p not in ('', '.')]
        if name.startswith('/') or '..' in parts or (parts and ':' in parts[0]):
            raise SystemExit(f'error: unsafe path in archive: {info.filename!r}')
        if parts and parts[0] == '__MACOSX':
            continue
        if len(parts) <= strip:
            continue
        yield info, os.path.join(*parts[strip:])


def fetch_pdf(cdir, spec, force):
    dest = os.path.join(cdir, 'problems.pdf')
    if os.path.exists(dest) and not force:
        print('  problems.pdf: already there')
        return
    print(f'  problems.pdf: {spec["url"]}')
    fd, tmp = tempfile.mkstemp(prefix='.problems-', suffix='.part', dir=cdir)
    os.close(fd)
    try:
        check(spec['url'], download(spec['url'], tmp, spec.get('size')), spec)
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print('    ok (sha256 verified)')


def fetch_data(cdir, spec, force):
    dest = os.path.join(cdir, 'data')
    marker = os.path.join(dest, MARKER)
    if os.path.isdir(dest) and not force:
        try:
            with open(marker) as f:
                if f.read().strip() == spec['sha256']:
                    print('  data/: already there')
                    return
        except FileNotFoundError:
            pass
        if os.listdir(dest):
            raise SystemExit(f'error: {dest} exists but was not fetched from {spec["url"]}.\n'
                             'Remove it, or run with --force to replace it.')
    print(f'  data/: {spec["url"]} ({human(spec.get("size") or 0)})')
    work = tempfile.mkdtemp(prefix='.fetch-', dir=cdir)
    try:
        archive = os.path.join(work, 'archive.zip')
        check(spec['url'], download(spec['url'], archive, spec.get('size')), spec)
        print('    sha256 verified; unpacking')
        out = os.path.join(work, 'data')
        os.makedirs(out)
        n = 0
        with zipfile.ZipFile(archive) as zf:
            for info, rel in safe_members(zf, int(spec.get('strip_components', 0))):
                target = os.path.join(out, rel)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with zf.open(info) as src, open(target, 'wb') as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                os.chmod(target, 0o644)
                n += 1
        with open(os.path.join(out, MARKER), 'w') as f:
            f.write(spec['sha256'] + '\n')
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        os.replace(out, dest)
        print(f'    ok ({n} files)')
    finally:
        shutil.rmtree(work, ignore_errors=True)


def generate(cdir, script, force):
    dest = os.path.join(cdir, 'data')
    have = any(f.endswith('.in') for _, _, fs in os.walk(dest) for f in fs) if os.path.isdir(dest) else False
    if have and not force:
        print('  data/: already generated')
        return
    print(f'  data/: running {script}')
    subprocess.run([sys.executable, os.path.join(cdir, script)], check=True)
    print('    ok')


def main():
    args = [a for a in sys.argv[1:] if a != '--force']
    force = len(args) != len(sys.argv) - 1
    if len(args) != 1:
        raise SystemExit(__doc__)
    cdir = os.path.abspath(args[0])
    with open(os.path.join(cdir, 'contest.json'), encoding='utf-8') as f:
        contest = json.load(f)
    print(f"{contest['id']}: {contest['name']}")
    dl = contest.get('download') or {}
    if 'problems.pdf' in dl:
        fetch_pdf(cdir, dl['problems.pdf'], force)
    if 'data' in dl:
        fetch_data(cdir, dl['data'], force)
    if contest.get('generate'):
        generate(cdir, contest['generate'], force)
    if not dl and not contest.get('generate'):
        print('  nothing to fetch')


if __name__ == '__main__':
    main()
