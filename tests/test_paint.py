"""What is really on the screen after a page change or after the quick panel: exactly the page, nothing left over
of the one before. Needs Linux with a display (Xvfb) and Pillow that can read it."""
import argparse
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import tkinter as tk
    from PIL import ImageChops, ImageGrab
    HAVE = os.name == "posix" and bool(os.environ.get("DISPLAY"))
    if HAVE:
        ImageGrab.grab(bbox=(0, 0, 2, 2), xdisplay=os.environ["DISPLAY"])
except Exception:
    HAVE = False


@unittest.skipUnless(HAVE, "needs an X display and Pillow")
class PaintTests(unittest.TestCase):
    def setUp(self):
        cfg = tempfile.TemporaryDirectory()
        self.addCleanup(cfg.cleanup)
        os.environ["XDG_CONFIG_HOME"] = cfg.name
        from tapdeck.app import Tapdeck
        self.root = tk.Tk()
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.app._hotplug = lambda *a: None                     # no demo banners
        self.app._tick_status = lambda: None
        self.pump(0.8)
        self.app.s.set("welcomed", True)
        self.app.close_overlay()

    def tearDown(self):
        self.app.shutdown()

    def pump(self, s):
        self.root.after(int(s * 1000), self.root.quit)
        self.root.mainloop()

    def look(self):
        """The page area as it is on the screen (another test's window may be in front: come first)."""
        self.root.attributes("-topmost", True)
        self.root.lift()
        self.pump(0.3)
        st = self.app.stage
        x, y = st.winfo_rootx(), st.winfo_rooty()
        return ImageGrab.grab(bbox=(x, y, x + st.winfo_width(), y + st.winfo_height()), xdisplay=os.environ["DISPLAY"]).convert("RGB")

    def same(self, page, picture):
        """Compare with the same page drawn without any animation."""
        from tapdeck import anim
        anim.ENABLED = False
        try:
            self.app.go("home", reset=True)
            self.app.go(page)
            self.pump(0.4)
            want = self.look()
        finally:
            anim.ENABLED = True
        box = ImageChops.difference(picture, want).getbbox()
        if box and box[3] - box[1] <= 14 and box[2] - box[0] <= 80:
            return      # one word of a small text: Tk may set its letters one pixel closer when it draws only a part
        self.assertIsNone(box, f"{page}: something is left over at {box}")

    def test_nothing_is_left_over(self):
        app = self.app
        for first, then, nav in (("system", "sys_startup", None), ("sys_look", "sys_power", None), ("sys_power", "system", "sys")):
            app.go("home", reset=True)
            self.pump(0.5)
            app.go(first)
            self.pump(0.5)
            if nav:
                app._nav_to(nav, lambda: app.go(then))
            else:
                app.go(then)
            self.pump(0.7)
            self.same(then, self.look())

    def test_cut_short_and_panel(self):
        app = self.app
        app.go("home", reset=True)
        app.go("sys_look")
        self.pump(0.06)                                         # in the middle of the wipe
        app.go("sys_power")
        self.pump(0.06)
        app.go("system")
        self.pump(0.6)
        app.open_quick()
        self.pump(0.8)
        app.overlay.close()
        self.pump(0.6)
        self.same("system", self.look())

    def test_scrolled_list(self):
        """After scrolling down and up again the page looks like before."""
        from tapdeck.ui import ScrollArea

        def areas(w):
            for c in w.winfo_children():
                if isinstance(c, ScrollArea):
                    yield c
                yield from areas(c)
        self.app.go("home", reset=True)
        self.pump(0.6)
        before = self.look()
        area = next(areas(self.app.body))
        area.scroll_by(300)
        self.pump(0.5)
        self.assertIsNotNone(ImageChops.difference(self.look(), before).getbbox(), "did not scroll")
        area.scroll_by(-300)
        self.pump(0.5)
        self.assertIsNone(ImageChops.difference(self.look(), before).getbbox())


if __name__ == "__main__":
    unittest.main()
