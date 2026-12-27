"""Enforce the dependency direction and limit the native code surface."""
from pathlib import Path
import re

allowed = {'wire': set(), 'runtime': {'wire'}, 'guest': {'wire'}, 'cli': {'runtime', 'wire'}}
seen = set()
for path in Path('pkg').glob('*/package.blood'):
    manifest = path.read_text()
    name = re.search(r'Package\s*\{\s*name:\s*"([^"]+)"', manifest)[1]
    deps = set(re.findall(r'Dep\s*\{\s*name:\s*"([^"]+)"', manifest))
    if name in seen or name not in allowed or not deps <= allowed[name]:
        raise ValueError(f'unexpected dependency: {path}: {name} -> {deps}')
    seen.add(name)
    if name in ('runtime', 'wire'):
        if 'caps: []' not in manifest or 'ffi' in manifest:
            raise ValueError(f'host capability in core: {name}')
        for source in path.parent.rglob('*.blood'):
            if re.search(r'extern service|std\.(sys|os|ffi)\.', source.read_text()):
                raise ValueError(f'native dependency in core: {source}')
if seen != allowed.keys():
    raise ValueError('missing package')
print('architecture: core has no platform dependencies')
