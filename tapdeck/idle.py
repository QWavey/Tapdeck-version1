"""How long nobody touched the device, and whether something (a film, a call) wants the screen to stay on."""
import ctypes
import ctypes.util
import os
import re
import shutil
import threading
import time

from .privileged import run_user


def _gnome_idle():
    rc, out = run_user(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor", "--object-path",
                        "/org/gnome/Mutter/IdleMonitor/Core", "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime"], timeout=5)
    m = re.search(r"uint64 (\d+)", out)
    return int(m.group(1)) / 1000 if rc == 0 and m else None


class _XInfo(ctypes.Structure):
    _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int), ("kind", ctypes.c_int),
                ("til_or_since", ctypes.c_ulong), ("idle", ctypes.c_ulong), ("mask", ctypes.c_ulong)]


def _x11_idle():
    """X11 only: under Wayland the X server sees just its own windows' input."""
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" or not os.environ.get("DISPLAY"):
        return None
    try:
        x = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        ss = ctypes.CDLL(ctypes.util.find_library("Xss") or "libXss.so.1")
    except (OSError, TypeError):
        return None
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XDefaultRootWindow.argtypes = x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    x.XDefaultRootWindow.restype = ctypes.c_ulong
    ss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(_XInfo)]
    d = x.XOpenDisplay(None)
    if not d:
        return None
    info = _XInfo()
    ok = ss.XScreenSaverQueryInfo(d, x.XDefaultRootWindow(d), ctypes.byref(info))
    x.XCloseDisplay(d)
    return info.idle / 1000 if ok else None


def seconds():
    """Seconds since the last touch or key anywhere, or None when the desktop can't tell."""
    if "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper() and shutil.which("gdbus"):
        v = _gnome_idle()
        if v is not None:
            return v
    return _x11_idle()


def kept_awake():
    """A program asked the desktop to keep the screen on (video player, presentation, browser video)."""
    if not shutil.which("gdbus"):
        return False
    d = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    if "GNOME" in d:
        rc, out = run_user(["gdbus", "call", "--session", "--dest", "org.gnome.SessionManager", "--object-path",
                            "/org/gnome/SessionManager", "--method", "org.gnome.SessionManager.IsInhibited", "8"], timeout=5)
    elif "KDE" in d:
        rc, out = run_user(["gdbus", "call", "--session", "--dest", "org.kde.Solid.PowerManagement.PolicyAgent",
                            "--object-path", "/org/kde/Solid/PowerManagement/PolicyAgent", "--method",
                            "org.kde.Solid.PowerManagement.PolicyAgent.HasInhibition", "4"], timeout=5)
    elif "XFCE" in d:
        rc, out = run_user(["gdbus", "call", "--session", "--dest", "org.freedesktop.PowerManagement", "--object-path",
                            "/org/freedesktop/PowerManagement/Inhibit", "--method",
                            "org.freedesktop.PowerManagement.Inhibit.HasInhibit"], timeout=5)
    else:
        return False
    return rc == 0 and "true" in out


class IdleWatch:
    """Calls on_idle() once when nobody touched the device for limit() seconds. Sleeps until the earliest
    moment that can happen, instead of asking all the time."""

    def __init__(self, limit, on_idle, own, blocked=lambda: False):
        self.limit, self.on_idle, self.own, self.blocked = limit, on_idle, own, blocked
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop.set()

    def check(self):
        """One look: seconds until the next one."""
        limit = self.limit()
        if not limit or self.blocked():
            return 30
        idle = seconds()
        if idle is None:                       # the desktop can't tell: what Tapdeck itself has seen
            idle = self.own()
        if idle is None:
            return 30
        if idle < limit:
            return min(120, max(1, limit - idle + 0.2))
        if kept_awake():
            return 30
        self.on_idle()
        return 30

    def _run(self):
        wait = 20.0
        while not self._stop.wait(wait):
            try:
                wait = self.check()
            except Exception:
                wait = 60
