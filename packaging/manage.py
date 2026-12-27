"""Host-only installer. Embedded in /cli; ordinary sandbox calls stay native."""
import argparse
import base64
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile

from command_path import check_command, remove_path, setup_path
from terminal import welcome

KEY = b''
PREVIEW = ''
ORIGIN = 'https://blood-sandbox.olostep.com'
PACKS = ('base', 'blood', 'python', 'node', 'bash', 'browser')
CORE = ('blood-sandbox', 'Image', 'initramfs.gz', 'manage.py')
LINUX = ('firecracker', 'jailer', 'launch.py')
THIN = ('blood-sandbox', 'manage.py', 'agent', 'guest.pyz', 'NOTICES.txt')
MANIFEST = 'release.json'
LIMIT = 128 * 1024
MANAGEMENT = {
    'install': 'Add runtime packs at the installed version',
    'upgrade': 'Update the CLI and keep your selected packs',
    'uninstall': 'Remove the managed installation (requires --yes)',
    'version': 'Show version, platform and installed packs (--version)',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def version(value):
    require(re.fullmatch(r'v(?:0|[1-9][0-9]{0,7})(?:\.(?:0|[1-9][0-9]{0,7})){2}', value), 'invalid version')
    return tuple(map(int, value[1:].split('.')))


def verify(envelope, target, work):
    require(KEY and len(envelope) <= LIMIT, 'missing trust anchor or oversized manifest')
    doc = json.loads(envelope)
    raw = base64.b64decode(doc['payload'], validate=True)
    signature = base64.b64decode(doc['signature'], validate=True)
    public, sig = work / 'public.pem', work / 'signature'
    public.write_bytes(KEY)
    sig.write_bytes(signature)
    result = subprocess.run(['/usr/bin/openssl', 'dgst', '-sha256', '-verify', public,
                             '-signature', sig], input=raw, stdout=subprocess.DEVNULL)
    require(result.returncode == 0, 'invalid manifest signature')
    release = json.loads(raw)
    require(release['schema'] in (1, 2), 'unsupported release format')
    version(release['version'])
    files = release['platforms'][target]
    if release['schema'] == 2:
        expected = set(THIN)
        if target == 'linux-amd64':
            expected.add('launch.py')
    else:
        expected = {*CORE, *(p + '.sqfs' for p in PACKS)}
        if target == 'linux-amd64':
            expected.update(LINUX)
    require(set(files) == expected, 'unexpected platform files')
    for item in files.values():
        for field in ('sha256', 'blob'):
            require(re.fullmatch('[0-9a-f]{64}', item[field]), 'invalid digest')
        for field in ('bytes', 'compressed'):
            require(type(item[field]) is int and 0 < item[field] <= 2**30, 'invalid asset size')
    return release['version'], files


def fetch(source, name, destination, limit):
    if PREVIEW and source == PREVIEW:
        bucket, prefix = PREVIEW[5:].split('/', 1)
        aws = shutil.which('aws')
        require(aws, 'this private preview requires the AWS CLI and an active AWS login')
        subprocess.run([aws, 's3api', 'get-object', '--region', 'us-east-1', '--bucket', bucket,
                        '--key', prefix + '/' + name, '--range', f'bytes=0-{limit}', destination],
                       check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       env=dict(os.environ, AWS_PAGER=''))
    elif source == ORIGIN:
        # No curl configuration, redirects, cleartext fallback or arbitrary mirrors.
        subprocess.run(['/usr/bin/curl', '-q', '--proto', '=https', '-fsS', '--max-time', '600',
                        '--max-filesize', str(limit), '-o', destination, ORIGIN + '/' + name],
                       check=True, stdin=subprocess.DEVNULL)
    else:
        path = Path(source) / name
        require(path.is_absolute() and path.is_file() and path.stat().st_size <= limit,
                'missing or oversized local object: ' + name)
        shutil.copyfile(path, destination)
    require(destination.stat().st_size <= limit, 'download exceeds size limit')


def materialize(source, item, path, work):
    blob = work / 'download.gz'
    fetch(source, 'objects/' + item['blob'] + '.gz', blob, item['compressed'])
    require(blob.stat().st_size == item['compressed'] and digest(blob) == item['blob'],
            'corrupt download: ' + path.name)
    with gzip.open(blob, 'rb') as data, path.open('xb') as file:
        remaining = item['bytes']
        while remaining:
            part = data.read(min(remaining, 1024 * 1024))
            require(part, 'truncated asset')
            remaining -= len(part)
            file.write(part)
        require(not data.read(1), 'expanded asset too large')
    require(digest(path) == item['sha256'], 'asset digest mismatch: ' + path.name)
    blob.unlink()
    path.chmod(0o555 if path.name in ('blood-sandbox', 'firecracker', 'jailer') else 0o444)


def platform_id():
    require(sys.version_info >= (3, 9), 'requires Python 3.9+')
    if sys.platform == 'darwin' and platform.machine() == 'arm64':
        require(os.geteuid() != 0, 'on macOS run as your normal user')
        require(int(platform.mac_ver()[0].split('.')[0]) >= 12, 'requires macOS 12+')
        return 'darwin-arm64'
    if sys.platform == 'linux' and platform.machine() == 'x86_64':
        require(os.geteuid() == 0, 'dedicated Linux host only: administrator installation required')
        return 'linux-amd64'
    raise ValueError('requires native Apple Silicon or Linux x86-64-v3')


def layout(target):
    if target == 'linux-amd64':
        return Path('/opt/blood-sandbox-releases'), Path('/opt/blood-sandbox'), Path('/usr/local/bin/blood-sandbox')
    home = Path.home()
    store = home / '.local/share/blood-sandbox'
    return store, store / 'current', home / '.local/bin/blood-sandbox'


def managed(active, store):
    if not os.path.lexists(active):
        return None
    require(active.is_symlink(), f'refusing unmanaged path: {active}')
    current = active.resolve(strict=True)
    require(current.parent == store.resolve() and re.fullmatch('generation-[a-z0-9_]+', current.name)
            and (current / MANIFEST).is_file(), 'unrecognized installation')
    return current


def installation_help():
    return '\nInstallation\n' + '\n'.join(f'  {name:<14} {text}' for name, text in MANAGEMENT.items())


def wrapper(active, release, target, installed):
    commands = '|'.join(MANAGEMENT)
    return f'''#!/bin/sh
root={shlex.quote(str(active))}
case "$1" in
    '')
        exec /usr/bin/python3 -IS "$root/manage.py" intro {release} ;;
    help|--help|-h)
        if [ "$#" -eq 1 ]; then
            "$root/blood-sandbox" help || exit $?
            printf '%s\\n' {shlex.quote(installation_help())}
            exit 0
        fi
        if [ "$#" -eq 2 ]; then
            case "$2" in
                {commands}) set -- "$2" --help ;;
            esac
        fi ;;
esac
case "$1" in
    version|--version)
        if [ "$#" -eq 2 ] && {{ [ "$2" = --help ] || [ "$2" = -h ]; }}; then
            printf '%s\\n' 'Usage: blood-sandbox version' {shlex.quote(MANAGEMENT['version'])}
            exit 0
        fi
        [ "$#" -eq 1 ] || exit 64
        printf '%s\\n' {shlex.quote(release + ' ' + target + ' ' + ','.join(sorted(installed)))} ;;
    install|upgrade|uninstall)
        exec /usr/bin/python3 -IS "$root/manage.py" "$@" ;;
    *) exec "$root/blood-sandbox" "$@" ;;
esac
'''


def prepare_guest(work, target, selected, cache):
    stage = work / 'stage'
    arch = target.split('-')[1]
    names = ['Image', 'initramfs.gz', *(p + '.sqfs' for p in selected)]
    if arch == 'amd64':
        names.extend(('firecracker', 'jailer'))
    hashes = {}
    if cache:
        hashes = json.loads((cache / 'local.json').read_text())
        cached_packs = (cache / 'profile').read_text().splitlines()
        expected = {n for n in names if not n.endswith('.sqfs') or n[:-5] in cached_packs}
        require(set(hashes) == expected, 'invalid local guest manifest')
    for name in names:
        if name in hashes:
            path = cache / name
            require(path.is_file() and not path.is_symlink() and digest(path) == hashes[name],
                    'corrupt local guest file: ' + name)
            os.link(path, stage / name)
    if not set(names) <= hashes.keys():
        subprocess.run(['/usr/bin/python3', '-IS', stage / 'guest.pyz', arch, *selected],
                       cwd=work, check=True, stdin=subprocess.DEVNULL,
                       env={'PATH': '/usr/bin:/bin', 'HOME': str(work), 'TMPDIR': str(work)})
    for name in names:
        if name not in hashes:
            path = stage / name
            path.chmod(0o555 if name in ('firecracker', 'jailer') else 0o444)
            hashes[name] = digest(path)
    (stage / 'local.json').write_text(json.dumps(hashes, sort_keys=True))


def update(args, target, store, active, command, work):
    current = managed(active, store)
    installed = {'base', 'blood'}
    source = PREVIEW or ORIGIN
    previous = {}
    link = active / 'cli'
    if os.path.lexists(command):
        require(current and command.is_symlink() and os.readlink(command) == str(link),
                f'refusing to overwrite {command}')
    mac_setup = target == 'darwin-arm64' and args.action == 'bootstrap' and not args.no_modify_path
    if mac_setup:
        check_command(command)
    if current:
        old = (current / MANIFEST).read_bytes()
        old_version, previous = verify(old, target, work)
        installed = set((current / 'profile').read_text().splitlines())
        require({'base', 'blood'} <= installed <= set(PACKS), 'invalid installed profile')
        source = (current / 'source').read_text()
        if args.action == 'uninstall':
            require(args.yes, 'confirm with uninstall --yes')
            lock = idle(current, target)
            if target == 'darwin-arm64':
                remove_path(command, store)
            if command.is_symlink():
                command.unlink()
            active.unlink()
            shutil.rmtree(current)
            lock.close()
            print('Removed Blood Sandbox')
            return
    else:
        require(args.action == 'bootstrap', 'run the installer first')
    if args.action == 'bootstrap' and args.source:
        require(args.source.is_absolute(), 'use an absolute path to the mirror')
        source = str(args.source.resolve(strict=True))
    if args.action == 'install':
        require(args.packs, 'specify at least one pack')
        installed.update(args.packs)
        envelope = old
    else:
        name = 'latest'
        if args.action == 'bootstrap' and args.version:
            version(args.version)
            name = args.version
        fetch(source, f'releases/{name}.json', work / MANIFEST, LIMIT)
        envelope = (work / MANIFEST).read_bytes()
    release, files = verify(envelope, target, work)
    if args.action == 'bootstrap' and args.version:
        require(release == args.version, 'incorrect pinned version')
    if current:
        require(version(release) >= version(old_version), 'refusing downgrade')
        require(release != old_version or files == previous, 'release contents changed in place')
    welcome(sys.stderr, release)
    if 'guest.pyz' in files:
        extra = ' This build is not notarized.' if target == 'darwin-arm64' else ''
        print('  Developer preview for trusted code only.' + extra, file=sys.stderr)
        print('  Verifying runtime for ' + target + '…', file=sys.stderr)
    else:
        print(f'Installing {release} for {target}: offline VMs, no shared folders.', file=sys.stderr)
    stage = work / 'stage'
    stage.mkdir()
    for name, item in files.items():
        if name.endswith('.sqfs') and name[:-5] not in installed:
            continue
        dest = stage / name
        if current and previous.get(name) == item and (current / name).exists():
            cached = current / name
            require(not cached.is_symlink() and cached.is_file() and digest(cached) == item['sha256'],
                    'corrupt cached file: ' + name)
            os.link(cached, dest)
        else:
            if sys.stderr.isatty() and 'guest.pyz' not in files:
                print(f'  + {name:<20} {item["compressed"] / 1e6:6.1f} MB', file=sys.stderr, flush=True)
            materialize(source, item, dest, work)
    selected = [p for p in PACKS if p in installed]
    if 'guest.pyz' in files:
        reuse = all(previous.get(n) == files[n] for n in ('guest.pyz', 'agent'))
        prepare_guest(work, target, selected, current if reuse else None)
    (stage / 'profile').write_text(''.join(p + '\n' for p in selected))
    (stage / 'profile').chmod(0o444)
    (stage / MANIFEST).write_bytes(envelope)
    (stage / 'source').write_text(source)
    (stage / 'cli').write_text(wrapper(active, release, target, installed))
    (stage / 'cli').chmod(0o555)
    (stage / '.in-use').touch()
    (stage / '.in-use').chmod(0o444)
    if target == 'darwin-arm64':
        subprocess.run(['/usr/bin/codesign', '--verify', '--strict', stage / 'blood-sandbox'], check=True)
        subprocess.run([stage / 'blood-sandbox', 'doctor'], check=True, stdout=subprocess.DEVNULL)
    else:
        require(os.access('/dev/kvm', os.R_OK | os.W_OK) and Path('/sys/fs/cgroup/cgroup.controllers').exists(),
                'requires an administrator-prepared KVM/cgroup v2 host')
        flags = set(Path('/proc/cpuinfo').read_text().split())
        require({'avx', 'avx2', 'bmi1', 'bmi2', 'fma', 'f16c', 'movbe', 'abm'} <= flags,
                'requires x86-64-v3')
        (stage / 'jails/firecracker').mkdir(parents=True, mode=0o700)
        stage.chmod(0o755)
    # All downloads and preflight happen before changing the active pointer.
    lock = idle(current, target) if current else None
    generation = store / ('generation-' + work.name)
    stage.rename(generation)
    try:
        (work / 'next').symlink_to(generation)
        if not command.is_symlink():
            command.symlink_to(link)
        (work / 'next').replace(active)
    except BaseException:
        if current is None and command.is_symlink() and os.readlink(command) == str(link):
            command.unlink()
        shutil.rmtree(generation)
        raise
    if current is not None:
        shutil.rmtree(current)
        lock.close()
    print(f'Installed {release}: {command}')
    if args.action == 'bootstrap':
        name = command.name if str(command.parent) in os.get_exec_path() else None
        if mac_setup:
            name = setup_path(command, store)
        name = name or shlex.quote(str(command))
        print(f'Try Blood: {name} playground\nAll commands: {name} help')


def idle(current, target):
    lock = (current / '.in-use').open('rb')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise ValueError('stop running sandboxes before changing the installation') from None
    if target == 'linux-amd64':
        require(not any((current / 'jails/firecracker').iterdir()), 'active or stale jail')
    return lock


def main():
    if len(sys.argv) == 3 and sys.argv[1] in ('intro', 'welcome'):
        version(sys.argv[2])
        legacy = sys.argv[1] == 'welcome'
        welcome(sys.stdout, sys.argv[2], tips=not legacy)
        if legacy:
            # v0.1.2 generates its own launcher during upgrade. It routes all
            # help requests here without the topic until the launcher refreshes.
            sys.stdout.flush()
            subprocess.run([Path(__file__).with_name('blood-sandbox'), 'help'], check=True)
            print(installation_help())
            print('\nUse COMMAND --help for details. Run blood-sandbox upgrade once more'
                  '\nto enable help COMMAND with the new launcher.')
        return
    parser = argparse.ArgumentParser(prog='blood-sandbox')
    commands = parser.add_subparsers(dest='action', required=True)
    setup = commands.add_parser('bootstrap')
    setup.add_argument('--source', type=Path, help='trusted local release mirror')
    setup.add_argument('--version')
    setup.add_argument('--no-modify-path', action='store_true',
                       help='macOS: install only in ~/.local/bin, without extra links or shell configuration')
    install = commands.add_parser('install', description=MANAGEMENT['install'],
                                  epilog='Example: blood-sandbox install python node browser')
    install.add_argument('packs', nargs='+', choices=PACKS[1:], help='one or more runtime packs')
    commands.add_parser('upgrade', description=MANAGEMENT['upgrade'])
    commands.add_parser('uninstall', description=MANAGEMENT['uninstall']).add_argument(
        '--yes', action='store_true', help='confirm removal after stopping all sandboxes')
    args = parser.parse_args()
    os.umask(0o077)
    target = platform_id()
    store, active, command = layout(target)
    store.mkdir(parents=True, exist_ok=True)
    info = store.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o022,
            'unsafe installation directory')
    if target == 'linux-amd64':
        store.chmod(0o755)
    if not command.parent.exists():
        command.parent.mkdir(parents=True, mode=0o755)
        if target == 'linux-amd64':
            command.parent.chmod(0o755)
    with (store / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(dir=store) as work:
            update(args, target, store, active, command, Path(work))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, EOFError, subprocess.CalledProcessError) as error:
        sys.exit(f'blood-sandbox: {error}')
