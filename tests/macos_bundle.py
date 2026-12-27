"""Exercise a real private archive in an isolated temporary installation root."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from relocation import check

sys.path.insert(0, str(Path('packaging/macos').resolve()))
from bundle import build


def test():
    archive = build().resolve()
    subprocess.run(['shasum', '-a', '256', '-c', archive.name + '.sha256'],
                   cwd=archive.parent, check=True)
    with tempfile.TemporaryDirectory(dir=archive.parent) as tmp:
        root = Path(tmp)
        package = root / 'blood-sandbox'
        cache = root / 'private install'
        subprocess.run(['tar', '-xf', archive], cwd=root, check=True)
        expected = {'setup', 'blood-sandbox', 'Image', 'initramfs.gz', 'profile', 'guest.sha256', 'SHA256SUMS'}
        original = Path('.build/profile').read_text()
        expected.update(name + '.sqfs' for name in original.splitlines())
        if {f.name for f in package.iterdir()} != expected:
            raise RuntimeError('unexpected archive payload')

        def setup(success=True):
            p = subprocess.run([package / 'setup', cache], cwd=root, text=True, capture_output=True,
                               env={'HOME': tmp, 'PATH': '/usr/bin:/bin'}, timeout=90)
            if (p.returncode == 0) != success:
                raise RuntimeError(p)
            return Path(p.stdout.strip())

        # A bad package must not populate a cache entry or leave partial files.
        profile = package / 'profile'
        profile.chmod(0o600)
        profile.write_text('broken')
        setup(False)
        if list(cache.iterdir()) != [cache / '.lock']:
            raise RuntimeError('partial installation survived a validation failure')
        profile.write_text(original)
        start = time.monotonic()
        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = list(pool.map(setup, [True, True]))
        elapsed = time.monotonic() - start
        if a != b or not a.is_file() or a.parent.parent != cache or set(cache.iterdir()) != {a.parent, cache / '.lock'}:
            raise RuntimeError('concurrent installs did not converge')
        check(a.parent)
        cached = a.parent / 'profile'
        cached.chmod(0o600)
        cached.write_text('broken')
        setup(False)
        if cached.read_text() != 'broken':
            raise RuntimeError('setup modified an existing installation')
        print(f'archive checks passed: two concurrent setups in {elapsed:.2f}s, failed inputs rejected')


if __name__ == '__main__':
    test()
