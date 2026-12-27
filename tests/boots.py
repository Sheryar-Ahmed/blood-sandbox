"""Hardware-only acceptance. A missing VM or an unexpected guest response fails."""
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
import uuid

OUT = Path('.build').resolve()
CLI = OUT / 'blood-sandbox'
PROBE = '''
set -eu
test "$(id -u)" = 1000
test "$(ls /sys/class/net)" = lo
test -z "${SANDBOX_HOST_CANARY+x}"
test ! -w /
test ! -w /bin
test ! -e /work/previous
echo dirty >/work/previous
uname -smr
cat /proc/sys/kernel/random/boot_id
printf '%s\\n' "$1" >&2
exit 37
'''


def processes():
    rows = subprocess.check_output(['ps', '-axo', 'pid=,comm='], text=True)
    return {row.strip() for row in rows.splitlines() if
            'Virtualization.VirtualMachine' in row or
            row.split()[-1].split('/')[-1] in ('blood-sandbox', 'firecracker', 'jailer')}


def check_cleanup(previous):
    deadline = time.monotonic() + 3
    while True:
        leaked = processes() - previous
        if not leaked:
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(f'new VM processes still live: {leaked}')
        time.sleep(0.05)


def main(count):
    if not 1 <= count <= 1000:
        raise ValueError('expected 1..1000 boots')
    machine = {('Darwin', 'arm64'): 'aarch64', ('Linux', 'x86_64'): 'x86_64'}[
        platform.system(), platform.machine()]
    previous = processes()
    ids = set()
    report = OUT / f'boots-{time.time_ns()}.jsonl'
    with report.open('x') as log, tempfile.TemporaryDirectory(dir=OUT) as scratch:
        env = {'PATH': '/usr/bin:/bin', 'TMPDIR': scratch, 'SANDBOX_HOST_CANARY': 'must-not-cross'}
        before = set(OUT.iterdir())
        for i in range(count):
            token = str(uuid.uuid4())
            result = subprocess.run([CLI, 'run', '--', 'sh', '-c', PROBE, 'probe', token],
                                    cwd=scratch, env=env, capture_output=True, timeout=40)
            if result.returncode != 37 or result.stderr != (token + '\n').encode():
                raise RuntimeError(f'boot {i + 1}: {result!r}')
            kernel, boot = result.stdout.decode('ascii').splitlines()
            if not kernel.startswith('Linux ') or not kernel.endswith(' ' + machine):
                raise RuntimeError(kernel)
            identity = uuid.UUID(boot)
            if identity in ids or identity.int == 0:
                raise RuntimeError(f'duplicate or invalid boot ID {identity}')
            ids.add(identity)
            check_cleanup(previous)
            if any(Path(scratch).iterdir()) or set(OUT.iterdir()) != before:
                raise RuntimeError('host scratch or build directory changed')
            print(json.dumps(dict(iteration=i + 1, stdout=result.stdout.decode(),
                                  stderr=result.stderr.decode(), status=result.returncode,
                                  cleanup='passed')), file=log, flush=True)
    print(f'{len(ids)}/{count} distinct boots; exact streams/status and cleanup passed; {report.name}')


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) == 2 else 100)
