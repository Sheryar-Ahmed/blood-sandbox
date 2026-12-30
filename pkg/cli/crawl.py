"""One bounded traversal across a succession of short-lived browser VMs."""
from collections import deque
from contextlib import contextmanager, ExitStack
import json
import os
import threading
import time


CRAWL_BATCH = 100
CRAWL_WINDOW = 8  # Finished pages per tab held back so output stays in discovery order.


@contextmanager
def new_artifact(path):
    """Spool in the destination directory; publish without replacing any path."""
    import tempfile
    with tempfile.NamedTemporaryFile(dir=os.path.dirname(os.path.abspath(path))) as tmp:
        yield tmp
        tmp.flush()
        os.link(tmp.name, path)


class CrawlBudget:
    def __init__(self, opt):
        self.deadline = time.monotonic() + opt.timeout
        self.remaining = opt.max_download_mib * MIB
        self.lock = threading.Lock()
        self.cache = AssetCache()

    def consume(self, n):
        with self.lock:
            self.remaining -= n
            if self.remaining < 0 or (not n and self.remaining == 0):
                self.remaining = -1
                raise _SnapshotError('crawl download limit exceeded')

    def failure(self):
        if time.monotonic() >= self.deadline:
            return 124, 'timeout', b'', b'crawl deadline exceeded\n'
        if self.remaining < 0:
            return 125, 'truncated', b'', b'crawl exceeds --max-download-mib\n'


