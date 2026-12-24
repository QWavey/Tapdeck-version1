"""Preview mode (`python -m tapdeck --preview`): try the whole UI on any PC.

Everything here is sample data held in memory. Nothing on the machine is changed:
no Wi-Fi, Bluetooth, apt or sudo calls are made. The status bar shows PREVIEW.
"""
import atexit
import math
import os
import re
import shutil
import time
from dataclasses import replace

from .missing import Item, Packages
from .net import HOTSPOT

HERE = os.path.dirname(os.path.abspath(__file__))
APPS_DIR = os.path.join(HERE, "preview_apps")


def snapshot():
    return {"temp": 48.0 + (time.time() % 7), "battery": 76, "charging": False, "ip": "192.168.1.42",
            "ssid": PreviewNet.current}


class PreviewNet:
    current = "HomeNet"

    def __init__(self):
        self.radio = True
        self.mode = {"wlan0": "managed", "wlan1": "managed"}
        self.known = {"HomeNet", "Workshop", "Office-Old"}
        self.nets = [("HomeNet", 82, "WPA2"), ("Workshop", 64, "WPA2"), ("Cafe Guest", 51, ""),
                     ("FRITZ!Box 7590 XY", 40, "WPA2"), ("Neighbour 5G", 22, "WPA3"), ("Printer-Setup", 15, "")]

    def status(self):
        time.sleep(0.4)
        wifi = []
        for name, monitor_ok in (("wlan0", False), ("wlan1", True)):
            mon = self.mode[name] == "monitor"
            on = self.radio and not mon
            cur = PreviewNet.current if (on and name == "wlan0") else None
            if PreviewNet.hotspot["active"] and name == PreviewNet.hotspot_on_iface:
                cur = HOTSPOT
            wifi.append({"name": name, "mode": self.mode[name], "monitor_ok": monitor_ok,
                         "state": "connected" if cur else ("unmanaged" if mon else ("disconnected" if self.radio else "unavailable")),
                         "connection": cur, "ssid": cur, "channel": "6" if cur else None,
                         "ip": "192.168.1.42" if cur else None, "signal": 82 if cur else None})
        return {"nm": True, "radio": self.radio, "wifi": wifi,
                "ethernet": [{"name": "eth0", "state": "unavailable", "ip": None}]}

    def scan(self, iface=None, rescan=True):
        time.sleep(1.2 if rescan else 0.2)
        if not self.radio:
            return []
        chans = [("6", "2437 MHz"), ("36", "5180 MHz"), ("11", "2462 MHz"), ("1", "2412 MHz"), ("44", "5220 MHz"), ("6", "2437 MHz")]
        return [{"ssid": s, "signal": sig, "security": sec, "in_use": s == PreviewNet.current,
                 "known": s in self.known, "profiles": [s] if s in self.known else [], "bssid": "AA:BB:CC:10:20:%02X" % i,
                 "chan": chans[i % len(chans)][0], "freq": chans[i % len(chans)][1], "rate": "130 Mbit/s"}
                for i, (s, sig, sec) in enumerate(self.nets)]

    def set_radio(self, on):
        time.sleep(0.6)
        self.radio = on
        if not on:
            PreviewNet.current = None
        return True, "", False

    def connect(self, ssid, password=None, iface=None, hidden=False, profile=None):
        time.sleep(1.5)
        if ssid not in self.known and any(s == ssid and sec for s, _, sec in self.nets) and not password:
            return False, "Secrets were required, but not provided.", False
        if password is not None and len(password) < 8 and password:
            return False, "Wrong password (preview: use 8+ characters)", False
        self.known.add(ssid)
        PreviewNet.current = ssid
        if hidden and not any(s == ssid for s, _, _ in self.nets):
            self.nets.append((ssid, 33, "WPA2"))
        return True, f"Connected to {ssid}", False

    def disconnect(self, iface):
        time.sleep(0.5)
        PreviewNet.current = None
        return True, "", False

    def forget(self, names):
        time.sleep(0.4)
        self.known.difference_update(names)
        if PreviewNet.current in names:
            PreviewNet.current = None
        return True, "", False

    # ---- advanced
    settings = {}
    hotspot = {"exists": False, "active": False, "ssid": None}
    hotspot_on_iface = None

    def iface_details(self, iface):
        return {"mac": "B8:27:EB:12:34:56" if iface == "wlan0" else "00:C0:CA:AB:CD:EF",
                "driver": "brcmfmac" if iface == "wlan0" else "rt2800usb", "country": "DE",
                "modes": ["managed", "AP"] if iface == "wlan0" else ["managed", "AP", "monitor"]}

    def connection_settings(self, name):
        return dict(self.settings.setdefault(name, {
            "connection.autoconnect": "yes", "802-11-wireless.cloned-mac-address": "", "ipv4.method": "auto",
            "ipv4.addresses": "", "ipv4.gateway": "", "ipv4.dns": ""}))

    def modify(self, name, props, reapply=True):
        time.sleep(0.6)
        self.connection_settings(name)
        self.settings[name].update(props)
        return True, "", False

    def saved_networks(self):
        auto = lambda n: self.connection_settings(n)["connection.autoconnect"] == "yes"
        return sorted([{"name": n, "autoconnect": auto(n), "active": n == PreviewNet.current} for n in self.known | {"Office-Old"}],
                      key=lambda n: (not n["active"], n["name"].lower()))

    def profile_info(self, name):
        if name == HOTSPOT:
            return {"ssid": PreviewNet.hotspot["ssid"], "security": "wpa-psk"}
        is_open = any(s == name and not sec for s, _, sec in self.nets)
        return {"ssid": name, "security": "" if is_open else "wpa-psk"}

    def is_hidden(self, name):
        return False

    def saved_password(self, name):
        return True, "sample-password-123", False

    def hotspot_state(self):
        return dict(PreviewNet.hotspot)

    def hotspot_on(self, iface, ssid=None, password=None):
        time.sleep(1.0)
        if ssid:
            PreviewNet.hotspot.update(exists=True, ssid=ssid)
        if not PreviewNet.hotspot["exists"]:
            return False, "no hotspot profile yet", False
        PreviewNet.hotspot["active"] = True
        PreviewNet.hotspot_on_iface = iface
        PreviewNet.current = None
        return True, "", False

    def hotspot_off(self):
        time.sleep(0.5)
        PreviewNet.hotspot["active"] = False
        return True, "", False

    def monitor_script(self, iface, on):
        return f"#preview-monitor {iface} {'on' if on else 'off'}"


