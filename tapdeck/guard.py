"""Desktop settings Tapdeck changes only while it runs (the power button, the desktop's own screen saver).

A tiny shell process waits next to Tapdeck. It puts everything back as soon as Tapdeck is gone, also when
Tapdeck crashed or was killed, so the desktop never stays changed without Tapdeck.

After a power cut nobody is left to do that. So the same commands also wait on the disk, and an autostart entry
runs them at the next login, with or without Tapdeck. A lock belongs to whoever changes or restores: the entry
does nothing while a Tapdeck has it, and a Tapdeck that starts meanwhile waits until the entry is done.
"""
import json
import os
import re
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


class GnomeExtension:
    """GNOME: one shell extension, "on" or "off". Off puts it on the list of disabled ones, which GNOME reads
    at once and which counts more than every other list; your own list of enabled extensions stays as it is."""
    KIND = "gnome-extension "
    LIST = "org.gnome.shell disabled-extensions"

    def __init__(self, uuid):
        if not re.fullmatch(r"[\w.@+-]+", uuid):         # it becomes part of a shell script
            raise ValueError("bad extension name")
        self.uuid, self.id = uuid, self.KIND + uuid

    def read(self):
        rc, out = run_user(["gnome-extensions", "list", "--enabled"], timeout=8)
        return None if rc != 0 else "on" if self.uuid in out.split() else "off"

    def write(self, value):
        # gsettings, not `gnome-extensions`: this also works while GNOME itself is ending (logout)
        name = f"'{self.uuid}'"
        change = (f'case "$l" in *"{name}"*) exit 0;; *"[]") l="[{name}]";; *) l="${{l%]}}, {name}]";; esac'
                  if value == "off" else f'l=$(printf %s "$l" | sed "s/{name}, //; s/, {name}//; s/{name}//")')
        # read again: gsettings says "done" even when it could not save (at logout), and the dock must come back
        check = "" if value == "off" else f'\ncase "$(gsettings get {self.LIST})" in *"{name}"*) exit 1;; esac'
        return ["sh", "-c", f'l=$(gsettings get {self.LIST}) || exit 1\n{change}\ngsettings set {self.LIST} "$l"{check}']


class XfSetting:
    """XFCE: xfconf-query -c CHANNEL -p PROPERTY"""

    def __init__(self, channel, prop, kind):
        self.channel, self.prop, self.kind = channel, prop, kind
        self.id = f"xfconf {channel} {prop}"

    def read(self):
        if not shutil.which("xfconf-query"):
            return None
        rc, out = run_user(["xfconf-query", "-c", self.channel, "-p", self.prop], timeout=5)
        if rc == 0:
            return out.strip()
        return "" if "does not exist" in out else None    # "" = not set; anything else: hands off

    def write(self, value):
        base = ["xfconf-query", "-c", self.channel, "-p", self.prop]
        return base + (["-r"] if value == "" else ["-n", "-t", self.kind, "-s", value])


