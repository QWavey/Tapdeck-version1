"""Tapdeck's built-in terminal: a pty per session, interpreted by pyte (VT100/xterm emulation,
colours, full-screen apps like htop or nano). Closing a session hangs up its program, like
closing a terminal window. Needs python3-pyte and a POSIX system; otherwise Tapdeck falls back
to the desktop's terminal."""
import os
import signal
import threading
import time

try:
    import pyte
except ImportError:
    # Not installed system-wide: use the copy Tapdeck ships (tapdeck/_vendor), so the terminal works
    # right after an update without apt. wcwidth gets a small stand-in when it is missing too.
    import sys as _sys
    _vendor = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_vendor")
    try:
        import wcwidth  # noqa: F401
    except ImportError:
        _sys.path.append(os.path.join(_vendor, "wcwidth_shim"))
    _sys.path.append(_vendor)                    # appended: a system copy always wins
    try:
        import pyte
    except ImportError:
        pyte = None

HISTORY = 2000


def available():
    return pyte is not None and os.name == "posix"


def _screen(cols, rows):
    # no LNM: like xterm, a bare LF keeps the column. The pty's ONLCR already turns program
    # output into CR+LF; vim/nano switch ONLCR off and rely on LF moving straight down.
    return pyte.HistoryScreen(cols, rows, history=HISTORY, ratio=0.5)


def resize_screen(screen, rows, cols):
    """Resize like a real terminal: when it gets shorter, keep the top and drop empty lines at the
    bottom; only if the cursor would fall off, scroll that many lines into the history.
    (pyte's own resize always deletes from the top and leaves the cursor misplaced.)"""
    hist = getattr(screen, "history", None)
    while hist is not None and hist.position < hist.size and hist.bottom:
        before = hist.position
        screen.next_page()                      # back to the live screen before changing its size
        if hist.position == before:
            break
    if rows < screen.lines:
        extra = max(0, screen.cursor.y - (rows - 1))
        if extra:
            x, y = screen.cursor.x, screen.cursor.y
            screen.cursor.y = screen.lines - 1
            for _ in range(extra):
                screen.index()                  # scroll up one line (top line goes to history)
            screen.cursor.y, screen.cursor.x = y - extra, x
        for yy in range(rows, screen.lines):
            screen.buffer.pop(yy, None)
        screen.lines = rows
    screen.resize(rows, cols)


_LOG_MAX = 1024 * 1024


def screen_text(screen, lock=None):
    """Plain text of a pyte HistoryScreen: history above the screen, then the screen, trailing blanks cut."""
    import contextlib
    with (lock or contextlib.nullcontext()):
        cols = screen.columns
        hist = getattr(screen, "history", None)
        older = list(hist.top) if hist is not None else []
        newer = list(hist.bottom) if hist is not None else []    # when scrolled back: lines below the view

        def row(line):
            # history lines keep their old width when the terminal got narrower: use all their cells
            width = max(cols, max(line.keys(), default=-1) + 1) if hasattr(line, "keys") else cols
            return "".join(line[x].data for x in range(width)).rstrip()
        lines = [row(l) for l in older] + [l.rstrip() for l in screen.display] + [row(l) for l in newer]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n"


def _which(name):
    import shutil
    return shutil.which(name)


def _log_error(what, data=b"", tb=""):
    """Terminal problems go to ~/.cache/tapdeck/terminal.log (with the bytes that caused them).
    Kept under 1 MB: an endless stream of odd output must not fill the SD card."""
    try:
        path = os.path.join(os.path.expanduser("~"), ".cache", "tapdeck", "terminal.log")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > _LOG_MAX:
            os.replace(path, path + ".old")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("\n=== %Y-%m-%d %H:%M:%S ") + what + "\n" + tb + "bytes: " + repr(data[:400]) + "\n")
    except OSError:
        pass


