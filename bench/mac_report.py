"""Summarize saved samples. Offline; no VM, browser or Docker calls."""
import json
import math
from pathlib import Path
import sys

from mac_common import CLI, VZ, require
from mac_memory import totals


def latency(rows, modes, count, stages=None):
    require(len(rows) == count, 'incomplete latency samples')
    for mode in modes:
        ns = sorted(row[mode + '_ns'] for row in rows)
        require(ns[0] > 0, 'invalid time')
        p50, p95 = (ns[math.ceil(count*p/100) - 1]/1e6 for p in (50, 95))
        print(f'{mode}: n={count} p50={p50:.6f} ms p95={p95:.6f} ms sum={sum(ns)/1e9:.9f} s')
        if mode == 'warm':
            total = sum(ns) + stages['create_ns'] + stages['destroy_ns']
            print(f'  plus create and destroy: {total/1e9:.9f} s')


def report(folder):
    def load(name):
        return json.loads((folder / f'mac-{name}.json').read_text())

    scripts, memory, browser, direct = map(load, ['scripts', 'memory', 'browser', 'direct'])
    for data in (scripts, memory, browser):
        require(data['cleanup'] == 'passed', 'cleanup not verified')
        require(data['host']['sha256'][CLI.name] == scripts['host']['sha256'][CLI.name],
                'different runtime binaries')
    rows = scripts['scripts']
    fresh = {row['fresh_boot'] for row in rows}
    warm = {row['warm_boot'] for row in rows}
    require(len(fresh) == len({row['sha256'] for row in rows}) == 100 and
            len(warm) == 1 and not warm & fresh, 'unexpected script or VM reuse')
    print('Python')
    latency(rows, ['fresh', 'warm'], 100, scripts['stages'])

    print(browser['version'])
    require(direct['sha256'] == browser['outputs']['native']['sha256'], 'different native PNGs')
    latency(direct['screenshots'], ['direct'], 20)
    latency(browser['screenshots'], ['native', 'fresh', 'warm'], 20, browser['stages'])

    print('Idle shell guests')
    require(len(memory['levels']) == 4, 'incomplete concurrency sweep')
    for n, level in enumerate(memory['levels'], 1):
        samples = level['samples']
        require(len(samples) == 5 and len({g['boot'] for g in level['guests']}) == n, 'missing VM')
        for sample in samples:
            require(set(sample) == {CLI.name, VZ} and
                    all(len(a) == n and min(a) > 0 for p in sample.values() for a in p.values()),
                    'incomplete process counters')
        print(f"{n}: configured {n*memory['configured_mib']} MiB")
        for key, mib in totals(samples).items():
            print(f'  {key}: {mib:.3f} MiB total, {mib/n:.3f} MiB/VM, {n*1024/mib:.3f} VMs/GiB')


if __name__ == '__main__':
    report(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / 'results')
