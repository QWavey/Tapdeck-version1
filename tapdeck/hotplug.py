"""Notice when adapters and drives are plugged in or removed, by comparing /sys snapshots
(no extra packages, no root). Each device appears once, as its most specific kind: a USB Wi-Fi
stick is reported as Wi-Fi, not also as 'USB device'."""
import os
import re
import threading

# USB vendor:product -> name, for devices without a kernel class that says what they are
KNOWN_USB = {
    "0bda:2838": "RTL-SDR", "0bda:2832": "RTL-SDR", "1d50:6089": "HackRF One", "1d50:60a1": "Airspy",
    "1d50:6108": "LimeSDR", "0403:601f": "LimeSDR Mini", "0456:b673": "ADALM-Pluto (PlutoSDR)",
    "2cf0:5246": "bladeRF", "2cf0:5250": "bladeRF 2.0", "1df7:3000": "SDRplay RSP1", "1df7:3010": "SDRplay RSP2",
    "0483:5740": "Flipper Zero", "1d50:6098": "Ubertooth One", "1915:521f": "nRF52 dongle",
    "10c4:ea60": "CP210x serial adapter", "1a86:7523": "CH340 serial adapter", "0403:6001": "FTDI serial adapter",
    "1546:01a7": "u-blox GPS", "1546:01a8": "u-blox GPS",
}
SDR_NAMES = {"RTL-SDR", "HackRF One", "Airspy", "LimeSDR", "LimeSDR Mini", "ADALM-Pluto (PlutoSDR)", "bladeRF",
             "bladeRF 2.0", "SDRplay RSP1", "SDRplay RSP2"}


# What the menu entry of an app says (name, description, categories, keywords) when it is made for such a device;
# the best fit first. A Flipper also talks to any serial terminal.
APPS_FOR = {"sdr": (r"sdr|ham ?radio|software[ -]defined[ -]radio",),
            "flipper": (r"flipper", r"\bserial[ ;-]?(?:port|terminal|console|communication|monitor)")}


def apps_for(kind, apps):
    """The installed apps that fit a device of this kind, [] when there is none."""
    for words in APPS_FOR.get(kind, ()):
        found = [a for a in apps if re.search(words, ";".join([a.name, a.comment, a.keywords, *a.categories]), re.I)]
        if found:
            return found
    return []


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _real(path):
    try:
        return os.path.realpath(path)
    except OSError:
        return path


def scan(sysfs="/sys"):
    """{key: {"kind", "name", "detail", "path"}} for removable / USB things worth telling about."""
    found = {}
    net = os.path.join(sysfs, "class", "net")
    for name in sorted(os.listdir(net)) if os.path.isdir(net) else []:
        base = os.path.join(net, name)
        if os.path.isdir(os.path.join(base, "wireless")) or os.path.exists(os.path.join(base, "phy80211")):
            dev = _real(os.path.join(base, "device"))
            found[f"net:{name}"] = {"kind": "wifi", "name": name, "path": dev,
                                    "detail": os.path.basename(_real(os.path.join(base, "device", "driver")))}
    bt = os.path.join(sysfs, "class", "bluetooth")
    for name in sorted(os.listdir(bt)) if os.path.isdir(bt) else []:
        if ":" in name:
            continue
        found[f"bt:{name}"] = {"kind": "bluetooth", "name": name, "detail": "",
                               "path": _real(os.path.join(bt, name, "device"))}
    blk = os.path.join(sysfs, "block")
    empty = []
    for name in sorted(os.listdir(blk)) if os.path.isdir(blk) else []:
        if not name.startswith("sd"):
            continue
        base = os.path.join(blk, name)
        path = _real(os.path.join(base, "device"))
        if _read(os.path.join(base, "removable")) == "1" or "/usb" in path:
            model = " ".join(x for x in (_read(os.path.join(base, "device", "vendor")),
                                         _read(os.path.join(base, "device", "model"))) if x)
            size = _read(os.path.join(base, "size"))
            if size == "0":                    # a card reader without a card: a drive once a card is in it
                empty.append(path)
                continue
            gb = int(size) * 512 / 1e9 if size.isdigit() else 0
            found[f"disk:{name}"] = {"kind": "drive", "name": model or name, "path": path, "dev": name,
                                     "detail": f"{gb:.0f} GB" if gb >= 1 else ""}
    inp = os.path.join(sysfs, "class", "input")
    for name in sorted(os.listdir(inp)) if os.path.isdir(inp) else []:
        if not name.startswith("input"):
            continue
        base = os.path.join(inp, name)
        ev = _read(os.path.join(base, "capabilities", "ev"))
        try:
            real = int(ev.split()[-1], 16) & 0x100002 == 0x100002     # EV_KEY + EV_REP: a real keyboard
        except (ValueError, IndexError):
            real = False
        keys = _read(os.path.join(base, "capabilities", "key")).split()
        if keys and not int(keys[-1], 16) >> 30 & 1:
            real = False                       # no letter A: the buttons of a headset, a remote
        title = _read(os.path.join(base, "name"))
        if real and title and not title.endswith("(AVRCP)"):
            # keyed by name: the inputN number changes when the keyboard comes back
            found[f"kbd:{title}"] = {"kind": "keyboard", "name": title, "detail": "",
                                     "path": _real(os.path.join(base, "device"))}
    usb = os.path.join(sysfs, "bus", "usb", "devices")
    claimed = [v["path"] for v in found.values()] + empty
    names = sorted(os.listdir(usb)) if os.path.isdir(usb) else []
    disks = [_real(os.path.join(blk, n)) for n in os.listdir(blk)] if os.path.isdir(blk) else []
    for name in names:
        if ":" in name or name.startswith("usb"):
            continue                                   # interfaces and root hubs
        base = os.path.join(usb, name)
        vid, pid = _read(os.path.join(base, "idVendor")), _read(os.path.join(base, "idProduct"))
        if not vid:
            continue
        if _read(os.path.join(base, "bDeviceClass")) == "09":
            continue                                   # hubs
        path = _real(base)
        if any(c.startswith(path + os.sep) or c == path for c in claimed):
            continue                                   # already reported as Wi-Fi / Bluetooth / drive
        if any(n.startswith(name + ":") and _read(os.path.join(usb, n, "bInterfaceClass")) == "08" for n in names) \
                and not any(d.startswith(path + os.sep) for d in disks):
            continue                                   # a drive that still spins up: reported once it is there
        known = KNOWN_USB.get(f"{vid}:{pid}")
        product = _read(os.path.join(base, "product")) or _read(os.path.join(base, "manufacturer"))
        kind = "sdr" if known in SDR_NAMES else ("flipper" if known == "Flipper Zero" else "usb")
        found[f"usb:{vid}:{pid}:{name}"] = {"kind": kind, "name": known or product or f"{vid}:{pid}",
                                            "detail": "", "path": path}
    return found


