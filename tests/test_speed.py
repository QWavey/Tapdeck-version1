"""What was made faster still has to do the same: lists that are built in batches, the filter in Files, the app menu
that is read ahead."""
import os
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tests import test_ui_taps as base  # noqa: E402
from tapdeck import catalog, files  # noqa: E402


def tool(i, name=None):
    return catalog.App(id=f"t{i}", name=name or f"tool {i:03d}", comment="", exec_line="x", terminal=True,
                       categories=["01-info"], path="x", icon="")


class ReadOnceTests(unittest.TestCase):
    def test_section_names(self):
        asked = []
        with mock.patch.object(catalog, "directory_name", lambda key, dirs=None: asked.append(key) or "Info"):
            cats = catalog.build_categories([tool(i) for i in range(5)])
        self.assertEqual((asked, cats[0].label, len(cats[0].apps)), (["01-info"], "Info", 5))

    def test_xdg_folders(self):
        files._xdg_dir.cache_clear()
        self.addCleanup(files._xdg_dir.cache_clear)
        with mock.patch.object(files.shutil, "which", lambda n: "/usr/bin/" + n), \
                mock.patch.object(files.subprocess, "run", return_value=mock.Mock(stdout="/nowhere\n")) as run:
            files.places()
            files.places()
        self.assertEqual(run.call_count, 3)


