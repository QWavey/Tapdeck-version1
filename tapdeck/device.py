"""What Tapdeck runs on: the PocketTerm, a phone or something else, what it is called, and which parts of
the screen are not free (camera hole, round corners)."""
import functools
import glob
import json
import os
import socket

SCREEN_FILE = "/etc/ptos/screen.json"
KEYS = (16, 30, 44, 28, 57)          # Q, A, Z, Enter, Space: only a real keyboard has all of them
# what PC makers leave in the name field when they forget it
NO_NAME = ("to be filled", "system product", "default string", "not specified", "not applicable", "o.e.m", "unknown", "none")


def _read(path, most=4096):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read(most).replace("\0", "").strip()
    except OSError:
        return ""


def ptos():
    """PocketTerm OS: Openbox without bars, and nothing else that belongs to a desktop."""
    return "PTOS" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")


def in_front():
    """The class of the window that has the keyboard, small letters. PocketTerm OS writes it down at every change; "" anywhere else."""
    return _read(os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "ptos-front")).lower()


def buzz(ms=None):
    """A short vibration, when the system has a helper for it (PocketTerm OS: a socket that takes the length in milliseconds, or a space for
    the length the user chose). Never waits, never fails."""
    if not ptos():
        return
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.setblocking(False)
            s.sendto(str(ms or " ").encode(), os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "ptos-buzz"))
    except (OSError, AttributeError):
        pass


@functools.lru_cache(maxsize=None)
def model(root="/"):
    return _read(os.path.join(root, "proc/device-tree/model"))


def is_pi():
    return "Raspberry" in model()


def is_pi5():
    """Also its keyboard version (Raspberry Pi 500) and the module of it: only these can cut their own power."""
    return is_pi() and ("Raspberry Pi 5" in model() or "Module 5" in model())


def has_keyboard(sysfs="/sys/class/input"):
    """A keyboard that is part of the device or plugged in. (One over Bluetooth comes and goes.)"""
    from .powerbutton import _has
    for d in glob.glob(os.path.join(sysfs, "event*", "device")):
        keys = _read(os.path.join(d, "capabilities", "key"))
        if keys and all(_has(keys, k) for k in KEYS) and _read(os.path.join(d, "id", "bustype")) != "0005":
            return True
    return False


def is_phone(sysfs="/sys/class"):
    """No keyboard, but a battery of its own. The PocketTerm never counts, also when its keyboard is unplugged."""
    if ptos():
        return True
    if os.name != "posix" or is_pi():
        return False
    from .sysinfo import battery
    return battery(os.path.join(sysfs, "power_supply")) is not None and not has_keyboard(os.path.join(sysfs, "input"))


def phone_shape(w, h):
    """An upright screen as narrow or as long as only phones have it. (A monitor on its side is wider.)"""
    return h > w and (w <= 720 or h >= 1.9 * w)


@functools.lru_cache(maxsize=None)
def name(root="/"):
    """How the device is called in sentences: "restart the …"."""
    found = model(root)
    if "Raspberry" in found:
        return "PocketTerm"
    for line in _read(os.path.join(root, "etc/machine-info")).splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "PRETTY_HOSTNAME" and value.strip(" \"'"):
            return value.strip(" \"'")[:30]
    for text in (found, _read(os.path.join(root, "sys/class/dmi/id/product_name"))):
        # (chip makers' boards have names like "Qualcomm Technologies, Inc. kona MTP": nobody calls a phone that)
        if 2 < len(text) <= 30 and "Inc." not in text and not any(x in text.lower() for x in NO_NAME):
            return text
    return "phone" if ptos() else "device"


def safe_area(path=SCREEN_FILE):
    """{"top": px, "corner": px, "hole": (x, y, w, h) or None}. A value that makes no sense counts as not there."""
    def px(v, most):
        return type(v) is int and 0 <= v <= most
    out = {"top": 0, "corner": 0, "hole": None}
    try:
        d = json.loads(_read(path) or "{}")
    except ValueError:
        return out
    if not isinstance(d, dict):
        return out
    for key in ("top", "corner"):
        if px(d.get(key), 200):
            out[key] = d[key]
    hole = d.get("hole")
    if isinstance(hole, list) and len(hole) == 4 and px(hole[0], 4000) and px(hole[1], 200) and \
            all(px(v, 400) and v for v in hole[2:]):
        out["hole"] = tuple(hole)
    return out
