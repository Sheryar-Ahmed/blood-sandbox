"""Time complete batches of ten checked inputs, including CLI and VM lifetimes."""
import base64
from itertools import permutations
import json
from pathlib import Path
from statistics import median
import struct
import subprocess
import sys
import tempfile
from time import perf_counter_ns

from mac_browser import NATIVE, VERSION, check_version
from mac_common import CLI, call, digest, require, run, timed

TASKS = ('csv', 'markdown', 'screenshot')
MODES = ('native', 'session', 'fresh')
SUM = ('import csv; print(sum(int(r["qty"])*int(r["cents"]) '
       'for r in csv.DictReader(open("orders.csv"))))')


def batch(task):
    for n in range(1, 11):
        rows = [(i % 5 + 1, 100 + n * i) for i in range(500)]
        total = sum(q * p for q, p in rows)
        if task == 'csv':
            text = 'qty,cents\n' + ''.join(f'{q},{p}\n' for q, p in rows)
            yield 'orders.csv', text, f'{total}\n'.encode()
        else:
            title = f'Report {n}'
            summary = f'500 orders: ${total // 100}.{total % 100:02d}'
            text = ('<!doctype html><style>body{padding:40px;color:#132242}'
                    'h1{color:#dc1f3a}</style>'
                    f'<h1>{title}</h1><p>{summary}</p>')
            yield 'report.html', text, f'# {title}\n\n{summary}\n'.encode()


def native(task, items):
    results = []
    with tempfile.TemporaryDirectory() as directory:
        for name, body, _ in items:
            path = Path(directory) / name
            path.write_text(body)
            if task == 'csv':
                cmd = (sys.executable, '-c', SUM)
            else:
                cmd = (NATIVE.resolve(), task, path.as_uri(), '-o', '-')
            proc = subprocess.run(cmd, capture_output=True, cwd=directory, timeout=30)
            require(proc.returncode == 0 and not proc.stderr, proc.stderr[:300])
            results.append(proc.stdout)
    return results


def agent(task, items):
    options = ('--languages', 'python') if task == 'csv' else ('--languages', 'none', '--browser')
    requests = []
    for name, text, _ in items:
        requests.append(dict(op='write', name=name, text=text))
        requests.append(dict(op='exec', argv=['python3', '-c', SUM]) if task == 'csv'
                        else dict(op='browser', action=task, name=name))
    lines = ''.join(json.dumps(r) + '\n' for r in requests).encode()
    raw, _ = timed(CLI, 'agent', *options, source=lines)
    replies = [json.loads(line) for line in raw.splitlines()]
    require(len(replies) == len(requests), 'missing response')
    for reply in replies:
        require(reply['ok'] and not reply['stderr'] and reply['guestNetwork'] == 'none', reply['phase'])
    return [base64.b64decode(r['stdoutBase64'], validate=True) if task == 'screenshot'
            else r['stdout'].encode() for r in replies[1::2]]


def measure():
    check_version()
    version, _ = call('run', '--languages', 'none', '--browser', '--', 'blood-browser', '--version')
    require(version == VERSION, 'browser version mismatch')
    python, _ = call('run', '--languages', 'python', '--', 'python3', '-V')
    rows, images = [], {}
    for order in permutations(MODES):
        for task in TASKS:
            items = list(batch(task))
            times = {}
            for mode in order:
                start = perf_counter_ns()
                if mode == 'native':
                    outputs = native(task, items)
                elif mode == 'session':
                    outputs = agent(task, items)
                else:
                    outputs = [agent(task, [item])[0] for item in items]
                times[mode] = perf_counter_ns() - start
                if task == 'screenshot':
                    for png in outputs:
                        require(png.startswith(b'\x89PNG\r\n\x1a\n') and png.endswith(b'IEND\xaeB`\x82')
                                and png[16:24] == struct.pack('>II', 1280, 720), 'expected 1280x720 PNG')
                    hashes = [digest(png) for png in outputs]
                    key = 'native' if mode == 'native' else 'guest'
                    require(len(set(hashes)) == 10 and images.setdefault(key, hashes) == hashes, 'PNG mismatch')
                else:
                    require(outputs == [expected for _, _, expected in items], (task, mode, outputs[:1]))
            rows.append(dict(task=task, ns=times))
    return dict(browser=version.decode().strip(), guest_python=python.decode().strip(),
                png_sha256=images, batches=rows)


def report(data):
    require(data['cleanup'] == 'passed', 'missing cleanup check')
    for task in TASKS:
        rows = [row['ns'] for row in data['batches'] if row['task'] == task]
        require([tuple(row) for row in rows] == list(permutations(MODES)), 'incomplete rotation')
        for row in rows:
            require(min(row.values()) > 0, 'invalid timing')
        direct, shared, fresh = [median(row[mode] for row in rows) / 1e9 for mode in MODES]
        print(f'{task}: native {direct:.3f}s, one VM {shared:.3f}s, ten VMs {fresh:.3f}s, '
              f'reuse {fresh/shared:.2f}x')


if __name__ == '__main__':
    if sys.argv[1:] == ['--report']:
        report(json.load(sys.stdin))
    else:
        run(measure, sys.argv[1], [CLI.parent / (name + '.sqfs') for name in ('base', 'python', 'browser')]
            + [NATIVE, Path(__file__)])
        report(json.loads(Path(sys.argv[1]).read_text()))
