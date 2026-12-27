"""macOS bootstrap only. Inlined into the signed manager by release.py."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import stat


# Literal shell syntax only: never interpolate a home directory into shell code.
_POSIX_PATH = b'''
# Blood Sandbox CLI
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) export PATH="$HOME/.local/bin:$PATH" ;;
esac
'''
_FISH_PATH = b'\n# Blood Sandbox CLI\nfish_add_path --path "$HOME/.local/bin"\n'


def _profiles(home):
    shell = Path(os.environ.get('SHELL', '')).name
    if shell == 'zsh':
        yield Path(os.environ.get('ZDOTDIR') or home) / '.zshrc'
    elif shell == 'bash':
        yield home / '.bashrc'
        for name in ('.bash_profile', '.bash_login', '.profile'):
            path = home / name
            if os.path.lexists(path) or name == '.profile':
                yield path
                break
    elif shell == 'fish':
        config = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config')
        yield config / 'fish/conf.d/blood-sandbox.fish'
    elif shell in ('sh', 'ksh'):
        yield home / '.profile'


def _profile(path, remove=False, created=False):
    # Skip symlinks, shared files, pipes, and non-user-owned dotfiles. Only
    # truncate our exact trailing block; never rewrite subsequent user edits.
    block = _FISH_PATH if path.suffix == '.fish' else _POSIX_PATH
    if not path.is_absolute():
        return False
    if path.is_symlink():
        return False
    if not remove:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    parent = path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid() or parent.st_mode & 0o022:
        return False
    flags = os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_APPEND
    fd = os.open(path, flags | os.O_CREAT | os.O_EXCL if created and not remove else flags, 0o600)
    with os.fdopen(fd, 'r+b') as file:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                info.st_mode & 0o022 or info.st_nlink != 1 or info.st_size > 2**20):
            return False
        content = file.read()
        if remove:
            if created and content == block and os.path.samestat(info, path.lstat()):
                path.unlink()
            elif content.endswith(block):
                file.truncate(len(content) - len(block))
        elif block in content:
            return False
        else:
            file.write(block)
    return True


def _link_on_path(command):
    # Never link into a project, virtualenv, temporary PATH entry or system
    # directory. A user-owned Homebrew bin may be writable by the admin group.
    home = Path.home()
    allowed = {home / 'bin', Path('/opt/homebrew/bin'), Path('/usr/local/bin')}
    for entry in os.get_exec_path():
        folder = Path(entry)
        if folder not in allowed:
            continue
        try:
            info = folder.lstat()
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or
                    info.st_mode & 0o002 or (info.st_mode & 0o020 and info.st_gid != 80)):
                continue
            alias = folder / command.name
            alias.symlink_to(command)  # Exclusive, including dangling links.
            return alias
        except OSError:
            continue
    return None


def check_command(command):
    existing = shutil.which(command.name)
    if existing and not (command.exists() and os.path.samefile(existing, command)):
        raise ValueError(f'another blood-sandbox is already on PATH at {existing}; left untouched')


def setup_path(command, store):
    """Return the executable in this shell, or None if a new shell is needed."""
    if shutil.which(command.name):
        return command.name
    record = store / 'path.json'
    paths = json.loads(record.read_text()) if record.exists() else {}
    alias = _link_on_path(command)
    if alias:
        paths[str(alias)] = 'link'
    else:
        configured = []
        for path in _profiles(Path.home()):
            try:
                created = not os.path.lexists(path)
                if _profile(path, created=created):
                    paths[str(path)] = 'created' if created else 'appended'
                if str(path) in paths:
                    configured.append(str(path))
            except OSError:
                continue
        if configured:
            print('Configured ' + ', '.join(configured) + '. Open a new terminal to use blood-sandbox by name.')
    if paths:
        record.write_text(json.dumps(paths))
    return command.name if alias else None


def remove_path(command, store):
    record = store / 'path.json'
    if not record.exists():
        return
    for value, kind in json.loads(record.read_text()).items():
        path = Path(value)
        try:
            if kind == 'link' and path.name == command.name:
                if path.is_symlink() and os.readlink(path) == str(command):
                    path.unlink()
            elif kind in ('created', 'appended'):
                _profile(path, remove=True, created=kind == 'created')
        except OSError:
            continue
    record.unlink()
