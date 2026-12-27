"""Summarize complete pairs only. Refuse partial, failed or inconsistent runs."""
import json
import math
import statistics
import sys


def load(lines):
    meta, *records = map(json.loads, lines)
    n = meta['n']
    if n < 1 or len(records) != 2 * (n + 1):
        raise ValueError('missing or extra samples')
    stages = {'create', 'first-id', 'fresh-id', 'warm-id', 'python', 'browser',
              'blood-first', 'blood-repeat', 'destroy', 'total'}
    pairs = {}
    for row in records:
        key = row['pair'], row['target']
        ms = row.get('ms', {})
        if key in pairs or row.get('failed') or set(ms) != stages:
            raise ValueError(f'invalid record {key}')
        if any(not math.isfinite(v) or v <= 0 for v in ms.values()):
            raise ValueError('invalid duration')
        pairs[key] = ms
    for i in range(n + 1):
        for target in ('blood', 'daytona'):
            if (i, target) not in pairs:
                raise ValueError(f'missing {i} {target}')
    return [(pairs[i, 'blood'], pairs[i, 'daytona']) for i in range(1, n + 1)]


def sessions(lines):
    records = list(map(json.loads, lines))
    if len(records) != 22:
        raise ValueError('expected one warm-up and ten measured session pairs')
    rows = {}
    for record in records:
        key = record['pair'], record['target']
        ms = record['ms']
        if key in rows or list(ms) != ['1', '10', '25', '50', '100', 'total']:
            raise ValueError('invalid session sample')
        last = 0
        for duration in ms.values():
            if not math.isfinite(duration) or duration <= last:
                raise ValueError('invalid session duration')
            last = duration
        rows[key] = ms
    pairs = [(rows[i, 'blood'], rows[i, 'daytona']) for i in range(11)]
    return pairs[1:]


def report(pairs):
    print('stage | Blood p50 / p95 ms | Daytona p50 / p95 ms | Blood faster (pairs)')
    print('--- | ---: | ---: | ---:')
    for key in pairs[0][0]:
        cols = []
        for side in (0, 1):
            values = sorted(pair[side][key] for pair in pairs)
            cols.append(' / '.join(f'{values[math.ceil(q * len(values))-1]:.2f}' for q in (.5, .95)))
        wins = sum(b[key] < d[key] for b, d in pairs)
        print(f'{key} | {cols[0]} | {cols[1]} | {wins}/{len(pairs)}')
    for key in ('create', 'blood-first', 'destroy', 'total'):
        if key not in pairs[0][0]:
            continue
        delta = statistics.mean(b[key] - d[key] for b, d in pairs)
        print(f'{key}: mean paired difference {delta:+.2f} ms (Blood minus Daytona)')


if __name__ == '__main__':
    report(sessions(sys.stdin) if sys.argv[1:] == ['--sessions'] else load(sys.stdin))
