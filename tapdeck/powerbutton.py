"""The device's power button: Tapdeck hears it first and asks what to do, instead of the desktop's
"powers off in 60 seconds" window.

The button is an input device (/dev/input/event*). Reading it needs permission; a udev rule gives the person
at the screen access to devices that ONLY have power keys, never to a keyboard.

On a phone it works like on every phone: pressed shortly the screen goes off and is locked, held it asks.
"""
import glob
import os
import select
import struct
import threading
import time

KEY_POWER = 116
KEY_VOLUMEDOWN = 114
KEY_Q = 16
EVENT = struct.Struct("llHHi")
RULE = "/etc/udev/rules.d/71-tapdeck-power-button.rules"      # before 73-seat-late, which applies "uaccess"
KNOWN = ("pwr_button", "Power Button", "gpio_ir_recv-power")  # Raspberry Pi 5, PCs
# Whatever the maker called it (pm8941_pwrkey, qpnp_pon …): what its driver says it can do. The power key, the
# volume keys beside it, and not a single other key. (udev compares this text; the second one is of a 32-bit kernel.)
ONLY_POWER = ("1[0-9a-f]000000000000 0", "1[0-9a-f]0000 0 0 0")
LONG = 0.6                  # seconds: held on a phone
TOGETHER = 0.3              # seconds: pressed so close to Volume down it is a screenshot (PocketTerm OS takes it) and no press
CHOICES = [("ask", "Ask"), ("poweroff", "Shut down"), ("sleep", "Sleep"), ("reboot", "Reboot")]


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _has(mask, bit):
    """`mask` is the kernel's list of 64-bit (or 32-bit) hex words, highest first."""
    words = mask.split()
    size = 64 if any(len(w) > 8 for w in words) or struct.calcsize("l") == 8 else 32
    try:
        return bool(int(words[-1 - bit // size], 16) >> (bit % size) & 1)
    except (IndexError, ValueError):
        return False


def devices(sysfs="/sys/class/input", dev="/dev/input", key=KEY_POWER):
    """[{"path", "name", "only_power", "readable"}] of everything with a power key (or another one)."""
    out = []
    for d in sorted(glob.glob(os.path.join(sysfs, "event*"))):
        keys = _read(os.path.join(d, "device", "capabilities", "key"))
        if keys and _has(keys, key):
            path = os.path.join(dev, os.path.basename(d))
            out.append({"path": path, "name": _read(os.path.join(d, "device", "name")),
                        "only_power": not _has(keys, KEY_Q), "readable": os.access(path, os.R_OK)})
    return out


def rule_script(found=()):
    """Root script: let the person at the screen read the power button (and nothing else)."""
    names = list(KNOWN) + [d["name"] for d in found if d["only_power"] and d["name"] not in KNOWN]
    lines = ["# Tapdeck: the person at the screen may read the power button (never a keyboard)"]
    for n in names:
        if n and not set(n) & set('"\\\n*?[|'):
            lines.append(f'ACTION!="remove", SUBSYSTEM=="input", KERNEL=="event*", ATTRS{{name}}=="{n}", TAG+="uaccess"')
    lines += [f'ACTION!="remove", SUBSYSTEM=="input", KERNEL=="event*", ATTRS{{capabilities/key}}=="{keys}", TAG+="uaccess"'
              for keys in ONLY_POWER]
    body = "\n".join(lines)
    # written beside it and then moved: on a full or read-only card no empty rule stays, and it counts as failed
    return (f"if cat > {RULE}.new <<'TAPDECK_RULE' && chmod 644 {RULE}.new && mv -f {RULE}.new {RULE}\n{body}\nTAPDECK_RULE\n"
            f"then :; else rm -f {RULE}.new; echo 'the rule could not be written to /etc' >&2; exit 1; fi\n"
            "udevadm control --reload && udevadm trigger --subsystem-match=input --action=change && udevadm settle --timeout=5\n"
            "exit 0")


class Listener:
    """Calls on_press() (from its own thread) once per press. With on_long, a press counts when the button is let
    go, and on_long() is called instead while it is held. beside: finds the devices with Volume down (on many phones not
    the one with the power button). Both buttons together are a screenshot then, which is made by somebody else."""

    def __init__(self, on_press, find=devices, on_long=None, beside=None):
        self.on_press, self.find, self.on_long, self.beside = on_press, find, on_long, beside
        self._held, self._both = {}, False       # {button: when it was pressed}, a screenshot until both are let go
        self._down = None               # when it was pressed (only with on_long)
        self._stop_r, self._stop_w = os.pipe()
        self.open = {}                  # path -> fd
        self._last = 0.0

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        try:
            os.write(self._stop_w, b"x")
        except OSError:
            pass

    def _open_new(self):
        for d in self.find() + (self.beside() if self.beside else []):
            if d["path"] not in self.open and d["readable"]:
                try:
                    self.open[d["path"]] = os.open(d["path"], os.O_RDONLY | os.O_NONBLOCK)
                except OSError:
                    pass

    def _run(self):
        while True:
            self._open_new()
            fds = {fd: p for p, fd in self.open.items()}
            # nothing readable yet (no permission, keyboard unplugged): look again now and then
            wait = None if fds else 20
            if self._down is not None:
                wait = max(0, self._down + LONG - time.monotonic())
            ready, _, _ = select.select([self._stop_r] + list(fds), [], [], wait)
            if not ready and self._down is not None and time.monotonic() - self._down >= LONG:
                self._down = None
                self.on_long()
                continue
            if self._stop_r in ready:
                for fd in fds:
                    os.close(fd)
                return
            events = []
            # with two devices always both, in the order in which it happened: Volume down may still lie unread in its own
            # when the end of the press has already come out of the other one
            for fd in list(fds) if self.beside and ready else ready:
                try:
                    data = os.read(fd, EVENT.size * 64)
                except BlockingIOError:
                    continue
                except OSError:
                    data = b""
                if not data:                                # the device is gone
                    os.close(fd)
                    self.open.pop(fds[fd], None)
                    self._down = None
                    self._held.clear()
                    time.sleep(1)
                    continue
                events += [EVENT.unpack_from(data, i) for i in range(0, len(data) - EVENT.size + 1, EVENT.size)]
            for s, us, kind, code, value in sorted(events, key=lambda e: e[:2]):
                if kind != 1:
                    continue
                if self.beside and self._together(code, value, s + us / 1e6):
                    self._down = None
                elif code != KEY_POWER:
                    continue
                elif value == 1 and time.monotonic() - self._last > 0.4:
                    self._last = time.monotonic()
                    if self.on_long:
                        self._down = self._last
                    else:
                        self.on_press()
                elif value == 0 and self._down is not None:
                    self._down = None
                    self.on_press()

    def _together(self, code, value, when):
        """Does this event belong to a screenshot? Only the kernel's own times count: whoever else hears the buttons has to
        come to the same answer."""
        if code not in (KEY_POWER, KEY_VOLUMEDOWN) or value not in (0, 1):
            return False
        if value:
            other = self._held.get(KEY_POWER if code == KEY_VOLUMEDOWN else KEY_VOLUMEDOWN)
            self._held[code] = when
            self._both = self._both or other is not None and abs(when - other) <= TOGETHER
            return self._both
        self._held.pop(code, None)
        was, self._both = self._both, self._both and bool(self._held)
        return was


def desktop_settings():
    """{setting: value} that keep the desktop from acting on the button too."""
    from .guard import GSetting, KSetting, XfSetting
    d = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    if "GNOME" in d:
        return {GSetting("org.gnome.settings-daemon.plugins.power", "power-button-action"): "'nothing'"}
    if "XFCE" in d:
        return {XfSetting("xfce4-power-manager", "/xfce4-power-manager/power-button-action", "uint"): "0"}
    if "KDE" in d:
        return {KSetting("powerdevilrc", [state, "SuspendAndShutdown"], "PowerButtonAction"): "0"
                for state in ("AC", "Battery", "LowBattery")}
    return {}


def desktop_reload():
    """KDE reads its power settings only when told."""
    if "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
        return [["qdbus6", "org.kde.Solid.PowerManagement", "/org/kde/Solid/PowerManagement", "refreshStatus"]]
    return []
