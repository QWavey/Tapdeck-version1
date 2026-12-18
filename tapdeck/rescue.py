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


def write_pid():
    try:
        os.makedirs(_runtime_dir(), exist_ok=True)
        with open(pid_file(), "w") as fh:
            fh.write(str(os.getpid()))
    except OSError:
        pass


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


def restart_running(extra_args=()):
    """`tapdeck --restart`: stop the running Tapdeck (if any) and start a new one, detached."""
    pid = None
    try:
        with open(pid_file()) as fh:
            pid = int(fh.read().strip())
    except (OSError, ValueError):
        pass
    if pid and pid != os.getpid() and _alive(pid):
        for sig, wait in ((signal.SIGTERM, 2.0), (signal.SIGKILL, 1.0)):
            try:
                os.kill(pid, sig)
            except OSError:
                break
            end = time.monotonic() + wait
            while time.monotonic() < end and _alive(pid):
                time.sleep(0.1)
            if not _alive(pid):
                break
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    subprocess.Popen(restart_command(extra_args), cwd=here, start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ------------------------------------------------------------ the desktop shortcut
def _cmd():
    return " ".join(shlex.quote(a) for a in restart_command(["--restart"]))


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
        rc, out = run(["gsettings", "get", schema, "custom-keybindings"], timeout=5)
        if rc != 0:
            return False, out.strip()[-80:]
        import re
        paths = re.findall(r"'([^']+)'", out)
        if GNOME_PATH not in paths:
            paths.append(GNOME_PATH)
            run(["gsettings", "set", schema, "custom-keybindings", "[" + ", ".join(f"'{p}'" for p in paths) + "]"],
                timeout=5)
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
        # a menu entry with a global shortcut; KDE picks it up after rebuilding its menu cache
        apps = os.path.expanduser("~/.local/share/applications")
        os.makedirs(apps, exist_ok=True)
        with open(os.path.join(apps, "tapdeck-restart.desktop"), "w", encoding="utf-8") as fh:
            fh.write("[Desktop Entry]\nType=Application\nName=Restart Tapdeck\nExec=" + cmd +
                     "\nIcon=tapdeck\nNoDisplay=true\nX-KDE-Shortcuts=Ctrl+Alt+R\n")
        for tool in ("kbuildsycoca6", "kbuildsycoca5"):
            if shutil.which(tool):
                run([tool], timeout=30)
                break
        return True, "KDE shortcut set (after the next login if it doesn't work yet)"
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
