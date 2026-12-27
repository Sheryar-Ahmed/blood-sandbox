"""Exercise the generated bootstrap and installed Mac CLI in a disposable home."""
from concurrent.futures import ThreadPoolExecutor
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

sys.path.insert(0, str(Path('packaging').resolve()))
import release


def key_at(path):
    subprocess.run(['openssl', 'ecparam', '-name', 'prime256v1', '-genkey',
                    '-noout', '-out', path], check=True)
    return path


def exercise(root):
    home, mirror = root / "developer's home", root / 'local mirror'
    home.mkdir()
    key = key_at(root / 'test.key')
    release.build(mirror, 'v0.1.0', key)
    latest = mirror / 'releases/latest.json'
    original = latest.read_bytes()
    payload = json.loads(base64.b64decode(json.loads(original)['payload']))
    files = payload['platforms']['darwin-arm64']
    bootstrap = (mirror / 'cli').read_bytes()
    cli = home / '.local/bin/blood-sandbox'
    active = home / '.local/share/blood-sandbox/current'
    user_bin = home / 'bin'
    user_bin.mkdir()
    alias = user_bin / 'blood-sandbox'
    env = {'PATH': f'{user_bin}:/usr/bin:/bin', 'HOME': str(home), 'SHELL': '/bin/zsh'}

    def run(*args, data=b'', ok=True):
        p = subprocess.run(args, input=data, env=env, capture_output=True, timeout=90)
        if (p.returncode == 0) != ok:
            raise RuntimeError((args, p.returncode, p.stdout, p.stderr))
        return p.stdout.decode() if ok else p.stderr.decode()

    def setup(*args, script=bootstrap, ok=True):
        return run('/bin/sh', '-s', '--', '--source', mirror, *args, data=script, ok=ok)

    def blob(pack):
        return mirror / 'objects' / (files[pack + '.sqfs']['blob'] + '.gz')

    setup(script=bootstrap[:-20], ok=False)
    latest.write_text(release.sign(payload, key_at(root / 'other.key')))
    assert 'invalid manifest signature' in setup(ok=False)
    latest.write_bytes(original)
    assert not os.path.lexists(cli) and not os.path.lexists(alias)
    # Make optional objects physically unavailable during bootstrap.
    for pack in ('python', 'browser', 'node', 'bash'):
        blob(pack).rename(root / pack)
    cli.parent.mkdir(parents=True, exist_ok=True)
    cli.write_text('unmanaged')
    assert 'refusing to overwrite' in setup(ok=False)
    assert cli.read_text() == 'unmanaged'
    cli.unlink()
    # The installing child cannot change the calling shell's PATH. The very
    # next command in that same shell must work without export or a restart.
    output = run('/bin/sh', '-c', 'sh -s -- --source "$1" --version v0.1.0 && blood-sandbox version',
                 'test', mirror, data=bootstrap)
    assert 'Try Blood: blood-sandbox playground' in output and output.endswith('v0.1.0 darwin-arm64 base,blood\n')
    assert alias.is_symlink() and not (home / '.zshrc').exists()
    setup('--version', 'v0.1.0')
    assert run(cli, 'version') == 'v0.1.0 darwin-arm64 base,blood\n'
    assert 'blood-sandbox help' in run(cli)
    overview = run(cli, 'help')
    assert overview == run(cli, '--help') == run(cli, '-h')
    legacy = run('/usr/bin/python3', '-IS', active / 'manage.py', 'welcome', 'v0.1.0')
    assert overview in legacy and 'upgrade once more' in legacy
    native = active / 'blood-sandbox'
    assert run(native) == run(native, 'help') == run(native, '-h')
    assert overview.startswith(run(native)) and 'Installation' not in run(native)
    assert '__lease' not in overview and 'bootstrap' not in overview
    for command in ('doctor', 'run', 'shell', 'playground', 'agent', 'browser', 'scrape', 'map', 'crawl', 'write', 'read', 'create', 'exec', 'inspect', 'ls', 'destroy', 'help',
                    'install', 'upgrade', 'uninstall', 'version'):
        assert '  ' + command + ' ' in overview, command
        detail = run(cli, 'help', command)
        assert detail == run(cli, command, '--help') == run(cli, command, '-h')
        assert 'blood-sandbox ' + command in detail and detail.endswith('\n'), command
    assert '--allow-all-hosts' in json.loads(run(cli, '--json', 'help'))['commands']['browser']
    assert run(cli, 'playground', data=b'run\n6 * 7\nexit\n') == 'Hello, Blood!\n42\n'
    assert run(cli, 'playground', data=b'tour json\nflip\n') == (
        '{"target":"Mimas","crater":"Herschel"}\n{"target":"Mimas"}\n')
    assert run(cli, 'shell', data=b'echo installed\n') == 'installed\n'
    assert '--count' in run(cli, 'help', 'run') and '--ttl' in run(cli, 'create', '-h')
    assert 'Unknown help topic' in run(cli, 'help', '__lease', ok=False)
    assert run(cli, 'run', '--', 'echo', '--help') == '--help\n'
    assert 'Blood Sandbox by Olostep' in run(cli) and '\x1b' not in run(cli)
    assert run(cli, '--version') == run(cli, 'version')
    assert 'missing runtime pack' in run(cli, 'run', '--browser', '--', 'id', ok=False)
    before = active.resolve(strict=True)
    blob('python').write_bytes(b'corrupt')
    assert 'corrupt download' in run(cli, 'install', 'python', ok=False)
    assert active.resolve() == before
    for pack in ('python', 'browser', 'node', 'bash'):
        (root / pack).replace(blob(pack))
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda pack: run(cli, 'install', pack), ['python', 'browser']))
    assert run(cli, 'version').endswith('base,blood,browser,python\n')
    assert not (active / 'node.sqfs').exists()
    name = 'installer-' + uuid4().hex[:10]
    run(cli, 'create', '--name', name, '--ttl', '1m')
    try:
        for action in [('upgrade',), ('uninstall', '--yes')]:
            assert 'stop running sandboxes' in run(cli, *action, ok=False)
        run(cli, 'write', name, 'note', data=b'hello')
        assert json.loads(run(cli, '--json', 'read', name, 'note'))['stdout'] == 'hello'
        assert run(cli, 'exec', name, '--', 'id', '-u') == '1000\n'
    finally:
        run(cli, 'destroy', name)
    payload['version'] = 'v0.1.1'
    latest.write_text(release.sign(payload, key))
    run(cli, 'upgrade')
    assert run(cli, 'version') == 'v0.1.1 darwin-arm64 base,blood,browser,python\n'
    assert run('blood-sandbox', 'version') == run(cli, 'version')
    latest.write_bytes(original)
    assert 'refusing downgrade' in run(cli, 'upgrade', ok=False)
    mirror.rename(root / 'unavailable')
    assert run(cli, 'run', 'examples/blood/hello.blood') == 'hello from Blood\n'
    assert run(cli, 'run', '--languages', 'python', '--', 'python3', '-c', 'print(42)') == '42\n'
    assert 'Blood Sandbox' in run(cli, 'run', '--browser', '--', 'sh', '-c',
                                  'blood-browser markdown --html "$(cat /offline.html)" -o -')
    assert 'Installed' in run(cli, 'browser', 'markdown', '-', data=b'<h1>Installed</h1>')
    run(cli, 'uninstall', ok=False)
    env['PATH'] = '/usr/bin:/bin'
    run(cli, 'uninstall', '--yes')
    assert not any(os.path.lexists(p) for p in (cli, active, alias))
    assert not list(active.parent.glob('generation-*'))
    (root / 'unavailable').rename(mirror)
    setup('--no-modify-path')
    assert not (home / '.zshrc').exists()
    assert 'Open a new terminal' in setup()
    assert run('/bin/zsh', '-fc', '. ~/.zshrc; blood-sandbox version').startswith('v0.1.0 ')
    run(cli, 'uninstall', '--yes')
    assert not (home / '.zshrc').exists()


if __name__ == '__main__':
    if sys.platform != 'darwin' or not __debug__:
        sys.exit('run on Apple Silicon with assertions enabled')
    with tempfile.TemporaryDirectory() as temp:
        exercise(Path(temp))
    print('private install, trust, pack selection, lease lock, upgrade, offline VMs and removal passed')
