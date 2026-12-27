"""Embed the offline tour and host adapters in the signed CLI as a C string."""
import json
from pathlib import Path
import sys


def embed(inputs):
    programs = {}
    modules = []
    for path in inputs:
        text = path.read_text(encoding='utf-8')
        if path.suffix == '.blood':
            programs[path.stem] = text
        else:
            modules.append(text)
    script = '\n'.join([f'PLAY_TOUR_SOURCES = {programs!r}', *modules])
    compile(script, '<blood-sandbox>', 'exec')
    # execve passes the script as one argument to python3 -IS -c on Linux.
    if len(script.encode()) >= 128 * 1024:
        raise ValueError('embedded CLI exceeds Linux argument length limit')
    print(json.dumps(script))


if __name__ == '__main__':
    embed(map(Path, sys.argv[1:]))
