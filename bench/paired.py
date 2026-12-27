"""Matched serial workloads via Blood's CLI and the unmodified Daytona runner v1 API."""
import argparse
import http.client
import json
from pathlib import Path
import platform
import shlex
import subprocess
import time
import uuid

CLI = '.build/blood-sandbox'
IMAGE = 'blood-bench:full'


class Blood:
    def create(self, name):
        result = self.call('create', '--name', name, '--ttl', '2m',
                           '--languages', 'blood,python,javascript,bash', '--browser')
        if result != name:
            raise RuntimeError('unexpected lease')

    @staticmethod
    def call(*args):
        result = subprocess.run([CLI, *args], capture_output=True, text=True, timeout=45)
        if result.returncode:
            raise RuntimeError((result.returncode, result.stderr[:300]))
        return result.stdout.strip()

    def execute(self, name, command):
        return self.call('exec', name, '--', '/bin/sh', '-c', command)

    def destroy(self, name):
        self.call('destroy', name)


class Daytona:
    def __init__(self):
        self.token = Path('.build/runner-token').read_text().strip()

    def post(self, path, data):
        conn = http.client.HTTPConnection('127.0.0.1', 39876, timeout=45)
        try:
            conn.request('POST', '/sandboxes' + path, json.dumps(data), {
                'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'})
            response = conn.getresponse()
            body = response.read(65536)
            if response.status not in (200, 201):
                raise RuntimeError((response.status, body[:300]))
            return json.loads(body)
        finally:
            conn.close()

    def create(self, name):
        self.post('', dict(id=name, name=name, userId='benchmark', osUser='sandbox',
                           snapshot=IMAGE, cpuQuota=2, memoryQuota=3, storageQuota=5,
                           networkBlockAll=True, metadata={}, env={}))

    def execute(self, name, command):
        result = self.post(f'/{name}/toolbox/process/execute',
                           dict(command=command, cwd='/work', timeout=15))
        if result.get('exitCode') != 0:
            raise RuntimeError(str(result)[:300])
        return result['result'].strip()

    def destroy(self, name):
        self.post(f'/{name}/destroy', {})


def workloads():
    source = Path('examples/blood/hello.blood').read_text()
    package = 'Package { name: "app", toolchain: "0.0.23" }'
    compile_run = (
        'set -e; export HOME=/tmp TMPDIR=/tmp LANG=C XDG_CACHE_HOME=/tmp/cache '
        'BLOOD_OFFLINE=1 BLOOD_TOOLCHAIN_AUTO=0; '
        f'printf %s {shlex.quote(source)} > main.blood; '
        f'printf %s {shlex.quote(package)} > package.blood; '
        'blood build app.main -o program >/dev/null; ./program')
    return [
        ('first-id', 'id -u', '1000'),
        ('warm-id', 'id -u', '1000'),
        ('python', "python3 -c 'print(6*7)'", '42'),
        ('browser', 'blood-browser markdown --html "$(cat /offline.html)" -o -',
         '# Blood Sandbox\n\nRendered offline in a disposable Linux VM.'),
        ('blood-first', compile_run, 'hello from Blood'),
        ('blood-repeat', compile_run, 'hello from Blood'),
    ]


def trial(client, commands):
    name = 'pair-' + uuid.uuid4().hex[:20]
    times = {}
    start = time.perf_counter_ns()
    try:
        client.create(name)
        ready = time.perf_counter_ns()
        times['create'] = (ready - start) / 1e6
        for operation, command, expected in commands:
            before = time.perf_counter_ns()
            result = client.execute(name, command)
            after = time.perf_counter_ns()
            if result != expected:
                raise RuntimeError((operation, result[:200]))
            times[operation] = (after - before) / 1e6
            if operation == 'first-id':
                times['fresh-id'] = (after - start) / 1e6
    finally:
        before = time.perf_counter_ns()
        client.destroy(name)
        after = time.perf_counter_ns()
    times['destroy'] = (after - before) / 1e6
    times['total'] = (after - start) / 1e6
    return times


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('-n', type=int, choices=range(1, 101), default=20)
    args = parser.parse_args()
    clients = [('blood', Blood()), ('daytona', Daytona())]
    commands = workloads()
    print(json.dumps(dict(kernel=platform.release(), arch=platform.machine(), n=args.n,
                          cpu=2, ram_mib=3072,
                          thp=Path('/sys/kernel/mm/transparent_hugepage/enabled').read_text().strip(),
                          comparator=Path('.build/linux/comparator.sha256').read_text().strip(),
                          guest=Path('.build/linux/guest.sha256').read_text())), flush=True)
    # Pair zero warms both host caches. Reverse the order on even measured pairs.
    for i in range(args.n + 1):
        for target, client in (clients if i % 2 else reversed(clients)):
            record = dict(pair=i, target=target)
            try:
                record['ms'] = trial(client, commands)
            except Exception:
                record['failed'] = True
                raise
            finally:
                print(json.dumps(record), flush=True)


if __name__ == '__main__':
    main()
