"""Run without other sandbox clients. Never reuse or destroy a pre-existing name."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import socket
import subprocess
import sys
import time
import uuid
from boots import CLI, check_cleanup, processes


def call(*args, source=b'', ok=True):
    p = subprocess.run([CLI, *args], input=source, capture_output=True, timeout=40)
    if ok != (p.returncode == 0):
        raise RuntimeError(p)
    return p


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def test(full):
    before = processes()
    name = 'test-' + uuid.uuid4().hex[:12]
    path = Path('/tmp') / f'blood-sandbox-{os.getuid()}' / name
    call('create', '--name', '../bad', ok=False)
    call('create', '--name', name, '--ttl', '0s', ok=False)
    call('ls')
    with socket.socket(socket.AF_UNIX) as stale:
        stale.bind(str(path))
    call('ls')
    require(not path.exists(), 'stale session socket not reconciled')
    call('create', '--name', name, '--ttl', '60s')
    try:
        require(path.is_socket() and path.parent.stat().st_mode & 0o777 == 0o700, 'owner-only socket directory')
        require(name.encode() in call('ls').stdout.splitlines(), 'missing lease')
        require(b'ready' in call('inspect', name).stdout, 'not ready')
        call('create', '--name', name, ok=False)
        boot = call('exec', name, '--', 'sh', '-c', 'echo state > value; cat /proc/sys/kernel/random/boot_id').stdout
        p = call('exec', name, '--', 'sh', '-c', 'cat value; echo err >&2; exit 19', ok=False)
        require((p.stdout, p.stderr, p.returncode) == (b'state\n', b'err\n', 19), p)
        require(call('exec', name, '--', 'cat', '/proc/sys/kernel/random/boot_id').stdout == boot, 'guest changed')
        if full:
            p = call('exec', name, '--lang', 'blood', '-', source=b'namespace app\npub fn main( {', ok=False)
            require(b'compile failed' in p.stderr, p)
            p = call('exec', name, 'examples/blood/hello.blood')
            require(p.stdout == b'hello from Blood\n', p)
            require(call('exec', name, '--', 'cat', '/proc/sys/kernel/random/boot_id').stdout == boot, 'retry changed VM')
    finally:
        call('destroy', name)
    call('destroy', name)
    require(not path.exists(), 'stale listener')
    call('exec', name, '--', 'id', ok=False)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: subprocess.run([CLI, 'create', '--name', name, '--ttl', '4s'],
                                                         capture_output=True, timeout=25), range(2)))
    try:
        require(sum(p.returncode == 0 for p in results) == 1, results)
        ready_at = time.monotonic()
        call('inspect', name)
        deadline = ready_at + 9
        while path.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        require(not path.exists(), 'TTL did not remove listener')
        require(time.monotonic() - ready_at >= 3.5, 'boot time consumed the client lease')
    finally:
        call('destroy', name)
    check_cleanup(before)
    print('sessions: owner, exclusivity, persistence, status, duplicate create, destroy, expiry, cleanup passed')


if __name__ == '__main__':
    test('--full' in sys.argv)
