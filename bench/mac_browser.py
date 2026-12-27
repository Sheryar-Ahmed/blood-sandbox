"""Compare the same released browser and offline fixture. No URL requests."""
from pathlib import Path
import json
import sys

from mac_common import BOOT, CLI, call, digest, require, run, session, timed

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
from browser import validate

NATIVE = Path('.build/mac-bench-upstream/blood-browser-macos-arm64')
FIXTURE = Path('examples/browser/offline.html')
VERSION = b'blood-browser 0.1.1\n'
OPTIONS = ('--languages', 'none', '--browser')
RENDER = ('sh', '-ec', 'exec "$1" screenshot --viewport 760x300 --html "$(cat "$2")" -o -', 'fixture')


def check_version():
    require(digest(NATIVE.read_bytes()) ==
            'b02733ea2353360679869e22c37fc060a695b22767d3a3339894ea3abcf9133f', 'wrong native build')
    require(timed(NATIVE, '--version')[0] == VERSION, 'wrong native version')


def direct():
    """Separate native control without the shell or cat in the timed region."""
    check_version()
    html = FIXTURE.read_bytes().rstrip(b'\n')
    samples, hashes = [], set()
    for _ in range(21):
        png, elapsed = timed(NATIVE, 'screenshot', '--viewport', '760x300', '--html', html, '-o', '-')
        validate(png)
        hashes.add(digest(png))
        samples.append(dict(direct_ns=elapsed))
    require(len(hashes) == 1, 'inconsistent direct PNG')
    return dict(sha256=hashes.pop(), prime=samples[0], screenshots=samples[1:])


def browser():
    check_version()
    stages, rows, outputs = {}, [], {}
    with session(stages, *OPTIONS) as name:
        def guest(*cmd):
            return call('exec', name, '--', *cmd)[0]

        require(guest('blood-browser', '--version') == VERSION, 'wrong guest version')
        require(guest('cat', '/offline.html') == FIXTURE.read_bytes(), 'wrong fixture')
        boot = guest('cat', BOOT)
        guest_render = (*RENDER, 'blood-browser', '/offline.html')
        commands = {
            'native': (*RENDER, NATIVE, FIXTURE),
            'fresh': (CLI, 'run', *OPTIONS, '--', *guest_render),
            'warm': (CLI, 'exec', name, '--', *guest_render),
        }
        order = list(commands)
        for _ in range(21):  # Exclude one priming round, then rotate first position.
            row = {}
            for mode in order:
                png, row[mode + '_ns'] = timed(*commands[mode])
                validate(png)
                key = 'native' if mode == 'native' else 'guest'
                result = dict(sha256=digest(png), size=len(png))
                require(outputs.setdefault(key, result) == result, 'inconsistent PNG')
            rows.append(row)
            order = order[1:] + order[:1]
        require(boot == guest('cat', BOOT), 'session changed')
    require(outputs['guest']['sha256'] == digest(Path('docs/assets/offline.png').read_bytes()),
            'guest differs from reference screenshot')
    return dict(version=VERSION.decode().strip(), outputs=outputs, stages=stages,
                prime=rows[0], screenshots=rows[1:])


if __name__ == '__main__':
    if sys.argv[1:2] == ['--direct']:
        with Path(sys.argv[2]).open('x') as out:
            json.dump(direct(), out, indent=2)
            out.write('\n')
    else:
        run(browser, sys.argv[1], [CLI.parent / 'base.sqfs', CLI.parent / 'browser.sqfs', FIXTURE, NATIVE])
