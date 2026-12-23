"""Bluetooth backend using bluetoothctl (BlueZ) and rfkill. All functions block."""
import os
import re
import shutil

from .privileged import looks_like_auth_error, run_user

MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$", re.I)


def available():
    return shutil.which("bluetoothctl") is not None


def _ctl(*args, timeout=20):
    return run_user(["bluetoothctl", *args], timeout=timeout)


def _service_down():
    """bluetoothctl waits without end while the Bluetooth service is not running. Without any Bluetooth
    hardware the service never runs; then starting it would not help."""
    return os.path.isdir("/sys/class/bluetooth") and \
        run_user(["systemctl", "is-active", "--quiet", "bluetooth"], timeout=5)[0] != 0


def status():
    st = {"available": available(), "controller": None, "powered": False, "blocked": False, "name": None,
          "service": True}
    if not st["available"]:
        return st
    rc, out = run_user(["rfkill", "list", "bluetooth"])
    if rc == 0 and re.search(r"Soft blocked:\s*yes", out):
        st["blocked"] = True
    rc, out = _ctl("show", timeout=8)
    if rc == 124 or rc != 0 and "Waiting to connect to bluetoothd" in out:
        st["service"] = not _service_down()
        return st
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


# BlueZ's own word for the kind of device -> Tapdeck's picture
_KINDS = {"audio-headset": "headset", "audio-headphones": "headset", "audio-card": "speaker", "multimedia-player": "speaker",
          "phone": "phone", "computer": "laptop", "input-keyboard": "kbd", "input-mouse": "mouse", "input-gaming": "gamepad",
          "input-tablet": "mouse", "camera-photo": "camera", "camera-video": "camera", "printer": "printer",
          "video-display": "tv", "network-wireless": "wifi"}
# many devices don't say what they are before they are paired: then the name often does
_NAMES = [(r"buds?(?![a-z])|airpods|earphone|freebuds", "earbuds"), (r"head(set|phone)|\bwh-|\bqc ?\d|jabra|arctis", "headset"),
          (r"speaker|soundbar|boom|\bjbl\b|soundcore", "speaker"), (r"keyboard|keys\b|\bk\d{3}\b", "kbd"), (r"mouse|trackball|\bmx ", "mouse"),
          (r"controller|gamepad|joy-?con|dualsense|dualshock|xbox", "gamepad"), (r"watch|\bband\b", "watch"),
          (r"iphone|galaxy|pixel|oneplus|redmi|phone", "phone"), (r"macbook|laptop|\bpc\b|desktop|thinkpad", "laptop"),
          (r"\btv\b|bravia|chromecast", "tv"), (r"printer|officejet|deskjet", "printer")]


def picture(d):
    """The icon (ui.ICONS) for a device: headset, phone, keyboard ... "bt" when nothing tells."""
    if d.get("type") in _KINDS:
        kind = _KINDS[d["type"]]
        if kind != "headset":
            return kind
    else:
        kind = None
    name = (d.get("name") or "").lower()
    return next((icon for pattern, icon in _NAMES if re.search(pattern, name) and kind in (None, "headset") and (
        kind is None or icon in ("earbuds", "headset"))), kind or "bt")


def _types():
    """{address: BlueZ's word for the kind of device}, all with one question to BlueZ."""
    import json
    rc, out = run_user(["busctl", "--json=short", "call", "org.bluez", "/", "org.freedesktop.DBus.ObjectManager",
                        "GetManagedObjects"], timeout=5)
    res = {}
    try:
        for ifaces in json.loads(out)["data"][0].values() if rc == 0 else ():
            dev = ifaces.get("org.bluez.Device1") or {}
            if "Address" in dev and "Icon" in dev:
                res[dev["Address"]["data"]] = dev["Icon"]["data"]
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        pass                                        # an old systemd or another format: the names have to do
    return res


def devices():
    """Paired devices first, then devices seen in the last scan. Each has paired/connected flags."""
    paired = {d["mac"]: d for d in _list("Paired")}
    connected = {d["mac"] for d in _list("Connected")}
    rc, out = _ctl("devices")
    seen = _parse_devices(out) if rc == 0 else []
    types = _types() if paired or seen else {}
    res = []
    for d in list(paired.values()) + [d for d in seen if d["mac"] not in paired]:
        res.append({"mac": d["mac"], "name": d["name"], "paired": d["mac"] in paired,
                    "connected": d["mac"] in connected, "type": types.get(d["mac"], "")})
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


ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|[\r\x01\x02]")

# What bluetoothctl's pairing agent asks. The first line of each comes once; the prompt behind it has no
# line end and is printed again after every other message.
QUESTION = re.compile(
    r"Request confirmation[\s\S]*?Confirm passkey (?P<confirm>\d+) \("
    r"|Request authorization[\s\S]*?(?P<accept>Accept pairing) \("
    r"|Authorize service\n[\s\S]*?Authorize service (?P<service>\S+) \("
    r"|Request PIN code[\s\S]*?(?P<pin>Enter PIN code)"
    r"|Request passkey[\s\S]*?(?P<passkey>Enter passkey)"
    r"|\[agent\] (?:PIN code|Passkey): (?P<show>\S+)\n"
    r"|(?P<gone>Request canceled)")