class Session:
    """One running program in a pty. `dirty` is set whenever the screen changed."""

    def __init__(self, title, command=None, cols=80, rows=24, cwd=None, on_exit=None):
        import fcntl
        import pty
        import struct
        import termios
        self.title, self.command = title, command
        self.cols, self.rows = cols, rows
        self.on_exit = on_exit
        self.lock = threading.Lock()
        self.screen = _screen(cols, rows)
        self.stream = pyte.ByteStream(self.screen)
        self.dirty, self.alive, self.exit_code = True, True, None
        self.started = time.time()
        env = dict(os.environ, TERM="xterm-256color", COLORTERM="truecolor", TAPDECK_TERMINAL="1")
        shell = env.get("SHELL") or "/bin/bash"
        argv = [shell, "-l"] if command is None else ["/bin/bash", "-c", command]
        self._proc = None
        setsid = _which("setsid")
        if setsid:
            # Spawn from C (subprocess), not with pty.fork(): Tapdeck runs several threads, and a fork
            # that runs Python code in the child can deadlock there (the shell then never starts).
            # `setsid -c` gives the shell its own session with this pty as controlling terminal.
            import subprocess
            master, slave = os.openpty()
            try:
                self._proc = subprocess.Popen([setsid, "-c"] + argv, stdin=slave, stdout=slave, stderr=slave,
                                              env=env, cwd=cwd or None, close_fds=True)
            except BaseException:
                os.close(master)                  # e.g. the folder is gone (USB stick unplugged)
                raise
            finally:
                os.close(slave)
            pid, fd = self._proc.pid, master
        else:
            pid, fd = pty.fork()
            if pid == 0:                        # child: becomes the program
                try:
                    if cwd:
                        os.chdir(cwd)
                    os.execvpe(argv[0], argv, env)
                finally:
                    os._exit(127)
        self.pid, self.fd = pid, fd
        self._winsize = lambda c, r: fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", r, c, 0, 0))
        self._winsize(cols, rows)
        import queue
        self._out = queue.Queue()
        self.errors = 0
        threading.Thread(target=self._reader, daemon=True).start()
        threading.Thread(target=self._writer, daemon=True).start()

    def _reader(self):
        while True:
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                break
            if not data:
                break
            failed = None
            with self.lock:
                try:
                    self.stream.feed(data)
                except Exception:
                    # never let one odd escape sequence kill the reader: the shell would block
                    # on its output, and then on our keys (the terminal looked dead / Tapdeck hung)
                    import traceback
                    self.errors += 1
                    failed = traceback.format_exc()
                    try:
                        self.stream = pyte.ByteStream(self.screen)     # fresh parser state
                    except Exception:
                        pass
                self.dirty = True
            if failed:
                _log_error("pyte could not show some output", data, failed)     # disk I/O outside the lock
        try:
            _, status = os.waitpid(self.pid, 0)
            self.exit_code = os.waitstatus_to_exitcode(status) if hasattr(os, "waitstatus_to_exitcode") \
                else (status >> 8)
        except ChildProcessError:
            self.exit_code = None
        if self._proc is not None:
            self._proc.returncode = self.exit_code if self.exit_code is not None else -1   # reaped above
        self.alive = False
        self.dirty = True
        self._out.put(None)                      # the writer closes the pty when it stops
        if self.on_exit:
            self.on_exit(self)

    def write(self, data):
        """Queue keys for the shell. Never blocks the UI: a separate thread does the writing."""
        if self.alive:
            self._out.put(data if isinstance(data, bytes) else data.encode("utf-8"))

    def _writer(self):
        """The only place that writes to (and finally closes) the pty: the fd number can't be reused
        by another file while keys are still queued for it."""
        try:
            while True:
                data = self._out.get()
                if data is None:
                    return
                view = memoryview(data)
                while view and self.alive:
                    try:
                        n = os.write(self.fd, view)
                        view = view[n:]
                    except InterruptedError:
                        continue
                    except OSError:
                        break
        finally:
            try:
                os.close(self.fd)
            except OSError:
                pass

    def resize(self, cols, rows):
        if (cols, rows) == (self.cols, self.rows) or cols < 10 or rows < 3:
            return
        self.cols, self.rows = cols, rows
        with self.lock:
            resize_screen(self.screen, rows, cols)
            self.dirty = True
        if self.alive:
            try:
                self._winsize(cols, rows)
                os.kill(self.pid, signal.SIGWINCH)
            except OSError:
                pass

    def full_text(self):
        """Everything still in this terminal: the scrollback history and the screen, as plain text."""
        return screen_text(self.screen, self.lock)

    def bracketed_paste(self):
        """True when the program turned on bracketed paste (mode 2004)."""
        return (2004 << 5) in self.screen.mode

    def app_cursor(self):
        """True when the app asked for 'application cursor keys' (DECCKM), e.g. vim, less."""
        # private mode 1 (DECCKM); pyte stores private modes shifted left by 5 and has no constant for it
        return (1 << 5) in self.screen.mode

    def scroll(self, lines):
        with self.lock:
            if lines < 0:
                self.screen.prev_page()
            else:
                self.screen.next_page()
            self.dirty = True

    def kill(self):
        """Force-stop everything in this session (SIGKILL to its process group)."""
        if self.alive:
            self.killed = True
            # the job in front (a program started from the shell has its own process group) ...
            try:
                fg = os.tcgetpgrp(self.fd)
                if fg > 0 and fg != self.pid:
                    os.killpg(fg, signal.SIGKILL)
            except OSError:
                pass
            # ... then the shell / program itself
            for target in (lambda: os.killpg(self.pid, signal.SIGKILL), lambda: os.kill(self.pid, signal.SIGKILL)):
                try:
                    target()
                    break
                except OSError:
                    continue

    def close(self):
        """Hang up the program (like closing a terminal window)."""
        if self.alive:
            try:
                os.killpg(self.pid, signal.SIGHUP)
            except OSError:
                try:
                    os.kill(self.pid, signal.SIGHUP)
                except OSError:
                    pass