class PreviewBt:
    def __init__(self):
        self.powered = True
        self.devs = [{"mac": "AA:BB:CC:00:00:01", "name": "Keyboard K380", "paired": True, "connected": True},
                     {"mac": "AA:BB:CC:00:00:02", "name": "Headphones", "paired": True, "connected": False}]
        self.nearby = [{"mac": "AA:BB:CC:00:00:03", "name": "Phone", "paired": False, "connected": False},
                       {"mac": "AA:BB:CC:00:00:04", "name": "Speaker", "paired": False, "connected": False}]

    def available(self):
        return True

    def status(self):
        time.sleep(0.3)
        return {"available": True, "controller": "B8:27:EB:00:00:00", "powered": self.powered,
                "blocked": False, "name": "pocketterm",
                "connected": [d for d in self.devs if d["connected"]] if self.powered else []}

    def devices(self):
        return [dict(d) for d in self.devs] if self.powered else []

    def scan(self, seconds=8):
        time.sleep(2.5)
        for d in self.nearby:
            if all(x["mac"] != d["mac"] for x in self.devs):
                self.devs.append(dict(d))
        return self.devices()

    def _find(self, mac):
        return next(d for d in self.devs if d["mac"] == mac)

    def set_power(self, on):
        time.sleep(0.6)
        self.powered = on
        return True, "", False

    def pair(self, mac, ask=None):
        time.sleep(2)
        d = self._find(mac)
        if ask and d["name"] == "Phone":           # phones compare a code
            said = []
            ask("confirm", "123456", said.append)
            for _ in range(200):
                if said:
                    break
                time.sleep(0.1)
            ask(None, "", None)
            if said != ["yes"]:
                return False, "Pairing cancelled", False
        d["paired"] = d["connected"] = True
        return True, "", False

    def connect(self, mac):
        time.sleep(1.2)
        self._find(mac)["connected"] = True
        return True, "", False

    def disconnect(self, mac):
        time.sleep(0.5)
        self._find(mac)["connected"] = False
        return True, "", False

    def remove(self, mac):
        time.sleep(0.5)
        self.devs = [d for d in self.devs if d["mac"] != mac]
        return True, "", False

    adapter = {"address": "B8:27:EB:00:00:00", "alias": "pocketterm", "discoverable": False, "pairable": True}
    trusted = {"AA:BB:CC:00:00:01"}

    def adapter_info(self):
        return dict(PreviewBt.adapter)

    def set_discoverable(self, on):
        time.sleep(0.4)
        PreviewBt.adapter["discoverable"] = on
        return True, "", False

    def set_pairable(self, on):
        time.sleep(0.4)
        PreviewBt.adapter["pairable"] = on
        return True, "", False

    def set_alias(self, name):
        PreviewBt.adapter["alias"] = name
        return True, "", False

    def device_info(self, mac):
        d = self._find(mac)
        return {"name": d["name"], "type": "input-keyboard" if "Keyboard" in d["name"] else "audio-headset",
                "trusted": mac in PreviewBt.trusted, "paired": d["paired"], "connected": d["connected"],
                "battery": 85 if d["connected"] else None}

    def set_trusted(self, mac, on):
        (PreviewBt.trusted.add if on else PreviewBt.trusted.discard)(mac)
        return True, "", False


