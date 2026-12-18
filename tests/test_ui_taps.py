"""Real-tap UI test in preview mode: press/release events go through Tk like a finger.
Guards against callbacks owned by widgets that their own command destroys
("can't delete Tcl command"). Skipped where Tk has no display."""
import argparse
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import tkinter as tk
    _root = tk.Tk()
    _root.destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class TapTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.TemporaryDirectory()
        os.environ["XDG_CONFIG_HOME"] = self.cfg.name
        from tapdeck.app import Tapdeck
        self.root = tk.Tk()
        self.errors = []
        self.root.report_callback_exception = lambda *a: self.errors.append(a[1])
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.pump(0.8)
        self.assertIsNotNone(self.app.overlay, "first start shows the welcome tour")
        self.app.s.set("welcomed", True)
        self.app.close_overlay()

    def tearDown(self):
        self.app.shutdown()
        self.cfg.cleanup()

    def pump(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.01)

    def find(self, cls, pred):
        res = []

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, cls) and pred(c):
                    res.append(c)
                walk(c)
        walk(self.root)
        self.assertTrue(res, f"no {cls.__name__} matched")
        return res[0]

    def tap(self, w):
        x, y = w.winfo_width() // 2, w.winfo_height() // 2
        for ev in ("<ButtonPress-1>", "<ButtonRelease-1>"):
            w.event_generate(ev, x=x, y=y, rootx=w.winfo_rootx() + x, rooty=w.winfo_rooty() + y)
        self.pump(0.4)

    def test_taps_that_rebuild_the_screen(self):
        from tapdeck.ui import Button, NavButton, Row, Tile
        nav = lambda label: self.tap(self.find(NavButton, lambda b: b.label == label))
        for _ in range(2):
            self.tap(self.find(Tile, lambda t: t.label == "Update"))
            nav("Home")
            nav("System")
            self.tap(self.find(Row, lambda r: r.title == "Look & feel"))
            self.tap(self.find(Button, lambda b: b.text == "Graphite"))   # rebuilds the whole window
            self.tap(self.find(Button, lambda b: b.text == "Dark"))
            nav("Back")
            self.tap(self.find(Row, lambda r: r.title == "Power"))
            self.tap(self.find(Row, lambda r: r.title == "Reboot"))
            self.tap(self.find(Button, lambda b: b.text == "Cancel"))    # destroys the dialog it sits in
            nav("Home")
        self.assertEqual(self.errors, [])
        self.assertEqual(self.app.stack[-1][0], "home")


    def test_keyboard_navigation(self):
        from tapdeck.ui import Tile
        key = lambda k: (self.root.event_generate(f"<{k}>"), self.pump(0.3))
        self.root.focus_force()
        key("Down")
        f = self.app.keynav.focus
        self.assertIsInstance(f, Tile)
        self.assertEqual(f.label, "All A–Z")
        key("Right")
        self.assertEqual(self.app.keynav.focus.label, "Favourites")
        key("Return")
        self.pump(0.4)
        self.assertEqual(self.app.stack[-1][0], "favourites")
        key("BackSpace")
        self.pump(0.4)
        self.assertEqual(self.app.stack[-1][0], "home")
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