class Crawl:
    def __init__(self, opt, limit, allowed, stream):
        self.opt = opt
        self.limit = limit
        self.allowed = allowed
        self.stream = stream
        self.budget = CrawlBudget(opt)
        self.scope = CrawlScope(allowed, opt.delay_ms / 1000)
        self.pending = deque([(opt.source, 0)])
        self.scheduled = set()
        self.out = bytearray()
        self.count = self.failed = self.size = self.boots = 0

    def visit(self, browser, url, depth):
        page = {}
        try:
            text, _ = browser.visit(self.opt, url, self.limit, page, check_page=self.scope.check,
                                    links=depth < self.opt.max_depth and self.opt.limit > 1)
        except _SnapshotError as error:
            if not depth:
                raise
            return dict(url=url, depth=depth, error=str(error)), []
        final = _snapshot_url(page['url'])
        if not depth:
            self.scope.host = final.hostname
        row = dict(url=page_key(final), depth=depth, markdown=text.decode(), assets=page['assets'])
        return row, page.get('links', [])

    def record(self, url, row, links, *, replay=False):
        line = (json.dumps(row, ensure_ascii=False) + '\n').encode()
        if len(line) > MIB:
            raise BrowserLimit('crawl record exceeds 1 MiB')
        if self.stream is None and self.size + len(line) > MIB:
            raise BrowserLimit('JSON stdout exceeds 1 MiB; use crawl -o FILE')
        added = []
        if row['depth'] < self.opt.max_depth:
            for link in links:
                if len(self.scheduled) >= 2 * self.opt.limit:
                    break
                if link not in self.scheduled and not self.scope.seen(link):
                    self.scheduled.add(link)
                    self.pending.append((link, row['depth'] + 1))
                    added.append(link)
        if self.opt.resume and not replay:
            with new_artifact(self.checkpoint()) as dest:
                dest.write(json.dumps([url, row, added], ensure_ascii=False).encode())
        if self.stream is None:
            self.out.extend(line)
        else:
            self.stream.write(line)
            self.stream.flush()
        self.count += 1
        self.failed += 'error' in row
        self.size += len(line)

    def checkpoint(self):
        return os.path.join(self.opt.resume, f'{self.count:04}.json')

    def restore(self, stack):
        # Explicit, caller-owned local state only. No cookies, browser data,
        # TLS connections or robots decisions are persisted.
        import fcntl
        import stat
        directory = self.opt.resume
        if os.path.dirname(os.path.realpath(self.opt.output)) == os.path.realpath(directory):
            raise ValueError('save output outside the checkpoint directory')
        os.makedirs(directory, mode=0o700, exist_ok=True)
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, fd)
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('use a private checkpoint directory (mode 0700)')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def load(path):
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as src:
                info = os.fstat(src.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > 2 * MIB:
                    raise ValueError('invalid checkpoint file')
                return json.loads(src.read(2 * MIB))

        settings = {k: v for k, v in vars(self.opt).items() if k not in
                    ('resume', 'output', 'concurrency', 'delay_ms', 'max_download_mib', 'timeout')}
        marker = os.path.join(directory, 'crawl.json')
        with os.scandir(fd) as entries:
            empty = next(entries, None) is None
        if empty:
            with new_artifact(marker) as dest:
                dest.write(json.dumps(settings).encode())
        if load(marker) != settings:
            raise ValueError('checkpoint belongs to a different crawl')
        # Resuming must not let a modified checkpoint authorize another host.
        self.scope.host = _snapshot_url(self.opt.source).hostname
        while self.count < self.opt.limit and os.path.lexists(self.checkpoint()):
            url, row, added = load(self.checkpoint())
            self.discard_seen()
            expected, depth = self.pending.popleft()
            final = _snapshot_url(row['url'])
            if (url != expected or row['depth'] != depth or final.hostname != self.scope.host
                    or not isinstance(row.get('markdown', row.get('error')), str)
                    or page_links(final.geturl(), added) != added):
                raise ValueError('invalid crawl checkpoint')
            self.scope.visited.update((page_key(_snapshot_url(url)), page_key(final)))
            self.record(url, row, added, replay=True)

    def discard_seen(self):
        while self.pending and self.scope.seen(self.pending[0][0]):
            self.pending.popleft()

    def batch(self, browser):
        # Record in discovery order so a fast sibling cannot jump ahead in the
        # output or take the last link slots. A free tab starts the next page
        # while an older, slower page is still loading (no head-of-line wait);
        # finished pages wait in a bounded window until their turn.
        from concurrent.futures import FIRST_COMPLETED, wait
        active = deque()
        stop = min(self.opt.limit, self.count + CRAWL_BATCH)
        rotate_at = time.monotonic() + 7
        window = CRAWL_WINDOW * self.opt.concurrency
        with ThreadPoolExecutor(max_workers=self.opt.concurrency) as tabs:
            while self.pending or active:
                self.discard_seen()
                # One snapshot drives both the refill and the wait below. Two
                # separate looks race with a page finishing in between.
                loading = [task for _, task in active if not task.done()]
                while (self.pending and len(loading) < self.opt.concurrency and len(active) < window
                       and self.count + len(active) < stop and not self.budget.failure()
                       and browser.has_capacity() and time.monotonic() < rotate_at
                       and len(loading) * self.scope.delay < 4):
                    url, depth = self.pending.popleft()
                    active.append((url, tabs.submit(self.visit, browser, url, depth)))
                    loading.append(active[-1][1])
                    self.discard_seen()
                if not active:
                    break
                if not active[0][1].done():
                    # Wake when any page finishes (the oldest included), then
                    # refill free tabs. Never block on the oldest page alone.
                    wait(loading, return_when=FIRST_COMPLETED)
                    continue
                url, task = active.popleft()
                row, links = task.result()
                if self.budget.failure():
                    break
                self.record(url, row, links)
        return b'', b''

    def run(self, result):
        while self.pending and self.count < self.opt.limit:
            self.discard_seen()
            if not self.pending:
                break
            if failure := self.budget.failure():
                return failure
            before = self.count
            self.boots += 1
            status, phase, _, err, _ = run_browser(self.opt, self.allowed, self.batch, crawl=self.budget)
            if failure := self.budget.failure():
                return failure
            if status:
                return status, phase, b'', err
            if self.count == before:
                return 124, 'timeout', b'', b'insufficient time remaining to start a page\n'
        result.update(count=self.count, failed=self.failed, bytes=self.size, vms=self.boots,
                      downloadBytes=self.opt.max_download_mib * MIB - self.budget.remaining,
                      mediaType='application/x-ndjson')
        return 0, 'execution', bytes(self.out), b''


class LinkMap(Crawl):
    """Discover URLs breadth first, without extracting Markdown or visiting leaves."""

    def record(self, url, row, links, *, replay=False):
        self.count += 1
        self.failed += 'error' in row
        for link in links:
            if len(self.links) == self.opt.limit:
                break
            if link in self.scheduled or self.scope.seen(link):
                continue
            self.scheduled.add(link)
            self.links.append(link)
            if row['depth'] + 1 < self.opt.max_depth:
                self.pending.append((link, row['depth'] + 1))
        if len(self.links) == self.opt.limit:
            self.pending.clear()

    def run(self, result):
        self.links = []
        summary = {}
        outcome = super().run(summary)
        if outcome[0]:
            return outcome
        result.update(count=len(self.links), attempted=self.count, mapFailures=self.failed,
                      downloadBytes=summary['downloadBytes'], vms=self.boots, mediaType='text/plain')
        return site_output(self.opt, result, ''.join(url + '\n' for url in self.links).encode())


def site_crawl(opt, limit, allowed, result, stream=None):
    import tempfile
    crawl = Crawl(opt, limit, allowed, stream)
    with ExitStack() as stack:
        if opt.output != '-':
            # Commit only after the last browser has been torn down successfully.
            parent = os.path.dirname(os.path.abspath(opt.output))
            crawl.stream = stack.enter_context(tempfile.NamedTemporaryFile(dir=parent))
        if opt.resume:
            try:
                crawl.restore(stack)
            except (LookupError, TypeError, ValueError, RecursionError, BrowserLimit) as error:
                raise ValueError('invalid or incompatible crawl checkpoint') from error
        outcome = crawl.run(result)
        if not outcome[0] and opt.output != '-':
            os.link(crawl.stream.name, opt.output)
            result['path'] = opt.output
        return outcome
