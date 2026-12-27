"""Measure one completed request at a time, never a prefilled batch."""
import json
import math
import platform
import subprocess
import sys
from time import perf_counter_ns

from mac_common import CLI, check_idle, digest, require, session, timed


def measure():
    stages = {}
    with session(stages, '--languages', 'none') as name:
        start = perf_counter_ns()
        with subprocess.Popen([CLI, 'agent', '--languages', 'none'], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE) as proc:
            def stream():
                proc.stdin.write(b'{"op":"exec","argv":["id","-u"]}\n')
                proc.stdin.flush()
                return proc.stdout.readline()

            def request(mode):
                t = perf_counter_ns()
                if mode == 'agent':
                    data = stream()
                else:
                    flags = ['--json'] if mode == 'json' else []
                    data, _ = timed(CLI, *flags, 'exec', name, '--', 'id', '-u')
                if mode != 'native':
                    result = json.loads(data)
                    require(result['ok'] and result['phase'] == 'execution' and not result['stderr'], result)
                    data = result['stdout'].encode()
                require(data == b'1000\n', data)
                return perf_counter_ns() - t

            try:
                request('agent')
                stages['agent_first_ns'] = perf_counter_ns() - start
                request('native')
                request('json')
                rows = []
                modes = ['native', 'json', 'agent']
                for i in range(30):
                    order = modes[i % 3:] + modes[:i % 3]
                    rows.append({mode: request(mode) for mode in order})
            finally:
                start = perf_counter_ns()
                proc.stdin.close()
                require(proc.wait(timeout=20) == 0, 'agent shutdown')
                stages['agent_close_ns'] = perf_counter_ns() - start
    return dict(macos=platform.mac_ver()[0], executable=digest(CLI.read_bytes()), stages=stages, rows_ns=rows)


def report(data):
    rows = data['rows_ns']
    require(len(rows) == 30, 'incomplete samples')
    for mode in ('native', 'json', 'agent'):
        samples = sorted(row[mode] for row in rows)
        require(samples[0] > 0, 'invalid timing')
        p50, p95 = [samples[math.ceil(len(rows) * q) - 1] / 1e6 for q in (.50, .95)]
        print(f'{mode}: p50 {p50:.3f} ms, p95 {p95:.3f} ms')


if __name__ == '__main__':
    if sys.argv[1:] == ['--report']:
        report(json.load(sys.stdin))
    else:
        check_idle()
        data = measure()
        check_idle()
        with open(sys.argv[1], 'x') as dest:
            print(json.dumps(data, indent=2), file=dest)
        report(data)
