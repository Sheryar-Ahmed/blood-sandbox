"""Blood-only hardware checks, including a real terminal round trip."""
import fcntl
import os
from pathlib import Path
import pty
import re
import select
import struct
import subprocess
import termios
import time

from boots import CLI, check_cleanup, processes


def batch(script, *options, status=0):
    p = subprocess.run([CLI, 'playground', *options], input=script.encode(),
                       capture_output=True, timeout=60)
    assert p.returncode == status and b'Traceback' not in p.stderr, p
    assert b'\x1b' not in p.stdout + p.stderr, p
    return p.stdout, p.stderr


def tour():
    # Exercise one entire tour in one VM. Native tests and a warmed run cache
    # together must fit, even when the user flips back after every example.
    names = sorted(p.stem for p in Path('examples/tour').glob('*.blood'))
    catalog, err = batch('tour\n')
    assert not err and all(b'  ' + name.encode() + b' ' in catalog for name in names)
    script = ''.join(f'tour {name}\nflip\nflip\n' for name in names)
    out, err = batch(script + 'example json\ncheck\ntest\n')
    log = out + err
    assert b'No space left' not in log and b'refused=1' not in log, log
    assert b'{"target":"Mimas","crater":"Herschel"}\n{"target":"Mimas"}\n' in out, out
    assert out.count(b'Q4\n') == 2 and b'quarter(13)' in err, log
    assert b'Both open: check A; check B; open A; open B;\nNo unsafe path\n' in out
    assert b'pass cases=8' in log and b'shrink:' in log and b'reduced:' in log, log
    assert b'three items ship free' in log and b'cached=1' in log, log
    assert re.search(rb'2 bytes saved at 0\n2 bytes saved at [1-9]\d*\n2 bytes saved at 0', out)
    assert b'Jupiter\nGanymede\nJupiter\n' in out
    # Task ordering depends on the scheduler. Both variants must complete.
    assert len(re.findall(rb'First reply: (?:east|west)\n', out)) == 3
    assert b'Found slash: true\nFound slash: false\nFound slash: true' in out
    assert re.search(rb'15000 bytes -> \d+ gzip bytes\n15 bytes -> \d+ gzip bytes', out)
    assert b'kick   x . x . x . . .' in out
    batch('tour missing\n', status=64)
    out, err = batch('tour json\npaste\nnamespace app\n// Keep this edit\n.\nflip\nshow\nundo\nflip\n')
    assert b'Keep this edit' in out and b'unedited demo' in err and out.endswith(b'{"target":"Mimas"}\n')


def terminal():
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 90, 0, 0))
    original = termios.tcgetattr(slave)

    def until(marker):
        buf = b''
        deadline = time.monotonic() + 20
        while marker not in buf:
            remaining = deadline - time.monotonic()
            assert remaining > 0 and select.select([master], [], [], remaining)[0], (marker, buf[-500:])
            buf += os.read(master, 8192)
        return buf

    def sessions():
        return set(subprocess.check_output([CLI, 'ls']).splitlines())

    before = sessions()
    with subprocess.Popen([CLI, 'playground', '--ttl', '30s'], stdin=slave, stdout=slave, stderr=slave,
                          start_new_session=True) as proc:
        try:
            assert b'Hello, Blood!' in until(b'blood> ')
            active = sessions()
            assert len(active - before) == 1
            os.write(master, b'edit\n')
            until(b'Cancel')
            # Change the greeting in line three, then save and run with Ctrl-R.
            os.write(master, b'\x1bOB\x1bOB\x05' + b'\x1bOD' * 3 + b'!\x12')
            assert b'Hello, Blood!!\r\n' in until(b'blood> ')
            os.write(master, b'edit\n')
            until(b'Cancel')
            os.write(master, b'bad edit\x07')
            until(b'blood> ')
            os.write(master, b'run\n')
            assert b'Hello, Blood!!\r\n' in until(b'blood> ')
            os.write(master, b'undo\n')
            until(b'blood> ')
            os.write(master, b'6 * 7\n')
            assert b'42\r\n' in until(b'blood> ')
            os.write(master, b'tour json\n')
            demo = until(b'blood> ')
            assert b'@derive(std.Json)' in demo and b'"crater":"Herschel"' in demo
            os.write(master, b'flip\n')
            assert b'{"target":"Mimas"}\r\n' in until(b'blood> ')
            assert sessions() == active
            os.write(master, b'\x04')
            # macOS libedit drains echoed ^D before restoring terminal modes.
            deadline = time.monotonic() + 5
            while proc.poll() is None and time.monotonic() < deadline:
                if select.select([master], [], [], 0.1)[0]:
                    os.read(master, 8192)
            assert proc.returncode == 0
            restored = termios.tcgetattr(slave)
            # PENDIN is a transient kernel flag on macOS after switching modes.
            for state in (original, restored):
                state[3] &= ~getattr(termios, 'PENDIN', 0)
            assert restored == original
        finally:
            if proc.poll() is None:
                proc.kill()
            os.close(master)
            os.close(slave)
    assert sessions() == before


def main():
    previous = processes()
    assert b'playground' in subprocess.check_output([CLI, 'help'])
    assert b'Ctrl-R' in subprocess.check_output([CLI, 'playground', '--help'])
    batch('', '--languages', 'none', status=64)
    batch('', '--ttl', '61m', status=64)
    batch('edit\n', status=64)
    batch('paste\nincomplete\n', status=64)
    out, err = batch('run\ncheck\ntest\n6 * 7\nrun\nexample functions\nrun\ntest\n'
                     'example loops\nrun\ntest\nguide list\nexit\n')
    assert out.count(b'Hello, Blood!\n') == 2 and out.count(b'42\n') == 2 and b'15\n' in out, out
    assert b'ownership' in out and (out + err).count(b'passed=1') == 3, (out, err)
    source = Path('examples/blood/hello.blood').read_text()
    out, err = batch('paste\nnamespace app\npub fn main( {\n.\nrun\npaste\n' + source + '\n.\nrun\n')
    assert b'main.blood' in err and b'hello from Blood\n' in out, (out, err)
    tour()
    terminal()
    for ttl in ('1s', '1m'):
        with subprocess.Popen([CLI, 'playground', '--ttl', ttl], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                proc.stdin.write(b'guide list\n')
                proc.stdin.flush()
                assert select.select([proc.stdout], [], [], 15)[0] and proc.stdout.readline()
                if ttl == '1m':
                    proc.terminate()
                assert proc.wait(timeout=10) == (124 if ttl == '1s' else 143), proc.stderr.read()
            finally:
                if proc.poll() is None:
                    proc.kill()
    check_cleanup(previous)
    print('Playground: examples, guides, retry, editor, VM reuse, expiry and cleanup passed')


if __name__ == '__main__':
    main()
