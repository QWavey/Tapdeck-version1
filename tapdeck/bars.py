"""KDE and XFCE: the desktop's panels hide themselves while Tapdeck runs in on-top mode.
(GNOME has no setting for that; there the bundled extension does it, see startup.py.)

Both desktops save the change, so it has to be undone whatever happens to Tapdeck:
- a small shell process waits on a pipe that only Tapdeck holds open. Closed, crashed, killed or
  restarted, the pipe ends and the shell runs the restore script;
- the script stays on disk until it worked. After a power cut, an autostart entry (or the next
  Tapdeck) runs it."""
import os
import re
import shlex
import shutil
import subprocess
import time

from .privileged import run_user

XFCE_HIDE = "2"        # xfce4-panel, autohide-behavior: 0 never, 1 when windows overlap, 2 always
_held = {}             # the running watcher: {"pipe": fd, "proc": Popen}


def _plasma():
    tool = shutil.which("qdbus6") or shutil.which("qdbus")
    return [tool, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript"] if tool else None


def _kde_plan():
    call = _plasma()
    if not call:
        return [], []
    rc, out = run_user(call + ["panels().forEach(p => print(p.id + '=' + p.hiding + ';'))"], timeout=8)
    panels = [(i, h) for i, h in re.findall(r"(\d+)=(\w+);", out) if h != "autohide"] if rc == 0 else []

    def hide(panel, how):
        return shlex.join(call + [f"var p = panelById({panel}); if (p) p.hiding = '{how}'"])
    return [hide(i, "autohide") for i, _ in panels], [hide(i, h) for i, h in panels]


def _xfce_plan():
    if not shutil.which("xfconf-query"):
        return [], []
    base = ["xfconf-query", "-c", "xfce4-panel"]
    rc, out = run_user(base + ["-l"], timeout=8)
    take, restore = [], []
    for name in sorted(set(re.findall(r"^/panels/(panel-\d+)/", out, re.M))) if rc == 0 else []:
        prop = f"/panels/{name}/autohide-behavior"
        rc, old = run_user(base + ["-p", prop], timeout=5)
        old = old.strip() if rc == 0 and old.strip().isdigit() else "0"       # never set: 0 is the default
        if old != XFCE_HIDE:
            def put(value):
                return shlex.join(base + ["-p", prop, "-n", "-t", "uint", "-s", value])
            take.append(put(XFCE_HIDE))
            restore.append(put(old))
    return take, restore


def plan():
    """(take_over, restore): two lists of shell commands for the running desktop, made from how its
    panels are set right now. Both are empty where there is nothing to do."""
    d = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    return _kde_plan() if "KDE" in d else _xfce_plan() if "XFCE" in d else ([], [])


WINDOW_KEYS = "xfconf xfce4-keyboard-shortcuts "


def on_xfce():
    return "XFCE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


def window_keys():
    """XFCE: {setting: value} that switches Alt+Tab and Super+Tab off (guard.py puts them back). KDE keeps its
    keys where a change only counts after the next login, so there they stay."""
    if not on_xfce() or not shutil.which("xfconf-query"):
        return {}
    from .guard import XfSetting
    rc, out = run_user(["xfconf-query", "-c", "xfce4-keyboard-shortcuts", "-p", "/xfwm4/custom", "-l", "-v"], timeout=8)
    keys = re.findall(r"^(/xfwm4/custom/\S+)\s+(?:cycle_(?:reverse_)?windows_key|switch_(?:window|application)_key)\s*$",
                      out, re.M) if rc == 0 else []
    return {XfSetting("xfce4-keyboard-shortcuts", k, "string"): "none" for k in keys}


# ------------------------------------------------------------ doing it
def _paths():
    base = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "tapdeck")
    conf = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return (os.path.join(base, "bars-restore.sh"), os.path.join(base, "bars.lock"),
            os.path.join(conf, "autostart", "tapdeck-bars-restore.desktop"))


def restore_script(commands, *files):
    """Runs all commands, again after a moment if one fails (at login the panel may not be up yet),
    and removes `files` once everything worked."""
    return ("#!/bin/sh\n# Tapdeck hid the desktop's panels. This brings them back, then deletes itself.\n"
            "for try in 1 2 3 4 5; do\n  ok=1\n"
            + "".join(f"  {c} >/dev/null 2>&1 || ok=0\n" for c in commands)
            + f"  [ $ok = 1 ] && {{ rm -f {shlex.join(files)}; exit 0; }}\n  sleep 3\ndone\nexit 1\n")


def _lock(path, seconds=20):
    """The lock belongs to whoever still has to restore: an earlier Tapdeck's watcher finishes first."""
    import fcntl
    fh = open(path, "a")
    end = time.monotonic() + seconds
    while True:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fh
        except OSError:
            if time.monotonic() > end:
                fh.close()
                return None
            time.sleep(0.2)


def take_over(tries=10):
    """Hide the panels until give_back() or the end of this process. True when they are hidden."""
    d = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    if _held or os.name != "posix" or not ("KDE" in d or "XFCE" in d):
        return bool(_held)
    script, lock, autostart = _paths()
    os.makedirs(os.path.dirname(script), exist_ok=True)
    fh = _lock(lock)
    if fh is None:
        return False
    with fh:
        # left over from a power cut: go back first, or "hidden" would be taken for the user's setting
        if os.path.exists(script) and run_user(["sh", script], timeout=60)[0] != 0:
            return False
        take, restore = plan()
        while not take and tries > 1:             # started together with the desktop: no panel yet
            tries -= 1
            time.sleep(3)
            take, restore = plan()
        if not take:
            return False
        with open(script + ".tmp", "w", encoding="utf-8", newline="\n") as out:
            out.write(restore_script(restore, script, autostart))
        os.replace(script + ".tmp", script)
        os.makedirs(os.path.dirname(autostart), exist_ok=True)
        with open(autostart, "w", encoding="utf-8", newline="\n") as out:
            # -n: with a Tapdeck running, its own watcher does this
            out.write("[Desktop Entry]\nType=Application\nName=Bring the desktop's panels back after Tapdeck\n"
                      f'Exec=flock -n "{lock}" sh "{script}"\nNoDisplay=true\nOnlyShowIn=KDE;XFCE;\n')
        end, pipe = os.pipe()
        # it keeps the lock (pass_fds) and ignores the signals that end a session, to finish its work
        proc = subprocess.Popen(["sh", "-c", 'trap "" TERM HUP INT; read _; exec sh "$1"', "tapdeck-bars", script],
                                stdin=end, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                pass_fds=(fh.fileno(),), start_new_session=True)
        os.close(end)
        _held.update(pipe=pipe, proc=proc)
        for command in take:
            run_user(["sh", "-c", command], timeout=8)
    return True


def give_back():
    """Panels as they were. Also happens by itself when Tapdeck ends in any way."""
    if not _held:
        return
    os.close(_held.pop("pipe"))
    try:
        _held.pop("proc").wait(timeout=20)
    except subprocess.TimeoutExpired:
        pass