class StartTests(unittest.TestCase):
    def python(self, code):
        r = subprocess.run([sys.executable, "-W", "ignore", "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120,
                           encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return r.stdout

    def test_menu_thread_slow_or_broken(self):
        def slow(dirs=None):
            time.sleep(0.4)
            return [tool(1), tool(2)]
        with mock.patch.object(catalog, "load_apps", slow):
            apps, cats = catalog.read_ahead()()
        self.assertEqual(([a.id for a in apps], [len(c.apps) for c in cats]), (["t1", "t2"], [2]))
        with mock.patch.object(catalog, "load_apps", side_effect=OSError("card")):
            self.assertIsNone(catalog.read_ahead()())

    @unittest.skipUnless(base.HAVE_TK, "needs Tk")
    def test_big_parts_wait_and_an_update_still_loads_all(self):
        out = self.python("""
import os, sys, pkgutil, tapdeck.app
late = ["pages_conn", "pages_form", "pages_term", "term", "cliform", "missing", "selfupdate"]
print([m for m in late if "tapdeck." + m in sys.modules])
from tapdeck.selfupdate import load_all_parts
load_all_parts()
print([m.name for m in pkgutil.iter_modules(tapdeck.__path__) if m.name[0] != "_" and "tapdeck." + m.name not in sys.modules])
a = tapdeck.app.Tapdeck.__new__(tapdeck.app.Tapdeck)
print(a.cli.__name__, hasattr(a, "nothing"))
a._read_the_rest()
""")
        self.assertEqual(out.split("\n")[:3], ["[]", "[]", "tapdeck.cliform False"])

    def test_doctor_without_tk(self):
        out = self.python("import sys; sys.modules['tkinter'] = None; sys.argv = ['tapdeck', '--doctor']\n"
                          "from tapdeck.__main__ import main; main()")
        self.assertGreater(len(out), 200)


@unittest.skipUnless(base.HAVE_TK, "needs Tk with a display")
class BatchTests(unittest.TestCase):
    setUp0, pump, find, _all = (getattr(base.TapTests, n) for n in ("setUp", "pump", "find", "_all"))

    def setUp(self):
        self.setUp0()
        self.app._hotplug_show = lambda *a: None         # the preview's USB stick would draw Files again

    def tearDown(self):
        self.assertEqual(self.errors, [])
        base.TapTests.tearDown(self)

    def until(self, cond):
        for _ in range(100):
            if cond():
                return
            self.pump(0.05)
        self.fail("did not happen")

    def rows(self, start=""):
        from tapdeck.ui import Row
        return [w.title for w in self._all(self.app.body) if isinstance(w, Row) and w.title.startswith(start)]

    def folder(self, n):
        path = os.path.join(self.app.files_backend.root, "many")
        os.makedirs(path)
        for i in range(n):
            open(os.path.join(path, f"scan-{i:03d}.txt"), "w").close()
        return path

    def test_home_is_complete(self):
        from tapdeck.ui import Tile
        app = self.app
        app.cats = [catalog.Category(f"c{i}", f"Section {i}", "tool", [tool(1), tool(2)]) for i in range(20)]
        app.go("home", direction=0)
        tiles = lambda: [w for w in self._all(app.body) if isinstance(w, Tile)]  # noqa: E731
        self.assertLess(len(tiles()), len(app._home_labels))
        self.until(lambda: len(tiles()) == len(app._home_labels))
        self.assertEqual([t.label for t in tiles()], app._home_labels)

    def test_menu_read_ahead(self):
        """main() started it: the home page has everything also when the thread is slow, and when it fails."""
        from tapdeck.ui import Tile
        app = self.app
        for ahead, n in ((lambda: (time.sleep(0.3), ([tool(1), tool(2)], [catalog.Category("i", "Info", "tool", [tool(1)])]))[1], 2),
                         (lambda: None, len(catalog.load_apps(app.app_dirs)))):
            app.reload_apps(ahead)
            app.go("home", direction=0)
            self.until(lambda: len([w for w in self._all(app.body) if isinstance(w, Tile)]) == len(app._home_labels))
            self.assertEqual((len(app.apps), app._home_labels[-2]), (n, app.cats[-1].label))

    def test_files_stay_where_they_are_after_a_job(self):
        from tapdeck.pages_files import folder_changed
        app = self.app
        app.go("files", path=self.folder(70), direction=0)
        page = app.current_page
        self.until(lambda: len(self.rows("scan")) == 70)
        self.pump(0.2)
        page.set_filter("scan")
        self.until(lambda: len(self.rows("scan")) == 70)
        self.pump(0.2)
        page.area.scroll_by(40 * 58)
        self.pump(0.2)
        top = page.area.canvas.canvasy(0)
        self.assertGreater(top, 1500)
        folder_changed(app)
        self.until(lambda: len(self.rows("scan")) == 70)
        self.pump(0.3)
        self.assertIs(app.current_page, page)
        self.assertLess(abs(page.area.canvas.canvasy(0) - top), 60)

    def test_copy_has_room_on_a_narrow_phone(self):
        app = self.app
        path = os.path.join(self.app.files_backend.root, "long.txt")
        with open(path, "w") as fh:
            fh.write("one two three\n" * 400)
        app.root.geometry("540x800")
        self.pump(0.3)
        app.go("viewer", path=path, direction=0)
        self.until(lambda: getattr(app.current_page, "text", None) is not None)
        page = app.current_page
        page.text.update_idletasks()
        x, y, _w, h = page.text.bbox("1.5")
        page.text.event_generate("<ButtonPress-1>", x=x, y=y + h // 2)
        self.pump(0.7)
        page.text.event_generate("<ButtonRelease-1>", x=x, y=y + h // 2)
        self.pump(0.2)
        self.assertGreaterEqual(page._copy_btn.winfo_width(), 110)

    def test_the_rest_waits_for_the_slide_and_ends_with_the_page(self):
        app = self.app
        app.apps = [tool(i) for i in range(100)]
        app.go("all")
        first = len(self.rows("tool"))
        self.assertLess(first, 20)
        self.assertIsNotNone(app._slide)
        self.assertEqual(len(app.after_slide), 1)
        during, add = [], app.app_row
        app.app_row = lambda *a: (during.append(app._slide), add(*a))
        self.until(lambda: len(self.rows("tool")) == 100)
        self.assertEqual(set(during), {None}, "not while the page slides in")
        del app.app_row
        app.go("home", direction=0)
        app.go("all", direction=0)
        built = []
        with mock.patch.object(app, "app_row", lambda *a: built.append(a)):
            app.go("system", direction=0)
            self.pump(0.3)
        self.assertEqual(built, [])
        app.go("all", direction=0)
        self.until(lambda: self.rows("tool") == [a.name for a in app.apps])

    def test_back_marks_a_far_row_again(self):
        app = self.app
        app.apps = [tool(i) for i in range(100)]
        app.go("all", direction=0)
        self.until(lambda: len(self.rows("tool")) == 100)
        row = next(w for w in self._all(app.body) if getattr(w, "title", "") == "tool 083")
        app.keynav._set(row, sound=False)
        app.keynav.press()
        self.until(lambda: app.stack[-1][0] == "app" and app._slide is None)
        app.back()
        self.until(lambda: getattr(app.keynav.focus, "title", "") == "tool 083")
        area = app.keynav._area(app.keynav.focus)
        self.root.update()
        y = app.keynav.focus.winfo_rooty() - area.winfo_rooty()
        self.assertTrue(0 <= y < area.winfo_height(), "scrolled to it")

    def test_files_show_more_and_what_is_below(self):
        from tapdeck.ui import Button, Expander
        app = self.app
        app.go("files", path=self.folder(320), direction=0)
        page = app.current_page
        self.assertIsNone(page._drawer, "nothing below the rows that would move away")
        self.until(lambda: page._drawer is not None)
        self.assertEqual(len(self.rows("scan-")), 80)
        page._drawer.toggle(animate=False)
        self.find(Button, lambda b: b.text == "Show 220 more")._fire()
        self.assertFalse(page._drawer.winfo_manager())
        self.until(lambda: page._drawer.winfo_manager())
        self.assertEqual(self.rows("scan-"), [f"scan-{i:03d}.txt" for i in range(300)])
        last = page.area.inner.pack_slaves()
        self.assertTrue(last[-2].cget("text").startswith("Showing the first 300 of 320"))
        self.assertIsInstance(last[-1], Expander)
        self.assertTrue(last[-1].is_open, "it stays as it was")

    def test_filter_reads_the_folder_once(self):
        app = self.app
        path = self.folder(120)
        app.go("files", path=path, direction=0)
        page, real = app.current_page, app.files_backend.list_dir
        key = lambda ks, ch="": type("E", (), {"widget": app.root, "keysym": ks, "char": ch, "state": 0})()  # noqa: E731
        with mock.patch.object(app.files_backend, "list_dir", side_effect=real) as read:
            for ch in "11":                              # (while the first rows are still being added)
                page.handle_key(key(ch, ch))
            self.until(lambda: page._drawer is not None)
            self.assertEqual(self.rows("scan-"), [f"scan-{n}.txt" for n in ("011", *range(110, 120))])
            page.handle_key(key("Escape"))
            self.until(lambda: page._drawer is not None)
            self.assertEqual(len(self.rows("scan-")), 80)
            self.assertEqual(read.call_count, 0)
            open(os.path.join(path, "scan-new.txt"), "w").close()
            page.handle_key(key("n", "n"))
            page.handle_key(key("e", "e"))
            page.handle_key(key("w", "w"))
            self.assertEqual(self.rows("scan-"), [])
            page.render()                                # something was copied here
            self.assertEqual((self.rows("scan-"), read.call_count), (["scan-new.txt"], 1))

    def test_keyboard_is_made_when_it_is_shown(self):
        app = self.app
        app.go("terminal", direction=0)
        page = app.current_page
        self.assertIsNone(page.kb.keys)
        page._toggle_kb()
        self.root.update()
        self.assertEqual(len(page.kb.keys), 36)
        keys = page.kb.keys
        page._toggle_kb()
        page._toggle_kb()
        self.assertIs(page.kb.keys, keys, "made once")

    def test_more_packages_are_added_below(self):
        from tapdeck.pages_pkgs import PackageRow
        from tapdeck.ui import Button
        app = self.app
        app.go("packages", items=[(f"pkg{i:03d}", "2", "1") for i in range(100)], direction=0)
        rows = lambda: [w for w in self._all(app.body) if isinstance(w, PackageRow)]  # noqa: E731
        more = lambda: [b for b in self._all(app.body) if isinstance(b, Button) and b.text.startswith("Show more")]  # noqa: E731
        self.until(more)
        first = rows()
        self.assertEqual((len(first), more()[0].text), (40, "Show more (60)"))
        more()[0]._fire()
        self.until(more)
        self.assertEqual((rows()[:40], len(rows()), more()[0].text), (first, 80, "Show more (20)"))
        more()[0]._fire()
        self.until(lambda: len(rows()) == 100)
        self.assertEqual((more(), len(app.current_page.slots)), ([], 100))

    def test_app_starts_in_the_background(self):
        from tapdeck import terminal
        app, tk_thread, seen = self.app, threading.get_ident(), []
        ws = catalog.App("ws", "Wireshark", "", "wireshark", False)
        app.toast = lambda text: seen.append(text)
        with mock.patch.object(app, "preview", False), \
                mock.patch.object(terminal, "syntax_error", lambda c: seen.append(threading.get_ident() == tk_thread)), \
                mock.patch.object(terminal, "run_detached", seen.append), \
                mock.patch.object(terminal, "notify_launch", lambda: seen.append("aside")):
            app.launch(ws)
            self.until(lambda: len(seen) == 4)
            self.assertEqual(seen, [False, ["bash", "-c", "wireshark"], "aside", "Starting Wireshark…"])
            del seen[:]
            with mock.patch.object(terminal, "syntax_error", lambda c: "quote"):
                app.launch(ws)
                self.until(lambda: seen)
            self.assertEqual(seen, ["The menu entry's command has a quoting mistake"])

    def test_photo_is_opened_in_the_background(self):
        from tapdeck import pages_viewer
        from tapdeck.preview import _write_png
        app, go_on, real, asked = self.app, threading.Event(), pages_viewer.decode_image, []
        path = os.path.join(app.files_backend.root, "big.png")
        _write_png(path, 1200, 900)
        self.addCleanup(go_on.set)

        def slow(*a):
            asked.append(a[1:])
            go_on.wait(20)
            return real(*a)
        with mock.patch.object(pages_viewer, "decode_image", slow):
            app.go("viewer", path=path, direction=0)
            page = app.current_page
            self.until(lambda: page.wheel is not None)
            page._toggle_zoom()                          # tapped too early: nothing happens
            app.go("viewer", path=path, direction=0)     # the next one, the first is still being opened
            left, page = page, app.current_page
            go_on.set()
            self.until(lambda: page.img is not None)
            self.assertIsNone(left.img)
            self.assertEqual(len(asked), 2)
            self.assertIsNone(page.wheel)
            self.assertTrue(page.img_cv.find_all())
            fit = page.img
            page._toggle_zoom()
            self.until(lambda: page.zoomed)
            self.assertEqual((page.img.width(), page.img.height()), (1200, 900))
            page._toggle_zoom()
            self.assertIs(page.img, fit)
            page._toggle_zoom()
            self.assertTrue(page.zoomed, "the large one is kept")
            self.assertEqual(asked[2:], [(4096, 4096)])

    def test_short_tap_is_seen(self):
        from tapdeck.ui import Button
        app, seen = self.app, []
        b = Button(app.nav, app.pal, "x", command=lambda: seen.append(b.itemcget(1, "fill")), width=60, height=40)
        b.place(x=0, y=0)
        self.root.update()
        b.event_generate("<ButtonPress-1>", x=5, y=5)
        b.event_generate("<ButtonRelease-1>", x=5, y=5)
        lit = b.itemcget("all", "fill"), app.pal["acc"]
        self.until(lambda: seen)
        self.assertEqual(*lit)


if __name__ == "__main__":
    unittest.main()
