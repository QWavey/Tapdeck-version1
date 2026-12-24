"""Hotplug detection on a fake /sys tree."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import hotplug  # noqa: E402


def w(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


class HotplugTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sys = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def usb(self, name, vid, pid, product="", cls="00"):
        base = os.path.join(self.sys, "devices", "usb1", name)
        for f, v in (("idVendor", vid), ("idProduct", pid), ("product", product), ("bDeviceClass", cls)):
            w(os.path.join(base, f), v)
        os.makedirs(os.path.join(self.sys, "bus", "usb", "devices"), exist_ok=True)
        link = os.path.join(self.sys, "bus", "usb", "devices", name)
        try:
            os.symlink(base, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            # no symlinks (Windows without rights): use a real dir with the same files
            for f, v in (("idVendor", vid), ("idProduct", pid), ("product", product), ("bDeviceClass", cls)):
                w(os.path.join(link, f), v)
        return base

    def test_sdr_flipper_and_hub(self):
        self.usb("1-1", "0bda", "2838", "RTL2838UHIDIR")
        self.usb("1-2", "0483", "5740", "Flipper Zero")
        self.usb("1-3", "05e3", "0610", "USB2.0 Hub", cls="09")
        found = hotplug.scan(self.sys)
        kinds = sorted((v["kind"], v["name"]) for v in found.values())
        self.assertEqual(kinds, [("flipper", "Flipper Zero"), ("sdr", "RTL-SDR")])

    def test_drive_and_wifi(self):
        w(os.path.join(self.sys, "block", "sdb", "removable"), "1")
        w(os.path.join(self.sys, "block", "sdb", "size"), str(64 * 10**9 // 512))
        w(os.path.join(self.sys, "block", "sdb", "device", "model"), "Ultra Fit")
        os.makedirs(os.path.join(self.sys, "class", "net", "wlan1", "wireless"))
        found = hotplug.scan(self.sys)
        self.assertEqual(found["disk:sdb"]["kind"], "drive")
        self.assertEqual(found["disk:sdb"]["detail"], "64 GB")
        self.assertEqual(found["net:wlan1"]["kind"], "wifi")
        self.assertEqual(hotplug.describe(found["disk:sdb"], True), "USB drive connected: Ultra Fit · 64 GB")


    def test_card_reader(self):
        """Empty: nothing to report. A card put in or taken out: a drive that comes or goes."""
        self.usb("1-2", "05e3", "0749", "Card Reader")
        size = os.path.join(self.sys, "block", "sda", "size")
        w(size, "0")
        w(os.path.join(self.sys, "block", "sda", "removable"), "1")
        w(os.path.join(self.sys, "block", "sda", "device", "model"), "STORAGE DEVICE")
        real, dev = hotplug._real, os.path.join(self.sys, "block", "sda", "device")
        usb = real(os.path.join(self.sys, "bus", "usb", "devices", "1-2"))
        scans = []
        with mock.patch("tapdeck.hotplug._real", lambda f: os.path.join(usb, "host0", "0") if f == dev else real(f)):
            for s in ("0", "62333952", "62333952", "0", "0"):
                w(size, s)
                scans.append(hotplug.scan(self.sys))
        self.assertEqual([list(s) for s in scans], [[], ["disk:sda"], ["disk:sda"], [], []])
        last, seen = scans[0], []
        for prev, now in zip(scans, scans[1:]):
            a, r, last = hotplug.diff(last, prev, now)
            seen.append((list(a), list(r)))
        self.assertEqual(seen, [([], []), (["disk:sda"], []), ([], []), ([], ["disk:sda"])])

    def watch(self, scans):
        """What the Watcher reports for these scans (the last one stays): [(added, removed)]."""
        seen, n = [], []
        watcher = hotplug.Watcher(lambda a, r: seen.append((list(a), list(r))), interval=0)

        def scan(_):
            n.append(1)
            return dict(scans[min(len(n), len(scans)) - 1])

        def signature(_):                       # changes with the hardware; ends the loop when it is idle
            if len(n) > len(scans) + 12 or calls.append(1) or len(calls) > 60:
                watcher.stop()
            return sorted(scans[min(len(n) + 1, len(scans)) - 1])
        calls = []
        with mock.patch("tapdeck.hotplug.scan", scan), mock.patch("tapdeck.hotplug.signature", signature):
            watcher._run()
        return seen

    def test_slow_wifi_stick_is_reported_once(self):
        usb = {"usb:x": {"kind": "usb", "name": "802.11 NIC", "path": "/d/usb1/1-2"}}
        wifi = {"net:wlan1": {"kind": "wifi", "name": "wlan1", "path": "/d/usb1/1-2/1-2:1.0"}}
        self.assertEqual(self.watch([{}, usb, usb, usb, wifi]), [(["net:wlan1"], [])])
        self.assertEqual(self.watch([{}, usb]), [(["usb:x"], [])], "a plain USB device is still reported, later")
        self.assertEqual(self.watch([{}, wifi]), [(["net:wlan1"], [])])
        self.assertEqual(self.watch([wifi, usb]), [(["usb:x"], [])], "its driver was unloaded: as before, not \"removed\"")

    def test_slow_drive_is_reported_once(self):
        """A disk that spins up: nothing while only the USB side is there, then the drive.
        (The interface folder is faked: a name with ':' can't be made on Windows.)"""
        base = self.usb("1-2", "0781", "5583", "Ultra Fit")
        self.usb("1-3", "1234", "0001", "Gadget")
        listdir, read = os.listdir, hotplug._read
        usb = os.path.join(self.sys, "bus", "usb", "devices")
        cls = {"1-2:1.0": "08", "1-3:1.0": "ff"}
        with mock.patch("tapdeck.hotplug.os.listdir", lambda d: listdir(d) + (list(cls) if d == usb else [])), \
                mock.patch("tapdeck.hotplug._read", lambda f: cls.get(os.path.basename(os.path.dirname(f))) or read(f)):
            self.assertEqual([i["name"] for i in hotplug.scan(self.sys).values()], ["Gadget"])
            # a stick that only offers a CD drive never becomes sdX: shown as a USB device
            os.makedirs(os.path.join(self.sys, "block", "sr0"))
            real = hotplug._real
            with mock.patch("tapdeck.hotplug._real", lambda f: os.path.join(real(os.path.join(usb, "1-2")), "host0", "sr0")
                            if f.endswith("sr0") else real(f)):
                self.assertEqual(sorted(i["name"] for i in hotplug.scan(self.sys).values()), ["Gadget", "Ultra Fit"])
        self.assertTrue(os.path.isdir(base))

    def test_debounce_and_renames(self):
        d = hotplug.diff
        wlan0 = {"kind": "wifi", "name": "wlan0", "path": "/d/usb1/1-1/1-1:1.0"}
        mon = dict(wlan0, name="wlan0mon")
        a, r, last = d({}, {}, {"net:wlan0": wlan0})            # seen once: not yet
        self.assertEqual((a, r), ({}, {}))
        a, r, last = d(last, {"net:wlan0": wlan0}, {"net:wlan0": wlan0})
        self.assertEqual(list(a), ["net:wlan0"])
        # airmon-ng renames it: no "removed" and no "connected"
        a, r, last = d(last, {"net:wlan0": wlan0}, {"net:wlan0mon": mon})
        a2, r2, last = d(last, {"net:wlan0mon": mon}, {"net:wlan0mon": mon})
        self.assertEqual((a, r, a2, r2), ({}, {}, {}, {}))
        # USB stick: bare USB device first, then the drive under it -> only the drive is reported
        usb = {"kind": "usb", "name": "SanDisk", "path": "/d/usb1/1-2"}
        disk = {"kind": "drive", "name": "Ultra", "path": "/d/usb1/1-2/1-2:1.0/host0/target0/0:0:0:0"}
        a, r, last = d({}, {"usb:x": usb}, {"usb:x": usb})
        self.assertEqual(list(a), ["usb:x"])
        a, r, last = d(last, {"usb:x": usb}, {"disk:sda": disk})
        a, r, last = d(last, {"disk:sda": disk}, {"disk:sda": disk})
        self.assertEqual((list(a), r), (["disk:sda"], {}))


    def test_a_headset_is_no_keyboard(self):
        for i, (name, keys) in enumerate((("WH-1000 (AVRCP)", ""), ("Remote", "10 0 c0000 0"), ("Small Board", "10000 7ff ffff07fffffff"))):
            base = os.path.join(self.sys, "class", "input", f"input{i}")
            w(os.path.join(base, "name"), name)
            w(os.path.join(base, "capabilities", "ev"), "100007")
            if keys:
                w(os.path.join(base, "capabilities", "key"), keys)
        self.assertEqual([v["name"] for v in hotplug.scan(self.sys).values()], ["Small Board"])
        sleeps = {"kind": "keyboard", "name": "K380", "path": "/sys/devices/virtual/misc/uhid/0005:046D:B342.0007"}
        self.assertEqual(hotplug.describe(sleeps, False), "Keyboard removed: K380")

    @unittest.skipUnless(os.name == "posix", "sysfs-style names with ':' (Linux)")
    def test_keyboard_found_and_usb_not_doubled(self):
        base = self.usb("1-4", "1234", "abcd", "PocketTerm Keyboard")
        dev = os.path.join(base, "1-4:1.0", "0003:1234:ABCD.0001")
        os.makedirs(dev)
        inp = os.path.join(self.sys, "class", "input", "input7")
        w(os.path.join(inp, "name"), "PocketTerm Keyboard")
        w(os.path.join(inp, "capabilities", "ev"), "120013")
        try:
            os.symlink(dev, os.path.join(inp, "device"), target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("no symlinks here")
        pwr = os.path.join(self.sys, "class", "input", "input0")
        w(os.path.join(pwr, "name"), "pwr_button")
        w(os.path.join(pwr, "capabilities", "ev"), "3")
        found = hotplug.scan(self.sys)
        self.assertEqual([v["kind"] for v in found.values()], ["keyboard"])
        self.assertIn("reset button", hotplug.describe(found["kbd:PocketTerm Keyboard"], False))


if __name__ == "__main__":
    unittest.main()
