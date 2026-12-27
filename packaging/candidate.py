"""Rehearse both installer builds with an ephemeral key. No uploads or credentials."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import manage
import release


def next_version():
    # This is a display hint, not a trusted update or an instruction to publish.
    data = subprocess.check_output(['/usr/bin/curl', '-qfsS', '--proto', '=https', '--max-time', '30',
                                    '--max-filesize', str(manage.LIMIT), '--retry', '2',
                                    manage.ORIGIN + '/releases/latest.json'])
    payload = json.loads(base64.b64decode(json.loads(data)['payload'], validate=True))
    major, minor, patch = manage.version(payload['version'])
    return f'v{major}.{minor}.{patch + 1}'


def main():
    os.umask(0o077)
    version = next_version()
    sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    subprocess.run(['make', '-B', 'check', '.build/blood-sandbox', '.build/agent',
                    '.build/linux/blood-sandbox', '.build/linux/agent'], check=True)
    with tempfile.TemporaryDirectory() as tmp:
        key = Path(tmp) / 'candidate.key'
        public = Path(tmp) / 'public.pem'
        site = Path(tmp) / 'site'
        # Only the local file set is tested. Never install from this placeholder.
        host = 'dexample.cloudfront.net'
        subprocess.run(['openssl', 'ecparam', '-name', 'prime256v1', '-genkey', '-noout', '-out', key], check=True)
        subprocess.run(['openssl', 'pkey', '-in', key, '-pubout', '-out', public], check=True)
        release.build(site, version, key, cdn_host=host)
        subprocess.run([sys.executable, '-B', 'tests/installer_site.py', site, version, host, public], check=True)
    summary = (f'### Installer candidate {version}\n\nCommit `{sha}` passed the macOS and Linux '
               'build and installer checks. No artifacts were published.\n')
    print(summary)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as out:
            out.write(summary)


if __name__ == '__main__':
    main()
