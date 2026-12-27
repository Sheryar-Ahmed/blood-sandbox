"""On-host E2B Embed versus the Blood shell-only VM. No hosted endpoints."""
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter_ns
import uuid

from paired import Blood


class ShellVM(Blood):
    def create(self, name):
        if self.call('create', '--name', name, '--ttl', '60s', '--languages', 'none') != name:
            raise RuntimeError('unexpected lease')


class Embed:
    def __init__(self):
        # Read the local stack's SDK settings without evaluating shell text.
        config = subprocess.check_output(
            ['sudo', '-n', 'docker', 'compose', 'exec', '-T', 'ready', 'cat', '/run/e2b/sdk.env'],
            cwd=Path.home() / 'e2b', text=True)
        fields = dict(line.removeprefix('export ').split('=', 1) for line in config.splitlines())
        for field, port in [('E2B_API_URL', 3000), ('E2B_SANDBOX_URL', 3002)]:
            if fields[field] not in (f'http://127.0.0.1:{port}', f'http://localhost:{port}'):
                raise ValueError('expected a local Embed deployment')
            os.environ[field] = fields[field]
        os.environ['E2B_API_KEY'] = fields['E2B_API_KEY']
        from e2b import Sandbox
        self.sdk = Sandbox

    def create(self, name):
        self.vm = self.sdk.create('base', timeout=60, allow_internet_access=False)

    def execute(self, name, command):
        result = self.vm.commands.run(command, timeout=10)
        if result.exit_code != 0 or result.stderr:
            raise RuntimeError('unexpected command status or stderr')
        return result.stdout.strip()

    def destroy(self, name):
        if not self.vm.kill():
            raise RuntimeError('Embed kill did not acknowledge a live VM')


def trial(client, count):
    name = 'shell-' + uuid.uuid4().hex[:12]
    start = perf_counter_ns()
    client.create(name)
    ready = perf_counter_ns()
    elapsed = []
    try:
        for _ in range(count):
            if client.execute(name, 'printf 42') != '42':
                raise RuntimeError('unexpected output')
            elapsed.append(perf_counter_ns())
        done = elapsed[-1]
    finally:
        client.destroy(name)
    end = perf_counter_ns()
    return {'create': (ready - start) / 1e6, 'first': (elapsed[0] - start) / 1e6,
            'warm': (done - elapsed[0]) / (count - 1) / 1e6,
            'commands': (done - start) / 1e6, 'destroy': (end - done) / 1e6,
            'total': (end - start) / 1e6}


def report(lines):
    meta, *records = map(json.loads, lines)
    n = meta['pairs']
    if n != 20 or meta['count'] != 25 or len(records) != 2 * (n + 1):
        raise ValueError('expected one warm-up and twenty 25-command pairs')
    stages = ('create', 'first', 'warm', 'commands', 'destroy', 'total')
    rows = {}
    for row in records:
        key = row['pair'], row['target']
        ms = row['ms']
        if key in rows or set(ms) != set(stages) or not all(math.isfinite(v) and v > 0 for v in ms.values()):
            raise ValueError('invalid or duplicate measurement')
        if not ms['create'] < ms['first'] < ms['commands'] < ms['total']:
            raise ValueError('invalid cumulative timings')
        rows[key] = ms
    pairs = [(rows[i, 'blood'], rows[i, 'embed']) for i in range(n + 1)][1:]
    print('stage | Blood p50 / p95 ms | E2B Embed p50 / p95 ms | Blood faster')
    for stage in stages:
        cols = []
        for side in (0, 1):
            values = sorted(pair[side][stage] for pair in pairs)
            cols.append(' / '.join(f'{values[math.ceil(n*q)-1]:.2f}' for q in (.5, .95)))
        wins = sum(b[stage] < e[stage] for b, e in pairs)
        print(f'{stage} | {cols[0]} | {cols[1]} | {wins}/{n}')


def main():
    clients = [('blood', ShellVM()), ('embed', Embed())]
    count, pairs = 25, 20
    meta = dict(kernel=platform.release(), arch=platform.machine(), count=count, pairs=pairs)
    for target, client in clients:
        client.create('probe-' + target)
        try:
            probe = client.execute('probe-' + target,
                                   "id -u; while read -r line; do case \"$line\" in processor*) "
                                   "echo cpu;; esac; done < /proc/cpuinfo; "
                                   "head -n 1 /proc/meminfo; uname -r").splitlines()
            meta[target] = dict(uid=int(probe[0]), cpus=probe.count('cpu'),
                                memory_kib=int(probe[-2].split()[1]), kernel=probe[-1])
        finally:
            client.destroy('probe-' + target)
    print(json.dumps(meta), flush=True)
    for pair in range(pairs + 1):
        for target, client in (clients if pair % 2 else reversed(clients)):
            print(json.dumps(dict(pair=pair, target=target, ms=trial(client, count))), flush=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['--report']:
        report(sys.stdin)
    elif len(sys.argv) == 1:
        main()
    else:
        sys.exit('usage: embed.py [--report]')
