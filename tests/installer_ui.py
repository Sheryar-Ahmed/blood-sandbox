"""Terminal output is presentation only; never add escapes to pipes or logs."""
from io import StringIO
import os
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path('packaging').resolve()))
import terminal


class BannerTest(unittest.TestCase):
    def render(self, tty=True, **env):
        stream = StringIO()
        stream.isatty = lambda: tty
        options = {'TERM': 'xterm-256color', 'COLUMNS': '80', 'LINES': '24', **env}
        with patch.dict(os.environ, options, clear=True):
            terminal.welcome(stream, 'v0.1.1', tips=True)
        return stream.getvalue()

    def test_wordmark(self):
        text = self.render()
        colors = re.findall(r'\033\[38;2;[0-9;]+m', text)
        self.assertEqual(colors, ['\033[38;2;220;31;58m'] * 5 + ['\033[38;2;166;133;255m'])
        plain = re.sub(r'\033\[[0-9;]*m', '', text)
        self.assertIn('by Olostep  v0.1.1', plain)
        self.assertIn('Blood Sandbox', self.render(COLUMNS='45'))
        self.assertIn('blood-sandbox help ', plain)
        self.assertIn('blood-sandbox help run', plain)
        self.assertIn('____', plain)
        self.assertLessEqual(max(map(len, plain.splitlines())), 80)
        self.assertNotIn('____', self.render(COLUMNS='45'))

    def test_plain(self):
        for output in (self.render(False), self.render(NO_COLOR='1'),
                       self.render(TERM='dumb'), self.render(CI='true')):
            self.assertNotIn('\033', output)
            self.assertIn('Blood Sandbox by Olostep', output)


if __name__ == '__main__':
    unittest.main()
