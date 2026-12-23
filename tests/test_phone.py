"""Tapdeck on a phone: full screen by itself, texts that fit, the power button, the keyboard over other programs."""
import argparse
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tests  # noqa: E402,F401  (hidden desktop)
from tapdeck import device  # noqa: E402

try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))
except ImportError:
    HAVE_TK = False


def write(root, files):
    for path, text in files.items():
        path = os.path.join(root, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(device.model.cache_clear)
        self.addCleanup(device.name.cache_clear)

    def called(self, **files):
        with tempfile.TemporaryDirectory() as d:
            write(d, files)
            device.model.cache_clear()
            device.name.cache_clear()
            return device.name(d)

    def test_shape_of_a_phone(self):
        for w, h in ((640, 1422), (720, 1584), (540, 1200), (1440, 3168), (720, 1280)):
            self.assertTrue(device.phone_shape(w, h), (w, h))
        for w, h in ((640, 480), (1920, 1080), (1080, 1920), (1200, 1920), (3440, 1440), (1422, 640), (1920, 2160)):
            self.assertFalse(device.phone_shape(w, h), (w, h))

    def test_name(self):
        tree, dmi = "proc/device-tree/model", "sys/class/dmi/id/product_name"
        for files, want in (({tree: "Raspberry Pi 5 Model B Rev 1.0\0"}, "PocketTerm"),
                            ({tree: "Raspberry Pi 5 Model B", "etc/machine-info": "PRETTY_HOSTNAME=Mine"}, "PocketTerm"),
                            ({tree: "OnePlus 8 Pro\0"}, "OnePlus 8 Pro"),
                            ({tree: "Qualcomm Technologies, Inc. kona v2.1 MTP"}, "device"),
                            ({tree: "x", "etc/machine-info": 'ICON=a\nPRETTY_HOSTNAME="Test phone"\n'}, "Test phone"),
                            ({dmi: "To be filled by O.E.M.\n"}, "device"), ({dmi: "NUC7i5BNH\n"}, "NUC7i5BNH"), ({}, "device")):
            with self.subTest(files):
                self.assertEqual(self.called(**files), want)
        with mock.patch.dict(os.environ, XDG_CURRENT_DESKTOP="PTOS"):
            self.assertEqual(self.called(), "phone")

    def test_phone_or_not(self):
        keyboard = "1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe"
        power, gesture = "10000000000000 0", "10000 0"            # a touchscreen that knows the letter Q
        battery = {"power_supply/battery/type": "Battery", "power_supply/battery/capacity": "50"}

        def phone(keys, supply=battery, bus="0018"):
            with tempfile.TemporaryDirectory() as d:
                write(d, supply)
                for i, k in enumerate(keys):
                    write(d, {f"input/event{i}/device/capabilities/key": k, f"input/event{i}/device/id/bustype": bus})
                return device.is_phone(d)
        with mock.patch.object(device, "is_pi", lambda: False), mock.patch.object(device.os, "name", "posix"), \
                mock.patch.dict(os.environ, XDG_CURRENT_DESKTOP="XFCE"):
            self.assertTrue(phone([power, gesture]))
            self.assertFalse(phone([power, keyboard]), "a laptop")
            self.assertTrue(phone([power, keyboard], bus="0005"), "a Bluetooth keyboard doesn't make it a laptop")
            self.assertFalse(phone([power], {}), "a PC or box without a battery")
            with mock.patch.object(device, "is_pi", lambda: True):
                self.assertFalse(phone([power]), "a PocketTerm without its keyboard")

    def test_safe_area_is_read_strictly(self):
        def read(text):
            with tempfile.TemporaryDirectory() as d:
                write(d, {"screen.json": text})
                return device.safe_area(os.path.join(d, "screen.json"))
        none = {"top": 0, "corner": 0, "hole": None}
        self.assertEqual(read(json.dumps({"top": 48, "corner": 40, "hole": [30, 8, 40, 40]})),
                         {"top": 48, "corner": 40, "hole": (30, 8, 40, 40)})
        self.assertEqual(device.safe_area("/not/there"), none)
        for bad in ("", "{", "[]", "7", '{"top": -1, "corner": "9", "hole": [1, 2, 3]}', '{"top": true, "corner": 1e3}',
                    '{"top": 5000, "corner": null, "hole": [0, 0, 0, 0]}', '{"top": NaN, "hole": {"x": 1}}'):
            self.assertEqual(read(bad), none, bad)
        self.assertEqual(read('{"top": 40, "corner": -3}'), {"top": 40, "corner": 0, "hole": None})


class Phone(unittest.TestCase):
    """Tapdeck in a window as large as a phone's screen."""
    SIZE, DESKTOP = "640x1422", "PTOS"

    @classmethod
    def setUpClass(cls):
        if not HAVE_TK:
            raise unittest.SkipTest("needs Tk with a display")
        cls.cfg = tempfile.TemporaryDirectory()
        cls.env = mock.patch.dict(os.environ, XDG_CONFIG_HOME=cls.cfg.name, XDG_CURRENT_DESKTOP=cls.DESKTOP)
        cls.env.start()
        from tapdeck.app import Tapdeck
        cls.root = tk.Tk()
        cls.root.maxsize(4000, 4000)
        cls.errors = []
        cls.root.report_callback_exception = lambda *a: cls.errors.append(a[1])
        cls.app = Tapdeck(cls.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        cls.root.geometry(cls.SIZE + "+0+0")
        cls.pump(0.8)
        cls.app.s.set("welcomed", True)

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        cls.env.stop()
        cls.cfg.cleanup()

    def setUp(self):
        self.errors.clear()
        self.app.close_overlay()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    @classmethod
    def pump(cls, seconds):
        cls.root.after(int(seconds * 1000), cls.root.quit)
        cls.root.mainloop()

    def all(self, w=None):
        out = []
        for c in (w or self.root).winfo_children():
            out += [c] + self.all(c)
        return out


class WidthTests(Phone):
    SIZE = "540x1200"
    PAGES = ("home", "favourites", "wifi", "bluetooth", "update", "packages", "monitor", "display", "files", "forms",
             "system", "sys_look", "sys_startup", "sys_term", "sys_power", "sys_about", "setup", "diag")

    def cut_off(self, where):
        """Labels that are wider than the place they got."""
        self.root.update_idletasks()
        return [c.cget("text")[:60] for c in self.all(where) if isinstance(c, tk.Label) and c.winfo_ismapped()
                and c.winfo_width() > 1 and c.winfo_reqwidth() > c.winfo_width() + 2]

    def test_no_text_is_cut_off_on_the_pages(self):
        for page in self.PAGES:
            with self.subTest(page):
                self.app.go(page, reset=True, direction=0)
                self.pump(0.7)
                self.assertEqual(self.cut_off(self.app.body), [])

    def test_nor_in_the_dialogs(self):
        a, long = self.app, "A long sentence that says what happens now and what does not happen, twice over. " * 2
        a.go("home", reset=True, direction=0)
        for name, show in (("confirm", lambda: a.confirm("Really power off on shutdown, or better not?", long, "Yes", int)),
                           ("sheet", lambda: a.sheet("Title", long, [])),
                           ("ask", lambda: a.ask_text("Password needed", "Your sudo password, to go on", int, secret=True)),
                           ("qr", lambda: a.show_qr("Join Wi-Fi", "WIFI:T:WPA;S:Home;P:sample-text;;", (long,)))):
            with self.subTest(name):
                show()
                self.pump(0.4)
                self.assertEqual(self.cut_off(a.overlay), [])
                box = a.overlay.winfo_children()[-1]
                self.assertLessEqual(box.winfo_reqwidth(), 540)
        for step in range(6):
            with self.subTest(wizard=step):
                a.welcome(step)
                self.pump(0.3)
                self.assertEqual(self.cut_off(a.overlay), [])

    def test_texts_follow_the_window(self):
        a = self.app
        a.confirm("Title", "word " * 60, "Yes", int)
        label = [c for c in self.all(a.overlay) if isinstance(c, tk.Label)][1]
        self.assertEqual(int(str(label.cget("wraplength"))), 380)
        try:
            for size, want in (("720x1200+0+0", 480 + 68), ("640x480+0+0", 480), ("540x1200+0+0", 380)):
                self.root.geometry(size)
                self.pump(0.3)
                self.assertEqual((int(str(label.cget("wraplength"))), a.wrap(480)), (want, want))
        finally:
            self.root.geometry("540x1200+0+0")
            self.pump(0.2)


class FullScreenTests(unittest.TestCase):
    def full(self, w, h, phone=False, setting="auto", windowed=False):
        from tapdeck.app import Tapdeck
        root = mock.Mock(winfo_screenwidth=lambda: w, winfo_screenheight=lambda: h)
        app = types.SimpleNamespace(root=root, s={"fullscreen": setting, "on_top": False}, phone=phone, _full_watch=True,
                                    args=types.SimpleNamespace(windowed=windowed, fullscreen=False), _apply_cursor=int)
        Tapdeck._geometry(app)
        return app._want_full

    def test_auto(self):
        self.assertTrue(self.full(640, 480), "the PocketTerm")
        self.assertTrue(self.full(480, 640))
        self.assertTrue(self.full(640, 1422) and self.full(1440, 3168))
        self.assertFalse(self.full(1920, 1080) or self.full(1080, 1920))
        self.assertTrue(self.full(1422, 640, phone=True), "a phone on its side")
        self.assertFalse(self.full(640, 1422, setting="off") or self.full(640, 1422, windowed=True))


if __name__ == "__main__":
    unittest.main()
