"""Screen brightness. Uses a real backlight when the kernel exposes one
(/sys/class/backlight), otherwise xrandr's software brightness on X11.
All functions block; call them from worker threads."""
import glob
import os
import re
import shutil

from .privileged import run_user


def _backlight():
    for d in sorted(glob.glob("/sys/class/backlight/*")):
        try:
            with open(os.path.join(d, "max_brightness")) as fh:
                mx = int(fh.read().strip())
            with open(os.path.join(d, "brightness")) as fh:
                cur = int(fh.read().strip())
            if mx > 0:
                return d, cur, mx
        except (OSError, ValueError):
            continue
    return None


def _xrandr_output():
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" or not shutil.which("xrandr") or not os.environ.get("DISPLAY"):
        return None
    rc, out = run_user(["xrandr", "--verbose"], timeout=5)
    if rc != 0:
        return None
    name, bright = None, None
    for line in out.splitlines():
        m = re.match(r"^(\S+) connected", line)
        if m and name is None:
            name = m.group(1)
        elif name and bright is None:
            b = re.match(r"\s+Brightness:\s*([\d.]+)", line)
            if b:
                bright = float(b.group(1))
                break
    return (name, bright if bright is not None else 1.0) if name else None


def status():
    """{"mode": "backlight"|"xrandr"|None, "value": 0..1, "detail": str}"""
    bl = _backlight()
    if bl:
        d, cur, mx = bl
        return {"mode": "backlight", "value": cur / mx, "detail": os.path.basename(d)}
    xo = _xrandr_output()
    if xo:
        return {"mode": "xrandr", "value": max(0.0, min(1.0, xo[1])), "detail": xo[0]}
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" and shutil.which("kscreen-doctor"):
        rc, out = run_user(["kscreen-doctor", "-o"], timeout=6)
        out = re.sub(r"\x1b\[[0-9;]*m", "", out)
        name = re.search(r"Output:\s*\d+\s+(\S+)\s+enabled", out)
        bri = re.search(r"Brightness:\s*(\d+)", out)
        if name:
            return {"mode": "kscreen", "value": int(bri.group(1)) / 100 if bri else 1.0, "detail": name.group(1)}
    if shutil.which("ddcutil"):
        rc, out = run_user(["ddcutil", "getvcp", "10", "--brief"], timeout=8)
        m = re.search(r"VCP 10 C (\d+) (\d+)", out) if rc == 0 else None
        if m:
            return {"mode": "ddc", "value": int(m.group(1)) / max(1, int(m.group(2))), "detail": "DDC/CI"}
    return {"mode": None, "value": 1.0, "detail": "no adjustable backlight on this screen"}


MIN_LEVEL = 0.08  # never go fully black from a slider


def set_level(mode, value):
    """Returns (ok, message, root_script_or_None). A root script is returned when the
    backlight file needs root and brightnessctl isn't available."""
    v = max(MIN_LEVEL, min(1.0, value))
    if mode == "backlight":
        if shutil.which("brightnessctl"):
            rc, out = run_user(["brightnessctl", "-q", "set", f"{round(v * 100)}%"])
            if rc == 0:
                return True, "", None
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
            return False, "needs root", f"echo {int(level)} > {path}"
    if mode == "kscreen":
        st = status()
        rc, out = run_user(["kscreen-doctor", f"output.{st['detail']}.brightness.{round(v * 100)}"], timeout=8)
        return rc == 0, out, None
    if mode == "ddc":
        rc, out = run_user(["ddcutil", "setvcp", "10", str(round(v * 100))], timeout=10)
        return rc == 0, out, None
    if mode == "xrandr":
        xo = _xrandr_output()
        if not xo:
            return False, "xrandr not available", None
        rc, out = run_user(["xrandr", "--output", xo[0], "--brightness", f"{v:.2f}"])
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
    out = re.sub(r"\x1b\[[0-9;]*m", "", out)
    m = re.search(r"Output:\s*\d+\s+(\S+)\s+enabled", out)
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
        for line in out.splitlines() if rc == 0 else []:
            m = re.match(r"^(\S+) connected(?: primary)?(?: \d+x\d+\+\d+\+\d+)?\s*(normal|left|right|inverted)?\s*\(", line)
            if m:
                return {"how": "xrandr", "output": m.group(1), "value": m.group(2) or "normal"}
    if _session() == "wayland":
        k = _kde_output()
        if k:
            return {"how": "kscreen", "output": k[0], "value": k[1]}
    return {"how": None, "output": None, "value": "normal"}


def _touch_devices():
    if not shutil.which("xinput"):
        return []
    rc, out = run_user(["xinput", "list", "--name-only"])
    return [l.strip() for l in out.splitlines() if rc == 0 and re.search(r"touch", l, re.I)]


def set_rotation(info, value):
    if value not in ROTATIONS:
        return False, "unknown rotation"
    if info["how"] == "xrandr":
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