class PreviewRoot:
    """Stands in for privileged.Root. Any password of 4+ characters is accepted."""

    def __init__(self, tk_root, net):
        self.tk, self.net, self.password = tk_root, net, None

    def needs_password(self):
        return self.password is None

    def check_password(self, pw, done):
        ok = len(pw) >= 4
        if ok:
            self.password = pw
        self.tk.after(700, done, ok)

    def forget(self):
        self.password = None

    def run(self, script, on_line=None, on_done=None, env=None, stdin_text=None):
        if script.startswith("#preview-monitor"):
            _, iface, state = script.split()
            if iface == "wlan0" and state == "on":
                msg = "command failed: Operation not supported (-95)"
                self.tk.after(900, lambda: on_done and on_done(1, msg))
                return
            self.net.mode[iface] = "monitor" if state == "on" else "managed"
            self.tk.after(900, lambda: on_done and on_done(0, f"{iface} switched"))
            return
        kind = re.search(r'echo "(\w+)" > "\$D/kind"', script)
        kind = kind.group(1) if kind else ""
        if kind == "check":
            lines = ["@@STEP 1 1 Refreshing package lists"] + [f"dlstatus:{i}:{i * 20}:Retrieving file {i} of 5" for i in range(1, 6)]
            lines += ["@@UPGRADABLE"] + [f"{n}/kali-rolling {v} arm64 [upgradable from: {o}]" for n, v, o in (
                ("libc6", "2.41-9", "2.41-7"), ("openssl", "3.5.1-1", "3.5.0-2"), ("firefox-esr", "128.6.0esr-1", "128.5.1esr-1"),
                ("python3.13", "3.13.5-2", "3.13.4-1"), ("raspi-firmware", "1.20251201", "1.20251015"))] + ["@@DONE"]
            self._play(lines, on_line, on_done)
            return
        if script.startswith("#preview-autologin"):
            self.tk.after(600, lambda: on_done and on_done(0, ""))
            return
        if kind == "repair":
            self._play(["@@STEP 1 2 Finishing interrupted installs", "@@STEP 2 2 Fixing broken dependencies",
                        "0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.", "@@DONE"], on_line, on_done)
            return
        if kind == "update":
            self.updated = True
            self._fake_update(on_line, on_done)
            return
        self.tk.after(500, lambda: on_done and on_done(0, ""))

    def _play(self, lines, on_line, on_done):
        for i, l in enumerate(lines):
            self.tk.after(220 * (i + 1), lambda l=l: on_line and on_line(l))
        self.tk.after(220 * (len(lines) + 2), lambda: on_done and on_done(0, ""))

    def _fake_update(self, on_line, on_done):
        lines = ["@@STEP 1 4 Refreshing package lists"]
        lines += [f"dlstatus:{i}:{p}:Retrieving file {i} of 6" for i, p in enumerate((10, 30, 55, 75, 90, 100), 1)]
        lines += ["Reading package lists...", "@@STEP 2 4 Upgrading packages",
                  "12 upgraded, 1 newly installed, 0 to remove and 0 not upgraded."]
        lines += [f"pmstatus:pkg{i}:{i * 7.5:.1f}:Installing pkg{i}" for i in range(1, 8)]
        lines += ["dpkg: error processing package libdemo1 (--configure):", "Errors were encountered while processing:",
                  " libdemo1", "E: Sub-process /usr/bin/dpkg returned an error code (1)",
                  "@@HEAL Finishing half-installed packages", "@@HEAL Repairing dependencies", "@@TRY 2"]
        lines += [f"pmstatus:pkg{i}:{i * 7.5:.1f}:Installing pkg{i}" for i in range(8, 14)]
        lines += ["@@STEP 3 4 Removing unused packages", "0 upgraded, 0 newly installed, 2 to remove and 0 not upgraded.",
                  "pmstatus:old-lib:50.0:Removing old-lib", "pmstatus:old-lib:100.0:Removed old-lib",
                  "@@STEP 4 4 Cleaning the package cache", "@@DONE"]
        for i, l in enumerate(lines):
            self.tk.after(250 * (i + 1), lambda l=l: on_line and on_line(l))
        self.tk.after(250 * (len(lines) + 2), lambda: on_done and on_done(0, ""))


