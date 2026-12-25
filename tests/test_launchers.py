"""The launcher themes: every home page is complete at every size, and swipes and taps lead where they should."""
import argparse
import os
import sys
import tempfile
import time
import tkinter as tk
import traceback
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tests  # noqa: E402,F401
from tapdeck import launchers, settings  # noqa: E402

try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))
except ImportError:
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, "needs a display")
class LauncherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = tempfile.TemporaryDirectory()
        os.environ["XDG_CONFIG_HOME"] = cls.cfg.name
        from tapdeck.app import Tapdeck
        cls.root = tk.Tk()
        cls.root.maxsize(4000, 4000)
        cls.errors = []
        cls.root.report_callback_exception = lambda *a: (cls.errors.append(a[1]), traceback.print_exception(*a))
        cls.app = Tapdeck(cls.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        cls.app._hotplug_show = lambda *a: None
        cls.pump(0.5)
        cls.app.s.set("welcomed", True)

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        cls.cfg.cleanup()

    @classmethod
    def pump(cls, s):
        cls.root.after(int(s * 1000), cls.root.quit)
        cls.root.mainloop()

    def setUp(self):
        self.errors.clear()
        self.app.close_overlay(animate=False)

    def tearDown(self):
        self.app.s.set("wallpaper", "")
        self.assertEqual(self.errors, [])

    def wait(self, cond):
        end = time.monotonic() + 8
        while not cond():
            self.assertLess(time.monotonic(), end, "did not happen in time")
            self.pump(0.05)

    def home(self, kind, size="640x480"):
        self.root.geometry(size + "+0+0")
        self.wait(lambda: f"{self.root.winfo_width()}x{self.root.winfo_height()}" == size)
        self.app.s.set("launcher", kind)
        self.app.go("home", reset=True, direction=0)
        page = self.app.current_page
        self.wait(lambda: page.size == (self.app.stage.winfo_width(), self.app.stage.winfo_height()))
        self.pump(0.3)
        return page

    def cells(self, page):
        return {w.title: w for w in page.frame.winfo_children() if isinstance(w, launchers.Glass) and w.title}

    def test_everything_lies_on_the_screen(self):
        for size in ("640x480", "411x700", "800x600"):
            for kind in launchers.WALLS:
                with self.subTest(kind, size=size):
                    page = self.home(kind, size)
                    cells = self.cells(page)
                    self.assertGreaterEqual(len(cells), 5)
                    boxes = [w.box for w in cells.values()]
                    for x, y, w, h in boxes:
                        self.assertTrue(x >= 0 and y >= 0 and x + w <= page.w + 1 and y + h <= page.h + 1, (x, y, w, h, page.size))
                    for i, a in enumerate(boxes):
                        for b in boxes[i + 1:]:
                            self.assertFalse(a[0] + 2 < b[0] + b[2] and b[0] + 2 < a[0] + a[2] and a[1] + 2 < b[1] + b[3] and b[1] + 2 < a[1] + a[3], (a, b))

    def test_bottom_bar_goes_only_for_the_dock(self):
        self.home("cards", "411x700")
        self.assertFalse(self.app.nav.winfo_ismapped())
        self.app.go("wifi", direction=0)
        self.pump(0.2)
        self.assertTrue(self.app.nav.winfo_ismapped())
        self.assertIsNone(self.app.bar_pic)
        self.home("cards")
        self.assertTrue(self.app.nav.winfo_ismapped(), "not on the PocketTerm")

    def test_the_page_that_goes_is_not_built_again(self):
        page = self.home("glass", "411x700")
        built = []
        page._build = lambda *a: built.append(a)
        self.app.go("wifi")
        self.pump(0.5)
        self.assertEqual(built, [])

    def swipe(self, page, dy):
        c = page.bg
        x, y = 200, page.h // 2
        ox, oy = c.winfo_rootx(), c.winfo_rooty()
        t = int(time.monotonic() * 1000) % 1000000
        c.event_generate("<ButtonPress-1>", x=x, y=y, rootx=ox + x, rooty=oy + y, time=t)
        for i in range(1, 5):
            c.event_generate("<B1-Motion>", x=x, y=y + dy * i // 4, rootx=ox + x, rooty=oy + y + dy * i // 4, time=t + 20 * i)
        c.event_generate("<ButtonRelease-1>", x=x, y=y + dy, rootx=ox + x, rooty=oy + y + dy, time=t + 100)
        self.pump(0.3)

    def test_swipes(self):
        page = self.home("dots")
        self.swipe(page, -120)
        self.assertEqual(self.app.stack[-1][0], "all")
        page = self.home("dots")
        self.swipe(page, 120)
        self.wait(lambda: getattr(self.app.overlay, "state", None) in ("open", "moving"))
        self.app.close_overlay(animate=False)

    def test_the_panel_follows_the_finger(self):
        page = self.home("cards")
        c, a = page.bg, self.app
        a.close_overlay(animate=False)
        ox, oy, t = c.winfo_rootx(), c.winfo_rooty(), 5000

        def move(kind, y, t):
            c.event_generate(kind, x=300, y=y, rootx=ox + 300, rooty=oy + y, time=t)
        move("<ButtonPress-1>", 40, t)
        seen = []
        for i, y in enumerate((60, 100, 160, 220, 180)):
            move("<B1-Motion>", y, t + 60 * i)
            self.pump(0.02)
            seen.append(a.overlay.y)
        self.assertTrue(seen[0] < seen[1] < seen[2] < seen[3] > seen[4], seen)
        self.assertEqual(seen[3] - seen[2], 60, "as far as the finger")
        move("<B1-Motion>", 60, t + 700)
        move("<ButtonRelease-1>", 50, t + 1000)
        self.wait(lambda: a.overlay is None)
        self.assertEqual(a.stack[-1][0], "home", "and up again, nothing was tapped")

    def test_all_apps_rise_where_pages_move_in_one_piece(self):
        a = self.app
        self.home("dots")
        with mock.patch.object(a, "smooth", True), mock.patch("tapdeck.smooth.part"):
            def moves():
                """Where the page is, step by step. (Tk does not know: another connection to the X server moves it)"""
                ys = []
                while a._slide:
                    ys.append(a._slide[0].at[0][1])
                    self.pump(0.02)
                return ys
            a.go("all")
            new, up = a.body, moves()
            self.assertEqual(up, sorted(up, reverse=True))
            self.wait(lambda: (new.master.winfo_x(), new.master.winfo_y()) == (0, 0))
            self.pump(0.2)
            a.back()
            down = moves()
            self.assertEqual(down, sorted(down))
            if os.name == "posix":
                self.assertGreater(up[0] - up[-1], 50, "it rises")
                self.assertGreater(down[-1] - down[0], 50, "and goes down there again")
            self.wait(lambda: (a.stack[-1][0], a.body.master.winfo_y()) == ("home", 0))

    def test_folder_opens_and_a_tap_beside_closes_it(self):
        page = self.home("glass")
        self.cells(page)["Tapdeck"].command()
        self.pump(0.4)
        self.assertEqual(self.app.stack[-1], ("folder", {"name": "Tapdeck"}))
        inside = self.cells(self.app.current_page)
        self.assertIn("Bluetooth", inside)
        inside["Bluetooth"].command()
        self.assertEqual(self.app.stack[-1][0], "bluetooth")
        self.app.back()
        self.pump(0.4)
        self.app.current_page.bg.event_generate("<ButtonRelease-1>", x=5, y=5)
        self.pump(0.3)
        self.assertEqual(self.app.stack[-1][0], "home")

    def test_letters(self):
        page = self.home("thumb")
        letter = page.letters[0]
        page.at = letter
        page._names()
        names = [r.title for r in page.rows]
        self.assertTrue(names and all(n.upper().startswith(letter) for n in names), names)
        page.at = None
        page._names()
        self.assertIn("Files", [r.title for r in page.rows])

    def drag(self, cell, dx, dy, hold=0.7):
        x, y, t = 20, 20, 9000
        ox, oy = cell.winfo_rootx() + x, cell.winfo_rooty() + y
        cell.event_generate("<ButtonPress-1>", x=x, y=y, rootx=ox, rooty=oy, time=t)
        self.pump(hold)
        for i in range(5):                       # (x, y count from the cell, and that moves along)
            cell.event_generate("<B1-Motion>", x=x, y=y, rootx=ox + dx * i // 4, rooty=oy + dy * i // 4, time=t + 800 + 30 * i)
            self.pump(0.02)
        cell.event_generate("<ButtonRelease-1>", x=x, y=y, rootx=ox + dx, rooty=oy + dy, time=t + 1000)
        self.pump(0.4)

    @unittest.skipUnless(launchers.Image, "needs Pillow")
    def test_no_room_for_an_icon(self):
        page = mock.Mock(masks={}, _mask=launchers.Launcher._mask)
        self.assertEqual(launchers.Launcher.mask(page, (1, 1), -2).size, (1, 1))

    def test_move_icons(self):
        a = self.app
        self.addCleanup(lambda: (a.s.set("home_icons", []), a.s.set("home_off", []), a.s.set("favourites", [])))
        for kind in ("cards", "dots", "thumb"):
            with self.subTest(kind):
                a.s.set("home_icons", [])
                page = self.home(kind)
                a.close_overlay(animate=False)
                keys = [k for k, _ in page.spots]
                one, three = page.spots[0][1], page.spots[2][1]
                self.drag(one, three.box[0] - one.box[0], three.box[1] - one.box[1])
                self.assertEqual(a.stack[-1][0], "home")
                self.assertIsNone(a.overlay)
                now = [k for k, _ in a.current_page.spots]
                self.assertEqual(now[:3], [keys[1], keys[2], keys[0]])
                self.assertEqual(sorted(now), sorted(keys))
        self.drag(a.current_page.spots[0][1], 0, 0)
        self.assertIsNotNone(a.overlay, "held and let go: its menu")
        a.close_overlay(animate=False)

    def test_an_icon_in_the_hand_goes_back(self):
        """The power button's window opens while it is carried: the finger's release never arrives."""
        a = self.app
        page = self.home("cards")
        a.close_overlay(animate=False)
        key, cell = page.spots[0]
        page.lift(cell, None)
        page.carry(cell, type("E", (), {"x_root": 0, "y_root": 0})())
        page.carry(cell, type("E", (), {"x_root": 150, "y_root": 40})())
        self.pump(0.1)
        self.assertNotEqual((cell.winfo_x(), cell.winfo_y()), cell.box[:2])
        a.cover.show_prompt()
        a.cover.close_prompt()
        self.pump(0.1)
        self.assertEqual((cell.winfo_x(), cell.winfo_y(), cell.kb_focus, page.lifted), (*cell.box[:2], False, None))

    def test_back_from_a_letter(self):
        a = self.app
        page = self.home("thumb")
        a.close_overlay(animate=False)
        page.at = page.letters[0]
        page._names()
        a.turn_page(1, True)
        self.assertIsNone(page.at)
        self.assertIs(a.current_page, page)
        self.assertIn("Files", [r.title for r in page.rows])

    def test_new_favourite_after_arranging(self):
        a = self.app
        self.addCleanup(lambda: (a.s.set("home_icons", []), a.s.set("home_off", []), a.s.set("favourites", [])))
        page = self.home("cards")
        item = a.apps[-1]
        a.s.set("home_icons", [e.key for e in page.entries(20) if e.key != "app:" + item.id])
        a.s.set("home_off", ["app:" + item.id])
        a.toggle_fav(item, quiet=True)
        self.pump(0.2)
        self.assertIn(item.name, [e.label for e in a.current_page.entries(8)])

    def test_the_old_panel_is_gone(self):
        """Its buttons were still found by the arrow keys."""
        from tapdeck.quick import QuickPanel, panel
        self.home("cards")
        old = panel(self.app)
        self.home("dots")
        self.assertIsNot(panel(self.app), old)
        self.assertEqual(len([w for w in self.root.winfo_children() if isinstance(w, QuickPanel)]), 1)

    def test_picker_for_a_picture(self):
        from tapdeck.ui import Button
        a, got = self.app, []
        a.go("files", direction=0, pick={"title": "Wallpaper", "want": "picture", "done": got.append, "type": False})
        self.pump(0.3)

        def words(w):
            return sum(([c.text] if isinstance(c, Button) else words(c) for c in w.winfo_children()), [])
        self.assertNotIn("This folder", words(a.body))
        self.assertIn("Cancel", words(a.body))

    def test_round_look(self):
        """Cards with round corners: a tap on what draws them is one on the card. Tiles stay as they were."""
        from tapdeck import ui
        a, got = self.app, []
        self.addCleanup(lambda: (a.s.set("launcher", "cards"), a.build(), a.go("home", reset=True, direction=0)))
        for kind, canvases in (("cards", 1), ("tiles", 0)):
            a._set_launcher(kind)
            self.pump(0.2)
            row = ui.SwitchRow(a.body, a.pal, "Title", "text", False, got.append, font=a.f_bold, small=a.f_small)
            row.place(x=10, y=10, width=300)
            self.pump(0.2)
            backs = [c for c in row.winfo_children() if type(c) is tk.Canvas]
            self.assertEqual(len(backs), canvases, kind)
            for c in backs:
                c.event_generate("<ButtonPress-1>", x=20, y=12)
                c.event_generate("<ButtonRelease-1>", x=20, y=12)
                self.pump(0.4)
                self.assertEqual(got, [True])
            row.destroy()

    def test_letters_do_not_pile_up_pictures(self):
        page = self.home("thumb")
        page._names()
        n = len(page.stores)
        for l in page.letters * 2:
            page.at = l
            page._names()
        page.at = None
        page._names()
        self.assertEqual(len(page.stores), n)

    def test_sliders_and_menus_by_keyboard(self):
        from tapdeck.ui import Slider
        a = self.app
        page = self.home("cards")
        a.close_overlay(animate=False)
        a.open_quick()
        self.wait(lambda: a.overlay.state == "open")
        nav, bar = a.keynav, a.overlay.bright
        bar.enabled = True
        self.assertIn(bar, nav.candidates())
        got, bar.on_change = [], lambda v, final: got.append((round(v, 2), final))
        bar.set(0.5)
        nav._set(bar)
        nav.move(1, 0)
        nav.move(-1, 0)
        self.assertEqual(got, [(0.55, True), (0.5, True)])
        self.assertIsInstance(nav.focus, Slider)
        a.close_overlay(animate=False)
        nav._set(page.spots[1][1])
        nav.hold()
        self.wait(lambda: a.overlay is not None)
        a.close_overlay(animate=False)
        a._shift([k for k, _ in page.spots], 1, 0)
        self.addCleanup(a.s.set, "home_icons", [])
        self.pump(0.2)
        self.assertEqual(a.current_page.spots[0][0], page.spots[1][0] if page.spots else a.s["home_icons"][0])

    def test_mark_stays_when_the_page_is_drawn_anew(self):
        a = self.app
        a.go("sys_startup", reset=True, direction=0)
        self.pump(0.3)
        a.close_overlay(animate=False)
        a.keynav.move(0, 1)
        a.keynav.move(0, 1)
        first = a.keynav.focus.master.title.cget("text")
        self.assertIn(first, ("Start Tapdeck at login", "Stay on top of everything"), "Down does not jump over the switches")
        a.refresh()
        self.pump(0.2)
        a.keynav.press()
        self.assertEqual(a.keynav.focus.master.title.cget("text"), first)

    def test_choose_by_picture(self):
        a = self.app
        self.home("cards")
        a.go("homes", direction=0)
        self.pump(0.3)

        def pics(w):
            return sum(([c] if isinstance(c, launchers.HomePicture) else pics(c) for c in w.winfo_children()), [])
        found = pics(a.body)
        self.assertEqual([(c.title, c.on, c.pic is not None) for c in found],
                         [(name, kind == "cards", True) for kind, name in launchers.NAMES])
        found[-1].command()
        self.pump(0.3)
        self.assertEqual((a.s["launcher"], a.stack[-1][0]), ("dots", "home"))

    def test_down_the_left_side_misses_nothing(self):
        a = self.app
        a.s.set("launcher", "tiles")
        a.build()
        self.addCleanup(lambda: (a.s.set("launcher", "cards"), a.build(), a.go("home", reset=True, direction=0)))
        self.root.geometry("640x480+0+0")
        self.wait(lambda: a.stage.winfo_width() == 640 and a.stage.winfo_height() < 440)
        a.go("sys_look", reset=True, direction=0)
        self.wait(lambda: len(a.keynav.candidates()) > 12)
        a.close_overlay(animate=False)
        seen = []
        for _ in range(14):
            a.keynav.move(0, 1)
            seen.append(a.keynav._name(a.keynav.focus))
        for name in ("Wallpaper", "Tiles", "Hide the mouse pointer in full screen"):
            self.assertIn(name, seen)

    def test_an_ended_tab_closes_once(self):
        from types import SimpleNamespace as NS
        a = self.app
        a.sessions.clear()
        for name in "AB":
            a.term_new(name, None, show=False)
        for s in a.sessions:
            s.alive = False
        a.open_terminal()
        self.pump(0.7)
        a.close_overlay(animate=False)
        for _ in range(5):                       # held down
            a.current_page._key(NS(keysym="BackSpace", char="\b", state=0))
            self.pump(0.05)
        self.assertEqual(len(a.sessions), 1)
        self.pump(0.7)
        a.sessions.clear()
        a.go("home", reset=True, direction=0)

    def test_menu_of_a_search_result(self):
        """The keyboard stays in the field: Ctrl+Enter opened the app instead of its menu."""
        a = self.app
        a.go("search", reset=True, direction=0, initial=a.apps[0].name)
        self.pump(0.6)
        a.close_overlay(animate=False)
        entry = [w for w in a.body.winfo_children()[0].winfo_children() if isinstance(w, tk.Entry)][0]
        launched = []
        with mock.patch.object(a, "launch", launched.append), mock.patch.object(a, "app_menu", lambda item: launched.append("menu")):
            row = next(c for c in a.keynav.candidates() if getattr(c, "title", None) == a.apps[0].name)
            a.keynav._set(row)
            entry.focus_force()
            self.pump(0.1)
            entry.event_generate("<Control-Return>")
            self.pump(0.2)
        self.assertEqual(launched, ["menu"])

    def test_wallpaper_from_files(self):
        a, said = self.app, []
        a.s.set("launcher", "glass")
        a.go("files", reset=True, direction=0)
        self.pump(0.3)
        entry = {"name": "Photo.JPG", "path": "/x/Photo.JPG", "dir": False, "size": 5, "mtime": 0}
        with mock.patch.object(a, "sheet", lambda title, sub, acts, **k: said.append([x[0] for x in acts])):
            a.current_page.menu(entry)
            a.current_page.menu(dict(entry, name="notes.txt"))
            a.s.set("launcher", "tiles")
            a.current_page.menu(entry)
        self.assertEqual(["Use as wallpaper" in x for x in said], [True, False, False])

    def test_nothing_gets_over_the_lock(self):
        from types import SimpleNamespace as NS
        a, c = self.app, self.app.cover
        page = self.home("cards")
        a.close_overlay(animate=False)
        g = self.root
        page.bg.event_generate("<ButtonPress-1>", x=200, y=100, time=100)        # a finger that lies there already
        c.lock_now()
        self.addCleanup(lambda: c.locked and c.unlock())
        self.pump(0.3)
        for y in (140, 200, 260):
            page.bg.event_generate("<B1-Motion>", x=200, y=y, time=200 + y)
        a._pull_down(NS(y_root=300, time=900), 100, 100)
        a._sb = None
        self.assertIsNone(a.overlay, "no quick settings over it")
        a.step_aside()
        self.assertFalse(a._aside, "an app that starts now stays behind")
        a.toast("something is done")
        a.notify("nmap is done")
        self.assertIs(g.winfo_containing(g.winfo_rootx() + 300, g.winfo_rooty() + 60).winfo_toplevel(), g)
        order = g.tk.splitlist(g.tk.call("winfo", "children", "."))
        self.assertIn(str(c.win), order)
        c.unlock()
        a.step_aside()
        self.assertTrue(a._aside)
        a._aside, a._aside_until = False, 0

    def test_a_try_counts_also_when_you_leave_at_once(self):
        c = self.app.cover
        c.lock_now()
        self.pump(0.2)
        before = c.fails
        for _ in range(3):
            c.busy = False
            c.blocked_until = 0
            c.var.set("wrong")
            c._try()
            c.show_saver()                       # Esc, before the answer
            c.show_lock()
        self.assertEqual(c.fails, before + 3)
        self.assertGreater(c.blocked_until, time.monotonic())
        c.fails, c.blocked_until = 0, 0.0
        c.unlock()

    # ------------------------------------------------------------ the themes' own pages, on phones
    def test_system_page_of_each_theme(self):
        a = self.app
        for kind in launchers.WALLS:
            with self.subTest(kind):
                self.home(kind, "411x820")
                a.go("system", direction=0)
                self.pump(0.3)
                page = a.current_page
                self.assertIsInstance(page, launchers.Launcher)
                cells = self.cells(page)
                self.assertLessEqual({name for _, group in a.system_groups() for _, name, _ in group}, set(cells))
                for w in cells.values():
                    x, y, ww, h = w.box
                    self.assertTrue(x >= 0 and y >= 0 and x + ww <= page.w + 1 and y + h <= page.h + page.low + 1, (kind, w.title, w.box))
                self.assertFalse(a.nav.winfo_ismapped())
        cells["Display"].command()
        self.pump(0.3)
        self.assertEqual(a.stack[-1][0], "display")
        self.home("cards")
        a.go("system", direction=0)
        self.assertNotIsInstance(a.current_page, launchers.Launcher, "the PocketTerm keeps its page")

    def test_search_page(self):
        from tapdeck import launcher_pages
        a = self.app
        item = next(x for x in a.apps if x.terminal)
        for kind in ("cards", "thumb"):
            with self.subTest(kind), mock.patch("tapdeck.device.has_keyboard", lambda *x: False):
                self.home(kind, "411x820")
                a.go("search", direction=0)
                self.pump(0.3)
                a.close_overlay(animate=False)
                page = a.current_page
                self.assertIsInstance(page, launcher_pages.Search)
                for ch in item.name:
                    page.key(ch)
                self.pump(0.3)
                self.assertIn(item.name, [r.title for r in page.rows])
                n = len(page.stores)
                page.fill()
                self.assertEqual(len(page.stores), n, "no pictures pile up")
                next(e for e in page.hits if e.label == item.name).command()
                self.pump(0.3)
                self.assertEqual(a.stack[-1], ("app", {"app_id": item.id}))
                a.back()
                self.pump(0.3)
                self.assertEqual(a.current_page.words, item.name, "the whole word is still there")

    def test_navigation(self):
        a = self.app
        self.addCleanup(lambda: (setattr(a, "phone", False), a.s.set("navigation", "auto"), a.build(), a.go("home", reset=True, direction=0)))
        a.phone = True

        def names(w):
            own = [c.title for c in w.winfo_children() if isinstance(getattr(c, "title", None), str)]
            return own + sum((names(c) for c in w.winfo_children()), [])
        for want, titles in (("line", {"Home"}), ("buttons", {"Open apps", "Home", "Back"}), ("bar", set())):
            with self.subTest(want):
                a.s.set("navigation", want)
                a.build()
                self.home("glass", "411x820")
                a.go("wifi", direction=0)
                self.pump(0.3)
                a.close_overlay(animate=False)
                strip = [c for c in a.body.master.winfo_children() if c.winfo_name() == "loweredge"]      # (it belongs to the page)
                self.assertEqual(set(names(strip[0])) if strip else set(), titles)
                self.assertEqual(a.nav.winfo_ismapped(), want == "bar")
                if strip:
                    self.assertEqual(a.body.winfo_height() + strip[0].winfo_height(), a.stage.winfo_height(), "nothing lies below them")
        a.s.set("navigation", "buttons")
        a.build()
        page = self.home("dots", "411x820")
        self.assertLessEqual({"Open apps", "Home", "Back"}, set(self.cells(page)))
        a.phone = False
        self.assertEqual(a.nav_style(), "bar", "nothing of that on the PocketTerm")

    def test_colours_of_each_home_page(self):
        a = self.app
        self.addCleanup(lambda: (a.s.set("accent_own", False), a.s.set("accent", "yellow"), a.s.set("launcher", "tiles")))
        for kind, look in settings.LOOKS.items():
            a.s.set("launcher", kind)
            self.assertEqual((a.s.palette()["acc"], a.s.palette()["bg"]), (look["acc"], look["bg"]))
        a.s.set("accent_own", True)              # you picked one yourself
        self.assertNotEqual(a.s.palette()["acc"], look["acc"])
        a.s.set("accent_own", False)
        a.s.set("launcher", "tiles")
        self.assertNotIn(a.s.palette()["acc"], [x["acc"] for k, x in settings.LOOKS.items() if k != "cards"])

    def test_one_keyboard_for_all_pages(self):
        from tapdeck.ui import BoardPlace
        a, got = self.app, []
        self.home("cards")
        self.addCleanup(lambda: (setattr(a, "board", None), a.build(), a.go("home", reset=True, direction=0)))
        with mock.patch.object(a, "smooth", True), mock.patch("tapdeck.smooth.part"):
            one = a.keyboard(a.body, got.append, "Open")
            self.assertIsInstance(one, BoardPlace)
            board = a.board
            one.pack(side="bottom")
            board.kb.on_key("x")
            two = a.keyboard(a.body, lambda k: got.append("two " + k), "Enter")
            self.assertIs(a.board, board)
            two.pack(side="bottom", pady=(0, 40))
            self.pump(0.4)
            self.assertAlmostEqual(board.kb.winfo_y() + board.kb.winfo_height(), a.stage.winfo_height() - 40, delta=1)
            board.kb.on_key("y")
            self.assertEqual((got, board.kb.enter_label), (["x", "two y"], "Enter"))
            one.destroy()
            self.assertIs(board.place, two, "the page that goes does not take it away")
            two.destroy()
            self.assertIsNone(board.place)
            three = a.keyboard(a.body, got.append, "Open")
            three.pack(side="bottom")
            board.kb.destroy()                   # (another look: the keyboard goes first, then the page)
            three.destroy()
            self.assertEqual((self.errors, board.place), ([], None))
            a.keyboard(a.body, got.append, "Open").destroy()
            board = a.board
            with mock.patch.object(a, "key_h", lambda px: px + 14):            # the phone was turned
                a.keyboard(a.body, got.append, "Open").destroy()
                self.assertIsNot(a.board, board)
                self.assertFalse(board.kb.winfo_exists())

    def test_wallpaper_of_the_whole_phone(self):
        a = self.app
        link = a.ptos_wallpaper()
        os.makedirs(os.path.dirname(link), exist_ok=True)
        with open(link, "w") as fh:
            fh.write("x")
        self.addCleanup(os.remove, link)
        self.assertEqual(a.wallpaper(), "", "only there")
        with mock.patch.object(a, "ptos", True):
            self.assertEqual(a.wallpaper(), os.path.realpath(link))
            a.s.set("wallpaper", "own")
            self.assertEqual(a.wallpaper(), "")

    def test_keys_before_the_page_is_built(self):
        a = self.app
        a.s.set("launcher", "thumb")
        frame = tk.Frame(a.stage)
        self.addCleanup(frame.destroy)
        with mock.patch.object(launchers.Launcher, "_build"):
            page = launchers.Launcher(a, "thumb", frame)
        self.assertFalse(page.on_back())
        self.assertFalse(page.arrow(0, 1, None))
        from tapdeck.quick import QuickPanel
        self.assertEqual(len(QuickPanel.jobs), 0)

    def test_nothing_lies_on_the_clock(self):
        a = self.app
        self.addCleanup(lambda: (a.s.set("text_size", "M"), a.build(), a.go("home", reset=True, direction=0)))
        for size in "SML":
            a.s.set("text_size", size)
            a.build()
            for kind in ("thumb", "cards"):
                page = self.home(kind)
                a.status = dict(a.status, battery=100, charging=True, ssid="FRITZ!Box 7590 Wohnzimmer")
                page.tick(first=True) if hasattr(page, "tick") else None
                if kind == "thumb":
                    page.bg.itemconfigure(page.big[0], text="00:00")
                    self.assertLess(page.bg.bbox(page.big[0])[2] + 8, min(r.box[0] for r in page.rows), size)
                else:
                    card = self.cells(page)["Clock"]
                    card.redraw()
                    boxes = [card.bbox(i) for i in card.find_all() if card.type(i) == "text"]
                    for i, b in enumerate(boxes):
                        self.assertTrue(0 <= b[0] and b[2] <= card.winfo_width() and all(b[3] <= o[1] + 3 or o[3] <= b[1] + 3 for o in boxes[:i]), (size, boxes))

    def test_arrow_keys_from_letter_to_letter_in_all_apps(self):
        a = self.app
        self.home("thumb")
        a.close_overlay(animate=False)
        a.go("all", direction=0)
        self.wait(lambda: len(a.current_page.rows) == len(a.apps) and a.current_page.rows[-1][1].winfo_ismapped() and a.current_page.rows[-1][1].winfo_y() > 100)
        self.pump(0.1)
        rows, nav = a.current_page.rows, a.keynav
        letters = sorted({x.letter for x in a.apps})
        nav._set(rows[0][1])
        seen = []
        for _ in range(len(letters) + 1):
            seen.append(next(n for n, r in rows if r is nav.focus))
            nav.move(1, 0)
        self.assertEqual(seen, [*letters, letters[0]], "each letter once, then round")
        two = next(i for i in range(1, len(rows)) if rows[i][0] == rows[i - 1][0])
        nav._set(rows[two][1])
        nav.move(-1, 0)
        self.assertIs(nav.focus, rows[two - 1][1], "first to the beginning of this letter")
        nav.move(0, 1)
        self.assertIs(nav.focus, rows[two][1])

    def test_arrow_keys_go_through_all_letters(self):
        a = self.app
        page, nav = self.home("thumb"), a.keynav
        a.close_overlay(animate=False)
        nav.reset()
        nav._set(page.rows[0])
        seen, names = [None], []
        for _ in range(400):                     # only Down, until the bar below the list
            if nav.focus not in page.rows:
                break
            names.append(nav.focus.title)
            if page.at != seen[-1]:
                seen.append(page.at)
            nav.move(0, 1)
        self.assertEqual(seen, [None, *page.letters])
        self.assertLessEqual({x.name for x in a.apps if sum(a.letter_of(y) == a.letter_of(x) for y in a.apps) < 6}, set(names))
        nav._set(page.rows[0])
        nav.move(0, -1)
        self.assertEqual((page.at, nav.focus), (page.letters[-2], page.rows[-1]), "up: the last one of the letter before")
        nav.move(1, 0)
        self.assertEqual((page.at, nav.focus), (page.letters[-1], page.rows[0]))
        nav.move(1, 0)
        self.assertIsNone(page.at, "round to the favourites")
        nav.move(-1, 0)
        self.assertEqual(page.at, page.letters[-1])
        nav.move(1, 0)
        nav.move(0, -1)
        self.pump(0.6)
        self.assertIsNotNone(a.overlay, "up from the first favourite: the quick settings")
        a.close_overlay(animate=False)

    def test_first_and_away(self):
        a = self.app
        self.addCleanup(lambda: (a.s.set("home_icons", []), a.s.set("home_off", []), a.s.set("favourites", [])))
        key = "app:" + a.apps[-1].id
        self.home("cards")
        labels = lambda: [e.key for e in a.current_page.entries(8)]  # noqa: E731
        a._first(key)
        self.pump(0.2)
        self.assertEqual(labels()[0], key)
        a._off("own:wifi")
        self.pump(0.2)
        self.assertNotIn("own:wifi", labels())
        self.assertEqual(len(labels()), 8, "others move up")

    def test_all_apps_are_all_there(self):
        for kind in ("cards", "glass", "dots"):
            with self.subTest(kind):
                self.home(kind)
                self.app.go("all", direction=0)

                def names(w):
                    return sum(([c.title] if isinstance(c, launchers.AppCell) else names(c) for c in w.winfo_children()), [])
                self.wait(lambda: set(names(self.app.body)) == {a.name for a in self.app.apps})

    @unittest.skipUnless(launchers.Image, "needs Pillow")
    def test_wallpaper(self):
        a = self.app
        path = os.path.join(self.cfg.name, "w.png")
        launchers.Image.new("RGB", (5000, 1500), "#ff0000").save(path)
        self.home("glass")
        a.set_wallpaper(path)
        self.wait(lambda: a.s["wallpaper"])
        os.remove(path)                          # Tapdeck has a copy of its own, not larger than needed
        with launchers.Image.open(a.s["wallpaper"]) as img:
            self.assertLessEqual(max(img.size), 2 * 1.2 * 800)
        page = self.home("glass")
        r, g, b = page.wall.getpixel((5, page.wall.height - 5))
        self.assertTrue(r > 100 and g < 40 and b < 40, (r, g, b))
        with open(a.s["wallpaper"], "w") as fh:  # broken later: the theme's own, no error
            fh.write("no picture")
        a.wall_cache = {}
        self.home("glass")
        said = []
        with mock.patch.object(a, "toast", said.append):
            before = a.s["wallpaper"]
            a.set_wallpaper(before)
            self.wait(lambda: said)
        self.assertEqual((a.s["wallpaper"], said), (before, ["This is no picture that can be a wallpaper"]))

    def test_pictures_go_with_their_page(self):
        """Not some day in another thread: that one would wait for Tk."""
        import gc
        import weakref
        page = self.home("glass")
        list(self.cells(page).values())[0].hold_pressed()
        pics = [weakref.ref(v) for d in page.stores for v in d.values()]
        self.assertGreater(len(pics), 3)
        own = {id(p) for p in self.app.icons.pics.values()}
        gc.disable()
        try:
            self.app.go("wifi", direction=0)
            self.pump(0.2)
            left = [r() for r in pics if r() is not None and id(r()) not in own]
            self.assertEqual(left, [])
        finally:
            gc.enable()

    def test_many_apps_under_one_letter(self):
        a = self.app
        page = self.home("thumb")
        letter = max(page.letters, key=lambda x: sum(p.name[:1].upper() == x for p in a.apps))
        many = sum(p.name[:1].upper() == letter for p in a.apps)
        page.area_ = (*page.area_[:3], 52 * (many - 1) + 5)
        page.at = letter
        page._names()
        self.assertTrue(page.rows[-1].title.endswith("more"), [r.title for r in page.rows])
        page.rows[-1].command()
        self.assertEqual(self.app.stack[-1], ("all", {"letter": letter}))

    def test_a_menu_that_opened_meanwhile_stays(self):
        a = self.app
        page = self.home("cards")
        a.close_overlay(animate=False)
        act = a.flick(type("E", (), {"widget": page.bg, "y_root": self.root.winfo_rooty() + 100})())
        a.app_menu(a.apps[0])
        act()
        self.assertEqual(a.stack[-1][0], "home")
        self.assertIsNotNone(a.overlay)

    def test_turned(self):
        self.home("cards", "411x700")
        self.root.geometry("700x411+0+0")
        self.wait(lambda: self.app.nav.winfo_ismapped() and self.app.current_page.w > 600)

    def test_without_pillow(self):
        with mock.patch.object(launchers, "Image", None):
            for kind in launchers.WALLS:
                with self.subTest(kind):
                    self.assertGreaterEqual(len(self.cells(self.home(kind))), 5)

    def test_new_readings_are_shown(self):
        page = self.home("cards")
        drawn = []
        for g in page.live:
            g.redraw = lambda g=g: drawn.append(g)
        self.app._set_status(dict(self.app.status, temp=71.0))
        self.assertEqual(len(drawn), len(page.live))
        drawn.clear()
        self.app._set_status(dict(self.app.status))
        self.assertEqual(drawn, [], "nothing new: nothing is drawn")


if __name__ == "__main__":
    unittest.main()
