"""Terminal UI embedded in the CLI. Only the guest compiler handles Blood."""

PLAY_LIMIT = 16128  # Workspace write limit in UTF-8 bytes.
PLAY_MAIN = 'pub fn main() needs { std.sys.Stdio } fails { std.sys.IoError }'
PLAY_EXAMPLES = {
    'hello': '''namespace app

pub fn greet() -> str { "Hello, Blood!" }

''' + PLAY_MAIN + ''' {
    std.sys.Stdio.write_out("${greet()}\\n")?
}

test "greeting" { assert greet() == "Hello, Blood!" }
''',
    'functions': '''namespace app

pub fn double(n: i64) -> i64 { n * 2 }

''' + PLAY_MAIN + ''' {
    std.sys.Stdio.write_out("${double(21)}\\n")?
}

test "doubles" { assert double(3) == 6 }
''',
    'loops': '''namespace app

pub fn sum() -> i64 {
    let total: i64 = 0
    for i in 1..6 { total += i.to_i64() }
    total
}

''' + PLAY_MAIN + ''' {
    std.sys.Stdio.write_out("${sum()}\\n")?
}

test "sum to five" { assert sum() == 15 }
''',
}

# Each stop has one reversible edit. Run only the exact bundled programs with
# "flip": never apply a text replacement to a user's edited project.
PLAY_TOUR = {
    'json': ('Derive a JSON encoder. Remove a field by setting it to None.',
             '.Some("Herschel")', '.None', 'run'),
    'month': ('Refine a type with where. Ask the compiler for month 13.',
              'quarter(12)', 'quarter(13)', 'run'),
    'airlock': ('Explore door-opening sequences. Add an interlock to stop a race.',
                'interlock = false', 'interlock = true', 'run'),
    'vault': ('Run a randomized test. Break the lock and see Blood shrink a failure.',
              'locked || amount', 'amount', 'test'),
    'effects': ('Use needs and provide. Swap a fixed clock for the VM clock.',
                'std.sys.Clock.Fixed', 'std.sys.Clock.Live', 'run'),
    'views': ('Borrow the longer string with view. Change which input wins.',
              '"Io"', '"Ganymede"', 'run'),
    'race': ('Race two local timers with race_ok. Slow down the first mirror.',
             '"east", 10', '"east", 150', 'run'),
    'simd': ('Scan 32 bytes at once. Move the slash out of the log.',
             'GET /quote', 'GET :quote', 'run'),
    'gzip': ('Compress a log with std.compress. Compare one line with 1,000.',
             '0..1000', '0..1', 'run'),
    'beats': ('Sequence drums with a bit mask. Toggle a kick with XOR.',
              'kick = 17u8', 'kick = 17u8 ^ 4u8', 'run'),
    'edits': ('Test a checkout. Add a discount and see which tests rerun.',
              'qty * 20', 'qty * 18', 'test'),
}

PLAY_HELP = '''tour / tour NAME       Browse the Blood tour or load and run a demo
flip                   Toggle the demo edit and rerun it (flip again to restore)
run / check / test     Run the project, check types or run its tests
edit                   Open main.blood (Ctrl-R run, Ctrl-D save, Ctrl-G cancel)
show / undo            Print the source or swap back to the previous edit
paste                  Replace main.blood; end with a single . on its own line
example NAME           Load hello, functions, loops or a tour demo without running
guide [TOPIC]          Read the offline Blood guide; try guide list
6 * 7                  Compile an expression without changing your project
exit                   Discard the VM, files and compiler cache'''


def play_catalog():
    print('Blood tour  ·  native code, no garbage collector  ·  offline Linux VM\n')
    for name, (title, *_) in PLAY_TOUR.items():
        print(f'  {name:9} {title}')
    print('\nTry tour json, then flip. Use edit to make your own changes.')
    print('\nBlood reports 2.37× vs ripgrep on one 50 MB regex search (not a VM result).')
    print('Benchmarks, native UI and WebAssembly: https://blood-lang.org/', flush=True)


def play_demo(cmd, source):
    if cmd != 'flip':
        name = cmd.partition(' ')[2]
        if name not in PLAY_TOUR:
            raise ValueError('type tour to list available demos')
        title, _, _, action = PLAY_TOUR[name]
        return PLAY_TOUR_SOURCES[name], action, title
    for name, (_, before, after, action) in PLAY_TOUR.items():
        original = PLAY_TOUR_SOURCES[name]
        alternate = original.replace(before, after, 1)
        if source == original:
            return alternate, action, f'{before} → {after}'
        if source == alternate:
            return original, action, f'{after} → {before}'
    raise ValueError('flip needs an unedited demo; try tour json or undo')


def play_expression(expr):
    # Unsuffixed integers need a type in Blood. Other expressions infer theirs.
    annotation = ': i64' if re.fullmatch(r'[0-9 +*/%()_-]+', expr) else ''
    return ('namespace app\n\n' + PLAY_MAIN + ' {\n'
            '    let value' + annotation + ' = ' + expr + '\n'
            '    std.sys.Stdio.write_out("$value\\n")?\n}\n')


