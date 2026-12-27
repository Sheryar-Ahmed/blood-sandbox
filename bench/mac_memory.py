"""Measure named, idle shell guests, including the VZ XPC processes."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import ctypes
import json
import platform
import statistics
import sys
import time
import uuid

from mac_common import BOOT, CLI, VZ, call, processes, require, run, session, timed


class Usage(ctypes.Structure):
    # Darwin sys/resource.h, rusage_info_v0.
    _fields_ = [('uuid', ctypes.c_uint8 * 16)] + [
        (field, ctypes.c_uint64) for field in
        'user system idle interrupts pageins wired resident footprint start exit'.split()]


def snapshot(n=None):
    procs = processes(desktop=n is None)
    usage = ctypes.CDLL('/usr/lib/libproc.dylib').proc_pid_rusage
    result = {}
    names = {name for name, _ in procs.values()}
    if n is None:
        require(CLI.name not in names and 'com.docker.backend' in names, 'expected only Desktop')
        require(sum(name == VZ for name, _ in procs.values()) <= 1, 'ambiguous VZ attribution')
    else:
        require(names == {CLI.name, VZ}, names)
    for name in sorted(names):
        rss, physical = [], []
        for pid, (command, kib) in procs.items():
            if name == command:
                rss.append(kib)
                counters = Usage()
                require(usage(pid, 0, ctypes.byref(counters)) == 0, 'missing process counters')
                physical.append(counters.footprint)
        require((n is None or len(rss) == n) and min(rss) and min(physical), (name, rss, physical))
        result[name] = dict(rss_kib=rss, footprint_bytes=physical)
    return result


def totals(samples):
    result = {}
    for label, key, divisor in [('footprint', 'footprint_bytes', 1024**2), ('rss', 'rss_kib', 1024)]:
        sums = (sum(sum(group[key]) for group in sample.values()) for sample in samples)
        result[label] = statistics.median(sums) / divisor
    return result


def sample(n=None):
    time.sleep(1)
    samples = []
    for _ in range(5):
        samples.append(snapshot(n))
        time.sleep(.2)
    return samples


def desktop(count):
    """Read-only. Do not switch contexts, start Desktop or create containers."""
    require(platform.system() == 'Darwin' and count in (0, 4), 'expected macOS and 0 or 4')
    try:
        endpoint = timed('docker', 'context', 'inspect', 'desktop-linux', '--format',
                         '{{.Endpoints.docker.Host}}')[0]
    except (FileNotFoundError, RuntimeError):
        raise SystemExit('Docker Desktop context unavailable; no comparison recorded.') from None
    require(endpoint.startswith(b'unix:///'), 'local Desktop socket required')

    def docker(*args):
        return timed('docker', '--context', 'desktop-linux', *args)[0].decode().strip()

    info = docker('info', '--format', '{{.OperatingSystem}}|{{.ServerVersion}}|{{.MemTotal}}')
    os_name, version, ram = info.split('|')
    require(os_name == 'Docker Desktop', 'not Docker Desktop')
    active = docker('ps', '-q').splitlines()
    require(len(active) == count, 'unexpected container count')
    samples = sample()
    require(active == docker('ps', '-q').splitlines(), 'containers changed')
    print(json.dumps(dict(macos=platform.mac_ver()[0], engine=version, engine_ram_bytes=int(ram),
                          active=count, median_mib=totals(samples), samples=samples), indent=2))


def probe(name):
    result, _ = call('exec', name, '--', 'sh', '-ec', f'id -u; cat {BOOT}; cat /proc/meminfo')
    uid, boot, *lines = result.decode().splitlines()
    require(uid == '1000' and uuid.UUID(boot).int, (name, uid, boot))
    total = int(lines[0].split()[1])
    require(lines[0].startswith('MemTotal:') and 400*1024 < total < 512*1024, total)
    return dict(boot=boot, mem_total_kib=total)


def memory():
    levels = []
    with ExitStack() as leases:
        names = []
        # pkg/cli/lease.blood caps simultaneous named sessions at four.
        for n in (1, 2, 3, 4):
            while len(names) < n:
                names.append(leases.enter_context(session({}, '--languages', 'none')))
            with ThreadPoolExecutor(n) as workers:
                guests = list(workers.map(probe, names))
                require(len({g['boot'] for g in guests}) == n, 'duplicate guest')
                samples = sample(n)
                require(list(workers.map(probe, names)) == guests, 'guest changed')
            levels.append(dict(guests=guests, samples=samples))
    return dict(configured_mib=512, levels=levels)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--desktop']:
        desktop(int(sys.argv[2]))
    else:
        run(memory, sys.argv[1], [])
