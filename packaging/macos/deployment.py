"""Check the linked host, including when packaging a previously built binary."""
import re
import subprocess
import sys


def check(binary, *, legacy=False):
    def output(*args):
        return subprocess.check_output([*args, binary], text=True)

    build = output('xcrun', 'vtool', '-show-build')
    if not re.search(r'^\s*minos 12\.0$', build, re.M):
        raise ValueError('expected a macOS 12.0 deployment target')
    imports = output('nm', '-um')
    waits = [line for line in imports.splitlines() if '_os_sync_' in line]
    count = 0 if legacy else 4
    if len(waits) != count or any('weak external' not in line for line in waits):
        raise ValueError(f'expected {count} weak macOS 14.4 imports: {waits}')
    if '_objc_claimAutoreleasedReturnValue' in imports:
        raise ValueError('bridge was built with a newer Objective-C runtime requirement')
    print(f'macOS 12.0 deployment target; {count} optional macOS 14.4 wait APIs')


if __name__ == '__main__':
    check(sys.argv[1])
