"""Files page and viewer on screen, in preview mode (a sample folder tree in a temp folder)."""
import os
import shutil
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_ui_taps as base  # noqa: E402
from tapdeck import pages_files, pages_viewer  # noqa: E402


def key(app, ks, ch="", t=0):
    return type("E", (), {"widget": app.root, "keysym": ks, "char": ch, "state": 0, "time": t})()


class ShortTests(unittest.TestCase):
    def test_home_in_paths(self):
        home = os.path.join(os.sep + "home", "kali")
        self.assertEqual(pages_files._short(home, home), "~")
        self.assertEqual(pages_files._short(os.path.join(home, "x"), home), os.path.join("~", "x"))
        self.assertEqual(pages_files._short(home + "2", home), home + "2")


@unittest.skipUnless(base.HAVE_TK, "needs Tk with a display")
class FilesPageTests(unittest.TestCase):
    setUp0, pump, find, tap, _all = (getattr(base.TapTests, n) for n in ("setUp", "pump", "find", "tap", "_all"))

    def setUp(self):
        self.setUp0()
        self.fs = self.app.files_backend
        self.toasts = []
        self.app.toast = self.toasts.append

    def tearDown(self):
        self.assertEqual(self.errors, [])
        base.TapTests.tearDown(self)
        shutil.rmtree(self.fs.root, ignore_errors=True)

    def p(self, *parts):
        return os.path.join(self.fs.root, *parts)

    def show(self, *parts):
        self.app.go("files", path=self.p(*parts), direction=0)
        self.pump(0.2)
        return self.app.current_page

    def until(self, cond):
        for _ in range(60):
            if cond():
                return
            self.pump(0.1)
        self.fail("did not happen")

    def texts(self, top):
        return [w.cget("text") for w in self._all(top) if w.winfo_class() == "Label"]

    def test_paste_runs_once_and_leaves_dialog_and_filter_alone(self):
        app, go_on, calls = self.app, threading.Event(), []
        real = self.fs.paste
        self.addCleanup(go_on.set)

        def paste(*a):
            calls.append(a)
            go_on.wait(20)
            return real(*a)
        self.fs.paste = paste
        app.file_clip = ("copy", self.p("README.md"))
        page = self.show("scripts")
        page._paste()
        page._paste()                                   # tapped twice
        self.pump(0.2)
        self.assertEqual(len(calls), 1)
        self.assertIn("Still copying", self.toasts[-1])
        page.handle_key(key(app, "R", "r"))
        page._new_folder()                              # a dialog is open when the copy ends
        dialog = app.overlay
        self.assertIsNotNone(dialog)
        go_on.set()
        self.until(lambda: self.toasts[-1].startswith("Copied here"))
        self.assertIs(app.overlay, dialog)
        self.assertTrue(dialog.winfo_exists())
        self.assertIs(app.current_page, page)
        self.assertEqual(page.filter, "r")
        self.assertIn("README.md", [e["name"] for e in page._entries], "the list shows the new file")
        app.close_overlay()
        page._paste()                                   # done: the next one may start
        self.until(lambda: len(calls) == 2 and not app.paste_busy)

    def test_failed_and_partly_done_move(self):
        app = self.app
        clip = ("move", self.p("README.md"))
        for res, bar in (((False, "No space left on device"), clip), (("partly", "Copied, but …"), None)):
            app.file_clip = clip
            self.fs.paste = lambda *a, res=res: res
            self.show("scripts")._paste()
            self.until(lambda: self.toasts[-1] == res[1])
            self.assertEqual(app.file_clip, bar)
        self.fs.paste = mock.Mock(side_effect=ValueError("odd"))
        app.file_clip = clip
        self.show("scripts")._paste()
        self.until(lambda: self.toasts[-1] == "odd")
        self.assertFalse(app.paste_busy)

    def test_trash_in_the_background(self):
        from tapdeck.ui import Button
        app, tk_thread, seen = self.app, threading.get_ident(), []
        page = self.show()
        entry = next(e for e in page._entries if e["name"] == "README.md")
        real = self.fs.trash
        self.fs.trash = lambda path: (seen.append(threading.get_ident()), real(path))[1]
        page._trash(entry)
        self.until(lambda: "moved to the trash" in self.toasts[-1])
        self.assertNotEqual(seen, [tk_thread])
        self.assertFalse(os.path.exists(entry["path"]))
        self.assertTrue(os.path.exists(self.p(".Trash", "README.md")))
        # a drive without a trash: asks first, deletes only after Yes
        page = self.show("scripts")
        entry = page._entries[0]
        self.fs.trash = lambda path: (None, "This drive has no trash")
        page._trash(entry)
        self.until(lambda: app.overlay is not None)
        self.assertTrue(any("can't be restored" in t for t in self.texts(app.overlay)))
        self.assertTrue(os.path.exists(entry["path"]))
        self.find(Button, lambda b: b.text == "Delete for good").command()
        self.until(lambda: self.toasts[-1].endswith("deleted"))
        self.assertFalse(os.path.exists(entry["path"]))
        # somewhere else by now: no question pops up, nothing is deleted
        page = self.show("Documents")
        entry = page._entries[0]
        page._trash(entry)
        self.show("Pictures")
        self.until(lambda: "no trash" in self.toasts[-1])
        self.assertIsNone(app.overlay)
        self.assertTrue(os.path.exists(entry["path"]))

    def test_every_drive_has_a_button(self):
        from tapdeck.ui import Button
        extra = [(f"DRIVE{i}", self.p("USB-STICK")) for i in range(3)]
        real = self.fs.places
        self.fs.places = lambda: real() + extra
        self.show()
        labels = [b.text for b in self._all(self.app.body) if isinstance(b, Button)]
        for name, _ in real() + extra:
            self.assertIn(name, labels)

    def test_held_backspace_stops_at_the_empty_filter(self):
        app = self.app
        self.show()
        page = self.show("scripts")
        for ch in "ab":
            app.page_key(key(app, ch, ch))
        self.assertTrue(app.page_key(key(app, "BackSpace", t=10_000)))
        for t in range(10_660, 11_600, 30):             # held: the first repeat comes late, then many
            self.assertTrue(app.page_key(key(app, "BackSpace", t=t)))
        self.assertEqual(page.filter, "")
        self.assertFalse(app.page_key(key(app, "BackSpace", t=13_000)), "pressed again: the normal Back")
        # the search in the viewer
        app.go("viewer", path=self.p("Downloads", "notes.txt"), direction=0)
        self.pump(0.2)
        app.page_key(key(app, "b", "b"))
        for t in range(20_000, 21_000, 30):
            self.assertTrue(app.page_key(key(app, "BackSpace", t=t)))
        self.assertFalse(app.page_key(key(app, "BackSpace", t=23_000)))

    def test_text_follows_a_slow_finger(self):
        with open(self.p("long.txt"), "w") as fh:
            fh.write("a line with an e\n" * 3000)
        self.app.go("viewer", path=self.p("long.txt"), direction=0)
        self.pump(0.3)
        page = self.app.current_page
        t = page.text
        self.root.update()
        before = t.count("1.0", "@0,0", "ypixels")
        t.event_generate("<ButtonPress-1>", x=50, y=200)
        for y in range(199, 139, -1):                   # 60 px, one at a time
            t.event_generate("<B1-Motion>", x=50, y=y, state=0x100)
        t.event_generate("<ButtonRelease-1>", x=50, y=140)
        self.root.update()
        num = lambda v: (v[0] if isinstance(v, tuple) else v) or 0
        moved = num(t.count("1.0", "@0,0", "ypixels")) - num(before)
        line = num(t.count("1.0", "2.0", "ypixels"))
        self.assertLessEqual(abs(moved - 60), line, "(@0,0 is the start of the top line)")
        page.handle_key(key(self.app, "e", "e"))
        self.assertIn("2000+ found", page.find_lbl.cget("text"))

    def test_media_messages(self):
        app = self.app
        app.go("viewer", path=self.p("README.md"), direction=0)
        self.pump(0.2)
        page = app.current_page
        for rc, text in ((0, "Finished."), (2, "mpv couldn't play this file (error 2).")):
            page.proc = mock.Mock(poll=lambda rc=rc: rc)
            page._watch()
            self.assertIn(text, self.texts(page.box))
        # mpv is installed while you are in another place: that page stays as it is
        other = self.show()
        page._mpv_installed(0, "")
        self.assertIs(app.current_page, other)

    def test_install_mpv_once_and_say_so(self):
        app = self.app
        app.go("viewer", path=self.p("README.md"), direction=0)
        self.pump(0.2)
        page, runs, asked = app.current_page, [], []
        app.as_root = lambda reason, script, done, then=None: (asked.append(reason), then())
        app.root_runner = mock.Mock(run=lambda script, on_done: runs.append((script, on_done)))
        page._install_mpv()
        self.assertIn("Installing mpv", self.toasts[-1])
        page._install_mpv()
        self.assertIn("Still installing", self.toasts[-1])
        self.assertEqual((len(runs), len(asked)), (1, 1))
        self.assertIn("Lock::Timeout", runs[0][0])
        runs[0][1](100, "Reading...\nE: Unable to fetch some archives\nmore text")
        self.assertEqual(self.toasts[-1], "Unable to fetch some archives")
        page._install_mpv()                             # failed: can be tried again
        self.assertEqual(len(runs), 2)

    def test_picture_is_not_cut_off(self):
        from tapdeck.preview import _write_png
        for n in ("a.png", "b.png"):
            _write_png(self.p(n), 640, 480)
        self.app.go("viewer", path=self.p("a.png"), direction=0)
        page = self.app.current_page
        self.until(lambda: page.img is not None)
        self.root.update()
        self.assertLessEqual(page.fit_size[1], page.img_cv.winfo_height())
        self.assertLessEqual(page.img.height(), page.img_cv.winfo_height())

    def test_leftovers_go_when_the_folder_is_opened(self):
        seen = []
        self.fs.clean_leftovers = lambda folder: seen.append(folder) or 1
        self.app.s.set("files_hidden", True)
        self.show("scripts")
        self.until(lambda: len(seen) >= 2)              # looked, then showed the folder again without it
        self.assertEqual(set(seen), {self.p("scripts")})
        self.fs.clean_leftovers = lambda folder: 0
        self.pump(0.3)

    def test_photo_taken_upright(self):
        try:
            from PIL import Image, ImageTk  # noqa: F401
        except ImportError:
            self.skipTest("needs Pillow")
        exif = Image.Exif()
        exif[0x0112] = 6                                # stored lying, to be turned by 90 degrees
        im = Image.new("RGB", (1600, 1200), "#ff0000")
        im.paste("#0000ff", (0, 0, 800, 1200))          # left half blue: on top once it is turned
        im.save(self.p("up.jpg"), exif=exif)
        im.save(self.p("plain.jpg"))
        img, why = pages_viewer.load_image(self.p("up.jpg"), 600, 300)
        self.assertEqual(why, "")
        self.assertEqual((img.width(), img.height()), (225, 300))
        photo = ImageTk.getimage(img).convert("RGB")
        self.assertGreater(photo.getpixel((112, 40))[2], 200)
        self.assertGreater(photo.getpixel((112, 260))[0], 200)
        img, why = pages_viewer.load_image(self.p("plain.jpg"), 600, 300)
        self.assertEqual((img.width(), img.height()), (400, 300))

    def test_name_with_an_odd_byte(self):
        a, got = self.app, []
        a.ask_text("Rename", "", initial="caf\udce9.txt", ok_label="Save me", on_submit=lambda t, d: (got.append(t), d.close()))
        dlg = a.overlay
        self.pump(0.6)                           # (a tap right away is not for it)
        entry = next(w for w in self._all(dlg) if w.winfo_class() == "Entry")
        entry.insert(0, "my ")
        self.tap(next(w for w in self._all(dlg) if getattr(w, "text", "") == "Save me"))
        self.pump(0.2)
        self.assertEqual(got, ["my caf\udce9.txt"])

    def test_no_eject_while_something_is_copied(self):
        a = self.app
        a.go("files", direction=0)
        self.pump(0.3)
        with mock.patch.object(a, "paste_busy", True, create=True), mock.patch.object(a.files_backend, "eject", side_effect=AssertionError):
            a.current_page._eject("/media/x")
        self.pump(0.2)
        self.assertFalse(getattr(a, "eject_busy", False))

    def test_a_drive_that_does_not_answer(self):
        a, go_on = self.app, threading.Event()
        self.addCleanup(go_on.set)
        real = a.files_backend.list_dir
        with mock.patch.object(a.files_backend, "list_dir", lambda *w: (go_on.wait(10), real(*w))[1]):
            t = time.monotonic()
            a.go("files", direction=0)
            self.assertLess(time.monotonic() - t, 3, "nothing hangs")
            page = a.current_page
            self.pump(0.3)
            self.assertIn("Reading the folder", " ".join(str(w.cget("text")) for w in self._all(page.area.inner) if w.winfo_class() == "Label"))
            go_on.set()
            self.pump(0.8)
        self.assertGreater(page._rows_shown, 3)

    def test_one_very_long_line(self):
        a = self.app
        path = os.path.join(a.files_backend.home(), "long.json")
        text = "first\n" + "".join(f'"key{i}": {i}, ' for i in range(9000)) + "\nlast"
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        a.go("viewer", path=path, direction=0)
        self.pump(0.4)
        page = a.current_page
        t = time.monotonic()
        for _ in range(20):
            page.text.yview_scroll(30, "pixels")
            a.root.update_idletasks()
        self.assertLess(time.monotonic() - t, 3)
        page.text.tag_add("sel", "1.0", "end - 1c")
        page._copy()
        self.assertEqual(a.root.clipboard_get().replace("\r", ""), text, "copied without the breaks")


if __name__ == "__main__":
    unittest.main()
