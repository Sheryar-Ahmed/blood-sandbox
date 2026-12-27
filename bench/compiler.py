"""Fresh-VM compiler disk control. Use the same full selection as paired.py."""
import json
from pathlib import Path
from time import perf_counter_ns
from uuid import uuid4

from paired import Blood, workloads


def sample(client):
    name = 'compiler-' + uuid4().hex[:12]
    _, command, expected = next(w for w in workloads() if w[0] == 'blood-first')

    def counters():
        # Full selection attaches base first, then the compiler disk.
        fields = client.execute(name, 'cat /sys/block/vdb/stat').split()
        return int(fields[0]), int(fields[2]) * 512

    start = perf_counter_ns()
    client.create(name)
    ready = perf_counter_ns()
    try:
        identity = client.execute(name, 'cat /proc/sys/kernel/random/boot_id')
        reads, size = counters()
        begin = perf_counter_ns()
        result = client.execute(name, command)
        end = perf_counter_ns()
        if result != expected:
            raise RuntimeError(result[:200])
        count, total = counters()
        return identity, dict(create_ms=(ready - start) / 1e6, build_ms=(end - begin) / 1e6,
                              reads=count - reads, bytes=total - size)
    finally:
        client.destroy(name)


if __name__ == '__main__':
    seen = set()
    client = Blood()
    print(json.dumps(dict(disk_bytes=Path('/opt/blood-sandbox/blood.sqfs').stat().st_size,
                          version=client.call('version'), warmup=1)))
    for i in range(11):
        identity, metrics = sample(client)
        if not identity or identity in seen:
            raise RuntimeError('duplicate or missing boot identity')
        seen.add(identity)
        print(json.dumps(dict(index=i, **metrics)), flush=True)
