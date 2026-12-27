"""Isolate dispatch overhead over the lifetime of a fresh interactive sandbox."""
import json
import time
import uuid

from paired import Blood, Daytona


def measure(client):
    name = 'session-' + uuid.uuid4().hex[:20]
    elapsed = {}
    start = time.perf_counter_ns()
    try:
        client.create(name)
        for n in range(1, 101):
            if client.execute(name, 'id -u') != '1000':
                raise ValueError('unexpected identity')
            if n in (1, 10, 25, 50, 100):
                elapsed[str(n)] = (time.perf_counter_ns() - start) / 1e6
    finally:
        client.destroy(name)
    elapsed['total'] = (time.perf_counter_ns() - start) / 1e6
    return elapsed


if __name__ == '__main__':
    clients = [('blood', Blood()), ('daytona', Daytona())]
    for i in range(11):
        for target, client in (clients if i % 2 else reversed(clients)):
            print(json.dumps(dict(pair=i, target=target, ms=measure(client))), flush=True)
