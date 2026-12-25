"""Screen brightness. Uses a real backlight when the kernel exposes one
(/sys/class/backlight), otherwise xrandr's software brightness on X11.
All functions block; call them from worker threads."""
import ast
import glob
import json
import os
import re
import shutil

from . import sense
from .audio import Latest
from .guard import XBlank
from .privileged import run_user


def _backlight():
    """(folder, brightness, highest one) of the backlight with the finest steps. One that is only on or off is none: a slider does nothing there."""
    best = None
    for d in sorted(glob.glob("/sys/class/backlight/*")):
        try:
            with open(os.path.join(d, "max_brightness")) as fh:
                mx = int(fh.read().strip())
            with open(os.path.join(d, "brightness")) as fh:
                cur = int(fh.read().strip())
            if mx > 3 and (best is None or mx > best[2]):
                best = d, cur, mx
        except (OSError, ValueError):
            continue
    return best


def _xrandr_output():
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" or not shutil.which("xrandr") or not os.environ.get("DISPLAY"):
        return None
    rc, out = run_user(["xrandr", "--verbose"], timeout=5)
    if rc != 0:
        return None
    found = []                                   # [how good, name, brightness]
    for line in out.splitlines():
        m = X_OUTPUT.match(line)
        if m:
            found.append([(m[3] is None, m[2] is None, len(found)), m[1], None])
        elif re.match(r"\S", line):
            found.append([(True, True, 99), "", None]) if " disconnected" in line else None
        elif found and found[-1][2] is None:
            b = re.match(r"\s+Brightness:\s*([\d.]+)", line)
            if b:
                found[-1][2] = float(b.group(1))
    found = [f for f in found if f[1]]
    if not found:
        return None
    _, name, bright = min(found)
    return name, bright if bright is not None else 1.0


# "DSI-1 connected primary 640x480+0+0 …": one without a size is plugged in, but switched off
X_OUTPUT = re.compile(r"^(\S+) connected( primary)?(?: (\d+x\d+\+\d+\+\d+))?\s*(normal|left|right|inverted)?\s*\(")


def _kde_screen(out):
    """What kscreen-doctor says about the screen that is on (it lists all of them)"""
    return next((part for part in re.split(r"(?=Output:\s*\d)", out) if KDE_OUTPUT.search(part)), out)


# "Output: 1 DP-1 enabled"; newer versions write an id behind the name and "enabled" on the next line
KDE_OUTPUT = re.compile(r"Output:\s*\d+\s+(\S+)(?:\s+[0-9a-fA-F-]{8,})?\s+enabled")
KDE_BRIGHTNESS = re.compile(r"Brightness(?: control)?:\s*(?:supported, set to\s*)?(\d+)")

SOFT_SCHEMA = "org.gnome.shell.extensions.soft-brightness-plus"
SOFT_KEY = "current-brightness"
_SOFT_CACHE = {}
_NAME_CACHE = {}      # method -> screen output, found by status(): a slider step needs no search


def _runs(uuid):
    """Does GNOME really run this extension? One that is too old for the new GNOME stays switched on, but does nothing any more:
    its setting can still be changed, and the screen stays as it is."""
    if not shutil.which("gnome-extensions"):
        return True
    rc, out = run_user(["gnome-extensions", "info", uuid], timeout=8)
    state = re.search(r"State:\s*(.+)", out)
    return rc != 0 or not state or state.group(1).strip().upper() in ("ACTIVE", "ENABLED")