class DemoSession:
    """Preview mode (and tests): a fake shell that echoes input, so the terminal UI can be tried
    on any PC. Nothing is executed."""

    def __init__(self, title, command=None, cols=80, rows=24, cwd=None, on_exit=None):
        self.title, self.command, self.cols, self.rows = title, command, cols, rows
        self.lock = threading.Lock()
        self.screen = _screen(cols, rows)
        self.stream = pyte.ByteStream(self.screen)
        self.dirty, self.alive, self.exit_code, self.on_exit = True, True, None, on_exit
        self.line = ""
        self.started = time.time()
        intro = (b"\x1b[1;32mkali@pocketterm\x1b[0m:\x1b[1;34m~\x1b[0m$ " + (command or "").encode() + b"\r\n"
                 if command else b"")
        if command and "install.sh" in command:
            intro += (b"\x1b[97mTapdeck install\x1b[0m\r\n"
                      b"\x1b[97m[\x1b[92m  OK  \x1b[97m]\x1b[0m python3 3.13.7\r\n"
                      b"\x1b[97m[\x1b[92m  OK  \x1b[97m]\x1b[0m all system packages already installed\r\n"
                      b"\x1b[97m[\x1b[92m  OK  \x1b[97m]\x1b[0m terminal emulator (python3-pyte)\r\n"
                      b"\x1b[97m[\x1b[91m FAIL \x1b[97m]\x1b[0m example of a failed check (preview)\r\n"
                      b"\x1b[97m[\x1b[92m SUCCESS \x1b[97m]\x1b[0m Tapdeck is installed.\r\n")
        else:
            P = b"\x1b[1;33mkali@pocketterm\x1b[0m:\x1b[34m~\x1b[0m$ "
            intro += (b"Preview terminal: typing works, commands are not run.\r\n"
                      + P + b"\x1b[32mls\x1b[0m -la Downloads\r\n"
                      b"\x1b[34mdrwxr-xr-x\x1b[0m  kali  4096  \x1b[34mcaptures/\x1b[0m\r\n"
                      b"-rw-r--r--  kali   420  notes.txt\r\n"
                      + P + b"\x1b[4;31mlss\x1b[0m\r\nzsh: command not found: lss\r\n"
                      b"\x1b[97m[\x1b[92m  OK  \x1b[97m]\x1b[0m network-manager\r\n"
                      b"\x1b[97m[\x1b[91m FAIL \x1b[97m]\x1b[0m python3-pyte\r\n")
        self.stream.feed(intro + b"\x1b[1;32mkali@pocketterm\x1b[0m:\x1b[1;34m~\x1b[0m$ ")

    def write(self, data):
        if isinstance(data, str):
            data = data.encode("utf-8")
        with self.lock:
            for b in data:
                c = bytes([b])
                if c == b"\r":
                    self.stream.feed(b"\r\n(preview) " + self.line.encode() + b"\r\n\x1b[1;32mkali@pocketterm"
                                     b"\x1b[0m:\x1b[1;34m~\x1b[0m$ ")
                    self.line = ""
                elif c == b"\x7f":
                    if self.line:
                        self.line = self.line[:-1]
                        self.stream.feed(b"\b \b")
                elif b >= 32:
                    self.line += c.decode("latin-1")
                    self.stream.feed(c)
            self.dirty = True

    def resize(self, cols, rows):
        if (cols, rows) != (self.cols, self.rows) and cols >= 10 and rows >= 3:
            self.cols, self.rows = cols, rows
            with self.lock:
                resize_screen(self.screen, rows, cols)
                self.dirty = True

    def full_text(self):
        return screen_text(self.screen, getattr(self, "lock", None))

    def bracketed_paste(self):
        return False

    def app_cursor(self):
        return False

    def scroll(self, lines):
        with self.lock:
            (self.screen.prev_page if lines < 0 else self.screen.next_page)()
            self.dirty = True

    def kill(self):
        self.close()

    def close(self):
        self.alive = False
        self.exit_code = 0
        self.dirty = True
        if self.on_exit:
            self.on_exit(self)


