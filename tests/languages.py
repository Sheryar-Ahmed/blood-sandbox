"""Offline full-image contract, including input boundaries and diagnostics."""
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from boots import CLI, processes, check_cleanup

CASES = [
    ('blood', 'blood', Path('examples/blood/hello.blood').read_bytes(), b'hello from Blood\n'),
    ('python', 'py', b'import os; print(os.getuid(), 6 * 7)', b'1000 42\n'),
    ('javascript', 'js', b'console.log(6 * 7)', b'42\n'),
    ('typescript', 'ts', b'const n: number = 6; console.log(n * 7)', b'42\n'),
    ('bash', 'sh', b'[[ -n "$BASH_VERSION" ]] && echo $((6 * 7))', b'42\n'),
]


def invoke(*argv, source=b''):
    return subprocess.run([CLI, 'run', *argv], input=source, timeout=40, capture_output=True)


def verify(case):
    language, ext, source, expected = case
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / ('input.' + ext)
        path.write_bytes(source)
        for result in (invoke(path), invoke('--lang', language, '-', source=source)):
            if result.returncode != 0 or result.stdout != expected:
                raise RuntimeError((language, result))
        path.unlink()
        path.symlink_to('unavailable')
        if invoke(path).returncode == 0:
            raise RuntimeError('accepted symlink')
    return language


if __name__ == '__main__':
    previous = processes()
    with ThreadPoolExecutor(max_workers=2) as pool:
        print('file + stdin:', list(pool.map(verify, CASES)))
    bad = invoke('--lang', 'blood', '-', source=b'namespace app\npub fn main( {')
    if not bad.returncode or b'compile failed' not in bad.stderr or b'main.blood' not in bad.stderr:
        raise RuntimeError(bad)
    failed = invoke('--lang', 'python', '-', source=b'import sys; print("problem",file=sys.stderr);sys.exit(23)')
    if failed.returncode != 23 or failed.stderr != b'problem\n':
        raise RuntimeError(failed)
    if invoke('--lang', 'python', '-', source=b' ' * 16384).returncode == 0:
        raise RuntimeError('oversize source accepted')
    check_cleanup(previous)
    print('compile failure, execution failure, source limits and teardown passed')