def _soft_args():
    """gsettings arguments for the GNOME extension "Soft Brightness Plus" (joelkitching.com), or None.
    It dims the screen with an overlay and follows its `current-brightness` key live (0..1).
    Its schema often lives only inside the extension folder, so --schemadir may be needed."""
    if not shutil.which("gsettings"):
        return None
    rc, out = run_user(["gsettings", "get", "org.gnome.shell", "enabled-extensions"], timeout=5)
    uuid = re.search(r"'(soft-brightness-plus[^']*)'", out) if rc == 0 else None
    if not uuid or not _runs(uuid.group(1)):
        return None
    rc, _ = run_user(["gsettings", "get", SOFT_SCHEMA, SOFT_KEY], timeout=5)
    if rc == 0:
        return ["gsettings"]
    dirs = glob.glob(os.path.expanduser("~/.local/share/gnome-shell/extensions/soft-brightness-plus*/schemas")) + \
        glob.glob("/usr/share/gnome-shell/extensions/soft-brightness-plus*/schemas")
    for d in dirs:
        rc, _ = run_user(["gsettings", "--schemadir", d, "get", SOFT_SCHEMA, SOFT_KEY], timeout=5)
        if rc == 0:
            return ["gsettings", "--schemadir", d]
    return None


def _det_soft():
    soft = _soft_args()
    _SOFT_CACHE["args"] = soft
    if not soft:
        return None
    rc, out = run_user(soft + ["get", SOFT_SCHEMA, SOFT_KEY], timeout=5)
    try:
        v = float(out.strip())
    except ValueError:
        v = 1.0
    return {"mode": "soft", "value": max(0.0, min(1.0, v)), "detail": "Soft Brightness Plus"}


def _own(method, *args):
    """Tapdeck's own GNOME extension (data/gnome-tapdeck-kiosk) lays a dark layer over everything: (rc, output)"""
    from .windows import KIOSK
    return run_user(KIOSK[:-1] + [KIOSK[-1] + method, *args], timeout=8)


def _det_own():
    if "GNOME" not in os.environ.get("XDG_CURRENT_DESKTOP", "").upper() or not shutil.which("gdbus"):
        return None
    rc, out = _own("Status")
    try:
        level = json.loads(ast.literal_eval(out)[0])["dim"] if rc == 0 else None
        return None if level is None else {"mode": "own", "value": max(0.0, min(1.0, float(level))), "detail": "Tapdeck"}
    except (ValueError, SyntaxError, TypeError, LookupError):
        return None                              # one from before 1.21: the new one starts at the next login


def _det_backlight():
    bl = _backlight()
    if not bl:
        return None
    d, cur, mx = bl
    return {"mode": "backlight", "value": cur / mx, "detail": os.path.basename(d)}


def _det_xrandr():
    xo = _xrandr_output()
    _NAME_CACHE["xrandr"] = xo[0] if xo else None
    return {"mode": "xrandr", "value": max(0.0, min(1.0, xo[1])), "detail": xo[0]} if xo else None


def _det_kscreen():
    if os.environ.get("XDG_SESSION_TYPE") != "wayland" or not shutil.which("kscreen-doctor"):
        return None
    rc, out = run_user(["kscreen-doctor", "-o"], timeout=6)
    out = _kde_screen(re.sub(r"\x1b\[[0-9;]*m", "", out))
    name = KDE_OUTPUT.search(out)
    bri = KDE_BRIGHTNESS.search(out)
    _NAME_CACHE["kscreen"] = name.group(1) if name else None
    if not name:
        return None
    return {"mode": "kscreen", "value": int(bri.group(1)) / 100 if bri else 1.0, "detail": name.group(1)}


def _det_ddc():
    if not shutil.which("ddcutil"):
        return None
    rc, out = run_user(["ddcutil", "getvcp", "10", "--brief"], timeout=8)
    m = re.search(r"VCP 10 C (\d+) (\d+)", out) if rc == 0 else None
    return {"mode": "ddc", "value": int(m.group(1)) / max(1, int(m.group(2))), "detail": "DDC/CI"} if m else None


# automatic order: the user's own GNOME slider first, then hardware, then software dimming
METHODS = [("soft", _det_soft), ("backlight", _det_backlight), ("own", _det_own), ("xrandr", _det_xrandr),
           ("kscreen", _det_kscreen), ("ddc", _det_ddc)]