class PreviewScreen:
    value = 0.8

    def status(self, prefer="auto"):
        mode = prefer if prefer in ("soft", "xrandr") else "backlight"
        return {"mode": mode, "value": PreviewScreen.value, "detail": "sample " + mode}

    def set_level(self, mode, value):
        PreviewScreen.value = value
        return True, "", None

    rot = "normal"
    blank = 600

    def rotation(self):
        return {"how": "xrandr", "output": "DPI-1", "value": PreviewScreen.rot}

    def set_rotation(self, info, value):
        PreviewScreen.rot = value
        return True, ""

    def blanking(self):
        return {"supported": True, "seconds": PreviewScreen.blank}

    def set_blanking(self, seconds):
        PreviewScreen.blank = seconds
        return True, ""

    def display_power(self, on):
        return True, ""


class PreviewMonitor:
    """Sample readings that wander a little each second."""

    def __init__(self):
        import random
        self.r = random.Random(7)
        self.cpu, self.temp, self.mem = 18.0, 51.0, 0.42
        self.procs = [{"pid": 812, "user": "kali", "cpu": 6.0, "mem": 4.1, "name": "plasmashell"},
                      {"pid": 1204, "user": "kali", "cpu": 3.5, "mem": 2.2, "name": "python3"},
                      {"pid": 655, "user": "root", "cpu": 1.2, "mem": 1.5, "name": "Xorg"},
                      {"pid": 1490, "user": "kali", "cpu": 0.8, "mem": 6.3, "name": "firefox-esr"},
                      {"pid": 402, "user": "root", "cpu": 0.3, "mem": 0.4, "name": "NetworkManager"}]

    class Sampler:
        def __init__(self, outer):
            self.o = outer

        def sample(self):
            o, r = self.o, self.o.r
            o.cpu = max(2, min(97, o.cpu + r.uniform(-9, 9)))
            o.temp = max(42, min(78, o.temp + (o.cpu - 30) * 0.03 + r.uniform(-0.6, 0.6)))
            o.mem = max(0.2, min(0.9, o.mem + r.uniform(-0.01, 0.01)))
            gb = 1024 ** 3
            return {"cpu": o.cpu, "cores": [max(0, min(100, o.cpu + r.uniform(-15, 15))) for _ in range(4)],
                    "temp": o.temp, "mem": {"total": 4 * gb, "used": o.mem * 4 * gb, "swap_total": gb, "swap_used": 0},
                    "disk": {"total": 58 * gb, "used": 21.4 * gb}, "uptime": 3 * 3600 + 1260, "freq": 1500 + r.choice([0, 300, 900]),
                    "rx": r.uniform(2e3, 9e4), "tx": r.uniform(1e3, 2e4), "load": (0.42, 0.38, 0.31)}

    def sampler(self):
        return PreviewMonitor.Sampler(self)

    def throttled(self):
        return []

    def top_processes(self, n=6):
        return self.procs[:n]

    def end_process(self, pid):
        p = next((x for x in self.procs if x["pid"] == pid), None)
        if p and p["user"] == "root":
            return False, "belongs to another user", True
        self.procs = [x for x in self.procs if x["pid"] != pid]
        return True, "", False


