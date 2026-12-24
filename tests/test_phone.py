"""Tapdeck on a phone: full screen by itself, texts that fit, the power button, the keyboard over other programs."""
import argparse
import json
import os
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tests  # noqa: E402,F401  (hidden desktop)
from tapdeck import device, floatkeys, powerbutton as pb  # noqa: E402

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


class PowerButtonTests(unittest.TestCase):
    def test_rule_knows_the_button_by_what_it_can_do(self):
        import fnmatch
        rule = pb.rule_script()

        def heard(keys):
            return any(fnmatch.fnmatchcase(keys, k) and f'ATTRS{{capabilities/key}}=="{k}"' in rule for k in pb.ONLY_POWER)
        for keys in ("10000000000000 0", "14000000000000 0", "1c000000000000 0", "100000 0 0 0", "140000 0 0 0"):
            self.assertTrue(heard(keys), keys)                    # power; with volume down; with both; 32 bit
        for keys in ("4000000000000 0", "8000000000000 0", "10000000000000 4", "1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe",
                     "1 0 10000000000000 0", "0"):
            self.assertFalse(heard(keys), keys)                   # volume only, one more key, a keyboard

    @unittest.skipUnless(os.name == "posix", "needs a fifo")
    def test_short_and_long_press(self):
        with tempfile.TemporaryDirectory() as d:
            path = d + "/event0"
            os.mkfifo(path)
            keep = os.open(path, os.O_RDWR)
            got = []
            li = pb.Listener(lambda: got.append("short"), find=lambda: [{"path": path, "readable": True}],
                             on_long=lambda: got.append("long"))
            li.start()

            def send(value, wait, code=pb.KEY_POWER):
                os.write(keep, pb.EVENT.pack(0, 0, 1, code, value))
                time.sleep(wait)
            time.sleep(0.2)
            send(1, 0.15)
            self.assertEqual(got, [], "not yet: it may become a long one")
            send(0, 0.4)
            self.assertEqual(got, ["short"])
            send(1, 0.3)
            send(1, 0.1, code=114)                                 # volume down is on the same device
            self.assertEqual(got, ["short"])
            time.sleep(0.4)
            self.assertEqual(got, ["short", "long"], "while it is still held")
            send(0, 0.3)
            self.assertEqual(got, ["short", "long"], "letting go does nothing more")
            li.stop()
            time.sleep(0.1)
            os.close(keep)

    @unittest.skipUnless(os.name == "posix", "needs a fifo")
    def test_together_with_volume_down_it_is_a_screenshot(self):
        with tempfile.TemporaryDirectory() as d:
            paths, keep, got = {"power": d + "/event0", "volume": d + "/event1"}, {}, []
            for n, path in paths.items():
                os.mkfifo(path)
                keep[n] = os.open(path, os.O_RDWR)
            li = pb.Listener(lambda: got.append("short"), find=lambda: [{"path": paths["power"], "readable": True}],
                             on_long=lambda: got.append("long"), beside=lambda: [{"path": paths["volume"], "readable": True}])
            li.start()
            time.sleep(0.2)
            now = [100.0]

            def play(*steps):
                """(button, value, seconds after the one before)"""
                for name, value, after in steps:
                    time.sleep(after)
                    now[0] += after
                    code = pb.KEY_POWER if name == "power" else pb.KEY_VOLUMEDOWN
                    os.write(keep[name], pb.EVENT.pack(int(now[0]), int(now[0] % 1 * 1e6), 1, code, value))
                time.sleep(0.5)
                now[0] += 5
                out, got[:] = list(got), []
                return out
            for one, two in (("power", "volume"), ("volume", "power")):
                self.assertEqual(play((one, 1, 0), (two, 1, 0.1), (two, 0, 0.1), (one, 0, 0.1)), [], one)
                self.assertEqual(play((one, 1, 0), (two, 1, 0.1), (one, 0, 0.8), (two, 0, 0.1)), [], "held: " + one)
            self.assertEqual(play(("power", 1, 0), ("power", 0, 0.1)), ["short"])
            self.assertEqual(play(("volume", 1, 0), ("power", 1, 0.4), ("power", 0, 0.1), ("volume", 0, 0.1)), ["short"])
            self.assertEqual(play(("power", 1, 0), ("volume", 1, 0.4), ("volume", 0, 0.1), ("power", 0, 0.3)), ["long"])
            # both at once, and the end of the press as well, before anybody has read a thing
            li._open_new, stay = lambda: time.sleep(0.2), li._open_new
            os.write(keep["volume"], pb.EVENT.pack(200, 0, 1, 1, 0))                    # wakes it, now it is busy for a moment
            time.sleep(0.05)
            os.write(keep["power"], pb.EVENT.pack(201, 0, 1, pb.KEY_POWER, 1) + pb.EVENT.pack(201, 300000, 1, pb.KEY_POWER, 0))
            os.write(keep["volume"], pb.EVENT.pack(201, 100000, 1, pb.KEY_VOLUMEDOWN, 1) + pb.EVENT.pack(201, 200000, 1, pb.KEY_VOLUMEDOWN, 0))
            time.sleep(0.6)
            li._open_new = stay
            self.assertEqual(got, [])
            li.stop()
            time.sleep(0.4)
            for fd in keep.values():
                os.close(fd)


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
        name = mock.patch("tapdeck.device.name", lambda *a: "phone")        # (not that of the computer that runs the tests)
        name.start()
        cls.addClassCleanup(name.stop)
        from tapdeck.app import Tapdeck
        cls.root = tk.Tk()
        cls.root.maxsize(4000, 4000)
        cls.errors = []
        cls.root.report_callback_exception = lambda *a: cls.errors.append(a[1])
        cls.app = Tapdeck(cls.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        cls.root.geometry(cls.SIZE + "+0+0")
        cls.pump(0.8)
        cls.app.s.set("welcomed", True)
        if f"{cls.root.winfo_width()}x{cls.root.winfo_height()}" != cls.SIZE:
            cls.tearDownClass()
            raise unittest.SkipTest("the window manager doesn't allow a window larger than the screen")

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

    def wait(self, cond, seconds=8.0):
        end = time.monotonic() + seconds
        while not cond():
            self.assertLess(time.monotonic(), end, "did not happen in time")
            self.pump(0.05)

    def all(self, w=None):
        out = []
        for c in (w or self.root).winfo_children():
            out += [c] + self.all(c)
        return out


class ShowTests(Phone):
    """Another program hands over a file (PocketTerm OS: a new screenshot was tapped)."""

    def ask(self, path):
        from tapdeck.uiserver import clean
        got = []
        self.app.ui_asked(clean({"kind": "show", "text": path}), [os.getpid()], got.append)
        self.pump(0.5)
        return got

    def test_a_picture_opens_in_the_viewer(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            path = d + "/Screenshot_2026-12-24_15-30-05.png"
            Image.new("RGB", (1440, 3168), "#204060").save(path)
            self.app.go("home", reset=True, direction=0)
            self.assertEqual(self.ask(path), [{"ok": True}])
            self.assertEqual(self.app.stack[-1], ("viewer", {"path": path}))
            for wrong in (d + "/none.png", "Screenshot.png", d):
                self.assertEqual(self.ask(wrong), [None])
            self.app.go("home", reset=True, direction=0)
            with mock.patch.object(self.app.cover, "open", return_value=True):
                self.assertEqual(self.ask(path), [None], "never past the lock page")
            self.assertEqual(self.app.stack[-1][0], "home")


class WidthTests(Phone):
    SIZE = "540x1200"
    PAGES = ("home", "favourites", "wifi", "bluetooth", "update", "packages", "monitor", "display", "files", "forms",
             "system", "homes", "sys_look", "sys_startup", "sys_term", "sys_power", "sys_about", "setup", "diag")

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

    def test_nor_in_the_command_forms(self):
        from tapdeck.pages_guide import Chip
        a = self.app
        for view in ("favs", "last", "scripts", "results"):
            with self.subTest(view):
                a.go("formlist", view=view, reset=True, direction=0)
                self.pump(0.4)
                self.assertEqual(self.cut_off(a.body), [])
        a.open_form("ping")
        page = a.current_page
        self.wait(lambda: page.view == "ask")
        self.assertEqual(self.cut_off(a.body), [])
        page.set(page.current()["id"], "a-long-name-of-a-computer.somewhere.example.com")
        page.move("card")
        self.wait(lambda: page.next_btn.winfo_ismapped() and page.next_btn.winfo_width() > 1)
        self.assertEqual(self.cut_off(a.body), [])
        for chip in [c for c in self.all(a.body) if isinstance(c, Chip)]:
            self.assertLessEqual(chip.winfo_rootx() - self.root.winfo_rootx() + chip.wide, 540, chip.title)
        page.run()
        self.pump(0.5)
        run = a.runs[-1]
        self.assertEqual(a.stack[-1][0], "run")
        self.assertEqual(self.cut_off(a.body), [])
        a.stop_run(run)
        a.go("home", reset=True, direction=0)

    def test_nor_in_the_dialogs(self):
        from tapdeck.numberpad import NumberPad
        a, long = self.app, "A long sentence that says what happens now and what does not happen, twice over. " * 2
        a.go("home", reset=True, direction=0)
        for name, show in (("confirm", lambda: a.confirm("Really power off on shutdown, or better not?", long, "Yes", int)),
                           ("sheet", lambda: a.sheet("Title", long, [])),
                           ("ask", lambda: a.ask_text("Password needed", "Your sudo password, to go on", int, secret=True)),
                           ("qr", lambda: a.show_qr("Join Wi-Fi", "WIFI:T:WPA;S:Home;P:sample-text;;", (long,))),
                           ("shortcuts", a.show_shortcuts),
                           ("number", lambda: NumberPad(a, "How many?", long, int))):
            with self.subTest(name):
                show()
                self.pump(0.4)
                self.assertEqual(self.cut_off(a.overlay), [])
                box = a.overlay.winfo_children()[-1]
                self.assertLessEqual(box.winfo_reqwidth(), 540)
        for step in range(5):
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


class PhoneTests(Phone):
    def texts(self, where=None):
        out = []
        for w in self.all(where):
            out += [w.cget("text")] if isinstance(w, tk.Label) else [
                str(getattr(w, k)) for k in ("text", "title", "label", "sub") if isinstance(getattr(w, k, None), str)]
        return " | ".join(out)

    # ------------------------------------------------------------ PocketTerm OS
    def test_only_what_the_phone_has(self):
        a = self.app
        self.assertTrue(a.phone and a.ptos)
        for page, here, gone in (("system", ["Startup"], ["PocketTerm"]), ("sys_startup", ["Stay on top"], ["at login"]),
                                 ("sys_look", ["Tap sound"], ["System on-screen keyboard"]),
                                 ("sys_power", ["press it to switch the screen off", "restart the phone"], ["PocketTerm", "Pi 5"]),
                                 ("wifi", ["join this phone"], ["PocketTerm"])):
            with self.subTest(page):
                a.go(page, reset=True, direction=0)
                self.wait(lambda: here[0] in self.texts(a.body))
                text = self.texts(a.body)
                for t in here:
                    self.assertIn(t, text)
                for t in gone:
                    self.assertNotIn(t, text)
        with mock.patch("tapdeck.fan.find", lambda: {"hwmon": None, "cooling": None}):
            vars(a).pop("_fan_there", None)
            self.assertEqual([x for q in ("fan", "setup.sh", "pocketterm") for x in a.search_actions(q) if x[1] in ("Fan", "PocketTerm setup")], [])
        titles = []
        for i in range(5):
            a.welcome(i)
            titles.append(self.texts(a.overlay))
        self.assertNotIn("On-screen keyboard", " ".join(titles))
        self.assertIn("All set", titles[-1])

    def test_no_bars_to_hide_and_no_question(self):
        a = self.app
        with mock.patch.object(a, "preview", False), mock.patch.object(a, "_desktop_bars") as bars:
            a._bars_job = None
            a.apply_on_top()
            self.assertIsNone(a._bars_job)
            bars.assert_not_called()

    # ------------------------------------------------------------ power button
    def test_short_press_locks_and_long_press_asks(self):
        a, c = self.app, self.app.cover
        try:
            c.power_short()
            self.wait(lambda: c.mode == "off")
            self.assertTrue(c.locked)
            c.power_short()
            self.assertEqual((c.mode, c.locked), ("lock", True), "awake, and the password is needed")
            c.power_held()
            self.assertIsNotNone(c.prompt, "also over the lock screen")
            self.assertNotIn("Remember", self.texts(c.prompt))
            c.close_prompt()
            self.assertTrue(c.locked)
            c.power_short()                                        # lock screen: off again
            self.wait(lambda: c.mode == "off")
            c.power_held()                                         # from off: awake and the window
            self.assertEqual((c.mode, c.prompt is not None), ("lock", True))
        finally:
            c.close_prompt()
            c.unlock()
        a.s.set("power_button", "poweroff")                        # kept from an older version: a phone asks anyway
        with mock.patch.object(a, "_power") as power:
            c.power_held()
            power.assert_not_called()
        c.close_prompt()
        a.s.set("power_button", "ask")

    def test_clock_fits(self):
        c = self.app.cover
        c.show_saver()
        try:
            self.wait(lambda: c.canvas.winfo_height() > 1000)
            with mock.patch("tapdeck.cover.time.strftime", lambda f: "00:00" if "H" in f else "Wednesday, 23 September"):
                for _ in range(5):                                 # at each of its places
                    c._draw_clock()
                    boxes = [c.canvas.bbox(i) for i in c.canvas.find_all()]
                    for x1, _, x2, _ in boxes:
                        self.assertTrue(x1 >= 0 and x2 <= 640, (x1, x2))
                    self.assertLess(boxes[-1][1] - boxes[0][3], 60, "date and battery keep to the clock")
        finally:
            c.close()

    def test_lock_screen_uses_the_height(self):
        a, c = self.app, self.app.cover
        c.show_lock()
        try:
            self.wait(lambda: c.entry.winfo_height() > 1 and c.clock.winfo_height() > 1)
            top = self.root.winfo_rooty()
            kb = [w for w in c.win.winfo_children() if type(w).__name__ == "Keyboard"][0]
            self.assertLess(c.clock.winfo_rooty() - top, 1422 * 0.4)
            self.assertGreater(c.clock.winfo_height(), 100)
            self.assertLess(kb.winfo_rooty() - (c.msg.winfo_rooty() + c.msg.winfo_height()), 40, "field and keyboard together")
            self.assertEqual(kb.winfo_rooty() - top + kb.winfo_height(), 1422 - a.edge())
            middle = c.clock.winfo_rootx() - self.root.winfo_rootx() + c.clock.winfo_width() / 2
            self.assertAlmostEqual(middle, 320, delta=1)
        finally:
            c.unlock()

    def test_bottom_bar(self):
        a = self.app
        a.go("home", reset=True, direction=0)
        high = lambda: (a.nav.winfo_height(), a._nav_btns["home"].winfo_height())  # noqa: E731
        self.wait(lambda: high() == (112, 96))
        with mock.patch.dict(a.safe, corner=60):                   # the OS says how round the glass is
            self.assertEqual(a.nav_h(), 126)
        try:
            self.root.geometry("640x480+0+0")
            self.wait(lambda: high() == (74, 74))
            self.assertEqual((a.edge(), a.free_top()), (0, 0))
        finally:
            self.root.geometry(self.SIZE + "+0+0")
            self.wait(lambda: high() == (112, 96))

    def test_a_section_with_one_app_opens_it(self):
        from tapdeck.ui import Tile
        a = self.app
        self.assertLess({1}, {len(c.apps) for c in a.cats}, "the sample has both")
        started = []
        with mock.patch.object(a, "launch", started.append):
            for cat in a.cats:
                a.go("home", reset=True, direction=0)
                started.clear()
                {t.label: t for t in self.all(a.body) if isinstance(t, Tile)}[cat.label].command()
                page, kw = a.stack[-1]
                if len(cat.apps) > 1:
                    self.assertEqual((page, kw), ("category", {"key": cat.key}))
                elif cat.apps[0].terminal:
                    self.assertEqual((page, kw), ("app", {"app_id": cat.apps[0].id}), "it mostly wants to be asked something first")
                else:
                    self.assertEqual((page, started), ("home", [cat.apps[0]]), "a phone starts it at once")

    # ------------------------------------------------------------ edges of the screen
    def test_status_bar_keeps_clear_of_the_camera(self):
        a = self.app
        boxes = lambda: [a.status_bar.bbox(i) for i in a.status_bar.find_all()]  # noqa: E731
        try:
            for hole in ((300, 0, 40, 44), (30, 10, 36, 36)):      # in the middle; at the left
                with self.subTest(hole):
                    a.safe = {"top": 50, "corner": 28, "hole": hole}
                    a.build()
                    a.go("home", reset=True, direction=0)
                    self.wait(lambda: a.status_bar.winfo_height() == 50)
                    a._draw_status()
                    for x1, y1, x2, y2 in boxes():
                        self.assertTrue(x2 <= hole[0] + 1 or x1 >= hole[0] + hole[2] - 1, (x1, x2))
                        self.assertTrue(x1 >= 20 and x2 <= 620)
                    a.ask_text("Title", "Question", int)
                    top = [w for w in self.all(a.overlay) if getattr(w, "text", "") == "Cancel"][0]
                    self.wait(top.winfo_ismapped)
                    self.assertGreaterEqual(top.winfo_rooty() - self.root.winfo_rooty(), 50)
                    a.close_overlay()
        finally:
            a.safe = device.safe_area("/not/there")
            a.build()
            a.go("home", reset=True, direction=0)

    # ------------------------------------------------------------ volume keys
    def test_volume_keys(self):
        from tapdeck.preview import PreviewAudio
        a = self.app
        PreviewAudio.vol, PreviewAudio.muted, a.volume.state = 0.45, False, None
        a._key_sound(types.SimpleNamespace(keysym="XF86AudioMute", widget=self.root, char="", state=0))
        self.assertEqual(a.volume.todo, [], "PocketTerm OS does it itself")
        a.ptos = False
        self.addCleanup(setattr, a, "ptos", True)
        key = lambda k: a._key_sound(types.SimpleNamespace(keysym=k, widget=self.root, char="", state=0))  # noqa: E731
        self.assertEqual([key("XF86AudioRaiseVolume") for _ in range(3)], ["break"] * 3)
        self.wait(lambda: a.volume.box is not None and a.volume.box.winfo_ismapped())
        self.wait(lambda: round(PreviewAudio.vol, 2) == 0.6)       # none of the quick presses got lost
        key("XF86AudioMute")
        self.wait(lambda: PreviewAudio.muted)
        key("XF86AudioRaiseVolume")
        self.wait(lambda: (round(PreviewAudio.vol, 2), PreviewAudio.muted) == (0.65, False))
        for _ in range(9):
            key("XF86AudioRaiseVolume")
        self.wait(lambda: PreviewAudio.vol == 1.0)
        self.wait(lambda: not a.volume.box.winfo_exists())
        self.assertNotEqual(key("a"), "break")

    # ------------------------------------------------------------ the keyboard over other programs
    def fake_keys(self):
        a, typed = self.app, []

        class Keys:
            def type(self, key, ctrl=False):
                typed.append(("ctrl+" if ctrl else "") + key)

            def close(self):
                typed.append("closed")
        f = a.float_keys
        f.make, f.keys = Keys, None
        has, a._has_focus, a._focused = a._has_focus, lambda: True, True          # (Tapdeck is in front, whatever this desktop does)
        self.addCleanup(lambda: (vars(a).update(_aside=False, _has_focus=has), f.stop(),
                                 vars(f).update(make=floatkeys.XKeys, keys=None)))
        return a, f, typed

    def tap(self, text, icon=None):
        k = [w for w in self.all(self.app.float_keys.win) if getattr(w, "text", None) == text and
             (icon is None or w.icon == icon)][0]
        self.wait(lambda: k.winfo_width() > 5)
        k.event_generate("<ButtonPress-1>", x=5, y=5)
        k.event_generate("<ButtonRelease-1>", x=5, y=5)
        self.pump(0.2)

    def test_button_over_a_window_nobody_announced(self):
        a, f, _ = self.fake_keys()
        a._has_focus = lambda: False                               # a slow app, or one started in the terminal
        a._lost_focus()
        self.wait(lambda: f.kind == "button")
        a._has_focus = lambda: True
        a._aside_until = 0
        a._regain_top()
        self.wait(lambda: f.win is None)

    def test_types_into_the_other_program(self):
        a, f, typed = self.fake_keys()
        f.update()
        self.assertIsNone(f.win, "Tapdeck is in front: it has its own keyboard")
        a.step_aside()
        self.wait(lambda: f.kind == "button")
        self.assertTrue(f.win.overrideredirect())
        f.open()
        self.pump(0.2)
        self.assertEqual(f.kind, "keys")
        for key in ("Ctrl", "c", "c", "Esc", "↑", "⌫", "space", "Enter"):
            self.tap(key)
        self.assertEqual(typed, ["ctrl+c", "c", "Escape", "Up", "\b", " ", "\n"])
        self.assertTrue(a._aside, "typing there does not bring Tapdeck back")
        low = f.win.winfo_rooty()
        self.tap("Move")
        self.assertTrue(f.top, "the tap on Move arrived")
        self.wait(lambda: f.win.winfo_rooty() < low or int(f.win.geometry().split("+")[2]) < low)      # (Tk may learn late where it is)
        f.flip()
        self.tap("Hide")
        self.wait(lambda: f.kind == "button")
        a.cover.show_lock()                                        # not over the lock screen
        self.wait(lambda: f.win is None)
        a.cover.unlock()
        self.wait(lambda: f.kind == "button")                      # back behind the program
        f.open()
        self.tap("", icon="home")
        self.wait(lambda: not a._aside)
        self.assertIsNone(f.win)

    def test_the_button_can_be_pushed_away(self):
        a, f, typed = self.fake_keys()
        a.step_aside()
        self.wait(lambda: f.kind == "button")
        tab, y = f.win.winfo_children()[0], f.y
        at = lambda dy: {"x": 5, "y": 5, "rootx": 0, "rooty": 300 + dy}  # noqa: E731
        tab.event_generate("<ButtonPress-1>", **at(0))
        for dy in (5, 40, 90):
            tab.event_generate("<B1-Motion>", **at(dy))
        tab.event_generate("<ButtonRelease-1>", **at(90))
        self.pump(0.2)
        self.assertEqual((f.kind, f.y), ("button", y + 90), "pushed, not tapped")
        f.move(99999)
        self.assertLess(f.y, f._screen()[1])

    def test_only_where_it_is_wanted_and_works(self):
        a, f, _ = self.fake_keys()
        self.assertTrue(f.wanted(), "on by itself on PocketTerm OS")
        a.s.set("float_keys", "off")
        a.step_aside()
        self.wait(lambda: f.kind == "home")                        # no keyboard, but there is always a way back
        f.win.winfo_children()[0].command()
        self.assertFalse(a._aside)
        self.assertIsNone(f.win)
        a.s.set("float_keys", "auto")
        with mock.patch.object(a, "ptos", False):
            self.assertFalse(f.wanted(), "off by default elsewhere")
            a.step_aside()
            self.pump(0.2)
            self.assertIsNone(f.win, "other desktops have their own way back")
        for problem in (OSError("libXtst.so.6: cannot open"), AttributeError("XTestFakeKeyEvent")):
            f._drop()
            f.make, f.keys = mock.Mock(side_effect=problem), None
            f.update()
            self.assertEqual(f.kind, "home")
            self.assertFalse(f.available())

    # ------------------------------------------------------------ everything by touch
    def key(self, kb, text):
        return next(k for k in self.all(kb) if isinstance(k, floatkeys.Key) and k.text == text)

    def test_umlauts(self):
        a, got = self.app, []
        a.ask_text("Title", "Question", lambda t, d: got.append(t))
        kb = [w for w in a.overlay.winfo_children() if isinstance(w, floatkeys.Keyboard)][0]
        self.key(kb, "äöü").command()
        for k in ("ä", "⇧", "ö", "ü", "€"):                        # Shift counts for one letter here too
            self.key(kb, k if k != "ö" else "Ö").command()
        self.key(kb, "abc").command()
        self.key(kb, "x").command()
        self.key(kb, "OK").command()
        self.assertEqual(got, ["äÖü€x"])
        a.close_overlay()
        a.cover.show_lock()
        try:
            self.assertTrue(self.key(a.cover.win, "äöü"))
        finally:
            a.cover.unlock()
        with mock.patch.object(a, "phone", False):                 # a real keyboard is there: as before
            a.ask_text("Title", "Question", int)
            self.assertNotIn("äöü", [getattr(w, "text", "") for w in self.all(a.overlay)])

    def test_every_page_of_the_keyboard_fits_its_other_case(self):
        from tapdeck.ui import KEY_LAYOUTS, OTHER_CASE
        for a, b in OTHER_CASE.items():
            self.assertEqual([len(r) for r in KEY_LAYOUTS[a]], [len(r) for r in KEY_LAYOUTS[b]])

    def test_paste(self):
        a, got = self.app, []
        a.ask_text("Token", "Question", lambda t, d: got.append(t), initial="a")
        paste = next(w for w in self.all(a.overlay) if getattr(w, "text", "") == "Paste")
        with mock.patch.object(self.root, "clipboard_get", side_effect=tk.TclError):
            paste.command()
        self.assertIn("Nothing is copied yet", self.texts(a.overlay))
        with mock.patch.object(self.root, "clipboard_get", lambda: "bc\r\nd\n"):
            paste.command()
        self.key(a.overlay, "OK").command()
        self.assertEqual(got, ["abc d"])

    def test_find_in_files_and_in_a_text(self):
        from tapdeck.ui import Row
        a = self.app
        a.go("files", reset=True, direction=0)
        page = a.current_page
        rows = lambda: [w.title for w in self.all(page.area.inner) if isinstance(w, Row)]  # noqa: E731
        everything = rows()
        self.assertIn("Hold a file or folder", self.texts(a.body))
        page.find_btn.command()
        for k in "down":
            self.key(a.overlay, k).command()
        self.key(a.overlay, "Find").command()
        self.assertEqual(rows(), ["Downloads"])
        self.assertIn("tap here", page.filter_lbl.cget("text"))
        self.wait(page.filter_lbl.winfo_ismapped)
        page.filter_lbl.event_generate("<ButtonRelease-1>")
        self.assertEqual(rows(), everything)
        with tempfile.TemporaryDirectory() as d:
            write(d, {"a.txt": "one two\nthree Two\n"})
            a.go("viewer", path=os.path.join(d, "a.txt"), direction=0)
            page = a.current_page
            page.find_btn.command()
            for k in "two":
                self.key(a.overlay, k).command()
            self.key(a.overlay, "Find").command()
            self.assertEqual((page.hits, page.hit_i), (["1.4", "2.6"], 0))
            self.wait(page.find_lbl.winfo_ismapped)
            page.find_lbl.event_generate("<ButtonRelease-1>")
            self.assertEqual(page.hit_i, 1)
            page.find_btn.command()
            self.assertEqual((page.query, page.hits), ("", []))
            a.go("home", reset=True, direction=0)

    def test_nano_and_shell_open_here(self):
        a = self.app
        a.go("files", reset=True, direction=0)
        page, opened = a.current_page, []
        with mock.patch.object(a, "preview", False), mock.patch.object(a, "term_usable", lambda: True), \
                mock.patch.object(a, "term_new", lambda *args, **kw: opened.append((args, kw))):
            page._edit({"name": "a b", "path": "/x/a b"})
            page._terminal_here("/x")
        self.assertEqual(opened, [(("a b", "${EDITOR:-nano} '/x/a b'"), {"force": True}),
                                  (("Shell", None), {"cwd": "/x", "force": True})])

    def test_no_questions_and_words_for_a_keyboard(self):
        a = self.app
        a.go("sys_power", reset=True, direction=0)
        text = self.texts(a.body)
        self.assertIn("Restart Tapdeck", text)
        self.assertNotIn("Quit", text)
        self.assertNotIn("Keyboard shortcuts", [x[1] for x in a.search_actions("keyboard")])
        with mock.patch.object(a, "ptos", False):                  # a phone with another system: its keyboard stays
            seen = []
            for i in range(5):
                a.welcome(i)
                seen.append(self.texts(a.overlay))
        self.assertNotIn("On-screen keyboard", " ".join(seen))
        for word in ("arrow", "↑", "Ctrl"):
            self.assertNotIn(word, " ".join(seen))

    # ------------------------------------------------------------ height
    def test_height_is_used(self):
        a = self.app
        self.assertTrue(a.tall())
        a.ask_text("Title", "Question", int)
        self.wait(lambda: min(w.winfo_height() for w in self.all(a.overlay) if isinstance(w, floatkeys.Key)) >= 54)
        a.close_overlay()
        a.open_quick()
        self.wait(lambda: a.overlay.state == "open")
        self.assertGreaterEqual(a.overlay.wifi.winfo_height(), 88)
        a.overlay.hide()


@unittest.skipUnless(HAVE_TK and floatkeys.usable(), "needs X11")
class XTestTests(unittest.TestCase):
    """The real thing: keys arrive in the window that has the focus."""

    def test_every_kind_of_key(self):
        try:
            keys = floatkeys.XKeys()
        except OSError as exc:
            self.skipTest(str(exc))
        root = tk.Tk()
        try:
            entry = tk.Entry(root)
            entry.pack()
            ctrl = []
            entry.bind("<Control-k>", lambda e: ctrl.append(1))

            def pump(ms):
                root.after(ms, root.quit)
                root.mainloop()
            pump(500)
            entry.focus_force()
            pump(300)
            text = "aB1 ~|\\{}@\u20ac\u00e4"                       # the last two are on no US keyboard
            for c in text + "x\b":
                self.assertTrue(keys.type(c))
                pump(60)
            keys.type("k", ctrl=True)
            pump(200)
            self.assertEqual((entry.get(), ctrl), (text, [1]))
            spare = list(keys.spare.values())
            self.assertTrue(spare)
        finally:
            keys.close()
            root.destroy()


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
