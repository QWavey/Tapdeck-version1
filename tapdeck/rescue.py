"""When Tapdeck hangs: Ctrl+Alt+R (a desktop shortcut, so it works even when Tapdeck's own window
is frozen) runs `tapdeck --restart`, which ends the running Tapdeck and starts a fresh one.
A watchdog thread also restarts Tapdeck by itself when its window stops responding for a while."""
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time

COMBO_LABEL = "Ctrl+Alt+R"
GNOME_BINDING = "<Primary><Alt>r"
GNOME_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/tapdeck-restart/"
HANG_SECONDS = 30


def _runtime_dir():
    return os.environ.get("XDG_RUNTIME_DIR") or os.path.join(os.path.expanduser("~"), ".cache", "tapdeck")


def pid_file():
    return os.path.join(_runtime_dir(), "tapdeck.pid")


_lock_fh = []


def claim_single_instance():
    """Take an exclusive lock on the pid file (released automatically when this process ends).
    If another Tapdeck holds it, end that one first: there must be only one full-screen Tapdeck."""
    try:
        import fcntl
    except ImportError:
        return
    os.makedirs(_runtime_dir(), exist_ok=True)
    try:
        # started from a Tapdeck terminal: when the old Tapdeck closes that terminal, its hang-up
        # signal must not end this new one
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
    except (ValueError, OSError):
        pass
    fh = open(pid_file(), "a+")
    deadline = time.monotonic() + 6
    ended = False
    while True:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            if not ended:
                _end(_read_pid())                  # an older Tapdeck still runs: replace it
                ended = True
            if time.monotonic() > deadline:
                fh.close()
                try:
                    # a handler instead of "ignore": programs started from now on don't inherit it
                    signal.signal(signal.SIGHUP, lambda *_a: None)
                except (ValueError, OSError):
                    pass
                return                             # never hang the start-up on this
            time.sleep(0.2)
    fh.seek(0)
    fh.truncate()
    fh.write(str(os.getpid()))
    fh.flush()
    _lock_fh.append(fh)                           # keep it open (and locked) for the whole run
    try:
        # back to normal: ignoring SIGHUP was only needed while the old Tapdeck closed; programs
        # started from now on (shells in terminal tabs) inherit this and must be hang-up-able
        signal.signal(signal.SIGHUP, signal.SIG_DFL)
    except (ValueError, OSError):
        pass


def write_pid():
    claim_single_instance()


def remove_pid():
    """Empty the pid file on quit. Never delete it: a Tapdeck that is starting may already hold it
    open (waiting for our lock), and would then write its pid into a deleted file."""
    try:
        if _read_pid() == os.getpid():
            with open(pid_file(), "r+") as fh:
                fh.truncate(0)
    except OSError:
        pass


def _read_pid():
    try:
        with open(pid_file()) as fh:
            return int(fh.read().strip() or 0)
    except (OSError, ValueError):
        return 0


def _is_tapdeck(pid):
    """True only for a running Tapdeck (pids get reused: never kill anything else).
    Matches `python -m tapdeck` or the `tapdeck` launcher, not any command that mentions the word."""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            argv = [a.decode("utf-8", "replace") for a in fh.read().split(b"\0") if a]
    except OSError:
        return False
    if "--restart" in argv or "--doctor" in argv:
        return False
    for i, a in enumerate(argv[:3]):
        if a == "-m" and i + 1 < len(argv) and argv[i + 1] == "tapdeck":
            return True
        if os.path.basename(a) == "tapdeck":
            return True
    return False


def _running_holder():
    """The pid of a Tapdeck that really holds the instance lock, else 0 (stale pid file)."""
    try:
        import fcntl
        with open(pid_file(), "a+") as fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh, fcntl.LOCK_UN)
                return 0                          # nobody holds it: no Tapdeck is running
            except OSError:
                return _read_pid()
    except (ImportError, OSError):
        return _read_pid()


def _end(pid):
    if not pid or pid == os.getpid() or not _alive(pid) or not _is_tapdeck(pid):
        return
    for sig, wait in ((signal.SIGTERM, 2.0), (signal.SIGKILL, 1.0)):
        try:
            os.kill(pid, sig)
        except OSError:
            return
        end = time.monotonic() + wait
        while time.monotonic() < end and _alive(pid):
            time.sleep(0.1)
        if not _alive(pid):
            return


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def restart_command(extra_args=()):
    """How to start Tapdeck again: the installed launcher, else this Python with -m tapdeck."""
    launcher = shutil.which("tapdeck") or os.path.expanduser("~/.local/bin/tapdeck")
    if os.path.isfile(launcher) and os.access(launcher, os.X_OK):
        return [launcher] + list(extra_args)
    return [sys.executable, "-m", "tapdeck"] + list(extra_args)


