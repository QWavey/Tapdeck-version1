"""Desktop settings Tapdeck changes only while it runs (the power button, the desktop's own screen saver).

A tiny shell process waits next to Tapdeck. It puts everything back as soon as Tapdeck is gone, also when
Tapdeck crashed or was killed, so the desktop never stays changed without Tapdeck.
"""
import json
import os
import shlex
import shutil
import subprocess
import time

from .privileged import run_user

STATE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "tapdeck", "desktop-before.json")


# ---------------------------------------------------------------- one desktop setting
class GSetting:
    """GNOME: gsettings SCHEMA KEY"""

    def __init__(self, schema, key):
        self.schema, self.key = schema, key
        self.id = f"gsettings {schema} {key}"

    def read(self):
        if not shutil.which("gsettings"):
            return None
        rc, out = run_user(["gsettings", "get", self.schema, self.key], timeout=5)
        return out.strip() if rc == 0 else None

    def write(self, value):
        return ["gsettings", "set", self.schema, self.key, value]


class XfSetting:
    """XFCE: xfconf-query -c CHANNEL -p PROPERTY"""

    def __init__(self, channel, prop, kind):
        self.channel, self.prop, self.kind = channel, prop, kind
        self.id = f"xfconf {channel} {prop}"

    def read(self):
        if not shutil.which("xfconf-query"):
            return None
        rc, out = run_user(["xfconf-query", "-c", self.channel, "-p", self.prop], timeout=5)
        return out.strip() if rc == 0 else ""            # "" = not set

    def write(self, value):
        base = ["xfconf-query", "-c", self.channel, "-p", self.prop]
        return base + (["-r"] if value == "" else ["-n", "-t", self.kind, "-s", value])


class KSetting:
    """KDE: a key in a config file, e.g. powerdevilrc [AC][SuspendAndShutdown] PowerButtonAction"""

    def __init__(self, file, groups, key):
        self.where = ["--file", file] + [x for g in groups for x in ("--group", g)] + ["--key", key]
        self.id = f"kconfig {file} {'/'.join(groups)} {key}"

    def read(self):
        tool = shutil.which("kreadconfig6") or shutil.which("kreadconfig5")
        if not tool:
            return None
        rc, out = run_user([tool] + self.where, timeout=5)
        return out.strip() if rc == 0 else None

    def write(self, value):
        tool = "kwriteconfig6" if shutil.which("kwriteconfig6") else "kwriteconfig5"
        return [tool] + self.where + (["--delete"] if value == "" else [value])


# ---------------------------------------------------------------- the guard
class Guard:
    """take({setting: value}) changes settings; release() (or Tapdeck's end) puts the old values back."""

    def __init__(self, state=STATE):
        self.state, self.proc = state, None
        self.before = {}            # id -> [setting's write command for the old value]
        self.inhibit = None         # what logind must leave to us, e.g. "handle-power-key"
        self.after = []             # extra commands to run after restoring

    def _load(self):
        """Old values a crashed or killed Tapdeck did not get to put back (e.g. the battery ran empty)."""
        try:
            with open(self.state, encoding="utf-8") as fh:
                d = json.load(fh)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def wait_for_old(self, seconds=3.0):
        """A Tapdeck that was just closed (restart, update) may still be restoring: let it finish first."""
        end = time.monotonic() + seconds
        while os.path.exists(self.state) and time.monotonic() < end:
            pid = self._load().get("pid")
            try:
                os.kill(int(pid), 0)
            except (OSError, TypeError, ValueError):
                return
            time.sleep(0.05)

    def take(self, wanted, inhibit=None, after=()):
        """wanted: {setting: value}. Values already remembered are never overwritten by our own.
        Returns the ids that were changed. Blocks; call it from a worker thread."""
        if self.proc is None:
            self.wait_for_old()
            self.before = self._load().get("before") or {}
        changed, todo = [], []
        for st, value in wanted.items():
            now = st.read()
            if now is None:
                continue
            if st.id not in self.before:
                self.before[st.id] = st.write(now)
            if now != value:
                todo.append(st.write(value))
            changed.append(st.id)
        if inhibit:
            self.inhibit = inhibit
        for cmd in after:
            if list(cmd) not in self.after:
                self.after.append(list(cmd))
        self._watch()                       # first the one who restores, then the change
        for cmd in todo:
            run_user(cmd, timeout=6)
        return changed

    def give_back(self, ids):
        """Restore only these settings now (e.g. the user switched the feature off)."""
        for i in ids:
            cmd = self.before.pop(i, None)
            if cmd:
                run_user(cmd, timeout=6)
        self._watch()

    def script(self):
        cmds = [shlex.join(c) + " >/dev/null 2>&1" for c in list(self.before.values()) + self.after]
        return "\n".join(['r=$(cat)', '[ "$r" = keep ] && exit 0'] + cmds + ["rm -f " + shlex.quote(self.state)])

    def _watch(self):
        """(Re)start the waiting process with the present list."""
        old, self.proc = self.proc, None
        if self.before or self.after or self.inhibit:
            argv = ["sh", "-c", self.script()]
            if self.inhibit and shutil.which("systemd-inhibit") and os.path.isdir("/run/systemd/system"):
                argv = ["systemd-inhibit", "--what=" + self.inhibit, "--who=Tapdeck", "--mode=block",
                        "--why=Tapdeck asks what to do"] + argv
            try:
                self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError:
                self.proc = None
            if self.proc:
                os.makedirs(os.path.dirname(self.state), exist_ok=True)
                tmp = self.state + ".new"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump({"pid": self.proc.pid, "before": self.before}, fh)
                os.replace(tmp, self.state)
        if old is not None:
            self._end(old, b"keep")

    @staticmethod
    def _end(proc, word=b""):
        try:
            proc.stdin.write(word)
            proc.stdin.close()
        except OSError:
            pass

    def release(self, wait=0.0):
        """Tapdeck closes: the process puts everything back by itself."""
        proc, self.proc = self.proc, None
        if proc is None:
            return
        self._end(proc)
        if wait:
            try:
                proc.wait(timeout=wait)
            except subprocess.TimeoutExpired:
                pass
