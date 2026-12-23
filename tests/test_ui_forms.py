"""Command forms on screen, in preview mode (sample help texts; nothing is run)."""
import os
import shlex
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_ui_taps as base  # noqa: E402
from tapdeck import cliform  # noqa: E402


@unittest.skipUnless(base.HAVE_TK, "needs Tk with a display")
class FormBase(unittest.TestCase):
    pump, find, tap, _all = (getattr(base.TapTests, n) for n in ("pump", "find", "tap", "_all"))
    MODE = "all"                                    # these tests are about the full form; the guided one: test_ui_guide.py

    def setUp(self):
        base.TapTests.setUp(self)
        self.app.form_mode = lambda tool: self.MODE

    def tearDown(self):
        self.assertEqual(self.errors, [])
        base.TapTests.tearDown(self)

    def open(self, *a, **k):
        # inside the main loop, as a tap does it: on a slow computer the worker's answer is lost otherwise
        opened = []
        self.app.root.after(0, lambda: (self.app.open_form(*a, **k), opened.append(1)))
        while not opened and not self.errors:
            self.pump(0.05)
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


class FormTests(FormBase):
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
        self.pump(0.8)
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
        app.go("formlist", view="favs", direction=0)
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
        self.assertEqual(self.field("More arguments").value, "edit 'my net'")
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


