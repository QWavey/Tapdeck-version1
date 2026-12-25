"""A drawer ("Advanced") slides as a finished picture on phones (smooth.unfold). Afterwards everything has to lie where Tk would have put it at once."""
import os
import time
import tkinter as tk
import unittest

from tapdeck import settings, smooth, ui

P = settings.THEMES["dark"]


@unittest.skipUnless(os.environ.get("DISPLAY"), "needs a screen")
class Drawer(unittest.TestCase):
    def setUp(self):
        self.r = tk.Tk()
        self.r.geometry("400x500+0+0")
        self.r._smooth = None
        smooth.switch_on(self.r)
        if not getattr(self.r, "_smooth", None):
            self.r.destroy()
            self.skipTest("no Composite here")
        self.wrong = []
        self.r.report_callback_exception = lambda *e: self.wrong.append(e)
        self.pal = {k: "#223344" for k in ("bg", "tile", "line", "fg", "mut", "ink", "held")}
        self.area = ui.ScrollArea(self.r, "#000000")
        self.area.pack(fill="both", expand=True)
        self.rows = [tk.Frame(self.area.inner, height=60, bg="#445566") for _ in range(6)]
        for w in self.rows[:4]:
            w.pack(fill="x", pady=4)
        self.d = ui.Expander(self.area.inner, self.pal, "Advanced", self.body)
        self.d.pack(fill="x", pady=(4, 10))
        for w in self.rows[4:]:
            w.pack(fill="x", pady=4)
        self.pump(.3)

    def tearDown(self):
        self.assertEqual(self.wrong, [])
        self.r.destroy()

    def body(self, f):
        for _ in range(3):
            tk.Frame(f, height=50, bg="#665544").pack(fill="x", pady=3)

    def pump(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            self.r.update()
            time.sleep(.004)

    def places(self):
        """(upper edge, height) of everything"""
        self.r.update_idletasks()
        return [(w.winfo_y(), w.winfo_height()) for w in (*self.rows, self.d)]

    def test_open_and_shut(self):
        before = self.places()
        self.d.toggle()
        self.assertTrue(self.d._sliding)
        self.pump(.7)
        self.assertFalse(self.d._sliding)
        self.assertTrue(self.d.is_open)
        by = self.d.body.winfo_reqheight()
        after = self.places()
        self.assertEqual([b[0] - a[0] for a, b in zip(before, after)], [0] * 4 + [by] * 2 + [0])
        self.assertEqual(int(self.d.clip["height"]), by)
        # below the lower edge: the page has moved up, so that all of the drawer is seen
        low = self.d.winfo_rooty() - self.area.winfo_rooty() + self.d.winfo_height()
        self.assertLessEqual(low, self.area.canvas.winfo_height())
        self.d.toggle()
        self.pump(.7)
        self.assertEqual(self.places(), before)
        self.assertEqual(self.d.clip.winfo_manager(), "")
        self.assertEqual(self.d.angle, 0)

    def test_tapped_again_while_it_moves(self):
        self.d.toggle()
        self.pump(.05)
        self.d.toggle()                                      # it opens to the end, then it shuts
        self.pump(1.2)
        self.assertFalse(self.d.is_open)
        self.d.toggle()
        self.d.toggle()
        self.d.toggle()                                      # twice more: that is as if nothing was
        self.pump(1.2)
        self.assertTrue(self.d.is_open)

    def test_the_page_goes_meanwhile(self):
        self.d.toggle()
        self.pump(.05)
        self.area.destroy()
        self.pump(.5)                                        # no error out of the blue


if __name__ == "__main__":
    unittest.main()
