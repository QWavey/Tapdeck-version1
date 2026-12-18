"""Hotplug detection on a fake /sys tree."""
import os
import sys
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
