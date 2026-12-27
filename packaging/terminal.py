"""Terminal-only presentation shared by the bootstrap and managed CLI."""
import os
import shutil
import sys


WORDMARK = r"""
    ____  __                __   _____                 ____
   / __ )/ /___  ____  ____/ /  / ___/____ _____  ____/ / /_  ____  _  __
  / __  / / __ \/ __ \/ __  /   \__ \/ __ `/ __ \/ __  / __ \/ __ \| |/_/
 / /_/ / / /_/ / /_/ / /_/ /   ___/ / /_/ / / / / /_/ / /_/ / /_/ />  <
/_____/_/\____/\____/\__,_/   /____/\__,_/_/ /_/\__,_/_.___/\____/_/|_|
""".strip('\n')

BLOOD_RED = '\033[38;2;220;31;58m'  # #dc1f3a, Blood's wordmark
OLOSTEP_PURPLE = '\033[38;2;166;133;255m'
RESET = '\033[0m'


def welcome(stream, release, *, tips=False):
    color = (stream.isatty() and 'NO_COLOR' not in os.environ
             and os.getenv('TERM') != 'dumb' and 'CI' not in os.environ)
    width = shutil.get_terminal_size().columns
    if color:
        print(file=stream)
        title = WORDMARK if width >= 78 else 'Blood Sandbox'
        for row in title.splitlines():
            print(f'  {BLOOD_RED}{row}{RESET}', file=stream)
        print(f'  {OLOSTEP_PURPLE}by Olostep{RESET}  {release}\n', file=stream)
    else:
        print('Blood Sandbox by Olostep  ' + release, file=stream)
    if tips:
        print('  Run code in a disposable, offline Linux VM.\n'
              '  Use trusted examples only. No host folders are shared.\n\n'
              '  blood-sandbox playground            Try Blood in a disposable editor\n'
              '  blood-sandbox help                  Show all commands\n'
              '  blood-sandbox help run              See options and examples\n\n'
              '  blood-sandbox shell                 Open a Linux shell\n'
              '  blood-sandbox --json help           Discover agent commands\n\n'
              '  blood-sandbox doctor\n'
              '  blood-sandbox run -- uname -sm\n'
              '  blood-sandbox install python node browser\n'
              '  blood-sandbox run --languages python -- python3 -V\n'
              '  blood-sandbox browser screenshot example.com -o page.png\n'
              '  blood-sandbox version\n', file=stream)
