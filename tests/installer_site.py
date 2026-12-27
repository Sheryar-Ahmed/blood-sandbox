"""Audit the exact thin site before publication. No network or signing key needed."""
import base64
import io
import json
from pathlib import Path
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path('packaging').resolve()))
import manage


def audit(root, version, host, public_key):
    cli = (root / 'cli').read_bytes()
    assert b'KEY = ' + repr(public_key).encode() in cli
    assert f"ORIGIN = 'https://{host}'".encode() in cli
    assert b's3://' not in cli and b'PRIVATE KEY' not in cli
    manage.KEY = public_key
    latest = (root / 'releases/latest.json').read_bytes()
    assert latest == (root / f'releases/{version}.json').read_bytes()
    payload = json.loads(base64.b64decode(json.loads(latest)['payload']))
    assert payload['schema'] == 2 and set(payload['platforms']) == {'darwin-arm64', 'linux-amd64'}
    expected = {'cli', f'releases/{version}.json', 'releases/latest.json'}
    for platform in payload['platforms']:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            actual, files = manage.verify(latest, platform, work)
            assert actual == version
            for name, item in files.items():
                obj = 'objects/' + item['blob'] + '.gz'
                expected.add(obj)
                path = work / name
                manage.materialize(str(root.resolve()), item, path, work)
                data = path.read_bytes()
                assert all(marker not in data for marker in (b'PRIVATE KEY', b'/Users/', b'olostep-api/', b's3://'))
                if name == 'guest.pyz':
                    with zipfile.ZipFile(io.BytesIO(data)) as app:
                        assert sorted(app.namelist()) == sorted([
                            '__main__.py', 'assemble.py', 'languages.py', 'disks.py', 'images/init',
                            'images/assets.sha256', 'images/x86.sha256', 'images/debian-amd64.lock',
                            'images/debian-arm64.lock', 'examples/browser/offline.html'])
                elif name == 'NOTICES.txt':
                    assert all(s in data for s in (b'Olostep', b'Anomaly', b'Zig contributors', b'Rich Felker'))
                elif name == 'manage.py':
                    assert data in cli
                elif name in ('blood-sandbox', 'agent'):
                    build = Path('.build/linux' if platform == 'linux-amd64' else '.build')
                    assert data == (build / name).read_bytes()
                elif name == 'launch.py':
                    assert data == Path('pkg/firecracker/launch.py').read_bytes()
                else:
                    raise AssertionError(name)
    assert not any(p.is_symlink() for p in root.rglob('*'))
    assert expected == {str(p.relative_to(root)) for p in root.rglob('*') if p.is_file()}
    print(f'{version}: verified both platform catalogs, notices and {len(expected)} installer files')


if __name__ == '__main__':
    if not __debug__:
        sys.exit('enable assertions')
    audit(Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4]).read_bytes())
