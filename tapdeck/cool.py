"""Keep cool: what the desktop does in the background and nobody sees while Tapdeck is on the screen pauses
as long as Tapdeck runs (guard.py puts it back): searching all files for the desktop's own search, moving
windows with animations, downloading updates for the desktop's app store."""
import os
import shutil

from .guard import GSetting
from .privileged import run_user


class UserService:
    """A background service of the desktop session. Stopped only until the next login (--runtime)."""

    def __init__(self, unit):
        self.unit, self.id = unit, f"service {unit}"

    def read(self):
        if not shutil.which("systemctl"):
            return None
        rc, out = run_user(["systemctl", "--user", "show", "-p", "LoadState,ActiveState", self.unit], timeout=5)
        state = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        if rc != 0 or state.get("LoadState") not in ("loaded", "masked"):
            return None                                   # not installed
        if state["LoadState"] == "masked":
            return "off"
        return "on" if state.get("ActiveState") in ("active", "activating", "reloading") else "stopped"

    def write(self, value):
        u = self.unit
        if value == "off":
            return ["systemctl", "--user", "mask", "--runtime", "--now", u]
        if value == "stopped":                            # you had stopped it yourself
            return ["systemctl", "--user", "unmask", "--runtime", u]
        return ["sh", "-c", f"systemctl --user unmask --runtime {u} && {{ systemctl --user start {u}; true; }}"]


class Baloo:
    """KDE's file indexer."""
    id = "baloo"

    def _tool(self):
        return shutil.which("balooctl6") or shutil.which("balooctl")

    def read(self):
        if not self._tool():
            return None
        rc, out = run_user([self._tool(), "status"], timeout=6)
        return None if rc != 0 or "disabled" in out.lower() else "suspended" if "suspended" in out.lower() else "on"

    def write(self, value):
        return [self._tool() or "balooctl6", "suspend" if value == "suspended" else "resume"]


def what():
    """The same in words, for the switch."""
    if "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
        return "Pauses the desktop's file indexing while Tapdeck runs"
    return "Pauses file indexing, animations and the app store's downloads of the desktop while Tapdeck runs"


def settings():
    """{setting: value while Tapdeck runs}"""
    d = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    out = {}
    if "GNOME" in d:
        for unit in ("localsearch-3.service", "tracker-miner-fs-3.service"):     # new and old name
            out[UserService(unit)] = "off"
        out[GSetting("org.gnome.desktop.interface", "enable-animations")] = "false"
        out[GSetting("org.gnome.software", "download-updates")] = "false"
    elif "KDE" in d:
        out[Baloo()] = "suspended"
    return out
