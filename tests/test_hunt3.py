"""Bugs of the third hunt: windows, lock, quick panel and terminal tabs together."""
import argparse
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class TogetherTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.TemporaryDirectory()
        os.environ["XDG_CONFIG_HOME"] = self.cfg.name
        from tapdeck.app import Tapdeck
        self.root = tk.Tk()
        self.errors = []
        self.root.report_callback_exception = lambda *a: self.errors.append(a[1])
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.app._hotplug = lambda *a: None
        self.pump(0.8)
        self.app.s.set("welcomed", True)
        self.app.close_overlay()

    def tearDown(self):
        self.app.shutdown()
        self.cfg.cleanup()
        self.assertEqual(self.errors, [])

    def pump(self, s):
        self.root.after(int(s * 1000), self.root.quit)
        self.root.mainloop()

    def until(self, ok, what, seconds=20):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if ok():
                return
            self.pump(0.05)
        self.fail("never: " + what)

    def test_closed_panel_is_not_reached_with_keys(self):
        from tapdeck import quick
        from tapdeck.ui import Tile
        app = self.app
        app.go("home", reset=True)
        q = quick.panel(app)
        self.pump(0.3)
        self.assertEqual(app.keynav.focus, None)
        self.assertFalse([c for c in app.keynav.candidates() if str(c).startswith(str(q))])
        app.keynav.move(0, 1)
        self.assertIsInstance(app.keynav.focus, Tile)
        app.keynav.move(0, -1)
        self.assertIs(app.overlay, q, "Up on the top row still opens it")
        self.until(lambda: q.state == "open", "open")
        self.assertTrue([c for c in app.keynav.candidates() if str(c).startswith(str(q))], "open: its keys work")

    def test_power_button_twice_while_copying(self):
        app = self.app
        app.s.set("power_button", "poweroff")
        app.paste_busy = True
        before = set(self.root.winfo_children())
        app.cover.power_pressed()
        app.cover.power_pressed()
        self.assertEqual(len([w for w in self.root.winfo_children() if w not in before]), 1)
        app.cover.close_prompt()
        self.assertFalse([w for w in self.root.winfo_children() if w not in before])

    def test_search_field_keeps_the_keyboard(self):
        app = self.app
        app.go("search")
        self.until(lambda: isinstance(self.root.focus_get(), tk.Entry), "the field has the keyboard")
        field = self.root.focus_get()
        app.open_quick()
        self.until(lambda: app.overlay.state == "open", "panel")
        app.cover.show_prompt()
        self.assertIs(app.cover.before, field)
        app.cover.close_prompt()

    def test_tap_on_a_banner_over_the_panel(self):
        app, did = self.app, []
        app.open_quick()
        self.until(lambda: app.overlay.state == "open", "panel")
        app.notify("Log in first", "Log in", lambda: did.append(1), seconds=30)
        b = app._banner
        self.pump(0.6)
        button = next(w for w in b.winfo_children() if hasattr(w, "command"))

        def tap(w):
            e = SimpleNamespace(widget=app.overlay, y=-5, x_root=w.winfo_rootx() + 5, y_root=w.winfo_rooty() + 5)
            with mock.patch.object(app.root, "winfo_containing", lambda x, y: w):
                app.overlay._outside(e)
                app.banner_tap(e)
        tap(button)
        self.assertEqual((did, bool(b.winfo_exists())), ([1], False))
        self.assertIsNotNone(app.overlay, "the panel stays")
        app.notify("Only text", seconds=30)
        self.pump(0.6)
        b = app._banner
        tap(b.winfo_children()[0])
        self.assertFalse(b.winfo_exists())

    def test_older_reading_does_not_win(self):
        from tapdeck import quick
        q = quick.panel(self.app)
        self.until(lambda: (q.known.get("screen") or {}).get("mode"), "read")
        act = q._acts["screen"]
        old = dict(q.known["screen"], value=0.1)
        q._bright(0.9, True)
        q._got("screen", old, act)
        self.assertEqual(q.known["screen"]["value"], 0.9)
        q._got("screen", old, q._acts["screen"])
        self.assertEqual(q.known["screen"]["value"], 0.1, "a new one counts")

    def test_panel_stays_under_a_window(self):
        from tapdeck import popup
        app = self.app
        app.open_quick()
        q = app.overlay
        self.until(lambda: q.state == "open", "panel")
        w = popup.open_popup(app, "wifi")
        self.pump(0.3)
        with mock.patch.object(q, "_height", lambda: q.h + 50), mock.patch.object(q, "_cover_rest") as cover:
            q._grown()
            cover.assert_not_called()
            app.close_layer()
            cover.assert_called()
        self.assertIsNotNone(w)

    def test_double_tap_on_a_finished_tab(self):
        app = self.app

        def dead(title):
            return SimpleNamespace(alive=False, title=title)
        from tapdeck.pages_term import TerminalPage
        page = TerminalPage.__new__(TerminalPage)
        closed = []
        page.app = SimpleNamespace(root=self.root)
        page.canvas = tk.Canvas(self.root)
        page._paste_btn_hide = lambda: None
        page._cell = lambda e: (0, 0)
        page._start_mark = lambda c: None
        page.session = lambda: dead("a")
        page._ended_tap = lambda e: closed.append(1)
        e = SimpleNamespace(x=5, y=5)
        page._armed = time.monotonic() + 5
        page._press(e)
        page._release(e)
        self.assertEqual(closed, [], "the page is new: a second tap was for the one before")
        page._armed = 0
        page._press(e)
        page._release(e)
        self.assertEqual(closed, [1])
        self.assertIsNotNone(app)

    def test_keys_for_the_app_in_front(self):
        """After the saver went back behind an app, keys don't reach the hidden page, and the app gets them."""
        app = self.app
        app._aside = app._aside_cover = True
        e = SimpleNamespace(widget=self.root, keysym="a", char="a", state=0, time=0)
        self.assertEqual(app._key_sound(e), "break")
        app._aside_cover = False
        self.assertNotEqual(app._key_sound(e), "break")
        done = []
        with mock.patch.object(app, "windows", SimpleNamespace(activate=lambda w: done.append(w["id"]))), \
                mock.patch.object(app, "bg", lambda fn, cb=None: fn()), \
                mock.patch.object(app, "come_front", lambda: done.append("front")):
            app._aside = app._aside_cover = True
            app.cover._hand_over(([{"id": "1", "minimized": True}, {"id": "2", "minimized": False}], ""))
            app.cover._hand_over(([], ""))
            app.cover._hand_over((None, "not known"))
            app.cover._hand_over((False, "error", False))
            app._aside = False
            app.cover._hand_over(([{"id": "3", "minimized": False}], ""))
        self.assertEqual(done, ["2", "front"])

    def test_saver_over_an_app_you_switched_to(self):
        app = self.app
        app._focused = False
        app.cover._come_front()
        self.assertTrue(app.cover.was_aside)
        app.cover.was_aside = False
        app.s.set("on_top", True)
        app._focused = False
        app.cover._come_front()
        self.assertFalse(app.cover.was_aside, "on top: Tapdeck belongs in front")
        app.s.set("on_top", False)

    def test_bluetooth_switch_without_its_service(self):
        from tapdeck.popup import BluetoothPopup
        did = []
        page = SimpleNamespace(st={"service": False}, sw=SimpleNamespace(set=lambda v: did.append(v)),
                               _start_service=lambda: did.append("start"), _act=lambda *a, **k: did.append("act"))
        BluetoothPopup._power_switch(page, True)
        self.assertEqual(did, [False, "start"])


