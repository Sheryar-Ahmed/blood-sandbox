import subprocess
from concurrent.futures import ThreadPoolExecutor
from boots import CLI, processes, check_cleanup


def run(*argv):
    return subprocess.run([CLI, 'run', '--', *argv], capture_output=True, timeout=40)


def require(ok, case):
    if not ok:
        raise RuntimeError(case)


if __name__ == '__main__':
    before = processes()
    require(run().returncode == 64, 'empty command')
    require(run('echo', 'x' * 16384).returncode == 64, 'oversize frame')
    require(run('/missing').returncode == 127, 'missing executable')
    require(run('printf', '%s', '$(id); *').stdout == b'$(id); *', 'literal argv')
    binary = run('head', '-c', '65536', '/dev/zero')
    require(binary.returncode == 0 and binary.stdout == bytes(65536), 'binary output')
    flood = run('yes')
    require(flood.returncode == 125 and len(flood.stdout) <= 1048576 and b'Limit' in flood.stderr, 'output cap')
    with ThreadPoolExecutor(max_workers=4) as pool:
        guests = list(pool.map(lambda _: run('cat', '/proc/sys/kernel/random/boot_id'), range(4)))
    require(all(g.returncode == 0 for g in guests) and len({g.stdout for g in guests}) == 4, 'parallel isolation')
    # Four shell VMs fit the 16 GiB lab; four compiler reservations do not.
    group = subprocess.run([CLI, 'run', '--count', '4', '--languages', 'none',
                            '--', 'cat', '/proc/sys/kernel/random/boot_id'],
                           capture_output=True, timeout=45)
    lines = group.stdout.splitlines()
    require(group.returncode == 0 and len(lines) == 4, group)
    require(len({line.split()[-1] for line in lines}) == 4, 'same VM in group')
    for n, line in enumerate(lines, 1):
        require(line.startswith(f'[vm {n}] '.encode()), 'missing VM label')
    stalled = run('sleep', '30')
    require(stalled.returncode == 124 and b'deadline' in stalled.stderr, 'deadline')
    check_cleanup(before)
    print('disposable: admission, literal argv, binary streams, errors, caps, parallelism and deadline passed')
