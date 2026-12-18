"""Desktop session actions that differ per desktop: lock, log out, screenshot.
Each tries the desktop's own tool first, then a generic fallback. Functions block."""
import os
import shutil
import socket
import subprocess
import time

from .privileged import run_user


def _desktop():
    return os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


def _try(cmds):
    last = "no suitable tool found"
    for argv in cmds:
        if not shutil.which(argv[0]):
            continue
        rc, out = run_user(argv, timeout=15)
        if rc == 0:
            return True, ""
        last = out or f"{argv[0]} failed"
    return False, last


def lock():
    d = _desktop()
    cmds = [["loginctl", "lock-session"]]
    if "XFCE" in d:
        cmds = [["xflock4"], ["light-locker-command", "-l"]] + cmds
    cmds += [["xdg-screensaver", "lock"]]
    return _try(cmds)


def logout():
    d = _desktop()
    cmds = []
    if "KDE" in d:
        cmds += [["qdbus", "org.kde.Shutdown", "/Shutdown", "logout"],
                 ["qdbus6", "org.kde.Shutdown", "/Shutdown", "logout"]]
    if "GNOME" in d:
        cmds += [["gnome-session-quit", "--logout", "--no-prompt"]]
    if "XFCE" in d:
        cmds += [["xfce4-session-logout", "--logout"]]
    sid = os.environ.get("XDG_SESSION_ID")
    if sid:
        cmds += [["loginctl", "terminate-session", sid]]
    return _try(cmds)


def screenshot_path():
    pics = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True, text=True).stdout.strip() \
        if shutil.which("xdg-user-dir") else ""
    base = os.path.join(pics or os.path.expanduser("~/Pictures"), "Screenshots")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, time.strftime("tapdeck-%Y%m%d-%H%M%S.png"))


def screenshot():
    """Full-screen screenshot. Returns (ok, path_or_error)."""
    path = screenshot_path()
    wayland = os.environ.get("XDG_SESSION_TYPE") == "wayland"
    cmds = [["spectacle", "-b", "-n", "-f", "-o", path], ["gnome-screenshot", "-f", path],
            ["xfce4-screenshooter", "-f", "-s", path]]
    cmds += [["grim", path]] if wayland else [["scrot", "-o", path], ["import", "-window", "root", path]]
    ok, msg = _try(cmds)
    if ok and os.path.exists(path):
        return True, path
    return False, msg if not ok else "the screenshot tool saved nothing"


# ------------------------------------------------------------ connection test
def _gateway():
    try:
        with open("/proc/net/route") as fh:
            for line in fh.readlines()[1:]:
                f = line.split()
                if len(f) > 2 and f[1] == "00000000":
                    g = int(f[2], 16)
                    return socket.inet_ntoa(g.to_bytes(4, "little"))
    except OSError:
        pass
    return None


def _ping(host):
    if not shutil.which("ping"):
        return None, "ping not installed"
    rc, out = run_user(["ping", "-c", "2", "-W", "2", host], timeout=8)
    import re
    m = re.search(r"= [\d.]+/([\d.]+)/", out)
    return rc == 0, (f"{float(m.group(1)):.0f} ms" if m else ("no answer" if rc != 0 else "ok"))


def connection_test():
    """[(step, ok, detail)] gateway -> DNS -> internet."""
    res = []
    gw = _gateway()
    if gw:
        ok, d = _ping(gw)
        res.append(("Router " + gw, ok, d))
    else:
        res.append(("Router", False, "no default route (not connected?)"))
    try:
        t0 = time.monotonic()
        addr = socket.getaddrinfo("debian.org", 443, proto=socket.IPPROTO_TCP)[0][4][0]
        res.append(("DNS lookup", True, f"debian.org → {addr} in {(time.monotonic() - t0) * 1000:.0f} ms"))
    except OSError as exc:
        res.append(("DNS lookup", False, str(exc)))
    try:
        t0 = time.monotonic()
        with socket.create_connection(("deb.debian.org", 443), timeout=5):
            pass
        res.append(("Internet", True, f"reached deb.debian.org in {(time.monotonic() - t0) * 1000:.0f} ms"))
    except OSError as exc:
        res.append(("Internet", False, str(exc)))
    return res
