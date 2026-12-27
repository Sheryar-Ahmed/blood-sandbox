"""Write immutable layers directly from verified inputs, without host extraction."""
import io
from pathlib import Path
import stat
import subprocess
import tarfile
import tempfile

import languages

MKFS = Path('.build/squashfs-tools-4.7.5/squashfs-tools/mksquashfs')


class Layer:
    def __init__(self, archive):
        self.archive = archive
        self.names = set()

    def add(self, path, data=b'', mode=0o100755):
        if path in self.names:
            raise ValueError('duplicate path: ' + path)
        self.names.add(path)
        item = tarfile.TarInfo(path)
        item.mode = stat.S_IMODE(mode)
        if stat.S_ISDIR(mode):
            item.type = tarfile.DIRTYPE
        elif stat.S_ISLNK(mode):
            item.type = tarfile.SYMTYPE
            item.linkname = data.decode()
        elif stat.S_ISREG(mode):
            item.size = len(data)
        else:
            raise ValueError(path)
        self.archive.addfile(item, io.BytesIO(data))


def build(output, arch, pack, mkfs=MKFS):
    target = output / (pack + '.sqfs')
    with tempfile.TemporaryDirectory(dir=output) as temp:
        image = Path(temp) / target.name
        # The distribution archive compresses once. Keep data blocks directly
        # readable so each cold compiler invocation does not inflate LLVM again.
        # Batch compiler reads on Firecracker; see the block-size control in docs/daytona.md.
        block = '512K' if arch == 'amd64' and pack == 'blood' else '128K'
        command = [mkfs, '-', image, '-tar', '-noappend', '-quiet', '-no-progress',
                   '-mkfs-time', '0', '-all-time', '0', '-b', block, '-noD', '-noF']
        with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
            with process.stdin, tarfile.open(fileobj=process.stdin, mode='w|') as archive:
                layer = Layer(archive)
                layer.add('bin', mode=0o40755)
                languages.install(layer, arch, [pack])
            if process.wait():
                raise RuntimeError(f'cannot build {pack}')
        image.replace(target)
    return target