def signature(sysfs="/sys"):
    """Cheap fingerprint (a few directory listings) that changes when hardware comes or goes."""
    out = []
    for d in ("class/net", "class/bluetooth", "block", "class/input", "bus/usb/devices"):
        try:
            names = sorted(os.listdir(os.path.join(sysfs, d)))
        except OSError:
            names = []
        out.append(tuple(names))
        if d == "block":                       # a card put into a reader that was already there
            out.append(tuple(_read(os.path.join(sysfs, d, n, "size")) for n in names if n.startswith("sd")))
    return out


LABEL = {"keyboard": "Keyboard", "wifi": "Wi-Fi adapter", "bluetooth": "Bluetooth adapter", "drive": "USB drive", "sdr": "SDR",
         "flipper": "Flipper Zero", "usb": "USB device"}


def describe(info, added):
    if info["kind"] == "keyboard" and not added and not re.search("bluetooth|uhid", info.get("path", "")):       # (those only went to sleep)
        return (f"Keyboard disconnected: {info['name']}. If typing stops, press the reset button on the back "
                "of the keyboard.")
    what = LABEL.get(info["kind"], "Device")
    verb = "connected" if added else "removed"
    name = info["name"] if info["kind"] not in ("flipper",) else ""
    extra = f" · {info['detail']}" if info.get("detail") and added else ""
    return f"{what} {verb}" + (f": {name}" if name else "") + extra


class Watcher:
    """Calls on_change(added: dict, removed: dict) from a background thread."""

    def __init__(self, on_change, interval=2.0, sysfs="/sys"):
        self.on_change, self.interval, self.sysfs = on_change, interval, sysfs
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop.set()

    def _run(self):
        try:
            mark = signature(self.sysfs)
            last = scan(self.sysfs)
        except OSError:
            return
        prev = dict(last)
        settled, age = 0, {}
        while not self._stop.wait(self.interval):
            try:
                new = signature(self.sysfs)
                settled = settled + 1 if new == mark else 0
                mark = new
                if settled > 5:            # nothing was plugged in or out: no need to read every device again
                    continue
                now = scan(self.sysfs)
            except OSError:
                continue
            age = {k: age.get(k, 0) + 1 for k in now}      # in how many scans in a row
            # a slow Wi-Fi or Bluetooth stick is a bare USB device for some seconds: wait for what it becomes
            # (not when it was one before: then this is only its driver going)
            for k, v in now.items():
                if v["kind"] == "usb" and k not in last and age[k] < 4 and not any(
                        (o.get("path") or "").startswith(v["path"] + "/") for o in last.values()):
                    prev.pop(k, None)
            added, removed, last = diff(last, prev, now)
            prev = now
            if added or removed:
                self.on_change(added, removed)


def diff(last, prev, now):
    """Debounced change between scans: something counts once seen in two scans in a row
    (a USB stick first appears as a bare USB device, a moment later as a drive).
    Returns (added, removed, new_reported_state)."""
    stable = {k: v for k, v in now.items() if k in prev}
    keep = {k: v for k, v in last.items() if k in now or k in prev}
    reported = {**keep, **stable}
    added = {k: v for k, v in stable.items() if k not in last}
    removed = {k: v for k, v in last.items() if k not in now and k not in prev}
    # the same hardware under a new name (wlan0 -> wlan0mon, "USB device" -> "USB drive"): no notice
    paths = [v.get("path") or "" for v in reported.values()]
    for k, v in list(removed.items()):
        p = v.get("path") or ""
        if p and any(q == p or q.startswith(p + "/") or p.startswith(q + "/") for q in paths):
            del removed[k]
            for ak, av in list(added.items()):
                if av["kind"] == v["kind"] and (av.get("path") or "") == p:
                    del added[ak]
    for k, v in list(added.items()):        # a bare USB device that is part of a reported drive/adapter
        p = v.get("path") or ""
        if v["kind"] == "usb" and any((o.get("path") or "").startswith(p + "/") for kk, o in reported.items() if kk != k):
            del added[k]
    return added, removed, reported
