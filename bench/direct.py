"""Linux-only control: same launcher, jailer, guest and budgets without the Blood host.

This measures a Python vsock client, not a pure VMM start time. Start the clock
outside the client process just as for the CLI. Only the fixed id workload is sent.
"""
import os
import signal
import socket
import struct
import subprocess
import sys


def receive(conn, size):
    buf = bytearray()
    while len(buf) < size:
        part = conn.recv(size - len(buf))
        if not part:
            raise EOFError('guest disconnected')
        buf.extend(part)
    return bytes(buf)


def identity(conn):
    argv = b'id\0-u\0'
    conn.sendall(struct.pack('!BBH', 1, 1, len(argv)) + argv)
    remaining = 1048576
    while True:
        version, tag, size = struct.unpack('!BBH', receive(conn, 4))
        if version != 1 or not 1 <= size <= 16384:
            raise ValueError('bad frame')
        if tag == 4 and size == 1:
            return receive(conn, 1)[0]
        if tag not in (2, 3) or size > remaining:
            raise ValueError('unexpected output')
        remaining -= size
        (sys.stdout if tag == 2 else sys.stderr).buffer.write(receive(conn, size))


def main():
    name = 'bs-' + os.urandom(16).hex()
    with socket.socket(socket.AF_UNIX) as server:
        server.bind('\0' + name)
        server.settimeout(20)
        server.listen(1)
        cmd = ['sudo', '-n', '--', '/usr/bin/python3', '-IS', '/opt/blood-sandbox/launch.py', name, '31' if '--full' in sys.argv else '1']
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as launcher:
            try:
                control, _ = server.accept()
                with control:
                    control.settimeout(2)
                    if struct.unpack('3i', control.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1] != 0:
                        raise PermissionError('unexpected launcher')
                    _, fds, _, _ = socket.recv_fds(control, 1, 1)
                    fd, = fds
                with socket.socket(fileno=fd) as guest:
                    signal.alarm(15)
                    result = identity(guest)
                    signal.alarm(0)
            finally:
                launcher.stdin.close()
                if launcher.wait(timeout=5):
                    raise RuntimeError('launcher failed')
    return result


if __name__ == '__main__':
    sys.exit(main())
