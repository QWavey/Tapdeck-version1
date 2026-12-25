"""Transitions on phones (smooth.py, app.py): pictures that melt or get darker, pages that stay below the others, answers that are there before a page comes in.
Afterwards everything has to lie where Tk believes it is, and nothing may be left over the window."""
import argparse
import os
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

from tapdeck import anim, app as app_module, device, settings, smooth, ui


class AskedTests(unittest.TestCase):
    def test_answers_in_time_and_late_ones(self):
        a = app_module.Asked()
        a.asked()
        a.asked()
        self.assertTrue(a.said("one", 1))
        self.assertEqual(a.answers(), [("one", 1)])
        self.assertFalse(a.wait(.01), "the second one takes longer")
        threading.Timer(.03, a.said, ("two", 2)).start()
        self.assertTrue(a.wait(2))
        self.assertEqual(a.close(), [("two", 2)])
        a.asked()
        self.assertFalse(a.said("three", 3), "too late: the page is on its way")

    def test_nothing_asked_nobody_waits(self):
        begun = time.monotonic()
        self.assertFalse(app_module.Asked().wait(5))
        self.assertLess(time.monotonic() - begun, 1)


class AccentTests(unittest.TestCase):
    def test_the_home_page_brings_its_accent_in_every_theme(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": t}):
            s = settings.Settings()
            for theme in settings.THEMES:
                s.data.update(theme=theme, launcher="thumb", accent="yellow", accent_own=False)
                self.assertEqual(s.palette()["acc"], settings.LOOKS["thumb"]["acc"], theme)
                s.data.update(accent="red", accent_own=True)
                self.assertEqual(s.palette()["acc"], settings.ACCENTS["red"], theme)
                for launcher in ("tiles", *settings.LOOKS):                  # whatever somebody chooses: it can be read
                    for own, accent in ((False, "yellow"), *((True, a) for a in settings.ACCENTS)):
                        s.data.update(launcher=launcher, accent=accent, accent_own=own)
                        p = s.palette()
                        for front, back in (("fg", "bg"), ("fg", "tile"), ("mut", "bg"), ("mut", "bar"), ("ink", "bg"), ("ink", "tile"), ("on_acc", "acc"), ("on_acc", "acc_dn"), ("fg", "held")):
                            self.assertGreaterEqual(settings.contrast(p[front], p[back]), 4.49, (theme, launcher, accent, front, back))
                        self.assertGreaterEqual(settings.contrast(p["ink"], p["bar"]), 3)
                        self.assertGreater(settings.contrast(p["held"], p["tile"]), 1.1, (theme, launcher, accent, "a row under the finger looks different"))
            s.data.update(launcher="tiles", accent="yellow", accent_own=False, theme="light")
            self.assertEqual(s.palette()["acc"], settings.ACCENTS["yellow"])


smooth_init = smooth.Glide.__init__


@unittest.skipUnless(os.environ.get("DISPLAY"), "needs a screen")
class PhoneCase(unittest.TestCase):
    """Tapdeck as on an upright phone, with the made-up data of the preview"""
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.env = mock.patch.dict(os.environ, {"HOME": cls.dir.name, "XDG_CONFIG_HOME": cls.dir.name + "/c", "XDG_RUNTIME_DIR": cls.dir.name, "XDG_CURRENT_DESKTOP": "PTOS"})
        cls.env.start()
        settings.Settings().data
        s = settings.Settings()
        s.data.update(welcomed=True, osk_asked=True, seen_version=app_module.VERSION, launcher="thumb", tap_sound="off", float_keys="off", power_asked=True, real_off_asked=True)
        s.save()

        class Phone(app_module.Tapdeck):
            @property
            def smooth(self):
                return self.__dict__.get("_sm", False)

            @smooth.setter
            def smooth(self, v):
                self.__dict__["_sm"] = self.__dict__.get("_sm") or smooth.switch_on(self.root)
        cls.root = tk.Tk()
        cls.frames, cls.on, anim.ENABLED = anim.FRAME_MS, anim.ENABLED, True
        cls.wrong = []
        cls.root.report_callback_exception = lambda *e: cls.wrong.append(e)
        with mock.patch.object(device, "safe_area", lambda *a: {"top": 30, "corner": 20, "hole": None}):
            cls.app = Phone(cls.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        cls.root.attributes("-fullscreen", False)
        cls.root.geometry("411x880+0+0")
        cls.app.notify = lambda *a, **k: None
        cls.pump(1.2)
        if not cls.app.smooth or not cls.app.tall():
            cls.tearDownClass()
            raise unittest.SkipTest("no Composite here, or the screen is too low")

    @classmethod
    def tearDownClass(cls):
        anim.ENABLED, anim.FRAME_MS = cls.on, cls.frames
        try:
            cls.root.destroy()
        except tk.TclError:
            pass
        ui.Pressable.gestures = ui.Pressable.tap_hook = ui.Pressable.leaving = None
        cls.env.stop()
        cls.dir.cleanup()

    @classmethod
    def pump(cls, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            cls.root.update()
            time.sleep(.003)

    def wait(self, ready, seconds=6):
        end = time.monotonic() + seconds
        while not ready():
            self.assertLess(time.monotonic(), end, "did not happen in time")
            self.pump(.01)

    def still(self):
        self.wait(lambda: not getattr(self.app, "_slide", None) and not self.app.sliding_in and (self.app._still is None or self.app._still.window is None))
        self.pump(.05)

    def setUp(self):
        self.app.close_overlay(animate=False)
        self.app.go("home", reset=True, direction=0)
        self.still()
        del self.wrong[:]

    def tearDown(self):
        self.assertEqual(self.wrong, [])

    def where(self, widget):
        """The place the X server knows, in the window"""
        import ctypes
        x, _, d = self.root._smooth
        a, b, child = ctypes.c_int(), ctypes.c_int(), ctypes.c_ulong()
        smooth.known(self.root)
        x.XTranslateCoordinates(d, ctypes.c_ulong(widget.winfo_id()), ctypes.c_ulong(self.app.stage.winfo_id()), 0, 0, ctypes.byref(a), ctypes.byref(b), ctypes.byref(child))
        return a.value, b.value

    def in_front(self, page):
        """Is this what one sees? The X server decides, not Tk"""
        import ctypes
        x, _, d = self.root._smooth
        a, b, child, z = ctypes.c_int(), ctypes.c_int(), ctypes.c_ulong(), getattr(tk, "PTOS_SCALE", 1)
        smooth.known(self.root)
        stage = ctypes.c_ulong(self.app.stage.winfo_id())
        x.XTranslateCoordinates(d, stage, stage, round(200 * z), round(300 * z), ctypes.byref(a), ctypes.byref(b), ctypes.byref(child))
        return child.value == page.master.winfo_id()

    def test_all_apps_are_ready_below_the_others(self):
        a = self.app
        for k in [k for k in a.kept if k.sign[0] == "all"]:
            a._drop(k)
        a.make_page_ready()
        every = next(k for k in a.kept if k.sign[0] == "all").body
        self.assertTrue(self.in_front(a.body), "nobody sees them yet")
        a.go("files")
        self.still()
        a.back()
        self.assertTrue(self.in_front(a.body) or a._slide)
        self.still()
        self.assertTrue(self.in_front(a.body), "home comes back above them")
        for way in ("the first time", "again"):
            a.go("all")
            self.assertIs(a.body, every, way)
            self.still()
            self.assertTrue(self.in_front(every))
            area = next(iter(a.areas(every)))
            self.assertEqual(area.canvas.canvasy(0), 0, "at its beginning")
            area.canvas.yview_moveto(.4)
            a.home()
            self.still()
            self.assertTrue(self.in_front(a.body))

    def test_what_is_not_seen_yet_is_drawn_on_the_way(self):
        a, begun = self.app, []
        with mock.patch.object(smooth.Glide, "__init__", autospec=True, side_effect=lambda *x, **k: (begun.append([w for w in self.taps() if not w.find_all()]), smooth_init(*x, **k))[1]):
            a.go("sys_look")
        self.assertTrue(begun and begun[0], "it did not wait for the lower part")
        low = a.stage.winfo_rooty() + a.stage.winfo_height()
        self.assertEqual([w for w in begun[0] if w.winfo_ismapped() and w.winfo_rooty() < low], [], "all that is seen is there")
        self.still()
        self.assertEqual([w for w in self.taps() if w.winfo_ismapped() and not w.find_all()], [])

    def test_a_pressed_icon_is_one_disc(self):
        """Only the disc answers to the finger. (It was painted, with the square of its picture, over a pill in the accent colour: two half moons were left)"""
        import ctypes
        from PIL import Image
        a, z = self.app, getattr(tk, "PTOS_SCALE", 1)
        search = next(w for w in self.taps() if getattr(w, "title", "") == "Search")

        def seen(t):
            search.press_t = t
            search.redraw()
            smooth.painted(self.root, search)
            x, _, d = self.root._smooth
            w, h = round(search.winfo_width() * z), round(search.winfo_height() * z)
            x.XGetImage.restype, x.XGetPixel.restype = ctypes.c_void_p, ctypes.c_ulong
            im = ctypes.c_void_p(x.XGetImage(d, ctypes.c_ulong(search.winfo_id()), 0, 0, w, h, ctypes.c_ulong(2 ** 32 - 1), 2))
            out = Image.new("L", (w, h))
            out.putdata([x.XGetPixel(im, i, k) >> 8 & 255 for k in range(h) for i in range(w)])
            return out
        rest = seen(0)
        for t in (.25, .5, 1.0):
            lit = seen(t)
            self.assertNotEqual(rest.tobytes(), lit.tobytes(), "it answers")
            size = min(rest.size)
            left = (rest.width - size) // 2
            for beside in ((0, 0, left - 2, rest.height), (left + size + 2, 0, rest.width, rest.height)):
                self.assertEqual(rest.crop(beside).tobytes(), lit.crop(beside).tobytes(), "nothing beside the disc")
        self.assertEqual(seen(0).tobytes(), rest.tobytes())

    def test_the_big_tiles_of_the_quick_settings(self):
        """No line before the arrow, and the texts end before it, also with large letters"""
        from tapdeck import quick
        a = self.app
        for size in ("M", "L"):
            a._set("text_size", size)
            self.pump(.5)
            quick.open_quick(a)
            q = a.overlay
            self.wait(lambda: q.state == "open")
            for on in (True, False):
                q.wifi.set(on, "not connected" if on else "A network with a very long name")
                q.bt.set(on, "Keyboard K380")
                self.pump(.3)
                for tile in (q.wifi, q.bt):
                    lines = [tile.bbox(i) for i in tile.find_all() if tile.type(i) == "line"]
                    self.assertFalse([b for b in lines if b[2] - b[0] < 8 and b[3] - b[1] > 20], "no line that parts it")
                    arrow = min(b[0] for b in lines if b[0] > tile.winfo_width() * .6)
                    self.assertLessEqual(max(tile.bbox(i)[2] for i in tile.find_all() if tile.type(i) == "text"), arrow, (size, tile.label, tile.sub))
            a.close_overlay()
        a._set("text_size", "M")
        self.pump(.5)

    def test_round_corners_are_curves(self):
        c = tk.Canvas(self.app.body, width=300, height=120)
        with mock.patch.object(ui, "ROUND", 1.6):
            for x1, y1, x2, y2, r in ((10, 10, 200, 88, 16), (10, 10, 200, 70, 30), (10, 10, 80, 80, 90)):
                shape = ui.round_rect(c, x1, y1, x2, y2, r, fill="#fff", outline="")
                self.assertEqual(c.itemcget(shape, "smooth"), "raw", "no polygon whose straight pieces can be seen")
                self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(c.bbox(shape), (x1, y1, x2, y2))), (c.bbox(shape), (x1, y1, x2, y2)))
                self.assertFalse(c.find_overlapping(x1, y1, x1 + 2, y1 + 2), "its corners are empty")
                self.assertTrue(c.find_overlapping((x1 + x2) / 2, y1 + 2, (x1 + x2) / 2, y1 + 3))
                c.delete("all")
        c.destroy()

    def test_a_finger_that_slides_off_a_button(self):
        a, done = self.app, []
        b = ui.Button(a.body, a.pal, "Try", command=lambda: done.append(1), font=a.f_bold)
        b.place(x=100, y=300, width=120, height=48)
        self.pump(.1)
        no_swipe = mock.patch.object(ui.Pressable.gestures, "flick", None)          # (up on the home page, quickly: that would open all apps)
        no_swipe.start()
        self.addCleanup(no_swipe.stop)
        b.event_generate("<ButtonPress-1>", x=60, y=20)
        self.pump(.15)
        self.assertEqual((b.pressed, b.press_t), (True, 1.0))
        b.event_generate("<B1-Motion>", x=70, y=22)
        self.assertTrue(b.pressed, "a finger is never quite still")
        b.event_generate("<B1-Motion>", x=60, y=-60)
        self.assertFalse(b.pressed)
        self.pump(.25)
        self.assertEqual(b.press_t, 0, "it is not lit any longer, the finger still lies beside it")
        b.event_generate("<ButtonRelease-1>", x=60, y=-60)
        self.pump(.1)
        self.assertEqual(done, [])
        b.event_generate("<ButtonPress-1>", x=60, y=20)
        b.event_generate("<ButtonRelease-1>", x=60, y=20)
        seen = []
        for _ in range(60):
            self.pump(.004)
            seen.append(b.press_t)
        self.assertEqual((done, seen[-1]), ([1], 0))
        self.assertGreater(len({round(x, 2) for x in seen if 0 < x < 1}), 5, "it goes back softly, not in one jump")
        b.destroy()

    def test_buttons_are_heard_together_and_forgotten(self):
        """One binding for the size and the end of all of them (ui.Pressable._listen)"""
        a = self.app
        a.go("sys_look")
        self.still()
        one, names = self.taps()[0], set(self.root._taps)
        self.assertIs(self.root._taps[str(one)], one)
        self.assertEqual(str(one.bindtags()[1]), "Pressable")
        with mock.patch.object(one, "redraw") as drawn:
            one.configure(height=int(one["height"]) + 5)
            self.pump(.1)
        self.assertTrue(drawn.called, "another size: drawn anew")
        a.home()
        self.still()
        self.assertFalse([n for n in names if n not in self.root._taps and n in ui.Pressable._live])
        self.assertTrue(all(w.winfo_exists() for w in self.root._taps.values()))
        self.assertTrue(all(w.winfo_exists() for w in ui.Pressable._live if w._root() is self.root))

    def test_the_status_bar_changes_with_the_page_not_before(self):
        a, seen = self.app, []
        a._set("theme", "light")
        self.pump(.6)
        a.home()
        self.still()
        home = a.bar_pic
        self.assertIsNotNone(home)
        with mock.patch.object(type(a), "_first_look", autospec=True, side_effect=lambda *x: seen.append(a.bar_pic)):
            a.go("sys_about")
        self.assertEqual(seen, [home], "while it was built, nothing was seen of it")
        self.assertIsNot(a.bar_pic, home)
        self.still()
        a.back()
        self.still()
        self.assertIs(a.bar_pic, home)
        a._set("theme", "dark")
        self.pump(.6)

    def test_a_new_page_has_its_size_from_the_beginning(self):
        """It is built in a frame of one point, but it counts with the whole stage"""
        a = self.app
        a.go("sys_about")
        self.root.update_idletasks()
        self.assertEqual(a.body.winfo_width(), a.stage.winfo_width())
        self.assertEqual((a.body.master.winfo_width(), a.body.master.winfo_height()), (a.stage.winfo_width(), a.stage.winfo_height()))
        self.still()
        self.assertEqual(a.body.place_info()["relwidth"], "1", "and it follows the window again")

    def test_the_icon_page_does_not_follow_a_window_that_goes_down(self):
        a = self.app
        mark = os.path.join(os.environ["XDG_RUNTIME_DIR"], "ptos-goes-down")
        for there in (False, True):
            a.opening(a.apps[0])
            self.pump(.4)
            page = a._opening
            self.assertTrue(page.winfo_exists())
            if there:
                open(mark, "w").close()
            a.opened()
            self.assertEqual(page.winfo_exists(), not there)
            self.wait(lambda: not page.winfo_exists())
        os.unlink(mark)

    def taps(self):
        todo = [self.app.body]
        for w in todo:
            todo += w.winfo_children()
        return [w for w in todo if isinstance(w, ui.Pressable)]

    def test_from_the_quick_settings_to_a_page(self):
        a = self.app
        from tapdeck import quick
        for _ in range(2):                                   # (the panel is the same one the second time)
            quick.open_quick(a)
            q = a.overlay
            self.wait(lambda: q.state == "open")
            q._leave(lambda: a.go("display", reset=True))
            self.assertIsNotNone(q._up, "the panel is on its way before the page is there")
            self.assertIsNone(a.overlay)
            self.still()
            self.wait(lambda: q._up is None)
            self.assertIsNone(q.shade)
            self.assertLess(q.winfo_y() + q.winfo_height(), 1, "above the window, ready for the next pull")
            self.assertTrue(self.in_front(a.body))
        quick.open_quick(a)
        self.wait(lambda: q.state == "open")
        q._leave(lambda: None)
        quick.open_quick(a)                                  # pulled again before it was gone
        self.wait(lambda: q.state == "open")
        self.assertEqual((a.overlay, q.y), (q, 0))
        a.close_overlay()

    def test_the_accent_goes_on_above_the_picture(self):
        a = self.app
        a.go("sys_look")
        self.still()
        seg = next(w for w in a.body.winfo_children()[-1].winfo_children()[0].winfo_children()[0].winfo_children() if isinstance(w, ui.Segmented))
        with mock.patch.object(smooth, "Floating", side_effect=smooth.Floating) as made:
            seg._pick("light")
        self.assertEqual((made.call_count, ui.Segmented.sliding), (1, None))
        self.pump(.6)
        self.assertEqual(a.body["bg"], settings.THEMES["light"]["bg"])
        a._set("theme", "dark")
        self.pump(.5)

    def test_another_theme_while_the_quick_settings_go_up(self):
        a = self.app
        a.open_quick()
        self.wait(lambda: a._quick.state == "open")
        old = a._quick
        old._leave(lambda: None)
        self.assertTrue(old._up)
        a.build()
        a.go("home", reset=True, direction=0)
        self.assertFalse(old.winfo_exists())
        self.pump(.5)                                        # tearDown: no error out of the blue

    def test_the_thread_that_moves_things_never_ends(self):
        """Without it no page gets to its place any more"""
        def goes():
            g = smooth.Glide(self.root, [], 30)
            self.wait(g.over.is_set)
        veil = smooth.Picture(self.root, self.root.winfo_id(), (0, 0, 60, 60))
        veil.on = [self.app.stage.winfo_id()]
        veil.free()                                          # its dialog went in the middle of it
        veil.free()
        g = smooth.Glide(self.root, [], 60, veil=(veil, 0.0, 1.0))
        self.wait(g.over.is_set)
        goes()
        broken = mock.Mock(mix=mock.Mock(side_effect=IndexError("something nobody thought of")))
        with mock.patch.object(smooth.traceback, "print_exc") as said:
            g = smooth.Glide(self.root, [], 60, veil=(broken, 0.0, 1.0))
            self.wait(g.over.is_set)
        self.assertTrue(said.called)
        goes()

    def test_a_finger_on_a_notice(self):
        a, e = self.app, lambda x, y: mock.Mock(x_root=x, y_root=y)
        show = lambda: (type(a).notify(a, "Something", seconds=60), self.pump(.4), a._banner)[2]                  # noqa: E731
        b = show()
        a._banner_down(b, e(200, 60))
        a._banner_drag(b, e(230, 60))
        a._banner_drop(b, e(230, 60))                        # not far enough: back
        self.pump(.3)
        self.assertTrue(b.winfo_exists())
        a._banner_down(b, e(200, 60))
        a._banner_away(b)                                    # its time is over while somebody holds it
        self.assertFalse(getattr(b, "gone", False))
        with mock.patch.object(self.root, "after", wraps=self.root.after) as after:
            a._banner_drag(b, e(225, 60))
            a._banner_drop(b, e(225, 60))
        self.assertIn(mock.call(2500, a._banner_away, b), after.call_args_list)
        self.pump(.3)
        two = show()
        self.assertFalse(b.winfo_exists(), "the next one came over it")
        a._banner_down(two, e(200, 60))
        a._banner_drag(two, e(330, 60))
        a._banner_drop(two, e(330, 60))
        self.wait(lambda: not two.winfo_exists())
        three = show()
        a._banner_down(three, e(200, 60))
        a._banner_drop(three, e(200, 60))                    # a tap
        self.wait(lambda: not three.winfo_exists())

    def test_home_stays_and_comes_back_as_it_is(self):
        a = self.app
        home, bar = a.body, a.bar_pic
        self.assertIsNotNone(bar)
        a.go("wifi")
        self.still()
        self.assertTrue(home.winfo_exists())
        self.assertEqual([k.body for k in a.kept if k.sign[0] != "all"], [home])
        self.assertEqual(self.where(home.master), (0, 0), "below the page, at its place")
        a.back()
        self.assertIs(a.body, home, "the same page, not another one")
        self.assertIsNotNone(a.current_page)
        self.assertIs(a.bar_pic, bar, "with the picture behind the status bar")
        self.still()
        self.assertEqual(([k for k in a.kept if k.sign[0] != "all"], self.where(home.master)), ([], (0, 0)))
        a.go("wifi")
        self.still()
        a.s.set("home_off", ["own:files"])                   # something of it has changed
        a.back()
        self.assertIsNot(a.body, home)
        self.still()
        self.assertFalse(home.winfo_exists())
        a.s.set("home_off", [])

    def test_arrows_do_not_reach_the_page_below(self):
        a = self.app
        a.go("sys_about")
        self.still()
        self.assertTrue(a.kept)
        self.assertFalse([w for w in a.keynav.candidates() if any(str(w).startswith(f"{k.clip}.") for k in a.kept)])

    def test_quick_steps_back_and_forth(self):
        a = self.app
        for _ in range(3):
            a.go("system")
            self.pump(.04)
            a.go("sys_look")
            self.pump(.04)
            a.back()
            self.pump(.04)
            a.home()
            self.pump(.03)
        self.still()
        self.assertEqual((a.stack, a._shown), ([("home", {})], "home"))
        self.assertEqual(self.where(a.body.master), (0, 0))
        self.assertLessEqual(len(a.kept), len(a.KEPT) - 1)
        self.assertTrue(self.in_front(a.body))
        self.assertEqual(len([c for c in a.stage.winfo_children() if isinstance(c, tk.Frame) and not isinstance(c, ui.Keyboard)]), 1 + len(a.kept), "no old page is left")

    def test_drawn_again_it_stays_scrolled(self):
        a = self.app
        a.go("sys_look")
        self.still()
        area = next(iter(a.areas(a.body)))
        area.canvas.yview_moveto(.3)
        top = area.canvas.canvasy(0)
        self.assertGreater(top, 20)
        a.refresh()
        self.still()
        again = next(iter(a.areas(a.body)))
        self.assertIsNot(again, area)
        self.assertAlmostEqual(again.canvas.canvasy(0), top, delta=3)

    def test_another_theme_below_a_picture(self):
        a = self.app
        a.go("sys_look")
        self.still()
        with mock.patch.object(smooth.Still, "melt", autospec=True, side_effect=smooth.Still.melt) as melt:
            a._set("theme", "light")
        self.assertEqual(melt.call_count, 1)
        self.pump(.5)
        self.assertIsNone(getattr(self.root, "_smooth_still", None), "the picture is gone")
        self.assertEqual(a.body["bg"], settings.THEMES["light"]["bg"])
        a._set("theme", "dark")
        self.pump(.5)

    def test_after_another_theme_back_is_ready_too(self):
        a = self.app
        a.go("system")
        a.go("sys_look")
        self.still()
        a._set("theme", "light")
        self.wait(lambda: any(k.sign[0] == "system" and k.sign == a._keep_sign("system", {}) for k in a.kept))
        ready = next(k for k in a.kept if k.sign[0] == "system")
        self.assertTrue(self.in_front(a.body), "nobody sees it yet")
        a.back()
        self.assertIs(a.body, ready.body)
        self.still()
        self.assertTrue(self.in_front(a.body))
        self.wait(lambda: any(k.sign[0] == "home" and k.sign == a._keep_sign("home", {}) for k in a.kept))
        home = next(k.body for k in a.kept if k.sign[0] == "home")
        a.home()
        self.assertIs(a.body, home)
        self.still()
        self.assertTrue(self.in_front(home))
        a._set("theme", "dark")
        self.pump(.5)

    def test_dialogs_get_dark_and_bright(self):
        a = self.app
        a.confirm("Really?", "Sure?", "Yes", lambda: None)
        ov = a.overlay
        self.wait(lambda: abs(ov.veil.part - smooth.DARK) < .01)
        a.confirm("And this?", "Sure?", "Yes", lambda: None)             # takes over the dark page
        two = a.overlay
        self.assertFalse(ov.winfo_exists())
        self.assertGreater(two.veil.part, .5, "it does not get bright in between")
        self.assertTrue(two.veil.pixmaps)
        self.pump(.5)
        a.close_overlay()
        self.wait(lambda: not two.winfo_exists())
        self.assertFalse(two.veil.pixmaps, "its pictures are free again")
        self.assertIsNone(a.overlay)

    def test_text_dialog_with_the_keyboard_of_the_dialogs(self):
        a, got = self.app, []
        a.ask_text("Name", "What?", lambda t, d: (got.append(t), d.close()))
        board = a.board2
        self.assertIsNotNone(board.place)
        self.pump(.5)
        self.assertEqual(board.at, 1.0)
        for k in "hi":
            board.kb.on_key(k)
        board.kb.on_key("\n")
        self.assertEqual(got, ["hi"])
        self.wait(lambda: a.overlay is None and board.place is None)
        self.pump(.4)
        self.assertEqual(board.at, 0.0)
        self.assertGreaterEqual(board.kb.winfo_y(), self.root.winfo_height() - 1, "below the lower edge again")

    def test_the_chosen_one_slides(self):
        a = self.app
        seg = ui.Segmented(a.body, a.pal, [(1, "One"), (2, "Two"), (3, "Three")], 1, lambda v: None)
        seg.place(x=10, y=300, width=300, height=48)
        self.pump(.1)
        seg.set_value(3)
        self.assertTrue(seg.pill.winfo_exists())
        seg.set_value(2)                                                 # before it is there
        self.pump(.4)
        self.assertFalse(seg.pill.winfo_exists())
        self.assertEqual([b.kind for _, b in seg.btns], ["normal", "primary", "normal"])
        seg.destroy()

    def test_replace_waits_for_the_slide(self):
        a, done = self.app, []
        a.go("sys_about")
        area = next(iter(a.areas(a.body)))
        self.assertTrue(a.sliding_in)
        a.replace(area, lambda: done.append(a.sliding_in))
        self.assertEqual(done, [])
        self.still()
        self.assertEqual(done, [False])

    def test_no_ring_after_back_without_a_keyboard(self):
        a = self.app
        a.keynav.used = False
        self.assertFalse(a.keynav.wanted())
        a.keynav.used = True
        self.assertTrue(a.keynav.wanted())
        a.keynav.used = False


if __name__ == "__main__":
    unittest.main()