METHOD_LABELS = [("auto", "Automatic"), ("backlight", "Backlight"), ("own", "Tapdeck"), ("soft", "Soft Brightness"),
                 ("xrandr", "xrandr"), ("kscreen", "KDE"), ("ddc", "DDC/CI")]


def status(prefer="auto"):
    """{"mode": "soft"|"backlight"|"own"|"xrandr"|"kscreen"|"ddc"|None, "value": 0..1, "detail": str}.
    prefer: a method to try first (Display → Advanced); "auto" = the order above."""
    order = sorted(METHODS, key=lambda m: m[0] != prefer)
    for _name, det in order:
        try:
            st = det()
        except (OSError, ValueError):
            st = None
        if st:
            return st
    if _waits_for_login():
        return {"mode": None, "value": 1.0, "detail": LOGIN_FIRST, "login": True}
    return {"mode": None, "value": 1.0, "detail": "no adjustable backlight on this screen"}


LOGIN_FIRST = "Log out and in once: then Tapdeck can dim this screen"


def _waits_for_login():
    """Tapdeck's own GNOME extension is switched on, but GNOME still runs the one from before the update, or none yet"""
    if "GNOME" not in os.environ.get("XDG_CURRENT_DESKTOP", "").upper() or not shutil.which("gsettings"):
        return False
    rc, out = run_user(["gsettings", "get", "org.gnome.shell", "enabled-extensions"], timeout=5)
    return rc == 0 and "tapdeck-kiosk@tapdeck" in out


def ways():
    """Every way to dim this screen and what it says about itself, for tapdeck --doctor"""
    out = [f"{name:<10} {round(st['value'] * 100)} %, {st['detail']}" if st else f"{name:<10} -" for name, st in ((n, det()) for n, det in METHODS)]
    for d in sorted(glob.glob("/sys/class/backlight/*")):
        out.append(f"{os.path.basename(d)}: highest step {_line(os.path.join(d, 'max_brightness'))}, now {_line(os.path.join(d, 'brightness'))}")
    if "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper() and shutil.which("gnome-extensions"):
        for uuid in re.findall(r"'((?:soft-brightness-plus|tapdeck-kiosk)[^']*)'", run_user(["gsettings", "get", "org.gnome.shell", "enabled-extensions"], timeout=5)[1]):
            info = run_user(["gnome-extensions", "info", uuid], timeout=8)[1]
            out.append(f"{uuid}: " + ", ".join(m.strip() for m in re.findall(r"^\s*((?:Version|State):.*)$", info, re.M)))
    return out


def _line(path):
    try:
        with open(path) as fh:
            return fh.read().strip()
    except OSError:
        return "?"


MIN_LEVEL = 0.08  # never go fully black from a slider


_level = Latest()


def set_level(mode, value):
    """_set_level() for the sliders of the Display page and the quick panel, which share the screen."""
    return _level.run(lambda: _set_level(mode, value), (True, "", None))