class FormFixTests(FormBase):
    """(a class of its own: run_all.py runs the classes side by side)"""

    def made_from(self, text):
        """Every program has this help text."""
        self.app.cli.load = lambda name, sub=(), fresh=False: cliform.make(name, sub, {"text": text, "short": "", "why": ""})

    @staticmethod
    def key_event(keysym, t=0, char=""):
        return type("E", (), {"keysym": keysym, "char": char, "state": 0, "time": t})()

    def test_values_stay_visible_after_search_and_another_way(self):
        from tapdeck.ui import Row, Segmented
        pg = self.open("ping")
        pg.set("-4", True)
        pg.set_filter("x")
        pg.set_filter("")
        self.assertTrue(pg.fields["-4"][0].value)
        self.assertTrue(self.field("destination").needed)
        # what belongs to the chosen way is shown as on, and the command line follows
        self.made_from("usage: key [-v] [--mode {a,b}] file\n       key -l [-f keyfile]\n       key -Y sign -n name\n"
                       "       key -Y verify -s sig\n\n  -l  list them\n  -n name  whose\n  --mode {a,b}  how\n")
        pg = self.open("key")
        seg = self.find(Segmented, lambda s: True)
        pg.set("--mode", "b")
        self.assertEqual(seg.value, "b", "the buttons follow the field")
        pg.set("--mode", None)
        self.assertEqual(seg.value, "")
        pg.pick_usage()
        self.pump(0.5)                                      # (a list that just opened takes no tap for 0.4 s)
        self.tap(self.find(Row, lambda r: r.title.startswith("key -l")))
        self.assertTrue(pg.fields["-l"][0].value)
        self.assertIn("-l", pg.line.cget("text"))
        pg.set(cliform.USAGE, 2)
        pg.fill()
        self.assertEqual(pg.fields["-Y"][0].value, "sign")
        self.assertTrue(pg.fields["-n"][0].needed, "its title is the description: found by its id")
        pg.values()[cliform.USAGE] = 99                     # remembered from an older version of the program
        pg.fill()
        pg.tap(pg.fields["-Y"][1], "-Y")
        self.app.close_overlay()

    def test_typed_path_and_folder_picker(self):
        from tapdeck.ui import Button, Row
        app = self.app
        self.open("tar")
        self.tap(self.field("File"))
        self.pump(0.4)
        self.find(Button, lambda b: b.text == "Type it…").command()
        self.type_in("~/a.tgz")
        pg = app.current_page
        self.assertEqual(pg.fields["-f"][0].value, "a.tgz", "the page on screen shows it")
        self.assertIn(os.path.expanduser("~/a.tgz"), shlex.split(pg.command()))
        pg.browse_cwd()
        self.pump(0.4)
        page = app.current_page
        page.tap({"path": "/x/notes.txt", "dir": False})
        page.menu({"path": "/x/notes.txt", "dir": False})
        self.assertIs(app.current_page, page, "a file is no folder")
        page.menu({"path": app.files_backend.root, "dir": True})
        self.pump(0.3)
        self.assertEqual(app.current_page.st["cwd"], app.files_backend.root)

    def test_a_space_is_a_value(self):
        self.made_from("Usage: cut [OPTION]... [FILE]...\n\n  -d, --delimiter=DELIM  use DELIM\n  -n, --lines=NUM  how many\n")
        pg = self.open("cut")
        pg.ask_value("-d", pg.fields["-d"][1], "Delimiter")
        self.type_in(" ")
        self.assertEqual((pg.command(), pg.fields["-d"][0].value), ("cut -d ' '", "' '"))
        pg.ask_value("-n", pg.fields["-n"][1], "Lines", keyboard=True)
        self.type_in(" ")
        self.assertEqual(pg.command(), "cut -d ' '", "but not for a number")

    def test_subcommand_without_help_runs_the_subcommand(self):
        app, ran = self.app, []
        app.cli.load = lambda name, sub=(), fresh=False: cliform.make(name, sub, {"text": "", "short": "", "why": "nothing"})
        app.term_new = lambda title, cmd, **k: ran.append(cmd)
        pg = self.open("tool", ["update"])
        self.assertEqual(pg.command(), "tool update")
        pg.run()
        self.assertEqual(ran, ["tool update"])

    def test_emptied_form_is_a_new_one(self):
        app, given = self.app, {}
        app.s.set("forms", [{"name": "tar", "tool": "tar", "sub": [], "values": {}}])
        pg = self.open("tar")
        pg.st["saved_as"] = "tar"
        pg.clear()
        app.ask_text = lambda title, prompt, done, **k: given.update(k)
        pg.save()
        self.assertEqual(given["initial"], "tar 2")
        self.assertIn("already", given["validate"]("tar"))

    def test_words_keep_their_quotes(self):
        self.made_from("Usage: nice [OPTION] [COMMAND [ARG]...]\n\n  -n, --adjustment=N   add N\n")
        pg = self.open("nice")
        pg.ask_value("COMMAND", pg.fields["COMMAND"][1], "COMMAND")
        self.type_in('cp "my file" "it\'s"')
        self.assertEqual(shlex.split(pg.command()), ["nice", "cp", "my file", "it's"])

    def test_saved_form_of_a_program_with_subcommands_and_its_name(self):
        app = self.app
        pg = self.open("git", plain=True)
        pg.set(cliform.USAGE, 0)
        pg.set(cliform.EXTRA, "status")
        said = []
        app.toast = lambda text, *a, **k: said.append(text)
        pg.save()
        self.type_in("my git")
        self.assertEqual(said, ["Saved in Favourites: my git"], "no password was left out")
        pg = self.open("git", saved="my git")
        self.assertEqual(pg.command(), "git status")
        # the suggested name never replaces another form
        app.s.set("forms", [{"name": "tar", "tool": "tar", "sub": [], "values": {"-x": True}}])
        pg = self.open("tar")
        given = {}
        app.ask_text = lambda title, prompt, done, **k: given.update(k, done=done)
        pg.save()
        self.assertEqual(given["initial"], "tar 2")
        self.assertIn("already", given["validate"]("tar"))
        given["done"]("tar 2", type("D", (), {"close": lambda self: None})())
        pg.save()
        self.assertEqual((given["initial"], given["validate"]("tar 2")), ("tar 2", None), "its own name may be used again")
        self.assertEqual([f["name"] for f in app.s["forms"]], ["tar", "tar 2"])

    def test_backspace_held_in_the_search_stays_on_the_form(self):
        pg = self.open("ping")
        pg.set_filter("ab")
        self.assertTrue(pg.handle_key(self.key_event("BackSpace", 1000)))
        self.assertTrue(pg.handle_key(self.key_event("BackSpace", 1600)))
        self.assertEqual(pg.filter, "")
        self.assertTrue(pg.handle_key(self.key_event("BackSpace", 1640)), "the same press")
        self.assertFalse(pg.handle_key(self.key_event("BackSpace", 5000)), "a new press goes Back")
        pg.set_filter("ab")
        pg.clear()
        self.assertEqual(pg.filter, "")

    def test_hold_a_field(self):
        app, shown = self.app, []
        self.made_from("Usage: x [-b NAME]\n\n  -b, --[no-]branch <branch>  " + "a very long description " * 28 + "\n  -v, --[no-]verbose  more\n")
        pg = self.open("x")
        app.s.set("text_size", "L")
        app._fonts()
        pg.set("-b", "main")
        pg.explain(pg.fields["-b"][1], "Branch")
        self.pump(0.4)
        self.assertGreaterEqual(app.overlay.winfo_children()[0].winfo_y(), 0, "the top of the sheet is on the screen")
        app.close_overlay()
        app.sheet = lambda title, sub, acts, **k: shown.append([a[0] for a in acts])
        v = next(o for o in pg.spec["opts"] if "--verbose" in o["names"])
        pg.explain(pg.fields["-b"][1], "Branch")
        pg.explain(v, "Verbose")
        self.assertEqual(shown, [["Clear"], ["Use --no-verbose"]], "an option with a value has no 'no'")

    def test_command_forms_page_with_the_keyboard(self):
        from tapdeck.ui import Row
        app = self.app
        app.s.set("forms", [{"name": "my scan", "tool": "tar", "sub": [], "values": {"-x": True}}])
        app.go("forms", direction=0)
        self.pump(0.5)
        page = app.current_page
        for _ in range(100):                        # laid out, also on a busy computer
            if page.rows()[0].winfo_ismapped():
                break
            self.pump(0.1)
        page.mark(1)
        self.assertEqual(page.marked().label, "Favourites")
        page.mark(-1)
        self.assertIsNone(page.marked())
        for k in "scxan":
            page.key(k)
        page.entry.icursor(3)
        page.key("\b")
        self.assertEqual(page.var.get(), "scan", "at the cursor")
        self.pump(0.4)
        page.enter()
        pg = self.ready()
        self.assertEqual((pg.saved, pg.command()), ("my scan", "tar -x"))
        app.go("forms", direction=0)
        self.pump(0.5)
        page = app.current_page
        page.entry.insert(0, "r")
        self.pump(0.5)
        want = [w for w in page.area.inner.winfo_children() if isinstance(w, Row)][1].title
        page.mark(1)
        page.mark(1)
        page.enter()
        self.pump(0.3)
        pg = self.ready()
        self.assertEqual(pg.saved or pg.tool, want)


if __name__ == "__main__":
    unittest.main()