def play_editor(screen, source):
    """In-memory editor: never invoke a host editor or materialize a host file."""
    import curses
    import unicodedata

    def width(text):
        return sum(0 if unicodedata.combining(c) else
                   2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in text)

    lines = source.expandtabs(4).split('\n')
    row = col = top = left = 0
    while True:
        height, cols = screen.getmaxyx()
        if height < 5 or cols < 24:
            raise ValueError('editor needs a 24×5 terminal; use paste instead')
        top = max(0, min(row, max(top, row - height + 3)))
        line = lines[row]
        left = min(col, left)
        if width(line[left:col]) >= cols - 6:
            left = col
            while left and width(line[left-1:col]) < cols - 6:
                left -= 1
        screen.erase()
        screen.addnstr(0, 0, f' Blood Playground   main.blood   {row+1}:{col+1} ', cols - 1, curses.A_REVERSE)
        for y, text in enumerate(lines[top:top + height - 2], 1):
            screen.addstr(y, 0, f'{top+y:4} ', curses.A_DIM)
            visible = text[left:left + cols - 6]
            while width(visible) > cols - 6:
                visible = visible[:-1]
            screen.addstr(y, 5, visible)
        screen.addnstr(height-1, 0, ' ^R Run   ^D Save   ^G Cancel ', cols-1, curses.A_REVERSE)
        screen.move(row-top+1, 5 + width(line[left:col]))
        key = screen.get_wch()
        if key == '\x07':
            return source, False
        if key in ('\x12', '\x04'):
            return '\n'.join(lines), key == '\x12'
        if key in (curses.KEY_UP, curses.KEY_DOWN):
            row = max(0, min(len(lines)-1, row + (1 if key == curses.KEY_DOWN else -1)))
            col = min(col, len(lines[row]))
        elif key in (curses.KEY_HOME, '\x01'):
            col = 0
        elif key in (curses.KEY_END, '\x05'):
            col = len(line)
        elif key == curses.KEY_LEFT:
            col = max(0, col-1)
        elif key == curses.KEY_RIGHT:
            col = min(len(line), col+1)
        elif key in (curses.KEY_BACKSPACE, '\b', '\x7f'):
            if col:
                lines[row] = line[:col-1] + line[col:]
                col -= 1
            elif row:
                row -= 1
                col = len(lines[row])
                lines[row] += lines.pop(row+1)
        elif key == curses.KEY_DC:
            if col < len(line):
                lines[row] = line[:col] + line[col+1:]
            elif row+1 < len(lines):
                lines[row] += lines.pop(row+1)
        elif key in ('\n', '\r', curses.KEY_ENTER):
            lines[row:row+1] = [line[:col], line[col:]]
            row += 1
            col = 0
        elif isinstance(key, str) and (key.isprintable() or key == '\t'):
            text = '    ' if key == '\t' else key
            lines[row] = line[:col] + text + line[col:]
            col += len(text)
        if len('\n'.join(lines).encode()) > PLAY_LIMIT:
            raise ValueError('source exceeds 16128 bytes; previous project retained')


def play_source(source):
    if (not source.strip() or len(source.encode()) > PLAY_LIMIT or
            any(not c.isprintable() and c not in '\t\n' for c in source)):
        raise ValueError('expected 1–16128 bytes of printable Blood source')
    return source


def play_output(data, stream):
    # Guest diagnostics, program output and guides must not control the terminal.
    text = data.decode('utf-8', 'replace')
    if text:
        print(''.join(c if c.isprintable() or c in '\n\t' else '�' for c in text),
              end='' if text.endswith('\n') else '\n', file=stream, flush=True)


def play_edit(tty, source):
    if not tty:
        raise ValueError('edit needs a terminal; use paste instead')
    try:
        import curses
    except ImportError:
        raise ValueError('terminal editor unavailable; use paste instead')
    # The native adapter deliberately drops the caller's environment.
    os.environ.setdefault('TERM', 'xterm-256color')
    try:
        return curses.wrapper(play_editor, source)
    except curses.error:
        raise ValueError('terminal error; use paste instead')


def play_paste(tty, read):
    if tty:
        print('Paste main.blood. Finish with a single . on a line.')
    lines = []
    size = 0
    while True:
        try:
            line = read('')
        except EOFError:
            raise ValueError('incomplete paste; expected a . on its own line')
        if line == '.':
            return ''.join(lines)
        size += len(line.encode()) + 1
        if size > PLAY_LIMIT:
            raise SystemExit('playground: pasted source exceeds 16128 bytes')
        lines.append(line + '\n')