def restart_running(extra_args=None):
    """`tapdeck --restart`: stop the running Tapdeck (if any) and start a new one, detached."""
    if extra_args is None:
        extra_args = [a for a in sys.argv[1:] if a in ("--windowed", "--fullscreen")]
    try:
        signal.signal(signal.SIGHUP, signal.SIG_IGN)       # typed in a Tapdeck terminal: survive its end
    except (ValueError, OSError):
        pass
    holder = _running_holder()
    from .cover import lock_file
    if holder and holder != os.getpid() and os.path.exists(lock_file()):
        return                       # locked: the key must not take the lock away for a moment (one that hangs restarts itself)
    _end(holder)
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    subprocess.Popen(restart_command(extra_args), cwd=here, start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ------------------------------------------------------------ the desktop shortcut
def _cmd():
    """The shortcut's command. Desktops run it from $HOME: change to Tapdeck's folder first, so
    `python -m tapdeck` also works for a checkout without the launcher."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    inner = "cd " + shlex.quote(here) + " && exec " + " ".join(shlex.quote(a) for a in restart_command(["--restart"]))
    return "sh -c " + shlex.quote(inner)


def _desktop_exec(args):
    """Exec= value with the double-quote rules of the .desktop spec."""
    out = []
    for a in args:
        if any(c in a for c in ' \t"\'\\$`'):
            a = '"' + a.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$") + '"'
        out.append(a)
    return " ".join(out)


def install_shortcut(run=None):
    """Register Ctrl+Alt+R with the desktop (GNOME, XFCE, KDE). Returns (ok, message). Idempotent."""
    from .privileged import run_user
    run = run or run_user
    d = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    cmd = _cmd()
    if "GNOME" in d or "UNITY" in d or "BUDGIE" in d:
        if not shutil.which("gsettings"):
            return False, "gsettings missing"
        schema = "org.gnome.settings-daemon.plugins.media-keys"
        try:
            r = subprocess.run(["gsettings", "get", schema, "custom-keybindings"], capture_output=True, text=True,
                               timeout=5)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)[-80:]
        if r.returncode != 0:
            return False, r.stderr.strip()[-80:]
        import re
        paths = re.findall(r"'([^']+)'", r.stdout)              # stdout only: warnings can't sneak in
        if GNOME_PATH not in paths:
            paths.append(GNOME_PATH)
            rc, out = run(["gsettings", "set", schema, "custom-keybindings",
                           "[" + ", ".join(f"'{p}'" for p in paths) + "]"], timeout=5)
            if rc != 0:
                return False, out.strip()[-80:]
        rel = f"{schema}.custom-keybinding:{GNOME_PATH}"
        for key, val in (("name", "Restart Tapdeck"), ("command", cmd), ("binding", GNOME_BINDING)):
            rc, out = run(["gsettings", "set", rel, key, val], timeout=5)
            if rc != 0:
                return False, out.strip()[-80:]
        return True, "GNOME shortcut set"
    if "XFCE" in d:
        if not shutil.which("xfconf-query"):
            return False, "xfconf-query missing"
        rc, out = run(["xfconf-query", "-c", "xfce4-keyboard-shortcuts", "-p", "/commands/custom/<Primary><Alt>r",
                       "-n", "-t", "string", "-s", cmd], timeout=5)
        return rc == 0, "XFCE shortcut set" if rc == 0 else out.strip()[-80:]
    if "KDE" in d:
        # a hidden menu entry plus its global shortcut in kglobalshortcutsrc (Plasma 5 and 6 layouts)
        apps = os.path.expanduser("~/.local/share/applications")
        os.makedirs(apps, exist_ok=True)
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(apps, "tapdeck-restart.desktop"), "w", encoding="utf-8") as fh:
            fh.write("[Desktop Entry]\nType=Application\nName=Restart Tapdeck\nExec=" +
                     _desktop_exec(restart_command(["--restart"])) + "\nPath=" + here +
                     "\nIcon=tapdeck\nNoDisplay=true\nX-KDE-Shortcuts=Ctrl+Alt+R\n")
        tool = shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")
        if tool:
            base = [tool, "--file", "kglobalshortcutsrc"]
            run(base + ["--group", "services", "--group", "tapdeck-restart.desktop", "--key", "_launch",
                        "Ctrl+Alt+R"], timeout=5)                                     # Plasma 6
            run(base + ["--group", "tapdeck-restart.desktop", "--key", "_launch",
                        "Ctrl+Alt+R,none,Restart Tapdeck"], timeout=5)                # Plasma 5
            run(base + ["--group", "tapdeck-restart.desktop", "--key", "_k_friendly_name",
                        "Restart Tapdeck"], timeout=5)
        for t in ("kbuildsycoca6", "kbuildsycoca5"):
            if shutil.which(t):
                run([t], timeout=30)
                break
        return True, "KDE shortcut set (works after the next login)"
    return False, "unknown desktop"


# ------------------------------------------------------------ hang watchdog
class Watchdog:
    """The Tk loop bumps `beat()` every second; if it stops for HANG_SECONDS while the window
    exists, Tapdeck restarts itself (a frozen launcher is worse than a restarted one)."""

    def __init__(self, on_hang, seconds=HANG_SECONDS):
        self.on_hang, self.seconds = on_hang, seconds
        self.last = time.monotonic()
        self.paused_until = 0.0
        self._stop = threading.Event()

    def beat(self):
        self.last = time.monotonic()

    def pause(self, seconds):
        """Known long blocking work on the UI thread (none expected; kept for safety)."""
        self.paused_until = time.monotonic() + seconds

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.wait(2.0):
            now = time.monotonic()
            if now > self.paused_until and now - self.last > self.seconds:
                self._stop.set()
                self.on_hang()
