"""Dedicated lab only: compare initrd encodings for the current small boot image."""
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from paired import Blood, trial, workloads

ROOT = Path('/opt/blood-sandbox')
INITRD = ROOT / 'initramfs.gz'


def sudo(*args):
    subprocess.run(['sudo', '-n', *args], check=True)


def run():
    if (ROOT / 'profile').read_text().splitlines() != ['base', 'blood', 'python', 'node', 'bash', 'browser'] or Blood.call('ls'):
        raise RuntimeError('requires an idle, dedicated full-image lab')
    wanted = Path('.build/linux/guest.sha256').read_text().splitlines()[1].split()[0]
    if hashlib.sha256(INITRD.read_bytes()).hexdigest() != wanted:
        raise ValueError('installed image differs from local manifest')
    with tempfile.TemporaryDirectory(dir='.build') as tmp:
        raw = Path(tmp) / 'guest.cpio'
        with gzip.open(INITRD, 'rb') as source, raw.open('wb') as out:
            shutil.copyfileobj(source, out, 1024 * 1024)
        print(json.dumps(dict(gzip_bytes=INITRD.stat().st_size, raw_bytes=raw.stat().st_size)), flush=True)
        # Keep the verified original inode. Switch the launcher's fixed filename
        # with an atomic rename; never modify any open guest image in place.
        saved, expanded, swap = [ROOT / ('bench-' + x) for x in ('saved', 'expanded', 'next')]
        if any(path.exists() for path in (saved, expanded, swap)):
            raise RuntimeError('existing control files; use a fresh lab')
        sudo('ln', INITRD, saved)
        try:
            sudo('install', '-m', '0644', raw, expanded)
            for i in range(1, 6):
                order = (expanded, saved) if i % 2 else (saved, expanded)
                for source in order:
                    if not source.samefile(INITRD):
                        sudo('ln', source, swap)
                        sudo('mv', '-T', swap, INITRD)
                    result = trial(Blood(), workloads())
                    encoding = 'gzip' if source == saved else 'raw'
                    print(json.dumps(dict(pair=i, encoding=encoding, ms=result)), flush=True)
        finally:
            if not saved.samefile(INITRD):
                sudo('mv', '-T', saved, INITRD)
            sudo('rm', '-f', saved, expanded, swap)
        if hashlib.sha256(INITRD.read_bytes()).hexdigest() != wanted or Blood.call('ls'):
            raise RuntimeError('failed to restore the original idle image')


if __name__ == '__main__':
    run()
