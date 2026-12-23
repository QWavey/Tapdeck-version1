"""The windows of other apps: which are open, bring one to the front, close one. (Shown by switcher.py.)

Every desktop has its own way, and each call may take a moment: use a worker thread.
  GNOME          Tapdeck's own shell extension answers over D-Bus (nobody else may ask GNOME this)
  X11            wmctrl, or xprop and xdotool
  KDE Wayland    KWin's part of KDE's search (KRunner), which finds open windows, too
A window is {"id", "title", "wm_class", "app_id", "app", "icon", "minimized"}; what is not known is "".
"""
import ast
import json
import os
import re
import shlex
import shutil

from .privileged import run_user

KIOSK = ["gdbus", "call", "--session", "--timeout", "5", "--dest", "org.gnome.Shell", "--object-path",
         "/io/github/qwavey/Tapdeck/Kiosk", "--method", "io.github.qwavey.Tapdeck.Kiosk."]
KRUNNER = ["gdbus", "call", "--session", "--timeout", "5", "--dest", "org.kde.KWin", "--object-path",
           "/WindowsRunner", "--method", "org.kde.krunner1."]
# parts of the desktop itself that some window managers list as well
NOT_APPS = {"tapdeck", "xfce4-panel", "xfdesktop", "plasmashell", "desktop_window", "gnome-shell", "ibus-ui-gtk3", "onboard",
            "wrapper-2.0", "xfce4-notifyd", "polybar", "tint2", "conky"}
NOT_WINDOWS = re.compile(r"_TYPE_(DESKTOP|DOCK|TOOLBAR|MENU|SPLASH|NOTIFICATION|TOOLTIP|POPUP_MENU|DROPDOWN_MENU)\b"
                         r"|_STATE_SKIP_TASKBAR\b")
LOGIN_FIRST = "Windows of other apps show up here after you log out and in once."
SWITCH_ON = "To see other apps here, switch on “Block the desktop's edge swipes” (System → Startup → Advanced)."
NOT_KNOWN = "This desktop doesn't tell Tapdeck which windows are open."


def _window(id, title="", wm_class="", app_id="", app="", icon="", minimized=False, **_more):
    return {"id": str(id), "title": title or "", "wm_class": wm_class or "", "app_id": app_id or "", "app": app or "",
            "icon": icon or "", "minimized": bool(minimized)}


def _way():
    """How to ask here: "gnome" | "x11" | "kde" | None"""
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    if "GNOME" in desktop and shutil.which("gdbus"):
        return "gnome"
    if os.environ.get("XDG_SESSION_TYPE") != "wayland" and os.environ.get("DISPLAY"):
        return "x11"
    return "kde" if "KDE" in desktop and shutil.which("gdbus") else None


def listing():
    """(windows or None when they can't be known, a note for the user or ""). The one used last comes first."""
    way = _way()
    if way == "gnome":
        found = parse_kiosk(run_user(KIOSK[:-1] + [KIOSK[-1] + "Windows"], timeout=8))
        if found is None and os.environ.get("XDG_SESSION_TYPE") == "x11":
            found = _x11_list()
        if found is None:
            rc, out = run_user(["gsettings", "get", "org.gnome.shell", "enabled-extensions"], timeout=8)
            return None, SWITCH_ON if rc == 0 and "tapdeck-kiosk@tapdeck" not in out else LOGIN_FIRST
        return found, ""
    if way == "x11":
        found = _x11_list()
        if found is None:
            return None, "To see the windows of other apps here: sudo apt install wmctrl"
        return found, ""
    if way == "kde":
        found = parse_krunner(run_user(KRUNNER[:-1] + [KRUNNER[-1] + "Match", _kde_word()], timeout=8))
        return found, "" if found is not None else NOT_KNOWN
    return None, NOT_KNOWN


def activate(win):
    """Bring it to the front. False when that did not work (it was closed meanwhile)."""
    return _do(win, "Activate", ["wmctrl", "-i", "-a"], ["xdotool", "windowactivate"], "0")


def close(win):
    """Ask it to close, like its own X button: the app itself asks about unsaved work."""
    return _do(win, "Close", ["wmctrl", "-i", "-c"], ["xdotool", "windowquit"], "1")


def _do(win, method, wmctrl, xdotool, action):
    kind, _, ident = win["id"].rpartition(":")
    if kind == "x":
        tool = wmctrl if shutil.which("wmctrl") else xdotool
        return run_user(tool + [ident], timeout=8)[0] == 0
    if kind == "k":
        return run_user(KRUNNER[:-1] + [KRUNNER[-1] + "Run", f"{action}_{ident}", ""], timeout=8)[0] == 0
    rc, out = run_user(KIOSK[:-1] + [KIOSK[-1] + method, ident], timeout=8)
    return rc == 0 and "true" in out


# ---------------------------------------------------------------- GNOME
def parse_kiosk(answer):
    """gdbus prints the JSON text as ('…',), quoted the way Python does it, too."""
    rc, out = answer
    if rc != 0:
        return None
    try:
        found = json.loads(ast.literal_eval(out)[0])
        return [_window(**w) for w in found if str(w.get("wm_class")).lower() != "tapdeck"]
    except (ValueError, SyntaxError, TypeError, LookupError, AttributeError):
        return None


