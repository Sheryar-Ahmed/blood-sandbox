"""Time a complete edit/compile/run loop with five different Blood programs."""
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns

from mac_common import CLI, call, digest, require, run, session


def revisions():
    # Integer cents. Keep the inputs fixed while changing the pricing rules.
    steps = [
        ('Subtotal', 'subtotal', b'4200 2000 10000\n'),
        ('Flat shipping', 'subtotal + 500', b'4700 2500 10500\n'),
        ('Free shipping threshold', 'subtotal + shipping', b'4700 2500 10000\n'),
        ('Volume discount', 'taxable + shipping', b'4280 2500 9000\n'),
        ('Sales tax', 'taxable + tax + shipping', b'4582 2660 9720\n'),
    ]
    for name, formula, expected in steps:
        lines = ['let subtotal = qty * price']
        if 'taxable' in formula:
            lines.extend(['let discount = if qty >= 3 { subtotal / 10 } else { 0 }',
                          'let taxable = subtotal - discount'])
        if 'shipping' in formula:
            base = 'taxable' if 'taxable' in formula else 'subtotal'
            lines.append('let shipping: i64 = if ' + base + ' >= 5000 { 0 } else { 500 }')
        if 'tax +' in formula:
            lines.append('let tax = taxable * 8 / 100')
        source = '''namespace app

pub fn checkout(qty: i64, price: i64) -> i64 {
    %s
}

pub fn main() needs { std.sys.Stdio } fails { std.sys.IoError } {
    std.sys.Stdio.write_out("${checkout(3, 1400)} ${checkout(1, 2000)} ${checkout(5, 2000)}\\n")?
}
''' % '\n    '.join([*lines, formula])
        yield name, source.encode(), expected


def measure():
    edits = list(revisions())

    def batch(*prefix):
        times = []
        for label, source, expected in edits:
            out, ns = call(*prefix, '--lang', 'blood', '-', source=source)
            require(out == expected, (label, out))
            times.append(ns)
        return times

    rounds = []
    for index in range(6):
        row = {}
        for mode in (('shared', 'fresh') if index % 2 else ('fresh', 'shared')):
            stages = {}
            start = perf_counter_ns()
            if mode == 'shared':
                with session(stages, '--languages', 'blood') as vm:
                    times = batch('exec', vm)
            else:
                times = batch('run')
            row[mode] = dict(total_ns=perf_counter_ns() - start, edits_ns=times, **stages)
        rounds.append(row)
    return dict(rounds=rounds, sources=[dict(rule=label, sha256=digest(source),
                                            expected=expected.decode().strip())
                                       for label, source, expected in edits])


def report(data):
    rows = data['rounds']
    require(data['cleanup'] == 'passed' and len(rows) == 6, 'expected six complete rounds')
    require(data['sources'] == [dict(rule=n, sha256=digest(s), expected=e.decode().strip())
                                for n, s, e in revisions()], 'changed workload')
    for row in rows:
        for mode in ('shared', 'fresh'):
            times = row[mode]['edits_ns']
            require(len(times) == 5 and min(times) > 0 and
                    sum(times) <= row[mode]['total_ns'], 'invalid timings')
    shared, fresh = (median(r[m]['total_ns'] for r in rows) / 1e9 for m in ('shared', 'fresh'))
    print(f'Five builds: one VM {shared:.3f}s, fresh VMs {fresh:.3f}s, reuse {fresh/shared:.2f}x')


if __name__ == '__main__':
    if sys.argv[1:] == ['--report']:
        report(json.load(sys.stdin))
    else:
        run(measure, sys.argv[1], [CLI.parent / 'base.sqfs', CLI.parent / 'blood.sqfs', Path(__file__)])
        report(json.loads(Path(sys.argv[1]).read_text()))
