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


def can_suspend():
    """Real standby. Not on a Raspberry Pi: it has none that it wakes up from reliably, so there "Sleep"
    means screen off and nothing to do."""
    try:
        with open("/proc/device-tree/model") as fh:
            if "Raspberry" in fh.read():
                return False
    except OSError:
        pass
    if not shutil.which("busctl"):
        return False
    rc, out = run_user(["busctl", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
                        "org.freedesktop.login1.Manager", "CanSuspend"], timeout=5)
    return rc == 0 and '"yes"' in out


def desktop_can_lock():
    """GNOME can only lock when its own login screen (GDM) runs. With SDDM or LightDM its lock is just a
    picture over the screen that opens without a password."""
    if "GNOME" not in _desktop():
        return True
    from .startup import display_manager
    return display_manager() == "gdm"


def saver_settings():
    """{setting: value}: the desktop's own screen saver and lock stay off while Tapdeck has its own."""
    from .guard import GSetting, KSetting, XBlank, XfSetting
    d = _desktop()
    x = {XBlank(): XBlank.OFF}             # X11's own timer would switch the screen off earlier
    if "GNOME" in d:
        return {**x, GSetting("org.gnome.desktop.session", "idle-delay"): "uint32 0",
                GSetting("org.gnome.desktop.screensaver", "idle-activation-enabled"): "false",
                GSetting("org.gnome.desktop.screensaver", "lock-enabled"): "false"}
    if "XFCE" in d:
        return {**x, XfSetting("xfce4-screensaver", "/saver/enabled", "bool"): "false",
                XfSetting("xfce4-power-manager", "/xfce4-power-manager/dpms-enabled", "bool"): "false"}
    if "KDE" in d and os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return x                           # (nobody tells us there how long nothing was touched in other programs: KDE's own lock stays)
    if "KDE" in d:
        return {**x, KSetting("kscreenlockerrc", ["Daemon"], "Autolock"): "false"}
    return x


def on(name):
    return name in _desktop()


def saver_reload():
    """KDE's lock reads its settings only when told."""
    tool = shutil.which("qdbus6") or shutil.which("qdbus")
    if "KDE" in _desktop() and tool:
        return [[tool, "org.kde.screensaver", "/ScreenSaver", "configure"]]
    return []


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


# Asks the desktop's screenshot service (xdg-desktop-portal) for a full-screen picture.
# Works on GNOME and KDE Wayland without extra tools; GNOME may ask once to allow it.
PORTAL_SCRIPT = r"""
import sys, shutil, urllib.parse
from gi.repository import Gio, GLib
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
token = "tapdeck%d" % GLib.random_int_range(0, 1 << 30)
sender = bus.get_unique_name()[1:].replace(".", "_")
handle = "/org/freedesktop/portal/desktop/request/%s/%s" % (sender, token)
loop, result = GLib.MainLoop(), {}
def got(conn, snd, path, iface, sig, params):
    code, res = params.unpack()
    result["code"], result["uri"] = code, res.get("uri", "")
    loop.quit()
bus.signal_subscribe("org.freedesktop.portal.Desktop", "org.freedesktop.portal.Request", "Response",
                     handle, None, Gio.DBusSignalFlags.NONE, got)
opts = {"handle_token": GLib.Variant("s", token), "interactive": GLib.Variant("b", False)}
try:
    bus.call_sync("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                  "org.freedesktop.portal.Screenshot", "Screenshot", GLib.Variant("(sa{sv})", ("", opts)),
                  None, Gio.DBusCallFlags.NONE, 10000, None)
except GLib.Error as e:
    sys.exit("the desktop screenshot service is not available (" + e.message.split(":")[-1].strip() + ")")
GLib.timeout_add_seconds(60, loop.quit)       # time for a first-use "Allow?" question
loop.run()
if result.get("code") != 0 or not result.get("uri", "").startswith("file://"):
    sys.exit("the desktop refused the screenshot" if "code" in result else "the desktop did not answer")
shutil.move(urllib.parse.unquote(result["uri"][7:]), sys.argv[1])
"""


def _portal_screenshot(path):
    py = shutil.which("python3") or shutil.which("python")
    if not py or not os.environ.get("DBUS_SESSION_BUS_ADDRESS", "unix") or os.name != "posix":
        return False, "no desktop screenshot service"
    rc, out = run_user([py, "-c", PORTAL_SCRIPT, path], timeout=75)
    if rc == 0 and os.path.exists(path):
        return True, ""
    if "No module named 'gi'" in out:
        return False, "python3-gi is missing (sudo apt install python3-gi)"
    return False, (out.strip().splitlines() or ["screenshot service failed"])[-1]


def screenshot():
    """Full-screen screenshot. Returns (ok, path_or_error)."""
    path = screenshot_path()
    wayland = os.environ.get("XDG_SESSION_TYPE") == "wayland"
    d = _desktop()
    cmds = [["spectacle", "-b", "-n", "-f", "-o", path], ["gnome-screenshot", "-f", path],
            ["xfce4-screenshooter", "-f", "-s", path]]
    if "KDE" not in d:
        cmds = [c for c in cmds if c[0] != "spectacle"] + [c for c in cmds if c[0] == "spectacle"]
    cmds += [["grim", path]] if wayland else [["scrot", "-o", path], ["import", "-window", "root", path]]
    ok, msg = _try(cmds)
    if ok and os.path.exists(path):
        return True, path
    pok, pmsg = _portal_screenshot(path)        # no tool (or it failed): the desktop's own service
    if pok:
        return True, path
    if not ok and msg == "no suitable tool found":
        return False, ("No screenshot tool found, and " + pmsg + ". Install one: sudo apt install "
                       + ("gnome-screenshot" if "GNOME" in d else "spectacle" if "KDE" in d else "scrot"))
    return False, msg if not ok else "the screenshot tool saved nothing"


# ------------------------------------------------------------ connection test
def _gateway(path="/proc/net/route"):
    """Address of the router; "" = connected without one (a VPN, a cable to another computer)."""
    best, direct = None, False
    try:
        with open(path) as fh:
            for line in fh.readlines()[1:]:
                f = line.split()
                if len(f) > 7 and f[1] == "00000000" and f[7] == "00000000":
                    if f[2] == "00000000":
                        direct = True
                    elif best is None or int(f[6]) < best[0]:
                        best = int(f[6]), socket.inet_ntoa(int(f[2], 16).to_bytes(4, "little"))
    except (OSError, ValueError):
        pass
    return best[1] if best else "" if direct else None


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
    elif gw is None:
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
