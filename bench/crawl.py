"""Replay a generated site through real VMs. No DNS, network or live-site load."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import resource
import sys
import threading
import time
from unittest.mock import patch
from urllib.parse import urlsplit

CLI = Path('.build/blood-sandbox').resolve()
BASE = 'https://docs.example.com/'
SCRIPT = b"""
const id = Number(document.body.dataset.page);
document.querySelector('h1').textContent = 'Rendered guide ' + id;
for (let n = 1; n <= 10; ++n) {
  let child = id * 10 + n;
  if (child >= 1000) break;
  let a = document.createElement('a');
  a.href = '/' + child;
  a.textContent = 'Guide ' + child;
  document.body.appendChild(a);
}
"""


def document(i):
    body = ''.join(f'<p>Guide {i} section {j}: Build a local application and inspect the result.</p>'
                   for j in range(32))
    return (f'<body data-page="{i}"><h1>Not rendered</h1>{body}'
            '<a href="/0#home">Home</a><script src="/navigation.js"></script></body>').encode()


class Site:
    def __init__(self, latency):
        self.requests = Counter()
        self.lock = threading.Lock()
        self.latency = latency

    def fetch(self, url, limit, allowed, kind, **opts):
        assert url.startswith(BASE)
        parts = urlsplit(url)
        if opts.get('check_page'):
            opts['check_page'](parts, opts['deadline'], opts['context'])
        with self.lock:
            self.requests[kind] += 1
        if self.latency:
            time.sleep(self.latency / 1000)
        if kind == 'robots':
            return b'User-agent: *\nAllow: /\n', parts
        if kind == 'js':
            assert parts.path == '/navigation.js' and parts.hostname in allowed
            return SCRIPT, parts, 'application/javascript', True
        assert kind == 'html'
        return document(int(parts.path[1:])), parts


class Verify:
    def __init__(self):
        self.pages = 0
        self.digest = hashlib.sha256()

    def write(self, line):
        if not self.pages:
            self.first = time.monotonic()
        row = json.loads(line)
        i = self.pages
        assert row['url'] == BASE + str(i) and row['depth'] == (0 if not i else 1 if i <= 10 else 2 if i <= 110 else 3)
        assert row['assets'] == {'loaded': 1, 'skipped': 0, 'blocked': 0}
        assert row['markdown'].startswith(f'# Rendered guide {i}\n')
        assert all(f'Guide {i} section {j}:' in row['markdown'] for j in range(32))
        self.digest.update(line)
        self.pages += 1

    def flush(self):
        pass


def run(pages, concurrency, latency):
    scope = {'__name__': 'benchmark'}
    for name in ('snapshot', 'assets', 'markdown', 'page', 'web', 'crawl', 'agent', 'adapter'):
        exec(Path('pkg/cli', name + '.py').read_text(), scope)
    site, sink, stats = Site(latency), Verify(), {}
    scope['_fetch'] = site.fetch
    args = ['crawl', BASE + '0', '--limit', str(pages), '--max-depth', '3',
            '--delay-ms', '0', '--concurrency', str(concurrency)]
    with patch.object(sys, 'argv', ['benchmark', str(CLI)]):
        start = time.monotonic()
        status, phase, out, err = scope['dispatch'](args, stats, sink)
        elapsed = time.monotonic() - start
    assert not status and not out, (status, phase, err, sink.pages)
    assert sink.pages == stats['count'] == pages and stats['failed'] == 0
    assert site.requests == {'html': pages, 'robots': 1, 'js': 1}, site.requests
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return dict(pages=pages, concurrency=concurrency, simulatedFetchMs=latency, seconds=round(elapsed, 4),
                firstMs=round(1000 * (sink.first - start), 1), pagesPerSecond=round(pages / elapsed, 2),
                adapterPeakMiB=round(rss / (1048576 if sys.platform == 'darwin' else 1024), 2),
                vms=stats['vms'], bytes=stats['bytes'], sha256=sink.digest.hexdigest())


if __name__ == '__main__':
    if not __debug__:
        sys.exit('enable assertions to verify all pages')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pages', type=int)
    parser.add_argument('--concurrency', type=int, default=3)
    parser.add_argument('--latency-ms', type=int, default=0, help='Simulated delay per fixture fetch')
    options = parser.parse_args()
    print(json.dumps(run(options.pages, options.concurrency, options.latency_ms)))