def pair(mac, ask=None, timeout=40):
    """Pair, trust and connect in ONE bluetoothctl session: it registers a pairing agent (without one,
    phones and keyboards fail with AuthenticationFailed) and keeps scanning, so the device found by the
    earlier scan doesn't vanish before pairing. Returns (ok, reason when it failed, needs_root).

    ask(kind, code, reply) is called when the device wants a code; most don't. kind: "confirm" = is `code`
    on both screens?, "accept" = allow it?, "show" = `code` must be typed on the device, "pin" / "passkey" =
    type the device's code here, None = the question is over. reply(text) answers, reply(None) cancels;
    both can come from any thread."""
    _check(mac)
    import codecs
    import subprocess
    import threading
    import time
    if not shutil.which("bluetoothctl"):
        return False, "bluetoothctl is not installed", False
    try:
        # this agent can show codes and ask for them; it is registered before the first command is read
        proc = subprocess.Popen(["bluetoothctl", "--agent", "KeyboardDisplay"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                env=dict(os.environ, LC_ALL="C.UTF-8"))
    except OSError as exc:
        return False, str(exc), False
    parts, replies = [], []
    read_to = number = 0                             # questions are handled up to here; number of the open one
    kind = shown = None
    cancelled = False

    def read():
        # in pieces, not lines: a prompt has no line end
        dec = codecs.getincrementaldecoder("utf-8")("replace")
        for data in iter(lambda: proc.stdout.read1(4096), b""):
            parts.append(dec.decode(data))
    reader = threading.Thread(target=read, daemon=True)
    reader.start()

    def text():
        return ANSI.sub("", "".join(parts))

    def send(cmd):
        try:
            proc.stdin.write((cmd + "\n").encode())
            proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def close():
        """No question is open any more; a late answer to it is ignored."""
        nonlocal kind, number
        number += 1
        if kind and ask:
            ask(None, "", None)
        kind = None

    def questions():
        """Pass new questions on and send the answers. True when something was asked or answered."""
        nonlocal read_to, kind, shown, cancelled
        busy = False
        said = text()
        for m in QUESTION.finditer(said, read_to):
            read_to = m.end()
            what = m.lastgroup
            code = m.group(what) if what in ("confirm", "show") else ""
            if what == "gone":
                close()
            elif what == "service":                  # the device you just paired wants to use its functions
                send("yes" if "Pairing successful" in said[:m.start()] else "no")
            elif what == "show" and code == shown:
                continue                             # printed again for every key typed on the device
            elif ask is None:
                send("no")
            else:
                close()
                kind, busy = what, True
                shown = code if what == "show" else None
                ask(what, code, lambda answer, n=number: replies.append((n, answer)))
        while replies:
            n, answer = replies.pop(0)
            if n != number or not kind:
                continue
            busy = True
            if answer is None:
                cancelled = True
                if kind != "show":
                    send("no")                       # the prompt takes the next line, whatever it is
                send(f"cancel-pairing {mac}")
            else:
                send(answer)
            kind = None                              # its window is closed
        return busy

    def wait_for(good, bad, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if questions():
                # time to read and type; after Cancel only the goodbye is left
                end = time.monotonic() + 3 if cancelled else max(end, time.monotonic() + 60)
            seen = text()
            if any(g in seen for g in good):
                return True
            if any(b in seen for b in bad):
                return False
            time.sleep(0.2)
        return None                                  # no answer in time

    wait_for(["Agent registered"], ["Failed to register"], 3)
    send("default-agent")
    send("scan on")
    wait_for([mac.upper()], [], 6)                   # give the device a moment to be seen again
    send(f"pair {mac}")
    paired = wait_for(["Pairing successful", "AlreadyExists"],
                      ["Failed to pair", "not available", "AuthenticationFailed", "AuthenticationCanceled",
                       "ConnectionAttemptFailed"], timeout)
    close()
    connected = False
    if paired:
        questions()                                  # an open prompt would swallow the next command
        send(f"trust {mac}")
        send(f"connect {mac}")
        connected = wait_for(["Connection successful"], ["Failed to connect"], 20)
        close()
    send("scan off")
    send("quit")
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    reader.join(2)                                   # its last lines
    if paired and connected is not False:
        return True, "", False
    # only the reason: what else happened nearby is printed in between
    if paired:
        m = re.search(r"Failed to connect:? *([^\n]*)", text())
        return False, "Paired, but it could not connect" + (f": {m.group(1)}" if m and m.group(1) else ""), False
    if cancelled:
        return False, "Pairing cancelled", False
    if paired is None:
        return False, "The device didn't answer. Put it in pairing mode and try again.", False
    why = re.findall(r"Failed to pair[^\n]*|Device \S+ not available", text())
    return False, why[-1] if why else "Failed to pair", False


def connect(mac):
    _check(mac)
    # without bluetoothctl's own --timeout: when that ends it, it looks like a success
    ok, out, root = _act(["bluetoothctl", "connect", mac], timeout=30)
    if ok and "Connection successful" not in out:
        return False, "The device did not answer. Switch it on and bring it closer.", False
    return ok, out, root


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
    secs = re.search(r"DiscoverableTimeout:\s*(0x[0-9a-f]+|\d+)", out, re.I)
    return {"visible_secs": int(secs.group(1), 0) if secs else 0, "address": m.group(1) if m else None, "alias": alias.group(1).strip() if alias else None,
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