def _set_level(mode, value):
    """Returns (ok, message, root_script_or_None). A root script is returned when the
    backlight file needs root and neither the login service nor brightnessctl can do it."""
    v = max(MIN_LEVEL, min(1.0, value))
    if mode == "own":
        rc, out = _own("Dim", f"{v:.3f}")
        return rc == 0, "" if rc == 0 else "Tapdeck's GNOME extension does not answer: log out and in once", None
    if mode == "soft":
        args = _SOFT_CACHE.get("args") or _soft_args()   # status() found it: no re-detection per slider step
        if not args:
            return False, "Soft Brightness Plus is not enabled", None
        rc, out = run_user(args + ["set", SOFT_SCHEMA, SOFT_KEY, f"{v:.3f}"], timeout=5)
        return rc == 0, out, None
    if mode == "backlight":
        bl = _backlight()
        if not bl:
            return False, "backlight disappeared", None
        d, _, mx = bl
        level = max(1, round(v * mx))
        path = os.path.join(d, "brightness")
        try:
            with open(path, "w") as fh:
                fh.write(str(level))
            return True, "", None
        except OSError:
            pass
        # the login service sets it for whoever sits at the screen, without a password; then brightnessctl
        for cmd in (["busctl", "--system", "call", "org.freedesktop.login1", "/org/freedesktop/login1/session/auto", "org.freedesktop.login1.Session",
                     "SetBrightness", "ssu", "backlight", os.path.basename(d), str(int(level))],
                    ["brightnessctl", "-q", "set", f"{round(v * 100)}%"]):
            if shutil.which(cmd[0]) and run_user(cmd, timeout=5)[0] == 0:
                return True, "", None
        return False, "needs root", f"echo {int(level)} > {path}"
    if mode == "kscreen":
        if not _NAME_CACHE.get("kscreen") and not _det_kscreen():
            return False, "no KDE screen found", None
        rc, out = run_user(["kscreen-doctor", f"output.{_NAME_CACHE['kscreen']}.brightness.{round(v * 100)}"], timeout=8)
        if rc != 0:
            _NAME_CACHE.pop("kscreen", None)       # another screen by now? look again next time
        return rc == 0, out, None
    if mode == "ddc":
        rc, out = run_user(["ddcutil", "setvcp", "10", str(round(v * 100))], timeout=10)
        return rc == 0, out, None
    if mode == "xrandr":
        if not _NAME_CACHE.get("xrandr") and not _det_xrandr():
            return False, "xrandr not available", None
        rc, out = run_user(["xrandr", "--output", _NAME_CACHE["xrandr"], "--brightness", f"{v:.2f}"])
        if rc != 0:
            _NAME_CACHE.pop("xrandr", None)
        return rc == 0, out, None
    return False, "not adjustable", None


# ------------------------------------------------------------ rotation and blanking
ROTATIONS = ["normal", "left", "right", "inverted"]
KDE_ROT = {"normal": "none", "left": "left", "right": "right", "inverted": "inverted"}


def _session():
    return os.environ.get("XDG_SESSION_TYPE", "x11" if os.environ.get("DISPLAY") else "")


def _x11():
    return bool(os.environ.get("DISPLAY")) and _session() != "wayland" and shutil.which("xrandr")


def _kde_output():
    if not shutil.which("kscreen-doctor"):
        return None
    rc, out = run_user(["kscreen-doctor", "-o"], timeout=6)
    out = _kde_screen(re.sub(r"\x1b\[[0-9;]*m", "", out))
    m = KDE_OUTPUT.search(out)
    if not m:
        return None
    name = m.group(1)
    rot = re.search(r"Rotation:\s*(\d)", out)
    rmap = {"1": "normal", "2": "left", "4": "inverted", "8": "right"}
    return name, rmap.get(rot.group(1), "normal") if rot else "normal"


def rotation():
    """{"how": "xrandr"|"kscreen"|None, "output": str, "value": rotation}"""
    if _x11():
        rc, out = run_user(["xrandr", "--query"], timeout=5)
        found = [m for m in map(X_OUTPUT.match, out.splitlines() if rc == 0 else []) if m]
        if found:
            m = min(found, key=lambda m: (m[3] is None, m[2] is None))
            return {"how": "xrandr", "output": m[1], "value": m[4] or "normal"}
    if _session() == "wayland":
        k = _kde_output()
        if k:
            return {"how": "kscreen", "output": k[0], "value": k[1]}
    return {"how": None, "output": None, "value": "normal"}


def _touch_devices():
    """The numbers of the touchscreens. Most say "touch" in their name, but not all: the OnePlus 8 Pro's is called "s6sy761". So whatever a finger touches directly counts, too"""
    if not shutil.which("xinput"):
        return []
    rc, out = run_user(["xinput", "list", "--long"])
    found, dev = [], None
    for line in out.splitlines() if rc == 0 else ():
        head = re.search(r"([^\s\u239c\u23a1\u23a3\u21b3].*?)\s+id=(\d+)\s+\[(\w+)\s+(\w+)", line)
        if head:
            dev = head[2] if head[3] in ("slave", "floating") and head[4] != "keyboard" else None
            if dev and re.search(r"touch(?!pad)", head[1], re.I):
                found.append(dev)
        elif dev and "Touch mode: direct" in line and dev not in found:
            found.append(dev)
    return found