class PreviewSession:
    def saver_settings(self):
        return {}

    def saver_reload(self):
        return []

    def lock(self):
        time.sleep(0.3)
        return True, ""

    def logout(self):
        return True, ""

    def screenshot(self):
        time.sleep(0.5)
        return True, "~/Pictures/Screenshots/tapdeck-sample.png"

    def connection_test(self):
        time.sleep(1.5)
        return [("Router 192.168.1.1", True, "3 ms"), ("DNS lookup", True, "debian.org → 151.101.2.132 in 24 ms"),
                ("Internet", True, "reached deb.debian.org in 41 ms")]


class PreviewFiles:
    """The real file code, pointed at a sample folder tree in a temp directory."""

    def __init__(self):
        import tempfile
        from . import files as real
        self.real = real
        self.root = tempfile.mkdtemp(prefix="tapdeck-preview-")
        atexit.register(self.stop)               # (4 MB, and the tests open hundreds of previews)
        tree = {"Downloads/kali-2025.4-rpi.img.xz": 2_400_000, "Downloads/notes.txt": 420,
                "Documents/setup-log.txt": 5_120, "Documents/wifi-survey.csv": 18_000,
                "Pictures/Screenshots/tapdeck-20261218-1830.png": 48_000, "captures/home-net.pcapng": 1_900_000,
                "scripts/backup.sh": 900, "README.md": 1_300, ".bashrc": 3_500,
                "USB-STICK/firmware/waveshare-35dpi-5b.dtbo": 2_048, "USB-STICK/handshakes.zip": 64_000}
        for rel, size in tree.items():
            full = os.path.join(self.root, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as fh:
                fh.write(b"x" * size)
        # a few real files so the viewer has something to show
        with open(os.path.join(self.root, "Downloads", "notes.txt"), "w", encoding="utf-8") as fh:
            fh.write("PocketTerm notes\n================\n\n" + "\n".join(
                f"{i:02d}. checked channel {i} - {'busy' if i % 3 == 0 else 'quiet'}" for i in range(1, 41)))
        with open(os.path.join(self.root, "scripts", "backup.sh"), "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\n# copy captures to the USB stick\ncp -r ~/captures /media/USB-STICK/\necho done\n")
        _write_png(os.path.join(self.root, "Pictures", "Screenshots", "tapdeck-20261218-1830.png"), 320, 200)

    def stop(self):
        shutil.rmtree(self.root, ignore_errors=True)
        atexit.unregister(self.stop)

    def home(self):
        return self.root

    def places(self):
        return [("Home", self.root)] + [(d, os.path.join(self.root, d)) for d in ("Downloads", "Documents", "Pictures")] + \
            [("USB-STICK", os.path.join(self.root, "USB-STICK"))]

    def list_dir(self, path, show_hidden=False, sort="name"):
        return self.real.list_dir(path, show_hidden, sort)

    def open_default(self, path):
        return True, ""

    def paste(self, mode, src, folder):
        return self.real.paste(mode, src, folder)

    def clean_leftovers(self, folder):
        return self.real.clean_leftovers(folder)

    def removable_mount(self, path):
        usb = os.path.join(self.root, "USB-STICK")
        return usb if os.path.abspath(path).startswith(usb) else None

    def eject(self, mount_point):
        return True, ""

    def rename(self, path, new):
        return self.real.rename(path, new)

    def mkdir(self, parent, name):
        return self.real.mkdir(parent, name)

    def trash(self, path):
        dest = os.path.join(self.root, ".Trash")
        os.makedirs(dest, exist_ok=True)
        ok, msg = self.real.paste("move", path, dest)      # (a second file of that name gets "(2)")
        return ok, "" if ok else msg

    def delete(self, path):
        return self.real.delete(path)


class PreviewAudio:
    vol, muted = 0.45, False

    def status(self):
        return {"tool": "wpctl", "volume": PreviewAudio.vol, "muted": PreviewAudio.muted}

    def set_volume(self, tool, v):
        PreviewAudio.vol = v
        return True, ""

    def set_muted(self, tool, m):
        PreviewAudio.muted = m
        return True, ""


class PreviewUpgrades:
    """Update → Packages with made-up versions; installing only waits (PreviewRoot)."""
    LIST = [("curl", "8.17.0-3", "8.16.0-2"), ("firefox-esr", "140.6.0esr-1", "140.5.0esr-1"), ("gimp", "3.0.6-2", "3.0.4-6"),
            ("libc6", "2.42-9", "2.42-7"), ("linux-image-rpi-2712", "1:6.18.2-1+rpt1", "1:6.12.47-1+rpt1"),
            ("network-manager", "1.54.3-1", "1.54.2-2"), ("openssh-client", "1:10.2p1-4", "1:10.2p1-2"),
            ("openssl", "3.6.1-1", "3.6.0-2"), ("python3.13", "3.13.11-1", "3.13.9-1"), ("vlc", "3.0.22-1", "3.0.21-10")]

    def upgradable(self):
        time.sleep(0.4)
        return list(self.LIST)

    def details(self, name):
        return {"text": "Sample description of " + name, "size": "3.4 MB"}


class PreviewWindows:
    """Stands in for windows.py."""

    def __init__(self):
        from .windows import _window
        self.open = [
            _window(1, "Kali Docs: Raspberry Pi 5 — Firefox ESR", "firefox-esr", "firefox.desktop"),
            _window(2, "holiday-2026.xcf [RGB, 1 layer] 1920x1080 – GIMP", "Gimp", "gimp.desktop"),
            _window(3, "handshake.pcapng", "Wireshark", "wireshark.desktop", minimized=True)]

    def listing(self):
        return list(self.open), ""

    def activate(self, win):
        return win in self.open

    def close(self, win):
        self.open = [w for w in self.open if w != win]
        return True


class PreviewSelfUpdate:
    """Pretends a newer release exists; installing only waits."""
    UpdateError = Exception

    def latest_release(self, token=None):
        time.sleep(1.0)
        return {"tag": "v9.9.0", "name": "Tapdeck 9.9.0 (sample)", "published": "2026-12-24", "via": "preview",
                "notes": "New\n- Sample release shown in preview mode\n- Nothing is downloaded or installed"}

    def is_newer(self, tag, current=None):
        return True

    def install_release(self, tag, token=None, log=print):
        for step in ("Downloading…", "Unpacking…", "Installing…"):
            log(step)
            time.sleep(0.6)
        return "~/.local/share/tapdeck"

    def restart_command(self):
        return None

    def prepare_release(self, tag, token=None, log=print):
        time.sleep(0.8)
        return "/tmp/tapdeck-update-preview/src/Tapdeck"


class PreviewStartup:
    state = {"dm": "sddm", "enabled": False, "user": "kali"}

    def autologin_status(self):
        time.sleep(0.3)
        return dict(PreviewStartup.state)

    def current_user(self):
        return "kali"

    def current_session(self):
        return "plasmax11"

    def autologin_script(self, dm, on, user, session=None):
        PreviewStartup.state.update(enabled=on, user=user)
        return "#preview-autologin"


class PreviewPackages(Packages):
    """A few packages in memory. nmap has extras; netdiscover prints that it misses programs."""
    LISTED = {
        "ndiff": ("compares two scan results", 338000), "zenmap": ("graphical front end for nmap", 742000),
        "nmap-common": ("architecture independent files for nmap", 4200000), "ncat": ("reads and writes data across networks", 480000),
        "arp-scan": ("finds the devices in the local network", 512000),
        "wireless-tools": ("tools for the Wireless Extensions of Linux", 112000),
        "python3-netifaces": ("network interfaces for Python programs", 21400)}
    HAS = {"iwpriv": "wireless-tools", "arp-scan": "arp-scan"}

    def __init__(self):
        super().__init__(run=lambda *a: (1, "", ""), which=lambda name: None)
        self.have = {"nmap-common"}

    def installed(self):
        return self.have

    def owner(self, path):
        return None

    def details(self, names):
        return {n: Item(n, "printed", *self.LISTED[n]) for n in names if n in self.LISTED}

    def by_command(self, name):
        return self.HAS.get(name)

    def _by_file(self, pattern):
        return []

    def extras(self, app):
        time.sleep(0.2)
        info = self.details(self.LISTED)
        return [replace(info[n], level=level) for n, level in (("ncat", "recommended"), ("ndiff", "optional"),
                                                               ("zenmap", "optional"))
                if n not in self.have] if app.program() == "nmap" else []

    @staticmethod
    def printed(command):
        return (b" \x1b[33m[!]\x1b[0m \x1b[33mWarning: Recommended app \x1b[31marp-scan\x1b[33m was not found.\x1b[0m\r\n"
                b" \x1b[33m[!]\x1b[0m \x1b[33mWarning: Recommended app \x1b[31miwpriv\x1b[33m was not found.\x1b[0m\r\n"
                b" \x1b[33m[!]\x1b[0m \x1b[33mWarning: Recommended app \x1b[31mlanmapper\x1b[33m was not found. install @ "
                b"\x1b[36mhttps://example.org/lanmapper\x1b[0m\r\n" if "netdiscover" in command else b"")

    def play(self, script, on_line, on_done):
        """The install, a little faster than a real one."""
        import tkinter as tk
        names = re.search(r"^work (.+?) </dev/null", script, re.M).group(1).split()
        lines = ["Reading package lists...", "Building dependency tree...", "The following NEW packages will be installed:",
                 "  " + " ".join(names)]
        lines += [f"dlstatus:{i}:{p}:Retrieving file {i} of 4" for i, p in enumerate((20, 45, 70, 100), 1)]
        for i, n in enumerate(names):
            lines += [f"Unpacking {n} ...", f"pmstatus:{n}:{100 * i / len(names) + 10:.1f}:Preparing {n}", f"Setting up {n} ...",
                      f"pmstatus:{n}:{100 * (i + 1) / len(names):.1f}:Installed {n}"]
        after = tk._get_default_root().after
        for i, line in enumerate(lines):
            after(150 * (i + 1), on_line, line)

        def done():
            self.have.update(names)
            on_done(0, "")
        after(150 * (len(lines) + 2), done)


class PreviewCli:
    """Command forms from the bundled help texts of a few everyday tools; no program is run."""
    folder = os.path.join(HERE, "preview_help")

    def programs(self):
        return sorted(f[:-4] for f in os.listdir(self.folder) if f.count(".") == 1 and "-" not in f)

    def interfaces(self):
        return ["eth0", "wlan0", "wlan1", "lo"]

    def interface_note(self, name):
        return {"eth0": "cable · not connected", "wlan0": "Wi-Fi · connected", "wlan1": "Wi-Fi · not connected"}.get(name, "only this device")

    def load(self, name, sub=(), fresh=False):
        from . import cliform
        time.sleep(0.3)

        def read(fn):
            try:
                with open(os.path.join(self.folder, fn), encoding="utf-8") as fh:
                    return fh.read()
            except OSError:
                return ""
        base = "-".join([name] + list(sub))
        text, full = read(base + ".txt"), read(base + ".all.txt")
        if not text:
            return cliform.make(name, sub, {"text": "", "short": "", "why": "There is no sample help text for it in the preview."})

        def run(argv):
            return (full if argv[-1] == "all" else text), True
        return cliform.make(name, sub, cliform.read_help(name, sub, name, run=run))


RUN_SECS = 4.0


def play_run(app, sess, code=0, lines=("Preview: nothing is really started.", "step 1 of 3 …", "step 2 of 3 …", "step 3 of 3 …")):
    """A run of a command form in the preview: a few lines, then it ends."""
    def show(text):
        if sess.alive:
            with sess.lock:
                sess.stream.feed(text.encode("utf-8"))
                sess.dirty = True

    def end():
        if sess.alive:
            sess.alive, sess.exit_code, sess.dirty = False, code, True
            sess.on_exit(sess)
    show("\x1b[2J\x1b[H")
    for i, line in enumerate(lines):
        app.root.after(int(RUN_SECS * 1000 * i / len(lines)), show, line + "\r\n")
    app.root.after(int(RUN_SECS * 1000), end)


def _png(w, h, rows, color_type=2):
    """PNG file content in pure Python. rows: the pixel bytes of each line (type 2: RGB, 6: RGBA)."""
    import struct
    import zlib

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, color_type, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + r for r in rows))) + chunk(b"IEND", b""))