class DockComesBack(unittest.TestCase):
    @unittest.skipUnless(__import__("shutil").which("sh"), "needs sh")
    def test_lost_write_is_noticed(self):
        import shutil
        import subprocess
        from tapdeck.guard import GnomeExtension
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        with open(os.path.join(d, "gsettings"), "w", newline="\n") as fh:
            fh.write('#!/bin/sh\ncd "$(dirname "$0")"\ncase $1 in get) cat list;; set) [ -e lost ] || printf "%s\\n" "$4" > list;; esac\n')
        os.chmod(os.path.join(d, "gsettings"), 0o755)

        def run(value, listed):
            with open(os.path.join(d, "list"), "w", newline="\n") as fh:
                fh.write(listed + "\n")
            cmd = GnomeExtension("dash@dock").write(value)
            script = 'PATH="$(cd "$1" && pwd):$PATH"; export PATH\n' + cmd[2].replace("exit 0", "exit 0")
            rc = subprocess.run([shutil.which("sh"), "-c", script, "x", d.replace("\\", "/")], capture_output=True).returncode
            with open(os.path.join(d, "list")) as fh:
                return rc, fh.read().strip()
        self.assertEqual(run("off", "['a@b']"), (0, "['a@b', 'dash@dock']"))
        self.assertEqual(run("on", "['a@b', 'dash@dock']"), (0, "['a@b']"))
        open(os.path.join(d, "lost"), "w").close()
        self.assertEqual(run("on", "['a@b', 'dash@dock']"), (1, "['a@b', 'dash@dock']"), "not saved: the note stays")


if __name__ == "__main__":
    unittest.main()
