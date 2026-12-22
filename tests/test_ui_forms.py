"""Command forms on screen, in preview mode (sample help texts; nothing is run)."""
import os
import shlex
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_ui_taps as base  # noqa: E402
from tapdeck import cliform  # noqa: E402


@unittest.skipUnless(base.HAVE_TK, "needs Tk with a display")
class FormTests(unittest.TestCase):
    setUp, pump, find, tap, _all = (getattr(base.TapTests, n) for n in ("setUp", "pump", "find", "tap", "_all"))

    def tearDown(self):
        self.assertEqual(self.errors, [])
        base.TapTests.tearDown(self)

    def open(self, *a, **k):
        self.app.open_form(*a, **k)
        return self.ready()

    def ready(self):
        """Wait until the form is there (the help is read in the background)."""
        for _ in range(100):
            self.pump(0.1)
            pg = self.app.current_page
            if getattr(pg, "st", None) and pg.st["values"] is not None:
                self.pump(0.3)
                return pg
        self.fail("the form did not open")

    def field(self, title):
        from tapdeck.pages_form import Field
        return self.find(Field, lambda f: f.title == title)

    def type_in(self, text):
        """Fill the text dialog that is open and press its OK."""
        import tkinter as tk
        entry = next(w for w in self._all(self.app.overlay) if isinstance(w, tk.Entry))
        entry.delete(0, "end")
        entry.insert(0, text)
        entry.event_generate("<Return>") if entry.focus_get() is entry else None
        if self.app.overlay is not None:           # no keyboard focus on this desktop: the OK key
            from tapdeck.ui import Button
            next(w for w in self._all(self.app.overlay) if isinstance(w, Button) and w.text in ("OK", "Save", "Use it")).command()
        self.pump(0.2)

    def test_fill_in_and_run_tar(self):
        from tapdeck.ui import Button, Row
        app = self.app
        ran = []
        app.term_new = lambda title, cmd, **k: ran.append((title, cmd))
        pg = self.open("tar")
        self.tap(self.field("Create"))
        self.assertEqual(pg.values(), {"-c": True})
        # the archive: the Files page as a picker, with a name that doesn't exist yet
        self.tap(self.field("File"))
        self.pump(0.4)
        self.assertEqual(app.stack[-1][0], "files")
        self.tap(self.find(Row, lambda r: r.title == "Documents"))
        self.pump(0.3)
        self.find(Button, lambda b: b.text == "New name…").command()
        self.type_in("my backup.tgz")
        self.pump(0.4)
        self.assertEqual([s[0] for s in app.stack], ["home", "form"], "the folders looked at are not in the way of Back")
        pg = app.current_page
        docs = os.path.join(app.files_backend.root, "Documents")
        self.assertEqual(pg.values()["-f"], os.path.join(docs, "my backup.tgz"))
        # two things to pack, the second one typed with a space and a dash in front
        pg.set("FILE", [docs])
        pg.ask_value("FILE", pg.fields["FILE"][1], "FILE")
        self.type_in(shlex.join([docs, "-odd name"]))
        want = ["tar", "-cf", os.path.join(docs, "my backup.tgz"), "--", docs, "-odd name"]
        self.assertEqual(shlex.split(pg.command()), want)
        self.assertIn("tar -cf", pg.line.cget("text"))
        self.find(Button, lambda b: b.text == "Run").command()
        self.assertEqual((ran[0][0], shlex.split(ran[0][1])), ("tar", want))
        # next time the values are there again; as root only when asked for
        pg = self.open("tar")
        self.assertEqual(shlex.split(pg.command()), want)
        pg.set_root(True)
        self.assertTrue(pg.command().startswith("sudo tar "))

    def test_needed_value_choice_and_search(self):
        from tapdeck.ui import Row
        app = self.app
        ran = []
        app.term_new = lambda title, cmd, **k: ran.append(cmd)
        pg = self.open("ping")
        self.assertTrue(self.field("destination").needed)
        pg.run()
        self.assertEqual(ran, [], "asks first")
        self.assertIsNotNone(app.overlay)
        app.close_overlay()
        self.tap(self.field("destination"))
        self.type_in("example.com")
        ev = lambda ch: type("E", (), {"widget": app.root, "keysym": ch, "char": ch, "state": 0})()
        for ch in "interface":
            self.assertEqual(app._key(ev(ch)), "break", "typing looks for an option, not for an app")
        self.pump(0.2)
        self.assertNotEqual(pg.fields["-I"][0].title, "-I", "a letter alone says nothing: its meaning is the title")
        self.tap(pg.fields["-I"][0])
        self.tap(self.find(Row, lambda r: r.title == "wlan0"))
        self.assertEqual(app.stack[-1][0], "form")
        self.assertTrue(app.page_key(type("E", (), {"widget": app.root, "keysym": "Escape", "char": "", "state": 0})()))
        self.assertEqual(pg.filter, "")
        pg.run()
        self.assertEqual(ran, ["ping -I wlan0 example.com"])

    def test_subcommands_saved_forms_and_password(self):
        from tapdeck.ui import Row
        app = self.app
        self.open("git")
        self.tap(self.find(Row, lambda r: r.title == "clone"))
        pg = self.ready()
        self.assertEqual(pg.name(), "git clone")
        pg.set("repo", "https://example.com/x.git")
        pg.save()
        self.type_in("My notes")
        app.go("forms", direction=0)
        self.pump(0.3)
        self.tap(self.find(Row, lambda r: r.title == "My notes"))
        self.ready()
        self.assertEqual(app.current_page.command(), "git clone https://example.com/x.git")
        pg = self.open("curl")
        pg.set("-u", "me:hunter2")
        pg.set("url", "https://example.com")
        self.assertNotIn("hunter2", pg.line.cget("text"))
        self.assertIn("hunter2", pg.command(hide=False))
        app.term_new = lambda *a, **k: None
        pg.run()
        with open(app.s.path, encoding="utf-8") as fh:
            kept = fh.read()
        self.assertIn("https://example.com", kept)
        self.assertNotIn("hunter2", kept, "passwords are not written to the settings file")

    def test_no_help_ends_in_the_simple_form(self):
        import tkinter as tk
        app = self.app
        pg = self.open("nmtui")
        self.assertTrue(any("No form for nmtui" in w.cget("text") for w in self._all(app.body) if isinstance(w, tk.Label)))
        self.tap(self.field("More arguments"))
        self.type_in("edit 'my net'")
        self.assertEqual(pg.command(), "nmtui edit 'my net'")
        pg.save()
        self.type_in("net")
        app.cli.load = lambda *a: 1 / 0                 # even a crash in the worker leaves a usable page
        self.assertIn("could not be read", self.open("tar").st["info"]["why"])

    def test_every_sample_opens_with_everything_shown(self):
        for f in sorted(os.listdir(self.app.cli.folder)):
            if f.count(".") > 1:
                continue
            parts = f[:-4].split("-")
            with self.subTest(form=f):
                pg = self.open(parts[0], parts[1:], plain=True)
                if not pg.drawer.is_open:
                    pg.drawer.toggle(animate=False)
                self.pump(0.2)
                for i in range(len(pg.spec["usages"])):
                    pg.values()[cliform.USAGE] = i
                    pg.fill()
                self.assertEqual(self.errors, [])

    def test_ways_in(self):
        from tapdeck.ui import Button, Row
        app = self.app
        app.go("app", app_id="htop", direction=0)
        self.pump(0.3)
        self.tap(self.find(Row, lambda r: r.title == "Open as form"))
        self.ready()
        self.assertEqual((app.stack[-1][0], app.current_page.tool), ("form", "htop"))
        app.app_menu(next(a for a in app.apps if a.id == "htop"))
        self.find(Button, lambda b: b.text == "Open as form")
        app.close_overlay()
        app.go("forms", direction=0)
        page = app.current_page
        page.entry.insert(0, "rsy")
        self.pump(0.5)
        self.find(Row, lambda r: r.title == "rsync")
        page.open_first()
        self.ready()
        self.assertEqual(app.current_page.tool, "rsync")
        self.assertIn("Command forms", [a[1] for a in app.search_actions("command")])


if __name__ == "__main__":
    unittest.main()
