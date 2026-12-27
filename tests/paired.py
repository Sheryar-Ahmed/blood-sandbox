"""Offline checks for comparison validity and cleanup. No host or cloud calls."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bench.paired import trial, workloads
from bench.report import load, sessions


class PairedTest(unittest.TestCase):
    def test_wrong_identity_ends_trial_and_destroys(self):
        client = Mock()
        client.execute.return_value = '0'
        with self.assertRaisesRegex(RuntimeError, 'first-id'):
            trial(client, workloads())
        client.destroy.assert_called_once_with(client.create.call_args.args[0])
        self.assertEqual(client.execute.call_count, 1)

    def test_session_times_must_be_cumulative(self):
        records = [dict(pair=i, target=t, ms=dict(zip(('1', '10', '25', '50', '100', 'total'), range(1, 7))))
                   for i in range(11) for t in ('blood', 'daytona')]
        self.assertEqual(len(sessions(map(json.dumps, records))), 10)
        records[-1]['ms']['100'] = 3
        with self.assertRaises(ValueError):
            sessions(map(json.dumps, records))

    def test_report_discards_only_warmup(self):
        stages = ['create', 'fresh-id', 'destroy', 'total', *(op for op, _, _ in workloads())]
        rows = [dict(pair=i, target=name, ms=dict.fromkeys(stages, i + 1))
                for i in range(3) for name in ('blood', 'daytona')]

        def read(records):
            return load(map(json.dumps, [{'n': 2}, *records]))

        self.assertEqual([b['total'] for b, _ in read(rows)], [2, 3])
        for bad in (rows[:-1], rows + rows[:1], [*rows[:-1], rows[0]],
                    [*rows[:-1], dict(rows[-1], failed=True)],
                    [*rows[:-1], dict(rows[-1], ms={})]):
            with self.assertRaises(ValueError):
                read(bad)


if __name__ == '__main__':
    unittest.main()
