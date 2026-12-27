"""Serial smoke measurements. Optional same-jailer Python control on Linux."""
import argparse
import json
import math
import platform
import subprocess
import sys
from pathlib import Path
from time import perf_counter_ns
from uuid import uuid4

CLI = Path('.build/blood-sandbox')


def measure(operation, *args, expected=None, status=0, program=CLI):
    start = perf_counter_ns()
    result = subprocess.run([program, *args], capture_output=True, timeout=45)
    elapsed = (perf_counter_ns() - start) / 1e6
    ok = result.returncode == status and (expected is None or result.stdout.startswith(expected))
    print(json.dumps(dict(operation=operation, ms=elapsed, status=result.returncode, passed=ok)), flush=True)
    if not ok:
        raise RuntimeError(result.stderr[:256])
    return elapsed


def sample(n, full, direct):
    records = {}
    flags = ['--languages', 'blood,python,javascript,bash', '--browser'] if full else []
    def record(op, *args, **kwargs):
        records.setdefault(op, []).append(measure(op, *args, **kwargs))
    print(json.dumps(dict(system=platform.system(), arch=platform.machine(), kernel=platform.release(),
                          samples=n, full=full, concurrency=1)), flush=True)
    for i in range(n):
        # Alternate order on each pair to avoid systematically warming one path.
        for target in (('direct', 'cli') if i % 2 else ('cli', 'direct')):
            if target == 'cli':
                record('cold-through-teardown', 'run', *flags, '--', 'id', '-u', expected=b'1000\n')
            elif direct:
                record('direct-python-through-teardown', 'bench/direct.py', *(['--full'] if full else []), program=sys.executable, expected=b'1000\n')
        name = 'bench-' + uuid4().hex[:16]
        record('create-to-ready', 'create', '--name', name, '--ttl', '2m', *flags, expected=name.encode())
        try:
            record('running-exec', 'exec', name, '--', 'id', '-u', expected=b'1000\n')
            if full:
                for phase in ('blood-first', 'blood-repeat'):
                    record(phase, 'exec', name, 'examples/blood/hello.blood', expected=b'hello from Blood\n')
                record('running-browser', 'exec', name, '--', 'sh', '-ec',
                       'exec blood-browser screenshot --viewport 760x300 --html "$(cat /offline.html)" -o -',
                       expected=b'\x89PNG\r\n\x1a\n')
        finally:
            record('destroy', 'destroy', name)
    for name, values in records.items():
        ordered = sorted(values)
        print(json.dumps(dict(summary=name, n=n, **{f'p{p}_ms': ordered[math.ceil(n*p/100)-1]
                                               for p in (50, 95)})))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('-n', type=int, choices=range(1, 101), default=5)
    parser.add_argument('--full', action='store_true')
    parser.add_argument('--direct', action='store_true', help='Linux lab only; adds raw vsock control')
    options = parser.parse_args()
    sample(options.n, options.full, options.direct)
