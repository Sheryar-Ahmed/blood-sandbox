"""Build a static, signed release tree. Never uploads or deploys anything."""
import argparse
import base64
import gzip
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
import zipfile

from macos import deployment
from manage import CORE, LINUX, PACKS, digest, version as parse_version

BUILD = Path('.build')


def artifact(directory, path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'expected a regular file: {path}')
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as tmp:
        raw = hashlib.sha256()
        with path.open('rb') as source, gzip.GzipFile('', 'wb', 2, tmp, mtime=0) as target:
            for chunk in iter(lambda: source.read(1024 * 1024), b''):
                raw.update(chunk)
                target.write(chunk)
    blob = Path(tmp.name)
    sha = digest(blob)
    size = blob.stat().st_size
    blob.replace(directory / (sha + '.gz'))
    return dict(sha256=raw.hexdigest(), bytes=path.stat().st_size, blob=sha, compressed=size)


def inputs(root, linux):
    manifest = (root / 'guest.sha256').read_text().splitlines()
    expected = ['Image', 'initramfs.gz', 'profile', *(p + '.sqfs' for p in PACKS)]
    if [line[66:] for line in manifest] != expected:
        raise ValueError('prepare all packs before building a release')
    for line in manifest:
        if digest(root / line[66:]) != line[:64]:
            raise ValueError('guest digest mismatch: ' + line[66:])
    if linux:
        for name in LINUX:
            yield name, Path('pkg/firecracker/launch.py') if name == 'launch.py' else root / name
    else:
        subprocess.run(['codesign', '--verify', '--strict', root / 'blood-sandbox'], check=True)
    for name in (*CORE, *(p + '.sqfs' for p in PACKS)):
        if name != 'manage.py':
            yield name, root / name


def sign(payload, key):
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    signature = subprocess.check_output(['openssl', 'dgst', '-sha256', '-sign', key], input=raw)
    return json.dumps({'payload': base64.b64encode(raw).decode(),
                       'signature': base64.b64encode(signature).decode()}) + '\n'


def thin_inputs(temp, folder, linux):
    """Only ship our runtime and installation recipe, never built guest images."""
    if linux:
        yield 'launch.py', Path('pkg/firecracker/launch.py')
    else:
        subprocess.run(['codesign', '--verify', '--strict', folder / 'blood-sandbox'], check=True)
    for name in ('blood-sandbox', 'agent'):
        yield name, folder / name
    yield 'guest.pyz', temp / 'guest.pyz'
    yield 'NOTICES.txt', temp / 'NOTICES.txt'


def recipe(temp):
    modules = {'__main__.py': 'packaging/guest_install.py', 'assemble.py': 'images/assemble.py',
               'languages.py': 'images/languages.py', 'disks.py': 'images/disks.py'}
    data = ('images/init', 'images/assets.sha256', 'images/x86.sha256', 'images/debian-arm64.lock',
            'images/debian-amd64.lock', 'examples/browser/offline.html')
    with zipfile.ZipFile(temp / 'guest.pyz', 'w') as app:
        for name, path in [*modules.items(), *((n, n) for n in data)]:
            app.writestr(zipfile.ZipInfo(name), Path(path).read_bytes())
    zig = BUILD / 'zig-aarch64-macos-0.15.2'
    notices = [('Blood Sandbox', Path('LICENSE')), ('Blood 0.0.23', Path('packaging/Blood-LICENSE')),
               ('Zig 0.15.2', zig / 'LICENSE'), ('musl', zig / 'lib/libc/musl/COPYRIGHT')]
    (temp / 'NOTICES.txt').write_text('\n'.join(title + '\n' + path.read_text() for title, path in notices))


def build(destination, version, key, bucket=None, cdn_host=None):
    parse_version(version)
    if destination.exists() or destination.is_symlink():
        raise ValueError('choose a new release directory')
    deployment.check(BUILD / 'blood-sandbox')
    public = subprocess.check_output(['openssl', 'pkey', '-in', key, '-pubout']).decode()
    source = Path(__file__).with_name('manage.py').read_text()
    manager = source.replace("KEY = b''", 'KEY = ' + repr(public.encode()), 1)
    if source == manager:
        raise ValueError('missing installer trust anchor')
    ui = Path(__file__).with_name('terminal.py').read_text()
    manager = manager.replace('from terminal import welcome', ui, 1)
    path_setup = Path(__file__).with_name('command_path.py').read_text()
    manager = manager.replace('from command_path import check_command, remove_path, setup_path', path_setup, 1)
    if cdn_host:
        if bucket or not re.fullmatch(r'd[a-z0-9]+\.cloudfront\.net', cdn_host):
            raise ValueError('expected one public CloudFront host')
        manager = manager.replace('https://blood-sandbox.olostep.com', 'https://' + cdn_host, 1)
    if bucket:
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,61}[a-z0-9]', bucket):
            raise ValueError('invalid preview bucket name')
        manager = manager.replace("PREVIEW = ''", f"PREVIEW = 's3://{bucket}/{version}'", 1)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        root = Path(temp) / 'site'
        objects = root / 'objects'
        objects.mkdir(parents=True)
        executable = Path(temp) / 'manage.py'
        executable.write_text(manager)
        management = artifact(objects, executable)
        # Group the entire script: a truncated pipe cannot execute a partial installer.
        bootstrap = ("#!/bin/sh\nset -eu\n{\nexec /usr/bin/python3 -IS - bootstrap \"$@\" <<'BS_INSTALL'\n"
                     + manager + "\nBS_INSTALL\n}\n")
        (root / 'cli').write_text(bootstrap)
        platforms = {}
        if cdn_host:
            recipe(Path(temp))
        for name, folder in [('darwin-arm64', BUILD), ('linux-amd64', BUILD / 'linux')]:
            linux = name == 'linux-amd64'
            assets = thin_inputs(Path(temp), folder, linux) if cdn_host else inputs(folder, linux)
            files = {n: artifact(objects, p) for n, p in assets}
            files['manage.py'] = management
            platforms[name] = files
            print(name, 'default download bytes:', sum(item['compressed'] for n, item in files.items()
                  if not n.endswith('.sqfs') or n in ('base.sqfs', 'blood.sqfs')))
        envelope = sign(dict(schema=2 if cdn_host else 1, version=version, platforms=platforms), key)
        releases = root / 'releases'
        releases.mkdir()
        (releases / (version + '.json')).write_text(envelope)
        (releases / 'latest.json').write_text(envelope)
        root.rename(destination)
    print('Local release tree:', destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cdn-host', help='build a thin installer for this CloudFront domain (no upload)')
    signing = parser.add_mutually_exclusive_group(required=True)
    signing.add_argument('--key', type=Path, help='external signing key, outside this repository')
    signing.add_argument('--preview', action='store_true', help='new throwaway key; not for distribution')
    args = parser.parse_args()
    os.umask(0o077)
    if args.preview:
        if args.cdn_host:
            parser.error('--cdn-host requires a persistent --key')
        with tempfile.TemporaryDirectory() as temp:
            key = Path(temp) / 'preview.key'
            subprocess.run(['openssl', 'ecparam', '-name', 'prime256v1', '-genkey',
                            '-noout', '-out', key], check=True)
            build(args.output, args.version, key)
    else:
        if Path.cwd() in args.key.resolve().parents:
            parser.error('keep the signing key outside the checkout')
        build(args.output, args.version, args.key, cdn_host=args.cdn_host)


if __name__ == '__main__':
    main()
