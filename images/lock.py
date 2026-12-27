"""Explicit maintenance action: select the guest userland from a reviewed index."""
import hashlib
import lzma
import argparse
from pathlib import Path

INDEX = '5b9a010e6730e4019e90fcb81c92ad59f061955890d691b7d111637d3f8d3dab'
PACKAGES = set("""
bash libc6 libc6-dev linux-libc-dev libgcc-s1 libgcc-14-dev libstdc++6
clang-19 libclang-cpp19 libclang-common-19-dev libllvm19 lld-19
libedit2 libffi8 libxml2 libz3-4 libzstd1 zlib1g libtinfo6 libbsd0 libmd0
liblzma5 libicu76 libatomic1 libgomp1 libexpat1 libssl3t64
python3.13-minimal libpython3.13-minimal libpython3.13-stdlib
libbz2-1.0 libsqlite3-0 libreadline8t64 libuuid1 libmpdec4
""".split())


def select(arch):
    name, digest = {
        'arm64': ('trixie.xz', INDEX),
        'amd64': ('trixie-amd64.xz', 'be3d7d96a040eda0505c1808cccc67f183bbc05dff0842c50f88e6c396557412'),
    }[arch]
    blob = (Path('.build') / name).read_bytes()
    if hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError('index changed; review the new Debian InRelease and package set first')
    selected = {}
    for entry in lzma.decompress(blob).decode().split('\n\n'):
        name = entry.split('\n', 1)[0].removeprefix('Package: ')
        if name in PACKAGES:
            fields = dict(line.split(': ', 1) for line in entry.splitlines()
                          if line.startswith(('Filename: ', 'SHA256: ')))
            selected[name] = fields['SHA256'] + '  ' + fields['Filename']
    if PACKAGES - selected.keys():
        raise ValueError(PACKAGES - selected.keys())
    return ''.join(selected[name] + '\n' for name in sorted(selected))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--arch', choices=['arm64', 'amd64'], default='arm64')
    arch = parser.parse_args().arch
    Path(f'images/debian-{arch}.lock').write_text(select(arch))
