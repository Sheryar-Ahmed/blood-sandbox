"""Replay 100 small AI-authored Python programs with checked results."""
import math
import sys
import uuid

from mac_common import BOOT, CLI, call, digest, require, run, session


def corpus():
    # Ten deterministic inputs for each task. Host oracles don't run the source.
    for n in range(20, 30):
        yield 'squares', f'answer = sum(i*i for i in range({n+1}))', n*(n+1)*(2*n+1)//6
        yield 'factorial', f'answer = 1\nfor i in range(1, {n+1}): answer *= i', math.factorial(n)
        yield 'distinct', f'answer = len(set(i % {n} for i in range(1000)))', n
        yield 'median', f'from statistics import median\nanswer = median(range({2*n+1}))', n
        yield 'json', (f'import json\nrows = json.loads(\'[{{"n":{n}}},{{"n":5}}]\')\n'
                       'answer = sum(r["n"] for r in rows)'), n+5
        yield 'regex', (f'import re\ntext = "http 200; http 503; " * {n}\n'
                        'answer = len(re.findall(r"http 5[0-9]{2}", text))'), n
        yield 'histogram', (f'from collections import Counter\ncounts = Counter("banana"*{n})\n'
                            'answer = counts["a"]'), 3*n
        yield 'csv', (f'import csv\nrows = csv.reader(["a,2", "b,3"] * {n})\n'
                      'answer = sum(int(row[1]) for row in rows)'), 5*n
        yield 'pairs', (f'from itertools import combinations\n'
                        f'answer = len(list(combinations(range({n}), 2)))'), n*(n-1)//2
        yield 'sort', (f'values = [(i % 7, i) for i in range({n})]\n'
                       'answer = sorted(values, key=lambda p: -p[1])[0][1]'), n-1


def scripts():
    tasks = []
    for kind, body, expected in corpus():
        source = (body + f'\nprint(open("{BOOT}").read().strip(), answer)\n').encode()
        tasks.append((kind, source, str(expected)))
    require(len(tasks) == len({item[1] for item in tasks}) == 100, 'duplicate source')
    rows = [dict(task=k, sha256=digest(src), expected=value) for k, src, value in tasks]

    def replay(mode, *prefix):
        boots = set()
        for row, (_, source, expected) in zip(rows, tasks):
            out, row[mode + '_ns'] = call(*prefix, '--lang', 'python', '-', source=source)
            boot = uuid.UUID(out.split()[0].decode())
            require(boot.int and out == f'{boot} {expected}\n'.encode(), (row, out))
            row[mode + '_boot'] = str(boot)
            boots.add(boot)
        return boots

    fresh = replay('fresh', 'run', '--languages', 'python')
    require(len(fresh) == 100, 'reused fresh guest')
    stages = {}
    with session(stages, '--languages', 'python') as name:
        warm = replay('warm', 'exec', name)
    require(len(warm) == 1 and warm.isdisjoint(fresh), 'wrong session boot')
    return dict(stages=stages, scripts=rows)


if __name__ == '__main__':
    run(scripts, sys.argv[1], [CLI.parent / p for p in ('base.sqfs', 'python.sqfs')])
