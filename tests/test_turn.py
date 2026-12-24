"""Swipes sideways: from the edge Back, in the middle the next page of the bottom bar."""
import argparse
import os
import sys
import tempfile
import time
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


@unittest.skipUnless(HAVE_TK, "needs a display")
class TurnTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.TemporaryDirectory()
        self.addCleanup(self.cfg.cleanup)
        os.environ["XDG_CONFIG_HOME"] = self.cfg.name
        from tapdeck import __version__, anim
        from tapdeck.app import Tapdeck
        from tapdeck.settings import Settings
        s = Settings()
        s.data.update(welcomed=True, seen_version=__version__, osk_asked=True, animations=False)     # nothing pops up
        s.save()
        self.addCleanup(setattr, anim, "ENABLED", True)
        self.root = tk.Tk()
        self.errors = []
        self.root.report_callback_exception = lambda *a: self.errors.append(a[1])
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.app._hotplug = lambda *a: None
        self.root.geometry("411x860+0+0")
        self.pump(0.4)

    def tearDown(self):
        self.app.shutdown()
        self.assertEqual(self.errors, [])

    def pump(self, seconds):
        self.root.after(max(1, int(seconds * 1000)), self.root.quit)
        self.root.mainloop()

    def page(self):
        return self.app.stack[-1][0]

    def swipe(self, x, x2, y=400, y2=None, w=None, ms=200):
        """In window coordinates, on the widget that lies there"""
        root, y2 = self.root, y if y2 is None else y2
        w = w or root.winfo_containing(root.winfo_rootx() + x, root.winfo_rooty() + y)
        ox, oy = w.winfo_rootx() - root.winfo_rootx(), w.winfo_rooty() - root.winfo_rooty()
        t = int(time.monotonic() * 1000) % 1000000 + 1000
        w.event_generate("<ButtonPress-1>", x=x - ox, y=y - oy, time=t)
        for i in range(1, 9):
            w.event_generate("<B1-Motion>", x=x + (x2 - x) * i // 8 - ox, y=y + (y2 - y) * i // 8 - oy, time=t + ms * i // 8)
        w.event_generate("<ButtonRelease-1>", x=x2 - ox, y=y2 - oy, time=t + ms + 5)
        self.pump(0.45)

    def test_through_the_pages_and_back(self):
        seen = []
        for _ in range(4):
            self.swipe(330, 90)
            seen.append(self.page())
        self.assertEqual(seen, ["search", "terminal", "system", "system"])
        self.swipe(90, 330)
        self.assertEqual(self.page(), "terminal")

    def test_from_the_edge_is_back(self):
        self.app.go("system")
        self.app.go("wifi")
        self.pump(0.4)
        self.swipe(3, 200)
        self.assertEqual(self.page(), "system")
        self.swipe(408, 200)
        self.assertEqual(self.page(), "home")
        self.swipe(3, 200)
        self.assertEqual(self.page(), "home", "nothing behind it")

    def test_a_page_further_down(self):
        self.app.go("system")
        self.app.go("wifi")
        self.pump(0.4)
        self.swipe(330, 90)
        self.assertEqual(self.page(), "wifi")
        self.swipe(90, 330)
        self.assertEqual(self.page(), "system")

    def test_not_these(self):
        self.swipe(300, 260)                             # too short, and no tap either
        self.swipe(300, 100, y=200, y2=600)              # slanted
        self.swipe(300, 100, ms=1500)                    # slow
        self.assertEqual(self.page(), "home")

    def test_a_slider_keeps_its_finger(self):
        from tapdeck.ui import Slider
        moved = []
        s = Slider(self.app.body, self.app.pal, 0.5, lambda v, final: moved.append(v))
        s.place(x=40, y=300, width=330, height=48)
        self.pump(0.2)
        self.swipe(300, 80, y=320 + self.app.stage.winfo_rooty() - self.root.winfo_rooty(), w=s)
        self.assertEqual(self.page(), "home")
        self.assertTrue(moved)

    def test_a_tap_starts_an_app_only_on_a_phone(self):
        a, started = self.app, []
        window = next(x for x in a.apps if not x.terminal)
        with mock.patch.object(a, "launch", started.append):
            for phone, page in ((True, "home"), (False, "app")):
                a.phone = phone
                a.open_app(window)
                self.assertEqual((a.stack[-1][0], len(started)), (page, 1))
            a.phone = True
            a.go("home", reset=True, direction=0)
            a.set_app_opt(window, "root", True)
            a.open_app(window)
            self.assertEqual((a.stack[-1][0], len(started)), ("app", 1), "it asks for a password: not by itself")

    def test_the_vibration_goes_to_the_system(self):
        with mock.patch.object(device, "ptos", lambda: False), mock.patch.object(device.socket, "socket") as s:
            device.buzz()
            s.assert_not_called()


if __name__ == "__main__":
    unittest.main()
