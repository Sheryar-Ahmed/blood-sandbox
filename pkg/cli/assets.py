"""Host policy and bounded asset cache for one browser invocation."""
import threading


class AssetCache:
    """Bounded to one invocation, including across disposable VM rotations."""
    def __init__(self):
        self.lock = threading.Lock()
        self.gates = [threading.Lock() for _ in range(128)]
        self.entries = {}
        self.remaining = ASSET_BUDGET

    def store(self, key, value):
        with self.lock:
            if len(self.entries) < ASSET_COUNT and len(value[0]) <= self.remaining:
                self.entries[key] = value
                self.remaining -= len(value[0])


class AssetBroker:
    KINDS = {'Stylesheet': 'css', 'Script': 'js', 'Image': 'image', 'Font': 'font'}

    def __init__(self, allowed, context, deadline, *, no_js=False, cache=None):
        self.allowed = allowed
        self.no_js = no_js
        self.context = context
        self.deadline = deadline
        self.remaining = ASSET_BUDGET
        self.lock = threading.Lock()
        self.requests = 0
        self.cache = cache or AssetCache()

    def admit(self, event, stats):
        # CDP messages are untrusted, even the method and resource type. Only
        # mint a fresh GET for an eligible URL; never tunnel a guest request.
        request = event['request']
        kind = self.KINDS.get(event['resourceType'])
        url = request['url']
        try:
            if (not kind or (self.no_js and kind == 'js')
                    or request['method'] != 'GET' or request.get('hasPostData')
                    or 'postData' in request or not url.startswith('https://')):
                raise _SnapshotBlocked('unsupported request')
            parts = _snapshot_url(url)
            if parts.hostname not in self.allowed:
                raise _SnapshotBlocked('not on allowlist')
        except ValueError:
            stats['blocked'] += 1
            return None
        with self.lock:
            if self.requests >= ASSET_COUNT:
                stats['skipped'] += 1
                return None
            self.requests += 1
        return parts._replace(fragment='').geturl(), kind

    def consume(self, count):
        with self.lock:
            self.remaining -= count
            if self.remaining < 0 or (not count and self.remaining == 0):
                raise _SnapshotError('asset budget exhausted')

    def close(self):
        # Queued requests must not start after the job ends.
        with self.lock:
            self.remaining = 0

    def get(self, url, kind):
        # Striped locks bound synchronization state and coalesce identical
        # cacheable requests. Other responses are fetched independently.
        key = (url, kind)
        with self.cache.gates[hash(key) % len(self.cache.gates)]:
            self.consume(0)
            if key in self.cache.entries:
                return self.cache.entries[key]
            body, final, mime, reusable = _fetch(url, ASSET_LIMIT, self.allowed, kind, deadline=self.deadline,
                                                  consume=self.consume, context=self.context, with_type=True)
            if reusable:
                self.cache.store(key, (body, final, mime))
            return body, final, mime
