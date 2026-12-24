"""Status bar readings. Every reader returns None when the value is not available."""
import glob
import os
import socket
import subprocess
import time


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return None


_sensors = {}                    # which files are there -> those to ask, the best one first


def _temp_files():
    """The processor's own sensor first. (On a PC the first zone is often one on the mainboard, which stays cool.)"""
    zones = tuple(sorted(glob.glob("/sys/class/thermal/thermal_zone*/temp")))
    if zones not in _sensors:
        def rank(z):
            kind = (_read(os.path.join(os.path.dirname(z), "type")) or "").lower()
            return 0 if kind == "x86_pkg_temp" or "cpu" in kind else 2
        chips = [os.path.join(h, "temp1_input") for h in sorted(glob.glob("/sys/class/hwmon/hwmon*"))
                 if _read(os.path.join(h, "name")) in ("coretemp", "k10temp", "zenpower")]
        _sensors.clear()
        _sensors[zones] = [f for _, _, f in sorted([(rank(z), i, z) for i, z in enumerate(zones)] + [(1, i, c) for i, c in enumerate(chips)])]
    return _sensors[zones]


def cpu_temp():
    for zone in _temp_files():
        v = _read(zone)
        if v and v.lstrip("-").isdigit():
            return int(v) / 1000.0
    return None


def _batteries(base="/sys/class/power_supply"):
    """This device's own batteries. A connected keyboard, mouse or headset has a node there too (scope Device)."""
    return [node for node in sorted(glob.glob(os.path.join(base, "*")))
            if _read(os.path.join(node, "type")) == "Battery" and _read(os.path.join(node, "scope")) != "Device"]


def battery(base="/sys/class/power_supply"):
    """Percent from a power_supply battery node. The stock PocketTerm35 has no fuel gauge,
    so this is usually None there."""
    for node in _batteries(base):
        cap = _read(os.path.join(node, "capacity"))
        if cap and cap.isdigit():
            return int(cap)
    return None


def ip_address():
    """Address of the interface that holds the default route, without sending anything."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # TEST-NET address; connect() on UDP sends no packet
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def _essid(iface):
    """Name of the connected network, asked from the kernel directly (no helper program to start)."""
    import array
    import fcntl
    import struct
    buf = array.array("B", bytes(33))
    addr, _ = buf.buffer_info()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        req = struct.pack("16sPHH", iface.encode()[:15], addr, 32, 0).ljust(40, b"\0")
        n = struct.unpack("16sPHH", fcntl.ioctl(s, 0x8B1B, req)[:struct.calcsize("16sPHH")])[2]    # SIOCGIWESSID
        return bytes(buf[:min(n, 32)]).rstrip(b"\0").decode("utf-8", "replace")
    finally:
        s.close()


_ssid_tool = [0.0, None]        # when the slow way was last used, and its answer


def wifi_ssid():
    """Runs every few seconds: the kernel is asked first; iwgetid/nmcli (new processes, which keep the Pi
    warm) only where that does not work, and at most twice a minute."""
    cards = [os.path.basename(os.path.dirname(p)) for p in sorted(glob.glob("/sys/class/net/*/wireless"))]
    answers = 0
    for c in cards:
        try:
            name = _essid(c)
        except (OSError, ImportError):           # (one in monitor or hotspot mode can refuse: ask the others)
            continue
        if name:
            return name
        answers += 1
    if answers:
        return None
    if not cards and not glob.glob("/sys/class/net/*/phy80211") and os.path.isdir("/sys/class/net"):
        return None                                  # no Wi-Fi card at all
    now = time.monotonic()
    if _ssid_tool[0] and now - _ssid_tool[0] < 30:
        return _ssid_tool[1]
    _ssid_tool[:] = [now, _ssid_from_tools()]
    return _ssid_tool[1]


def _ssid_from_tools():
    for argv in (["iwgetid", "-r"], ["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi", "list", "--rescan", "no"]):
        try:
            out = subprocess.run(argv, capture_output=True, text=True, timeout=2, encoding="utf-8",
                                 errors="replace").stdout
        except (OSError, subprocess.TimeoutExpired):
            continue
        if argv[0] == "iwgetid":
            if out.strip():
                return out.strip()
        else:
            for line in out.splitlines():
                if line.startswith("yes:"):
                    return line[4:].replace("\\\\", "\x00").replace("\\:", ":").replace("\x00", "\\")
    return None


def battery_details(base="/sys/class/power_supply"):
    """{"percent", "status", "minutes"} for the first battery, or None. minutes = time left
    (discharging) or until full (charging), when the battery reports its power or current."""
    for node in _batteries(base):
        cap = _read(os.path.join(node, "capacity")) or ""
        status = _read(os.path.join(node, "status")) or "Unknown"

        def n(f):
            v = (_read(os.path.join(node, f)) or "").strip()
            return int(v) if v.lstrip("-").isdigit() else None
        now, full, rate = n("energy_now"), n("energy_full"), n("power_now")
        if now is None or rate in (None, 0):
            now, full, rate = n("charge_now"), n("charge_full"), n("current_now")
        minutes = None
        if now is not None and rate:
            rate = abs(rate)
            if status == "Discharging":
                minutes = int(now / rate * 60)
            elif status == "Charging" and full:
                minutes = int(max(0, full - now) / rate * 60)
        return {"percent": int(cap) if cap.isdigit() else None, "status": status,
                "minutes": minutes if minutes is not None and 0 < minutes < 48 * 60 else None}
    return None


def charging(base="/sys/class/power_supply"):
    """Is it plugged in? A phone at a computer's weak port may use more than it gets, the battery says "Discharging" then."""
    for node in _batteries(base):
        return _read(os.path.join(node, "status")) in ("Charging", "Full") or plugged(base)
    return False


def plugged(base="/sys/class/power_supply"):
    try:
        nodes = os.listdir(base)
    except OSError:
        return False
    return any(_read(os.path.join(base, n, "type")) in ("USB", "Mains") and _read(os.path.join(base, n, "online")) == "1" for n in nodes)


def snapshot():
    return {"temp": cpu_temp(), "battery": battery(), "charging": charging(), "ip": ip_address(),
            "ssid": wifi_ssid()}