def play_loop(vm, ttl):
    tty = sys.stdin.isatty() and sys.stdout.isatty()

    def guest(*args, data=b''):
        code, phase, out, err = invoke([args[0], vm, *args[1:]], data)
        play_output(out, sys.stdout)
        play_output(err, sys.stderr)
        if phase in ('setup', 'timeout', 'truncated'):
            raise SystemExit(code or 125)
        return code

    def read(prompt):
        if tty:
            return input(prompt)
        line = sys.stdin.buffer.readline(PLAY_LIMIT + 2)
        if not line:
            raise EOFError
        if len(line) > PLAY_LIMIT + 1:
            raise SystemExit('playground: input line too long')
        return line.decode().rstrip('\r\n')

    def show():
        for number, line in enumerate(source.splitlines(), 1):
            print(f'{number:3} │ {line}')

    source, previous = PLAY_EXAMPLES['hello'], None
    if guest('write', 'package.blood', data=b'Package { name: "app", entry: "app.main" }\n'):
        return 125
    if tty:
        os.environ.setdefault('TERM', 'xterm-256color')
        try:
            import readline  # Enable command history and arrow keys for this process only.
        except ImportError:
            pass
        print(f'Blood Playground  ·  offline Linux VM  ·  {ttl}  ·  trusted code only\n')
        show()
        print('\nTry run, edit or 6 * 7. Type help for commands. Exit discards everything.')
        print('Try tour json, then flip to remove a field. Type tour for all Blood demos.')
    status = 0
    while True:
        try:
            cmd = read('blood> ').strip()
            if not cmd:
                continue
            if cmd in ('exit', 'quit'):
                return status
            if cmd == 'help':
                print(PLAY_HELP)
                continue
            if cmd in ('tour', 'examples', 'example'):
                play_catalog()
                continue
            if cmd == 'show':
                show()
                continue
            if cmd == 'guide' or cmd.startswith('guide '):
                if not re.fullmatch('guide( [a-z]+)?', cmd):
                    raise ValueError('try guide list')
                status = guest('exec', '--', 'blood', *cmd.split())
                continue
            demo = cmd == 'flip' or cmd.startswith('tour ')
            if demo or cmd in ('edit', 'paste', 'undo') or cmd.startswith('example '):
                action = None
                if demo:
                    new, action, hint = play_demo(cmd, source)
                    if tty:
                        print(hint)
                elif cmd == 'edit':
                    new, run = play_edit(tty, source)
                    if run:
                        action = 'run'
                elif cmd == 'paste':
                    new = play_paste(tty, read)
                elif cmd == 'undo':
                    if previous is None:
                        raise ValueError('nothing to undo')
                    new = previous
                else:
                    name = cmd.partition(' ')[2]
                    new = PLAY_EXAMPLES.get(name) or PLAY_TOUR_SOURCES.get(name)
                    if not new:
                        raise ValueError('try example hello, example loops or tour for the demo list')
                if new != source:
                    source, previous = play_source(new), source
                if tty and cmd != 'flip' and (not action or demo):
                    show()
                if not action:
                    continue
                cmd = action
            # Only fixed Blood verbs reach argv. Expressions use the same compiler
            # and cache, but never replace the user's in-memory project.
            action = cmd if cmd in ('run', 'check', 'test') else 'run'
            program = source if cmd == action else play_source(play_expression(cmd))
            if guest('write', 'main.blood', data=program.encode()):
                return 125
            # Native test artifacts plus the run cache can fill the 128 MiB
            # guest /tmp. Keep this project's database on its 256 MiB workspace.
            status = guest('exec', '--', 'blood', action, '--db', '/work/.blood-cache')
            if demo and tty:
                print('Type flip to switch versions, edit to experiment, or tour to explore.')
        except EOFError:
            return status
        except ValueError as error:
            print(f'playground: {error}', file=sys.stderr)
            status = 64


def playground(options):
    import signal

    ttl = '10m'
    if options:
        if len(options) != 2 or options[0] != '--ttl' or not re.fullmatch('[0-9]{1,4}[sm]', options[1]):
            print('usage: blood-sandbox playground [--ttl TIME]', file=sys.stderr)
            return 64
        ttl = options[1]
    vm = 'play-' + os.urandom(12).hex()
    signals = (signal.SIGINT, signal.SIGHUP, signal.SIGTERM, signal.SIGALRM)

    def stop(sig, _frame):
        if sig == signal.SIGALRM:
            print('\nPlayground expired.', file=sys.stderr)
            raise SystemExit(124)
        raise SystemExit(128 + sig)

    for sig in signals:
        signal.signal(sig, stop)
    try:
        # Native create validates the duration and enforces the actual lease.
        code, _, out, err = invoke(['create', '--name', vm, '--languages', 'blood', '--ttl', ttl], b'')
        if code or out != (vm + '\n').encode():
            play_output(err, sys.stderr)
            return code or 125
        signal.alarm(int(ttl[:-1]) * (60 if ttl.endswith('m') else 1))
        result = play_loop(vm, ttl)
    finally:
        signal.alarm(0)
        for sig in signals:
            signal.signal(sig, signal.SIG_IGN)
        stopped = invoke(['destroy', vm], b'')
        if stopped[0]:
            print('playground: check cleanup with blood-sandbox ls', file=sys.stderr)
    return stopped[0] or result