def set_rotation(info, value):
    if value not in ROTATIONS:
        return False, "unknown rotation"
    if info["how"] == "xrandr":
        if sense.there():
            ok, out = sense.turn(value)       # PocketTerm OS: nothing gets black meanwhile, and the touchscreen turns with it
            if ok:
                return True, ""
        rc, out = run_user(["xrandr", "--output", info["output"], "--rotate", value])
        if rc != 0:
            return False, out
        for dev in _touch_devices():  # keep touch lined up with the picture
            run_user(["xinput", "map-to-output", dev, info["output"]])
        return True, ""
    if info["how"] == "kscreen":
        rc, out = run_user(["kscreen-doctor", f"output.{info['output']}.rotation.{KDE_ROT[value]}"], timeout=10)
        return rc == 0, out
    return False, "rotation isn't supported in this session"


def blanking():
    """{"supported": bool, "seconds": int (0 = never)}  (X11 DPMS via xset)"""
    if not (os.environ.get("DISPLAY") and _session() != "wayland" and shutil.which("xset")):
        return {"supported": False, "seconds": 0}
    rc, out = run_user(["xset", "q"])
    if rc != 0:
        return {"supported": False, "seconds": 0}
    enabled = "DPMS is Enabled" in out
    m = re.search(r"Standby:\s*(\d+)\s+Suspend:\s*(\d+)\s+Off:\s*(\d+)", out)
    secs = int(m.group(3)) if (m and enabled) else 0
    return {"supported": True, "seconds": secs}


def set_blanking(seconds):
    if seconds <= 0:
        cmds = [["xset", "s", "off"], ["xset", "-dpms"], ["xset", "s", "noblank"]]
    else:
        cmds = [["xset", "s", str(seconds), str(seconds)], ["xset", "+dpms"], ["xset", "dpms", str(seconds), str(seconds), str(seconds)]]
    for c in cmds:
        rc, out = run_user(c)
        if rc != 0:
            return False, out
    return True, ""


# ------------------------------------------------------------ screen off / on right now
MUTTER_POWER = ["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.DisplayConfig", "--object-path",
                "/org/gnome/Mutter/DisplayConfig", "--method", "org.freedesktop.DBus.Properties.Set",
                "org.gnome.Mutter.DisplayConfig", "PowerSaveMode"]


def display_power_command(on):
    """The command that switches the display itself off or on in this kind of session, or None."""
    d = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    if _session() == "wayland":
        if "GNOME" in d and shutil.which("gdbus"):
            return MUTTER_POWER + ["<int32 0>" if on else "<int32 3>"]
        if "KDE" in d and shutil.which("kscreen-doctor"):
            return ["kscreen-doctor", "--dpms", "on" if on else "off"]
        return None
    if os.environ.get("DISPLAY") and shutil.which("xset"):
        return ["xset", "dpms", "force", "on" if on else "off"]
    return None


_timer = []                 # X11's own screen-off timer while the screen is off


def display_power(on):
    """Without a way to switch it off, the black picture of the screen saver has to do."""
    cmd = display_power_command(on)
    if not cmd:
        return False, "not possible in this session"
    if cmd[0] == "xset" and not on:
        if not _timer:
            _timer.append(XBlank().read())
        run_user(["xset", "+dpms"])                 # may be off ("keep screen on"); no timer of its own
        run_user(["xset", "dpms", "0", "0", "0"])
    rc, out = run_user(cmd, timeout=8)
    if on and _timer:
        was = _timer.pop()
        if was:
            run_user(XBlank().write(was))
    return rc == 0, out