class XBlank:
    """X11: the X server's own screen saver and screen-off timer (xset), as one value."""
    id = "xset"
    OFF = "0 0 no 0 0 0 off"          # timeout, cycle, blank, standby, suspend, off, enabled

    def read(self):
        if os.environ.get("XDG_SESSION_TYPE") == "wayland" or not os.environ.get("DISPLAY") or not shutil.which("xset"):
            return None
        rc, out = run_user(["xset", "q"], timeout=5)
        s = re.search(r"timeout:\s*(\d+)\s+cycle:\s*(\d+)", out)
        if rc != 0 or not s:
            return None
        d = re.search(r"Standby:\s*(\d+)\s+Suspend:\s*(\d+)\s+Off:\s*(\d+)", out)
        blank = re.search(r"prefer blanking:\s*(yes|no)", out)
        return " ".join([*s.groups(), blank.group(1) if blank else "yes", *(d.groups() if d else "000"),
                         "on" if "DPMS is Enabled" in out else "off"])

    def write(self, value):
        t, c, blank, a, b, o, on = value.split()
        return ["sh", "-c", f"xset s {t} {c}; xset s {'blank' if blank == 'yes' else 'noblank'}; "
                            f"xset dpms {a} {b} {o}; xset {'+' if on == 'on' else '-'}dpms; true"]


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
        base = os.path.splitext(state)[0]
        self.restore, self.login, self.lock_file = base + ".sh", base + ".desktop", base + ".lock"
        if state == STATE:
            self.login = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                                      "autostart", "tapdeck-settings-restore.desktop")
            self.lock_file = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or os.path.dirname(state), "tapdeck-settings.lock")
        self.lock = None            # the open lock file; the waiting process holds it too
        self.before = {}            # id -> [setting's write command for the old value]
        self.inhibit = None         # what logind must leave to us, e.g. "handle-power-key"
        self.after = []             # extra commands to run after restoring
        self.closed = False         # Tapdeck is closing: change nothing any more

    def _load(self):
        """Old values a crashed or killed Tapdeck did not get to put back (e.g. the battery ran empty)."""
        try:
            with open(self.state, encoding="utf-8") as fh:
                d = json.load(fh)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _begin(self):
        """Before the first change: wait for whoever still restores, then know what they could not put back."""
        try:
            import fcntl
            os.makedirs(os.path.dirname(self.lock_file), exist_ok=True)
            fh = None if self.lock else open(self.lock_file, "a")
        except (ImportError, OSError):
            fh = None
        end = time.monotonic() + 20
        while fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.lock = fh
                break
            except OSError:
                if time.monotonic() > end:              # something hangs there: go on without
                    fh.close()
                    break
                time.sleep(0.1)
        self.wait_for_old()                             # (a Tapdeck before 1.15 had no lock)
        self.before = self._load().get("before") or {}

    def _unlock(self):
        if self.lock:
            self.lock.close()
            self.lock = None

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
            self._begin()
        changed, todo = [], []
        if self.closed:
            return changed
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
            if self.closed:
                break
            run_user(cmd, timeout=6)
        return changed

    def give_back(self, ids=(), kind=None):
        """Restore only these settings now (e.g. the user switched the feature off), and all whose id starts
        with `kind`."""
        if self.proc is None and not self.before:       # what a crashed Tapdeck or a power cut left
            self._begin()
        for i in [*ids, *(i for i in self.before if kind and i.startswith(kind))]:
            cmd = self.before.get(i)
            if cmd and run_user(cmd, timeout=6)[0] == 0:
                self.before.pop(i, None)                # (one that failed is tried again at the end)
        self._watch()

    def script(self):
        # At logout or power off everything gets a TERM at the same moment: ignore it and finish. When a
        # value could not be put back any more, the files stay: the next login or the next Tapdeck does it.
        return "\n".join(["trap '' TERM HUP INT", "r=$(cat)", '[ "$r" = keep ] && exit 0', self._put_all_back()])

    def _put_all_back(self):
        return "\n".join(["ok=1"] + [line for c in self.before.values() for line in self._put_back(c)]
                         + [shlex.join(c) + " >/dev/null 2>&1" for c in self.after]
                         + ["[ $ok = 1 ] && rm -f " + shlex.join([self.login, self.restore, self.state])])

    def _for_next_login(self):
        """On the disk before anything is changed: what the next login has to do after a power cut."""
        # (again after a moment: right after login the desktop may not answer yet)
        self._write(self.restore, "#!/bin/sh\n# Tapdeck changed these settings while it ran. This puts them back, then "
                    f"deletes itself.\nfor try in 1 2 3; do\n{self._put_all_back()}\n[ $ok = 1 ] && exit 0\nsleep 2\ndone\nexit 1\n")
        self._write(self.login, "[Desktop Entry]\nType=Application\nName=Put the desktop's settings back after Tapdeck\n"
                    f'Exec=flock -n "{self.lock_file}" sh "{self.restore}"\nNoDisplay=true\n')

    @staticmethod
    def _write(path, text):
        try:
            with open(path, encoding="utf-8") as fh:
                if fh.read() == text:
                    return
        except (OSError, ValueError):
            pass
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".new", "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())                       # (a power cut right after this)
        os.replace(path + ".new", path)

    @staticmethod
    def _put_back(cmd):
        """gsettings says "done" even when it could not save (at logout): read it again. A setting that is gone
        (its program was removed) counts as done, or the others would be put back at every login for ever."""
        if cmd[:2] == ["gsettings", "set"] and len(cmd) == 5:
            schema, key, value = map(shlex.quote, cmd[2:])
            yield f"if gsettings range {schema} {key} >/dev/null 2>&1; then"
            yield shlex.join(cmd) + " >/dev/null 2>&1"
            yield f'[ "$(gsettings get {schema} {key} 2>/dev/null)" = {value} ] || ok=0'
            yield "fi"
        else:
            yield shlex.join(cmd) + " >/dev/null 2>&1 || ok=0"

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
                                             stderr=subprocess.DEVNULL, start_new_session=True,
                                             pass_fds=(self.lock.fileno(),) if self.lock else ())
            except OSError:
                self.proc = None
            if self.proc:
                self._write(self.state, json.dumps({"pid": self.proc.pid, "before": self.before}))
                try:
                    if self.before:
                        self._for_next_login()
                except OSError:                     # (no autostart folder of ours: then the next Tapdeck does it)
                    pass
        if not self.before:                         # everything is given back: forget the old values
            for path in (self.login, self.restore) + (() if self.proc else (self.state,)):
                try:
                    os.remove(path)
                except OSError:
                    pass
        if old is not None:
            self._end(old, b"keep")
        if self.proc is None:
            self._unlock()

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
        self._unlock()                                  # (the process still has it, until it is done)
        if proc is None:
            return
        self._end(proc)
        if wait:
            try:
                proc.wait(timeout=wait)
            except subprocess.TimeoutExpired:
                pass
