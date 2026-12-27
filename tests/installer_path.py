"""macOS command discovery without touching the developer's shell or PATH."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path('packaging').resolve()))
from command_path import check_command, remove_path, setup_path


class InstallerPathTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "developer's home"
        self.command = self.home / '.local/bin/blood-sandbox'
        self.command.parent.mkdir(parents=True)
        self.command.write_text('#!/bin/sh\necho ready\n')
        self.command.chmod(0o755)
        self.store = self.home / '.local/share/blood-sandbox'
        self.store.mkdir(parents=True)
        self.bin = self.home / 'bin'
        self.bin.mkdir()
        self.alias = self.bin / self.command.name
        self.rc = self.home / '.zshrc'
        env = patch.dict(os.environ, HOME=str(self.home), SHELL='/bin/zsh',
                         PATH='/usr/bin:/bin', clear=True)
        env.start()
        self.addCleanup(env.stop)

    def install(self):
        check_command(self.command)
        return setup_path(self.command, self.store)

    def test_canonical_directory_preferred_even_if_later(self):
        os.environ['PATH'] = f'{self.bin}:{self.command.parent}:/bin'
        self.assertEqual(self.install(), 'blood-sandbox')
        self.assertFalse(self.alias.exists())
        self.assertFalse(self.rc.exists())
        self.assertFalse((self.store / 'path.json').exists())

    def test_already_open_shell_and_cleanup_after_path_change(self):
        os.environ['PATH'] = f'./bin::{self.bin}:/bin'
        for _ in range(2):
            self.assertEqual(self.install(), 'blood-sandbox')
            self.assertEqual(subprocess.check_output(['blood-sandbox']), b'ready\n')
        self.assertFalse(self.rc.exists())
        os.environ['PATH'] = '/usr/bin:/bin'
        remove_path(self.command, self.store)
        self.assertFalse(os.path.lexists(self.alias))

    def test_conflicts_and_replaced_links(self):
        os.environ['PATH'] = str(self.bin)
        self.alias.write_text('different command')
        self.alias.chmod(0o755)
        with self.assertRaisesRegex(ValueError, 'already on PATH'):
            self.install()
        self.assertEqual(self.alias.read_text(), 'different command')
        self.alias.unlink()
        self.install()
        self.alias.unlink()
        self.alias.symlink_to('unrelated')
        remove_path(self.command, self.store)
        self.assertEqual(os.readlink(self.alias), 'unrelated')

    def test_zsh_fallback_is_idempotent_and_reversible(self):
        before = b'# existing configuration with no final newline'
        self.rc.write_bytes(before)
        for _ in range(2):
            self.assertIsNone(self.install())
        self.assertEqual(self.rc.read_bytes().count(b'# Blood Sandbox CLI'), 1)
        if Path('/bin/zsh').exists():
            self.assertEqual(subprocess.check_output(['/bin/zsh', '-fc', '. ~/.zshrc; blood-sandbox']), b'ready\n')
        remove_path(self.command, self.store)
        self.assertEqual(self.rc.read_bytes(), before)

    def test_skip_unsafe_bins_and_dotfiles(self):
        other = self.home / 'other'
        other.mkdir()
        self.bin.rmdir()
        self.bin.symlink_to(other)
        self.rc.symlink_to(other / 'untouched')
        os.environ['PATH'] = f'{self.bin}:{other}'
        self.assertIsNone(self.install())
        self.assertEqual(list(other.iterdir()), [])

    def test_bash_uses_first_login_file_and_preserves_user_edits(self):
        os.environ['SHELL'] = '/bin/bash'
        login = self.home / '.bash_login'
        login.write_bytes(b'# original\n')
        self.install()
        self.assertFalse((self.home / '.bash_profile').exists())
        self.assertFalse((self.home / '.profile').exists())
        self.assertEqual(subprocess.check_output(['/bin/bash', '-c', '. ~/.bash_login; blood-sandbox']), b'ready\n')
        login.write_bytes(login.read_bytes() + b'# subsequent edit\n')
        edited = login.read_bytes()
        remove_path(self.command, self.store)
        self.assertEqual(login.read_bytes(), edited)
        self.assertFalse((self.home / '.bashrc').exists())

    def test_fish_uses_conf_d_without_universal_variables(self):
        os.environ['SHELL'] = '/opt/homebrew/bin/fish'
        self.install()
        profile = self.home / '.config/fish/conf.d/blood-sandbox.fish'
        self.assertIn('fish_add_path --path', profile.read_text())
        remove_path(self.command, self.store)
        self.assertFalse(profile.exists())


if __name__ == '__main__':
    unittest.main()
