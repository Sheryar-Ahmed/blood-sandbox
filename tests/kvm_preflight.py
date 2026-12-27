"""Run on the dedicated host as the intended operator. Does not change host policy."""
import fcntl
import json
import os
from pathlib import Path
import platform
import shutil
import sys

KVM_GET_API_VERSION = 0xAE00
KVM_CREATE_VM = 0xAE01


def inspect():
    system, arch = platform.system(), platform.machine()
    result = {'system': system, 'arch': arch, 'kernel': platform.release()}
    if (system, arch) != ('Linux', 'x86_64'):
        return result, ['requires dedicated Linux x86-64']
    failures = []
    result['disk_free_gib'] = shutil.disk_usage('.').free // 2**30
    result['cpu_count'] = os.cpu_count()
    result['ram_gib'] = os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE') // 2**30
    flags = set(Path('/proc/cpuinfo').read_text().split())
    result['virtualization'] = sorted(flags & {'svm', 'vmx'})
    if not result['virtualization']:
        failures.append('no CPU virtualization flag')
    controllers = Path('/sys/fs/cgroup/cgroup.controllers')
    available = controllers.read_text().split() if controllers.is_file() else []
    result['cgroup_v2'] = available
    if not {'cpu', 'memory', 'pids'} <= set(available):
        failures.append('missing cgroup v2 CPU, memory or PID controller')
    result['tools'] = {name: shutil.which(name) for name in ('firecracker', 'jailer')}
    if not all(result['tools'].values()):
        failures.append('matching Firecracker and jailer not on PATH')
    try:
        with open('/dev/kvm', 'r+b', buffering=0) as dev:
            result['kvm_api'] = fcntl.ioctl(dev, KVM_GET_API_VERSION, 0)
            if result['kvm_api'] != 12:
                failures.append('unexpected KVM API version')
            else:
                # Empty VM only: no VCPUs, memory slots, image, network or guest execution.
                os.close(fcntl.ioctl(dev, KVM_CREATE_VM, 0))
                result['empty_vm_created_and_closed'] = True
    except OSError as error:
        failures.append(f'KVM unavailable: {error}')
    return result, failures


if __name__ == '__main__':
    facts, issues = inspect()
    print(json.dumps({'host': facts, 'blockers': issues, 'guest_boot_tested': False}, indent=2))
    sys.exit(1 if issues else 0)
