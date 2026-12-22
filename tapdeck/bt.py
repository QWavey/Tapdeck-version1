"""Bluetooth backend using bluetoothctl (BlueZ) and rfkill. All functions block."""
import re
import shutil

from .privileged import looks_like_auth_error, run_user

MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$", re.I)


def available():
    return shutil.which("bluetoothctl") is not None


def _ctl(*args, timeout=20):
    return run_user(["bluetoothctl", *args], timeout=timeout)


def status():
    st = {"available": available(), "controller": None, "powered": False, "blocked": False, "name": None}
    if not st["available"]:
        return st
    rc, out = run_user(["rfkill", "list", "bluetooth"])
    if rc == 0 and re.search(r"Soft blocked:\s*yes", out):
        st["blocked"] = True
    rc, out = _ctl("show", timeout=8)
    if rc != 0 or "No default controller" in out:
        return st
    m = re.search(r"Controller ([0-9A-F:]{17})", out, re.I)
    st["controller"] = m.group(1) if m else "yes"
    st["powered"] = bool(re.search(r"Powered:\s*yes", out))
    m = re.search(r"Alias:\s*(.+)", out) or re.search(r"Name:\s*(.+)", out)
    st["name"] = m.group(1).strip() if m else None
    st["connected"] = _list("Connected") if st["powered"] else []
    return st


def _parse_devices(out):
    res = []
    for line in out.splitlines():
        m = re.match(r"^Device ([0-9A-F:]{17}) (.*)$", line.strip(), re.I)
        if m:
            res.append({"mac": m.group(1), "name": m.group(2).strip() or m.group(1)})
    return res


def _list(kind):
    rc, out = _ctl("devices", kind)
    if rc == 0 and "Invalid" not in out:
        return _parse_devices(out)
    legacy = {"Paired": "paired-devices"}.get(kind)
    if legacy:
        rc, out = _ctl(legacy)
        return _parse_devices(out) if rc == 0 else []
    return []


def devices():
    """Paired devices first, then devices seen in the last scan. Each has paired/connected flags."""
    paired = {d["mac"]: d for d in _list("Paired")}
    connected = {d["mac"] for d in _list("Connected")}
    rc, out = _ctl("devices")
    seen = _parse_devices(out) if rc == 0 else []
    res = []
    for d in list(paired.values()) + [d for d in seen if d["mac"] not in paired]:
        res.append({"mac": d["mac"], "name": d["name"], "paired": d["mac"] in paired,
                    "connected": d["mac"] in connected})
    res.sort(key=lambda d: (not d["connected"], not d["paired"], d["name"].lower()))
    return res


def _act(argv, timeout=25):
    rc, out = run_user(argv, timeout=timeout)
    ok = rc == 0 and not re.search(r"Failed|Error|not available", out)
    return ok, out, (not ok) and looks_like_auth_error(out)


def set_power(on):
    if on:
        rc, out = run_user(["rfkill", "unblock", "bluetooth"])
        if rc != 0 and looks_like_auth_error(out):
            return False, out, True
    return _act(["bluetoothctl", "power", "on" if on else "off"])


def scan(seconds=8):
    run_user(["bluetoothctl", "--timeout", str(seconds), "scan", "on"], timeout=seconds + 5)
    return devices()


def _check(mac):
    if not MAC_RE.match(mac):
        raise ValueError("bad device address")


def pair(mac, timeout=40):
    """Pair, trust and connect in ONE bluetoothctl session: it registers a pairing agent (without one,
    phones and keyboards fail with AuthenticationFailed) and keeps scanning, so the device found by the
    earlier scan doesn't vanish before pairing. Returns (ok, output, needs_root)."""
    _check(mac)
    import shutil
    import subprocess
    import threading
    import time
    if not shutil.which("bluetoothctl"):
        return False, "bluetoothctl is not installed", False
    try:
        proc = subprocess.Popen(["bluetoothctl"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1,
                                env=dict(__import__("os").environ, LC_ALL="C.UTF-8"))
    except OSError as exc:
        return False, str(exc), False
    lines = []
    threading.Thread(target=lambda: [lines.append(l) for l in proc.stdout], daemon=True).start()

    def send(cmd):
        try:
            proc.stdin.write(cmd + "\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def wait_for(good, bad, seconds):
        end = time.monotonic() + seconds
        seen = 0
        while time.monotonic() < end:
            text = "".join(lines[seen:])
            if any(g in text for g in good):
                return True
            if any(b in text for b in bad):
                return False
            time.sleep(0.2)
        return None                                  # no answer in time

    send("agent NoInputNoOutput")
    send("default-agent")
    send("scan on")
    wait_for([mac.upper()], [], 6)                   # give the device a moment to be seen again
    send(f"pair {mac}")
    paired = wait_for(["Pairing successful", "AlreadyExists"],
                      ["Failed to pair", "not available", "AuthenticationFailed", "AuthenticationCanceled",
                       "ConnectionAttemptFailed"], timeout)
    if paired:
        send(f"trust {mac}")
        send(f"connect {mac}")
        connected = wait_for(["Connection successful"], ["Failed to connect"], 20)
    else:
        connected = False
    send("scan off")
    send("quit")
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    out = "".join(lines)
    if paired is None:
        out += "\nThe device didn't answer. Put it in pairing mode and try again."
    ok = bool(paired) and connected is not False
    return ok, out, (not ok) and looks_like_auth_error(out)


def connect(mac):
    _check(mac)
    return _act(["bluetoothctl", "--timeout", "20", "connect", mac], timeout=30)


def disconnect(mac):
    _check(mac)
    return _act(["bluetoothctl", "disconnect", mac])


def remove(mac):
    _check(mac)
    return _act(["bluetoothctl", "remove", mac])


# ------------------------------------------------------------ advanced
ALIAS_RE = re.compile(r"^[\w .\-]{1,40}$")


def adapter_info():
    rc, out = _ctl("show", timeout=8)
    if rc != 0:
        return None
    flag = lambda k: bool(re.search(rf"{k}:\s*yes", out))
    m = re.search(r"Controller ([0-9A-F:]{17})", out, re.I)
    alias = re.search(r"Alias:\s*(.+)", out)
    return {"address": m.group(1) if m else None, "alias": alias.group(1).strip() if alias else None,
            "discoverable": flag("Discoverable"), "pairable": flag("Pairable")}


def set_discoverable(on):
    return _act(["bluetoothctl", "discoverable", "on" if on else "off"])


def set_pairable(on):
    return _act(["bluetoothctl", "pairable", "on" if on else "off"])


def set_alias(name):
    if not ALIAS_RE.match(name):
        return False, "Use letters, digits, spaces, . _ - (max 40)", False
    return _act(["bluetoothctl", "system-alias", name])


def device_info(mac):
    _check(mac)
    rc, out = _ctl("info", mac)
    if rc != 0:
        return None
    get = lambda k: (re.search(rf"{k}:\s*(.+)", out) or [None, None])[1]
    bat = re.search(r"Battery Percentage:\s*\S+\s*\((\d+)\)", out)
    return {"name": (get("Name") or mac).strip(), "type": (get("Icon") or "").strip(),
            "trusted": (get("Trusted") or "").strip() == "yes", "paired": (get("Paired") or "").strip() == "yes",
            "connected": (get("Connected") or "").strip() == "yes", "battery": int(bat.group(1)) if bat else None}


def set_trusted(mac, on):
    _check(mac)
    return _act(["bluetoothctl", "trust" if on else "untrust", mac])
