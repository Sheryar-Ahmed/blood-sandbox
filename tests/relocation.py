"""Local relocation test only, not a clean-Mac install or notarization test."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

from boots import CLI, OUT, check_cleanup, processes
from browser import validate


def check(installed=None):
    before = processes()
    with tempfile.TemporaryDirectory(dir=OUT, prefix='relocation-') as tmp:
        install = installed or Path(tmp)
        packs = (OUT / 'profile').read_text().splitlines()
        if installed is None:
            for name in ('blood-sandbox', 'Image', 'initramfs.gz', 'profile', 'guest.sha256', *(p + '.sqfs' for p in packs)):
                shutil.copy2(OUT / name, install / name)
        binary = install / CLI.name
        subprocess.run(['codesign', '--verify', '--strict', binary], check=True)
        subprocess.run(['shasum', '-a', '256', '-c', 'guest.sha256'], cwd=install, check=True)
        empty = Path(tmp) / 'empty'
        empty.mkdir()

        def invoke(*args, source=b''):
            return subprocess.run(
                [binary, *args], input=source, capture_output=True, check=True, timeout=40,
                cwd=empty, env={'PATH': str(empty), 'HOME': str(empty), 'TMPDIR': str(empty)},
            ).stdout

        invoke('doctor', '--languages', 'none')
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = []
            if 'blood' in packs:
                jobs.append((pool.submit(invoke, 'run', '--lang', 'blood', '-',
                                         source=Path('examples/blood/hello.blood').read_bytes()), b'hello from Blood\n'))
            if 'python' in packs:
                jobs.append((pool.submit(invoke, 'run', '--lang', 'python', '-', source=b'print(42)'), b'42\n'))
            for job, expected in jobs:
                if job.result() != expected:
                    raise RuntimeError('relocated command output mismatch')
        if 'browser' in packs:
            validate(invoke('run', '--languages', 'none', '--browser', '--', 'sh', '-ec',
                            'exec blood-browser screenshot --viewport 760x300 --html "$(cat /offline.html)" -o -'))
        else:
            missing = subprocess.run([binary, 'run', '--browser', '--', 'id'], capture_output=True)
            if missing.returncode != 125 or b'missing runtime pack' not in missing.stderr:
                raise RuntimeError('missing optional pack not diagnosed')
        if os.listdir(empty):
            raise RuntimeError('unexpected host workspace changes')
        if installed is None:
            (install / 'Image').unlink()
            bad = subprocess.run([binary, 'doctor', '--languages', 'none'], capture_output=True, timeout=5)
            if not bad.returncode or b'missing Image' not in bad.stderr:
                raise RuntimeError('missing kernel not diagnosed')
    check_cleanup(before)
    print('relocated private build: empty PATH, selected packs and cleanup passed')


if __name__ == '__main__':
    check()
