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
    if mode == "xrandr":
        xo = _xrandr_output()
        if not xo:
            return False, "xrandr not available", None
        rc, out = run_user(["xrandr", "--output", xo[0], "--brightness", f"{v:.2f}"])
        return rc == 0, out, None
    return False, "not adjustable", None
