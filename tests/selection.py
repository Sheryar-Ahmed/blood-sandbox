"""Check real attachments and executables, not just command-line parsing."""
import subprocess
from uuid import uuid4

from boots import CLI, check_cleanup, processes


def call(*args, status=0):
    p = subprocess.run([CLI, *args], capture_output=True, text=True, timeout=40)
    if p.returncode != status:
        raise RuntimeError((args, p))
    return p.stdout


PROBE = """for cmd in blood python3 node bash blood-browser; do
    if command -v "$cmd" >/dev/null; then echo "$cmd"; fi
done
cat /proc/mounts"""


def check(args, expected):
    output = call(*args, '--', 'sh', '-ec', PROBE).splitlines()
    disks = [line.split() for line in output if line.startswith('/dev/vd')]
    tools = {line for line in output if ' ' not in line}
    if tools != set(expected) or len(disks) != (len(expected) + 1 if expected else 0):
        raise RuntimeError((args, output))
    for disk in disks:
        if disk[2] != 'squashfs' or not {'ro', 'nosuid', 'nodev'} <= set(disk[3].split(',')):
            raise RuntimeError(disk)


if __name__ == '__main__':
    before = processes()
    check(['run'], ['blood'])
    check(['run', '--languages', 'none'], [])
    check(['run', '--languages', 'none', '--browser'], ['blood-browser'])
    check(['run', '--languages', 'js,typescript'], ['node'])
    check(['run', '--browser', '--languages', 'blood,python,bash,js'],
          ['blood', 'python3', 'node', 'bash', 'blood-browser'])
    for value in ('', 'blood,', '../base', 'invalid', 'none,blood'):
        call('run', '--languages', value, '--', 'id', status=64)
    call('run', '--languages', 'none', '--lang', 'python', '-', status=64)
    call('run', '--', 'blood-browser', status=127)
    call('run', '--browser', '--browser', '--', 'id', status=64)
    out = call('run', '--count', '2', '--languages', 'python', '--', 'python3', '-c', 'print(42)')
    if out.splitlines() != ['[vm 1] 42', '[vm 2] 42']:
        raise RuntimeError(out)
    name = 'tools-' + uuid4().hex[:16]
    call('create', '--name', name, '--languages', 'python', '--browser', '--ttl', '1m')
    try:
        check(['exec', name], ['python3', 'blood-browser'])
        call('exec', name, '--', 'blood', status=127)
        call('exec', name, 'examples/blood/hello.blood', status=64)
        call('exec', name, '--', 'sh', '-ec', 'test ! -e /work/main.blood')
        if call('exec', name, '--', 'python3', '-c', 'print(42)') != '42\n':
            raise RuntimeError('selected runtime unavailable')
    finally:
        call('destroy', name)
    check_cleanup(before)
    print('defaults, read-only disks, selection, exclusions, invalid input, parallel and lease passed')