def _write_png(path, w, h):
    """A small gradient PNG, so the picture viewer can be tried in preview mode."""
    with open(path, "wb") as fh:
        fh.write(_png(w, h, [bytes(v for x in range(w) for v in (x * 255 // w, y * 255 // h, 180)) for y in range(h)]))


# Sample app pictures: background colour and a white shape, a test on x, y from -1 to 1. Drawn when needed,
# so preview mode has no picture files of its own; sample apps without one show the default icon.
SAMPLE_ICONS = {
    "tapdeck-globe": ("#e8702a", lambda x, y: x * x + y * y < .42 and abs(y) > .06 and abs(x) > .06
                      and not .85 < x * x / .13 + y * y / .42 < 1.25),
    "tapdeck-keys": ("#4a7fd6", lambda x, y: (-.6 < y < -.25 and abs(x) < .55) or (0 < y < .62 and any(
        abs(x - c) < .14 for c in (-.41, 0, .41)) and not .24 < y < .38)),
    "tapdeck-code": ("#2f9e6e", lambda x, y: abs(y) < .5 and .3 < abs(x) + abs(y) * .8 - .1 < .56),
    "tapdeck-paint": ("#8d5bd0", lambda x, y: x * x + y * y < .42 and (x - .32) ** 2 + (y - .3) ** 2 > .05
                      and all((x - a) ** 2 + (y - b) ** 2 > .014 for a, b in ((-.3, -.1), (0, -.35), (.32, -.18)))),
    "tapdeck-ball": ("#d9a514", lambda x, y: .2 < x * x + y * y < .45 or x * x + y * y < .06),
    "tapdeck-play": ("#d8484f", lambda x, y: -.36 < x < .6 and abs(y) < (.6 - x) * .6),
    "tapdeck-wave": ("#1f8fb3", lambda x, y: abs(x) < .68 and abs(y - .4 * math.sin(x * 7)) < .15),
    "tapdeck-page": ("#5b6fd8", lambda x, y: abs(x) < .45 and abs(y) < .62
                     and not (abs(x) < .3 and any(abs(y - c) < .06 for c in (-.3, 0, .3)))),
}


class PreviewIcons:
    """Stands in for appicons.Loader."""

    def __init__(self, names):
        pass

    def load(self, batch):
        return {(name, size): self._draw(size, *SAMPLE_ICONS[name]) if name in SAMPLE_ICONS else None
                for name, size in batch}

    @staticmethod
    def _draw(size, color, shape):
        bg = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
        steps = [(i + .5) / 3 for i in range(3)]             # 3 x 3 samples per pixel: smooth edges
        rows = []
        for py in range(size):
            row = bytearray()
            for px in range(size):
                pts = [((px + a) * 2 / size - 1, (py + b) * 2 / size - 1) for a in steps for b in steps]
                inside = sum(max(abs(x) - .5, 0) ** 2 + max(abs(y) - .5, 0) ** 2 < .2 for x, y in pts)   # round corners
                white = sum(bool(shape(x, y)) for x, y in pts) / 9
                row += bytes([round(c + (255 - c) * white) for c in bg] + [inside * 255 // 9])
            rows.append(row)
        return _png(size, size, rows, 6)
