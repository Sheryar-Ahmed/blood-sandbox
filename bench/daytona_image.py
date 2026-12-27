"""Stream our verified amd64 initramfs as a local Docker import for benchmarking."""
import gzip
import io
from pathlib import Path
import stat
import subprocess
import sys
import tarfile


def add(archive, name, mode, data, uid=0):
    item = tarfile.TarInfo(name)
    item.mode = stat.S_IMODE(mode)
    item.uid = item.gid = uid
    if stat.S_ISDIR(mode):
        item.type = tarfile.DIRTYPE
    elif stat.S_ISLNK(mode):
        item.type = tarfile.SYMTYPE
        item.linkname = data.decode()
    elif stat.S_ISREG(mode):
        item.size = len(data)
    else:
        raise ValueError(name)
    archive.addfile(item, io.BytesIO(data))


def convert(source, archive):
    # Input is restricted to the newc layout produced by images/assemble.py.
    while True:
        header = source.read(110)
        if len(header) != 110 or header[:6] != b'070701':
            raise ValueError('expected a newc archive')
        fields = [int(header[i:i+8], 16) for i in range(6, 110, 8)]
        mode, size, length = fields[1], fields[6], fields[11]
        name = source.read(length).removesuffix(b'\0').decode()
        source.read(-(110 + length) % 4)
        data = source.read(size)
        source.read(-size % 4)
        if name == 'TRAILER!!!':
            break
        if not name or name.startswith('/') or '..' in name.split('/') or len(data) != size:
            raise ValueError('invalid member')
        if name in ('init', 'bin/agent', 'dev', 'proc', 'sys', 'modules'):
            continue
        if name == 'tmp':
            mode = stat.S_IFDIR | 0o1777
        add(archive, name, mode, data, 1000 if name == 'work' else 0)
    # Resolve the same non-root identity for the Daytona daemon.
    add(archive, 'etc/passwd', 0o100644,
        b'root:x:0:0:root:/root:/bin/sh\nsandbox:x:1000:1000::/work:/bin/sh\n')
    add(archive, 'etc/group', 0o100644, b'root:x:0:\nsandbox:x:1000:\n')
    add(archive, 'root', 0o40700, b'')


if __name__ == '__main__':
    root = Path('.build/linux')
    subprocess.run(['sha256sum', '-c', 'comparator.sha256'], cwd=root, stdout=sys.stderr, check=True)
    with gzip.open(root / 'comparator.gz') as src, tarfile.open(fileobj=sys.stdout.buffer, mode='w|') as out:
        convert(src, out)
