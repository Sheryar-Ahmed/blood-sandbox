"""Separate, untimed cgroup v2 observations on the otherwise idle paired lab."""
import json
from pathlib import Path
import subprocess
import uuid

from paired import Blood, Daytona, workloads

CG = Path('/sys/fs/cgroup')


def group(target, name):
    if target == 'blood':
        path, = (CG / 'blood-sandbox').glob('vm-*')
        return path
    pid = int(subprocess.check_output(['sudo', '-n', 'docker', 'inspect', '--format',
                                       '{{.State.Pid}}', name]))
    line, = Path(f'/proc/{pid}/cgroup').read_text().splitlines()
    if not line.startswith('0::/') or line == '0::/':
        raise ValueError('expected a private unified cgroup')
    return CG / line[4:]


def snapshot(path):
    cpu = dict(row.split() for row in (path / 'cpu.stat').read_text().splitlines())
    return dict(cpu_ms=int(cpu['usage_usec']) / 1000,
                current_mib=int((path / 'memory.current').read_text()) / 2**20,
                peak_mib=int((path / 'memory.peak').read_text()) / 2**20)


def measure(target, client):
    name = 'pair-' + uuid.uuid4().hex[:20]
    result = {}
    try:
        client.create(name)
        path = group(target, name)
        for op, cmd, expected in workloads():
            if client.execute(name, cmd) != expected:
                raise ValueError(op)
            if op in ('first-id', 'browser', 'blood-first', 'blood-repeat'):
                result[op] = snapshot(path)
    finally:
        client.destroy(name)
    return result


if __name__ == '__main__':
    clients = [('blood', Blood()), ('daytona', Daytona())]
    for i in range(1, 6):
        for target, client in (clients if i % 2 else reversed(clients)):
            print(json.dumps(dict(pair=i, target=target, stats=measure(target, client))), flush=True)
