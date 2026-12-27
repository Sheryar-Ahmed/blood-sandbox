"""Local Apple Silicon benchmark primitives; run from the checkout root."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import time
import uuid

CLI = Path('.build/blood-sandbox').resolve()
VZ = 'com.apple.Virtualization.VirtualMachine'
BOOT = '/proc/sys/kernel/random/boot_id'


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def timed(*args, source=b''):
    start = time.perf_counter_ns()
    result = subprocess.run(args, input=source, capture_output=True, timeout=45)
    ns = time.perf_counter_ns() - start
    require(result.returncode == 0 and not result.stderr, (result.returncode, result.stderr[:500]))
    return result.stdout, ns


def call(*args, **kwargs):
    return timed(CLI, *args, **kwargs)


@contextmanager
def session(stages, *options):
    name = 'bench-' + uuid.uuid4().hex[:16]
    _, stages['create_ns'] = call('create', '--name', name, '--ttl', '2m', *options)
    try:
        yield name
    finally:
        _, stages['destroy_ns'] = call('destroy', name)


def processes(desktop=False):
    rows = subprocess.check_output(['ps', '-axo', 'pid=,rss=,comm='], text=True)
    result = {}
    for row in rows.splitlines():
        pid, rss, command = row.split(None, 2)
        name = Path(command).name
        if desktop and ('/Docker.app/Contents/' in command or name.startswith('com.docker.')):
            result[int(pid)] = (name, int(rss))
        elif name in (CLI.name, VZ):
            result[int(pid)] = (name, int(rss))
    return result


def check_idle():
    require(not call('ls')[0].strip(), 'expected no named sessions')
    deadline = time.monotonic() + 4
    while processes():
        require(time.monotonic() < deadline, 'other sandbox or VZ processes still running')
        time.sleep(.05)


def run(test, output, inputs):
    require((platform.system(), platform.machine()) == ('Darwin', 'arm64'), 'Apple Silicon only')
    require(not Path(output).exists(), f'{output} already exists; use a fresh path')
    info = dict(macos=platform.mac_ver()[0], python=platform.python_version(),
                model=timed('sysctl', '-n', 'machdep.cpu.brand_string')[0].decode().strip(),
                ram_bytes=int(timed('sysctl', '-n', 'hw.memsize')[0]),
                revision=timed('git', 'rev-parse', 'HEAD')[0].decode().strip())
    paths = [CLI, CLI.parent / 'Image', CLI.parent / 'initramfs.gz', *inputs]
    info['sha256'] = {p.name: digest(p.read_bytes()) for p in paths}
    check_idle()
    try:
        data = test()
    finally:
        check_idle()
    with Path(output).open('x') as stream:
        json.dump(dict(host=info, cleanup='passed', **data), stream, indent=2)
        stream.write('\n')
