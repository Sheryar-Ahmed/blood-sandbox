"""Real VM acceptance. Both hosts, all packs, no Internet needed."""
import base64
import json
import os
from pathlib import Path
import pty
import select
import subprocess
import tempfile
from uuid import uuid4

from boots import CLI, check_cleanup, processes
from browser import validate


def agent(*args, source=b'', status=0):
    p = subprocess.run([CLI, '--json', *args], input=source, capture_output=True, timeout=45)
    assert not p.stderr and len(p.stdout.splitlines()) == 1, (p.stderr, p.stdout[:200])
    data = json.loads(p.stdout)
    assert data['exitCode'] == p.returncode == status, (args, p.returncode, p.stdout[:500])
    assert data['schema'] == 1 and data['ok'] == (status == 0) and data['guestNetwork'] == 'none'
    return data


def stream():
    before = set(agent('ls')['sessions'])
    with subprocess.Popen([CLI, 'agent', '--languages', 'python', '--browser'], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        def ask(op, status=0, **fields):
            proc.stdin.write(json.dumps(dict(op=op, **fields)).encode() + b'\n')
            proc.stdin.flush()
            assert select.select([proc.stdout], [], [], 35)[0]
            result = json.loads(proc.stdout.readline())
            assert result['exitCode'] == status, result
            return result['stdout']

        try:
            ask('write', name='answer', text='42')
            ask('exec', 64, argv='cat answer')
            ask('browser', 64, action='markdown', name='page.html', url='example.com')
            assert ask('read', name='answer') == '42'
            assert ask('exec', argv=['cat', 'answer']) == '42'
            ask('run', language='python', source='open("page.html","w").write("<h1>42</h1>")')
            assert ask('browser', action='markdown', name='page.html') == '# 42\n'
            proc.stdin.close()
            assert proc.wait(timeout=15) == 0 and proc.stdout.read() == b'' and not proc.stderr.read()
        finally:
            if proc.poll() is None:
                proc.terminate()
    assert set(agent('ls')['sessions']) == before


def shell():
    script = b'export VALUE=42\ncd /tmp\nprintf "%s %s\\n" "$PWD" "$VALUE"\nid -u\nblood --version\nexit 23\n'
    p = subprocess.run([CLI, 'shell'], input=script, capture_output=True, timeout=40)
    assert p.returncode == 23 and p.stdout.startswith(b'/tmp 42\n1000\nblood 0.0.23'), p
    # Wait for each result *before* providing the next line. No replayed commands.
    master, slave = pty.openpty()
    with subprocess.Popen([CLI, 'shell', '--languages', 'none'], stdin=slave,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        os.close(slave)
        try:
            for line, expected in [(b'cd /tmp; x=41; echo $x\n', b'41\n'),
                                   (b'echo "$PWD:$((x+1))"\n', b'/tmp:42\n')]:
                os.write(master, line)
                assert select.select([proc.stdout], [], [], 25)[0]
                assert proc.stdout.readline() == expected
            os.write(master, b'\x04')
            assert proc.wait(timeout=10) == 0
            assert b'Disposable Linux shell' in proc.stderr.read()
        finally:
            if proc.poll() is None:
                proc.kill()
            os.close(master)
    p = subprocess.run([CLI, 'shell', '--languages', 'none', '--ttl', '1s'],
                       input=b'sleep 5\n', capture_output=True, timeout=30)
    assert p.returncode == 124 and b'deadline' in p.stderr, p
    p = subprocess.run([CLI, 'shell', '--languages', 'none'],
                       input=b'# x\n' * 262145, capture_output=True, timeout=30)
    assert p.returncode == 125 and b'stdin exceeds 1 MiB' in p.stderr, p


def workspace():
    name = 'agent-' + uuid4().hex[:10]
    assert agent('create', '--name', name, '--browser', '--languages', 'blood,python')['session'] == name
    try:
        assert name in agent('ls')['sessions']
        assert agent('inspect', name)['stdout'] == 'ready network=none\n'
        for data in (b'', b'$(id); "$HOME"\n`id`\n', b'a' * 16128):
            agent('write', name, 'code.py', source=data)
            assert agent('read', name, 'code.py')['stdout'].encode() == data
        for bad in (b'a\0b', b'a' * 16129, b'a' * 25000):
            agent('write', name, 'code.py', source=bad, status=64)
        for bad in ('../file', '-x', '/tmp/file', '.', ''):
            agent('write', name, bad, status=64)
        agent('write', name, 'code.py', source=b'print(6 * 7)\n')
        assert agent('exec', name, '--', 'python3', 'code.py')['stdout'] == '42\n'
        result = agent('exec', name, '--', 'sh', '-c', 'echo timeout; echo compile >&2; exit 124', status=124)
        assert result['phase'] == 'execution' and not result['timedOut'] and result['stderr'] == 'compile\n'
        result = agent('exec', name, '--lang', 'blood', '-', source=b'namespace app\npub fn main( {', status=1)
        assert result['phase'] == 'compile' and result['stderr']
        result = agent('exec', name, '--lang', 'blood', '-', source=Path('examples/blood/hello.blood').read_bytes())
        assert result['stdout'] == 'hello from Blood\n' and result['phase'] == 'execution'
        agent('write', name, 'page.html', source=b'<h1>Workspace</h1>')
        assert agent('browser', 'markdown', '--session', name, '--file', 'page.html')['stdout'] == '# Workspace\n'
        agent('exec', name, '--', 'sh', '-c',
              'head -c 1048576 /dev/zero | busybox tr "\\000" " " > big; echo "<h1>Inside</h1>" >> big')
        workspace_page = ('browser', 'markdown', '--session', name, '--file', 'big')
        assert '1 MiB' in agent(*workspace_page, '--max-html-mib', '1', status=64)['stderr']
        assert agent(*workspace_page)['stdout'] == '# Inside\n'
        result = agent('exec', name, '--', 'yes', status=125)
        assert result['phase'] == 'truncated' and result['truncated']
    finally:
        agent('destroy', name)
    assert name not in agent('ls')['sessions']


def browser():
    html = Path('examples/browser/offline.html').read_bytes()
    assert agent('browser', 'markdown', 'http://example.com', status=125)['phase'] == 'fetch'
    blocked = agent('browser', 'markdown', 'example.com', '--allow-host', 'www.example.com', status=125)
    assert blocked['phase'] == 'fetch' and 'allowlist' in blocked['stderr']
    agent('browser', 'markdown', '-', '--allow-host', 'example.com', source=html, status=64)
    commands = agent('help')['commands']
    for verb in ('browser', 'scrape', 'map', 'crawl'):
        assert '--allow-all-hosts' in commands[verb] and '--no-js' in commands[verb]
    script = b'<h1>Before</h1><script>document.querySelector("h1").textContent="After"</script>'
    assert agent('browser', 'markdown', '-', '--no-js', source=script)['stdout'] == '# Before\n'
    for verb in ('scrape', 'map', 'crawl'):
        assert agent(verb, 'example.com', '--allow-host', 'other.org', status=125)['phase'] == 'fetch'
        agent(verb, '-', status=64)
    agent('map', 'example.com', '--limit', '1001', status=64)
    agent('crawl', 'example.com', '--limit', '0', status=64)
    agent('crawl', 'example.com', '--limit', '1001', status=64)
    for option, value in [('--max-depth', '11'), ('--concurrency', '0'), ('--concurrency', '9'),
                          ('--delay-ms', '-1'), ('--timeout', '0'), ('--max-download-mib', '2049'),
                          ('--resume', 'dir')]:
        agent('crawl', 'example.com', option, value, status=64)
    for verb in ('crawl', 'map'):
        assert agent(verb, 'example.com', '--limit', '1000', '--allow-host', 'other.org', status=125)['phase'] == 'fetch'
    agent('browser', 'markdown', '-', '--allow-all-hosts', source=html, status=64)
    agent('browser', 'markdown', '--session', 'test', '--file', 'index.html', '--allow-all-hosts', status=64)
    agent('browser', 'markdown', 'example.com', '--allow-host', '*', status=64)
    agent('browser', 'markdown', 'example.com', '--allow-host', 'example.com', '--allow-all-hosts', status=64)
    blocked = agent('browser', 'markdown', 'example.com', '--allow-host', '*.example.com', status=125)
    assert blocked['phase'] == 'fetch' and 'allowlist' in blocked['stderr']
    agent('browser', 'markdown', '-', '--html-only', source=html, status=64)
    for invalid in ('0', '17', '-1', 'big'):
        agent('browser', 'markdown', '-', '--max-html-mib', invalid, source=html, status=64)
    limit = agent('help')['limits']['htmlBytes']
    assert limit == 10 * 1024 * 1024
    large = b'<h1>Last block</h1>'.rjust(limit)
    assert 'Last block' in agent('browser', 'markdown', '-', source=large)['stdout']
    error = agent('browser', 'markdown', '-', source=large + b'\n', status=64)
    assert '10 MiB' in error['stderr'] and '--max-html-mib' in error['stderr']
    larger = agent('browser', 'markdown', '-', '--max-html-mib', '11', source=large + b'\n')
    assert 'Last block' in larger['stdout']
    command = ('browser', 'screenshot', '-', '--viewport', '760x300')
    result = agent(*command, source=html)
    assert result['stdout'] is None and result['mediaType'] == 'image/png'
    png = base64.b64decode(result['stdoutBase64'], validate=True)
    validate(png)
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / 'page.png'
        both = ('browser', 'markdown', '-', '--viewport', '760x300', '--screenshot', path)
        agent(*both, '-o', path, source=html, status=64)
        assert not path.exists()
        page = agent(*both, source=html)
        assert 'Blood Sandbox' in page['stdout'] and page['mediaType'] == 'text/markdown'
        assert page['screenshot'] == {'path': str(path), 'bytes': len(png), 'mediaType': 'image/png'}
        agent(*both, source=b'other', status=64)
        assert path.read_bytes() == png
        path.unlink()
        saved = agent(*command, '-o', path, source=html)
        assert saved['path'] == str(path) and saved['bytes'] == len(png) and not saved['stdout']
        agent(*command, '-o', path, source=b'other', status=64)
        assert path.read_bytes() == png


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('requires Python assertions')
    before = processes()
    assert 'browser' in agent('help')['commands']
    agent('shell', status=64)
    agent('run', '--count', '2', '--', 'id', status=64)
    shell()
    stream()
    workspace()
    browser()
    check_cleanup(before)
    print('agent JSON, interactive shell, workspace, compile retry, browser and teardown passed')