# ---------------------------------------------------------------- X11
def _x11_list():
    if shutil.which("xprop") and (shutil.which("wmctrl") or shutil.which("xdotool")):
        rc, out = run_user(["xprop", "-root", "_NET_CLIENT_LIST_STACKING"], timeout=8)
        ids = re.findall(r"0x[0-9a-f]+", out.split("#", 1)[-1]) if rc == 0 else []
        if rc == 0 and "#" in out:
            names = "WM_CLASS _NET_WM_NAME WM_NAME _NET_WM_STATE _NET_WM_WINDOW_TYPE"
            rc, out = run_user(["sh", "-c", "for i in " + shlex.join(ids[::-1]) + f'; do echo "== $i"; xprop -id $i {names}; done; true'],
                               timeout=12)
            return parse_xprop(out)
    if shutil.which("wmctrl"):
        rc, out = run_user(["wmctrl", "-l", "-x"], timeout=8)
        return parse_wmctrl(out) if rc == 0 else None
    return None


def _is_app(wm_class):
    return not any(part.lower() in NOT_APPS for part in wm_class.split("."))


def parse_xprop(out):
    found = []
    for part in re.split(r"^== ", out, flags=re.M)[1:]:
        ident, _, rest = part.partition("\n")
        props = {}
        for line in rest.splitlines():
            m = re.match(r"(\w+)\([^)]*\) = (.*)", line)
            if m:
                props[m.group(1)] = m.group(2)

        def words(name):
            return [re.sub(r"\\(.)", r"\1", w) for w in re.findall(r'"((?:[^"\\]|\\.)*)"', props.get(name, ""))]
        wm_class = ".".join(words("WM_CLASS"))
        kind = props.get("_NET_WM_WINDOW_TYPE", "") + " " + props.get("_NET_WM_STATE", "")
        if props and _is_app(wm_class) and not NOT_WINDOWS.search(kind):
            title = (words("_NET_WM_NAME") or words("WM_NAME") or [""])[0]
            found.append(_window("x:" + ident, title, wm_class, minimized="_STATE_HIDDEN" in kind))
    return found


def parse_wmctrl(out):
    """0x03a00003  0 Navigator.firefox  kali Some title"""
    found = []
    for line in out.splitlines():
        m = re.match(r"(0x[0-9a-f]+)\s+(-?\d+)\s+(\S+)\s+\S+(?:\s(.*))?$", line)
        if m and _is_app(m.group(3)):
            found.append(_window("x:" + m.group(1), m.group(4), m.group(3)))
    return found


# ---------------------------------------------------------------- KDE Wayland
def _kde_word():
    """The word that makes KWin list all windows is translated, like everything in KRunner."""
    import gettext
    try:
        return gettext.translation("kwin", "/usr/share/locale", fallback=True).pgettext(
            "Note this is a KRunner keyword", "window")
    except (OSError, ValueError):
        return "window"


def parse_krunner(answer):
    """([('0_{uuid}', 'title', 'icon', …), …],). None when Tapdeck itself is missing in it: then KWin did
    not list all windows."""
    rc, out = answer
    text = r"""('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")"""
    found, complete = {}, False
    for ident, title, icon in re.findall(rf"\(\s*'\d+_(\{{[0-9a-f-]+\}})',\s*{text},\s*{text}", out if rc == 0 else ""):
        try:
            title, icon = ast.literal_eval(title), ast.literal_eval(icon)
        except (ValueError, SyntaxError):
            continue
        if title == "Tapdeck":
            complete = True
        else:
            found[ident] = _window("k:" + ident, title, icon=icon)       # (a dict: listed once per match)
    return list(found.values()) if complete else None


# ---------------------------------------------------------------- which app is it?
def describe(win, apps):
    """(app name, icon name) for a window, with the help of the installed apps' menu entries."""
    ident = "" if win["app_id"].startswith("window:") else win["app_id"].removesuffix(".desktop")     # (GNOME: unknown)
    guess = (win["wm_class"] or ident).split(".")[-1]
    names = [n.lower() for n in (ident, *reversed(win["wm_class"].split(".")), win["icon"]) if n and "/" not in n]
    app = None
    for name in names:
        app = next((a for a in apps if a.id.lower() == name), None) or \
            next((a for a in apps if name in (a.id.lower().rsplit(".", 1)[-1], a.name.lower(),
                                              os.path.basename(a.program()).lower())), None)
        if app:
            break
    icon = win["icon"]
    if icon.startswith(". GThemedIcon"):                 # several names, the best one first
        icon = (icon.split() + [""])[2]
    icon = icon or (app.icon if app else "") or (names[0] if names else "")
    name = win["app"] or (app.name if app else "") or guess.replace("-", " ").strip()
    if not name:                                         # "Some page — Firefox": most apps put their name last
        name = re.split(r"\s[-–—]\s", win["title"])[-1]
    return (name[:1].upper() + name[1:]) or "Window", icon