# ---------------------------------------------------------------- keys -> bytes
SPECIAL = {
    "Return": b"\r", "KP_Enter": b"\r", "BackSpace": b"\x7f", "Tab": b"\t", "Escape": b"\x1b",
    "Delete": b"\x1b[3~", "Insert": b"\x1b[2~", "Prior": b"\x1b[5~", "Next": b"\x1b[6~",
    "ISO_Left_Tab": b"\x1b[Z", "KP_Prior": b"\x1b[5~", "KP_Next": b"\x1b[6~",
    "KP_Delete": b"\x1b[3~", "KP_Insert": b"\x1b[2~",
    "F1": b"\x1bOP", "F2": b"\x1bOQ", "F3": b"\x1bOR", "F4": b"\x1bOS", "F5": b"\x1b[15~", "F6": b"\x1b[17~",
    "F7": b"\x1b[18~", "F8": b"\x1b[19~", "F9": b"\x1b[20~", "F10": b"\x1b[21~", "F11": b"\x1b[23~", "F12": b"\x1b[24~",
}
ARROWS = {"Up": "A", "Down": "B", "Right": "C", "Left": "D", "Home": "H", "End": "F",
          "KP_Up": "A", "KP_Down": "B", "KP_Right": "C", "KP_Left": "D", "KP_Home": "H", "KP_End": "F"}


def on_input_line(screen):
    """A shell (or another line editor) waits for input right now, so arrow keys and backspace edit its
    line. Only line editors ask for bracketed paste while they wait; full-screen programs also switch to
    the alternate screen."""
    mode = screen.mode
    if (2004 << 5) not in mode or any((m << 5) in mode for m in (47, 1047, 1049)):
        return False
    return not getattr(getattr(screen, "history", None), "bottom", None)      # scrolled back: not the live line


def replace_keys(screen, start, end, app_cursor=False):
    """The key presses that delete the marked cells (row, column; both included) from the line being typed
    and leave the cursor there. None when they are not part of that line (program output, for example)."""
    if not on_input_line(screen):
        return None
    cols, cy, cx = screen.columns, screen.cursor.y, min(screen.cursor.x, screen.columns)

    def cell(y, x):
        return screen.buffer[y][x].data

    def filled(y):                                     # the line goes on in the next row
        return cell(y, cols - 1) != " "
    first = last = cy
    while first > 0 and filled(first - 1):
        first -= 1
    while last < screen.lines - 1 and filled(last):
        last += 1
    (r1, c1), (r2, c2) = sorted((start, end))
    if r1 < first or r2 > last:
        return None
    cells = [(y, x) for y in range(first, last + 1) for x in range(cols)]
    a, b, cur = ((y - first) * cols + x for y, x in ((r1, c1), (r2, c2), (cy, cx)))
    typed = max([i for i, (y, x) in enumerate(cells) if cell(y, x) != " "] + [cur - 1]) + 1
    b = min(b + 1, typed)                              # not behind the end of the text
    if b <= a:
        return None
    count = lambda i, j: sum(1 for y, x in cells[i:j] if cell(y, x) != "")  # noqa: E731  (wide letters: 2 cells)
    arrow = key_bytes("Right" if b > cur else "Left", "", app_cursor=app_cursor)
    return arrow * count(min(cur, b), max(cur, b)) + b"\x7f" * count(a, b)


def paste_bytes(text, bracketed):
    """Clipboard text the way a terminal hands it over. In bracketed paste the shell shows it and waits for
    Enter; an end mark hidden in the text must not end that early (the rest would run at once)."""
    text = text.replace("\r\n", "\n")
    if bracketed:
        while "\x1b[201~" in text or "\x1b[200~" in text:
            text = text.replace("\x1b[201~", "").replace("\x1b[200~", "")
        return b"\x1b[200~" + text.encode("utf-8") + b"\x1b[201~"
    return text.replace("\n", "\r").encode("utf-8")


def key_bytes(keysym, char, ctrl=False, alt=False, app_cursor=False):
    """Bytes a terminal sends for a key press."""
    if keysym in ARROWS:
        mod = 1 + (2 if alt else 0) + (4 if ctrl else 0)
        if mod > 1:                                   # xterm: Ctrl+Left = ESC[1;5D, Alt+Up = ESC[1;3A
            return b"\x1b[1;%d%s" % (mod, ARROWS[keysym].encode())
        return (b"\x1bO" if app_cursor else b"\x1b[") + ARROWS[keysym].encode()
    if keysym in SPECIAL:
        out = SPECIAL[keysym]
    elif ctrl and char and len(char) == 1 and (char.isalpha() or char in "@[\\]^_ "):
        out = bytes([ord(char.upper()) & 0x1F]) if char != " " else b"\x00"
    elif ctrl and keysym and len(keysym) == 1 and keysym.isalpha():
        out = bytes([ord(keysym.upper()) & 0x1F])
    elif char:
        out = char.encode("utf-8")
    else:
        return b""
    return b"\x1b" + out if alt else out
