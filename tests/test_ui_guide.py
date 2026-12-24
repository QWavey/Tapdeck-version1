"""Guided forms, the run screen, results, own scripts and questions from scripts, in preview mode."""
import os
import shlex
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.test_ui_forms import FormBase  # noqa: E402
from tapdeck import preview  # noqa: E402


def key(app, keysym, char=""):
    """A key press as the window gets it (called directly: made-up events follow the focus of the desktop)."""
    e = type("E", (), {"widget": app.root, "keysym": keysym, "char": char, "state": 0, "time": 0})()
    if app.terminal_key(e) or app.page_key(e):
        return True
    if keysym in ("Escape", "BackSpace"):
        app.back()
    elif keysym == "Return":
        app.keynav.press()
    return False


class GuideBase(FormBase):
    MODE = "guided"

    def setUp(self):
        super().setUp()
        self.app._hotplug_show = lambda *a: None

    def until(self, what, secs=15):
        end = time.time() + secs
        while time.time() < end:
            if what():
                return
            self.pump(0.1)
        self.fail("it did not happen")

    def press(self, text):
        from tapdeck.ui import Button
        self.find(Button, lambda b: b.text == text and b.winfo_ismapped()).command()
        self.pump(0.15)

    def chips(self):
        from tapdeck.pages_guide import Chip
        return {c.title: c for c in self._all(self.app.body) if isinstance(c, Chip)}

    def start(self, code=0, lines=("hello",)):
        """Run what is on the card; it goes on until self.end()."""
        self.app.current_page.run()
        self.pump(0.4)
        return self.app.runs[-1]

    def end(self, run, code=0, text=""):
        s = run.sess
        with s.lock:
            s.stream.feed(text.encode())
        s.alive, s.exit_code, s.dirty = False, code, True
        s.on_exit(s)
        self.until(lambda: run.state != "running")
        self.pump(0.2)


class GuideTests(GuideBase):
    def test_one_question_after_another_then_run(self):
        app = self.app
        started = []
        app.form_start = started.append
        pg = self.open("ping")
        self.assertEqual((pg.view, pg.current()["name"]), ("ask", "destination"))
        self.assertIs(app.keynav.focus, pg.change_btn, "it is needed and empty: filling it in is the lit button")
        pg.next()
        self.pump(0.2)
        self.assertIsNotNone(app.overlay, "Next opens the keyboard as long as it is empty")
        self.type_in("example.com")
        self.assertEqual((pg.view, pg.value_box.text), ("ask", "example.com"))
        self.assertIs(app.keynav.focus, pg.next_btn)
        key(app, "Return")
        self.pump(0.3)
        self.assertEqual(pg.view, "card")
        self.assertEqual(self.chips()["Destination"].value, "example.com")
        self.assertIn("ping example.com", pg.line.cget("text"))
        self.assertIs(app.keynav.focus, pg.next_btn, "Run is preselected")
        # Back goes to the question, not away
        self.assertTrue(key(app, "BackSpace"))
        self.assertEqual(pg.view, "ask")
        pg.move("card")
        key(app, "Return")
        self.pump(0.3)
        self.assertEqual(started[0]["values"], {"destination": "example.com"})
        # the next time: straight to the card, one press runs it
        pg = self.open("ping")
        self.assertEqual((pg.view, pg.values()), ("card", {"destination": "example.com"}))
        self.assertFalse(pg.on_back(), "nothing was asked: Back leaves")

    def test_a_way_on_when_the_help_was_read_wrongly(self):
        app, started = self.app, []
        app.form_start = started.append
        pg = self.open("ping")

        def choose(text):
            self.pump(0.6)
            self.tap(next(b for b in self._all(app.overlay) if getattr(b, "text", None) == text))
            self.pump(0.4)
        pg.next()
        self.pump(0.3)
        app.close_overlay(animate=False)         # the keyboard, left empty
        pg.next()
        choose("Go on without it")
        self.assertEqual(pg.view, "card")
        pg.next()                                # Run
        choose("Run anyway")
        self.assertEqual([r["values"] for r in started], [{}])

    def test_enter_in_the_keyboard_dialog_only_answers(self):
        import tkinter as tk
        from tests import press
        app = self.app
        pg = self.open("ping")
        pg.change()
        self.pump(0.3)
        entry = next(w for w in self._all(app.overlay) if isinstance(w, tk.Entry))
        entry.insert(0, "example.com")
        press(entry, "Return")
        self.pump(0.5)
        self.assertEqual((pg.values(), app.overlay), ({"destination": "example.com"}, None))
        self.assertEqual(pg.view, "ask", "the same Enter must not press Next as well")

    def test_switches_dots_and_back(self):
        app = self.app
        pg = self.open("tar")
        self.assertEqual([q["id"] for q in pg.asked()], ["FILE", "-c", "-f", "-t"])
        pg.next()
        self.assertEqual(pg.value_box.switch, False)
        key(app, "y", "y")
        self.assertEqual((pg.values(), pg.value_box.text), ({"-c": True}, "Yes"))
        self.assertTrue(key(app, "x", "x"), "a stray letter does not start the app search")
        self.assertEqual(app.stack[-1][0], "form")
        pg.next()
        app.back()
        app.back()
        self.assertEqual((pg.st["step"], app.stack[-1][0]), (0, "form"))
        app.back()
        self.assertEqual(app.stack[-1][0], "home")

    def test_chips_change_and_come_back_to_the_card(self):
        app = self.app
        pg = self.open("curl")
        pg.set("url", "https://example.com")
        pg.move("card")
        chips = self.chips()
        chips["+ Silent"].command()
        self.assertTrue(pg.values()["-s"], "a switch turns on right there")
        chips = self.chips()
        chips["+ Output"].command()
        self.assertEqual((pg.view, pg.next_btn.text), ("ask", "Done"))
        pg.set("-o", "/tmp/x.html")
        pg.next()
        self.assertEqual((pg.view, self.chips()["Output"].value), ("card", "x.html"))
        self.chips()["+ As root"].command()
        self.assertTrue(pg.command().startswith("sudo curl"))
        pg.set("url", None)
        self.press("Run")
        self.assertEqual((pg.view, pg.current()["id"]), ("ask", "url"), "what is missing is asked")

    def test_more_options_and_back_keeps_the_answers(self):
        app = self.app
        pg = self.open("curl")
        pg.set("url", "https://example.com")
        pg.move("card")
        self.press("More options")
        self.pump(0.3)
        self.assertFalse(hasattr(app.current_page, "view"))
        app.back()
        self.pump(0.3)
        self.assertEqual((app.current_page.view, app.current_page.values()), ("card", {"url": "https://example.com"}))

    def test_switching_off_stays_on_the_question(self):
        pg = self.open("tar")
        first = [q["id"] for q in pg.asked()]
        pg.set("-v", True)
        pg.set("-x", True)
        self.assertEqual([q["id"] for q in pg.asked()], first, "what is set does not change what is asked")
        pg.move("card")
        self.assertIn("Verbose", " ".join(self.chips()))
        pg.move(1)
        pg.set("-c", True)
        pg.set("-c", False)
        self.assertEqual(pg.current()["id"], "-c")

    def test_double_taps(self):
        app = self.app
        pg = self.open("curl")
        pg.set("url", "x")
        pg.move("card")
        self.chips()["+ Silent"].command()
        self.assertTrue(all(c.armed_at > time.monotonic() for c in self.chips().values()), "they changed places")
        from tapdeck.ui import Row
        pg.set("-o", ["/a", "/b"])
        pg.ask_file(dict(pg.by_id("-o"), many=True), "Output")
        self.assertTrue(all(r.armed_at > time.monotonic() for r in self._all(app.overlay) if isinstance(r, Row)))
        app.close_overlay()

    def test_a_text_that_looks_like_an_option_of_tk(self):
        from tapdeck import cliform
        from tapdeck.pages_form import cut, wrap
        pg = self.open("ping")
        pg.set("destination", "-d")
        pg.set(cliform.EXTRA, "-displayof")
        pg.move("card")
        self.assertEqual(self.chips()["Destination"].value, "-d")
        self.assertEqual((cut("-d", self.app.f_bold, 200), wrap("-di", self.app.f_bold, 200)), ("-d", ["-di"]))
        from tapdeck.quick import clip_text
        self.assertEqual(clip_text(self.app.root, "-d", self.app.f_bold, 100), "-d")

    def test_delete_a_saved_form_leaves_it(self):
        app = self.app
        app.s.set("forms", [{"name": "mine", "tool": "curl", "sub": [], "values": {"url": "x"}}])
        for how in ("chip", "walked", "all"):
            app.s.set("forms", [{"name": "mine", "tool": "curl", "sub": [], "values": {"url": "x"}}])
            app.home()
            self.pump(0.3)
            pg = self.open("curl", saved="mine")
            if how == "chip":
                pg.move("card", edit="url")
            elif how == "walked":
                pg.st["walked"] = True
            else:
                pg.more()
                self.pump(0.3)
                pg = app.current_page
            pg.delete()
            self.pump(0.3)
            self.assertEqual((app.stack[-1][0], app.s["forms"]), ("home", []), how)

    def test_number_pad(self):
        import tkinter as tk
        app = self.app
        pg = self.open("ping")
        o = next(o for o in pg.spec["opts"] if o["id"] == "-c")
        pg.ask_value("-c", o, "Count")
        entry = next(w for w in self._all(app.overlay) if isinstance(w, tk.Entry))
        for k in ("1", "2"):
            next(w for w in self._all(app.overlay) if getattr(w, "text", "") == k).command()
        next(w for w in self._all(app.overlay) if getattr(w, "text", "") == "+").command()
        self.assertEqual(entry.get(), "13")
        next(w for w in self._all(app.overlay) if getattr(w, "text", "") == "OK").command()
        self.assertEqual((pg.values()["-c"], app.overlay), ("13", None))

    def test_all_options_is_remembered(self):
        app = self.app
        del app.form_mode                              # the real one
        pg = self.open("tar")
        self.press("All options")
        pg = self.ready()
        self.assertFalse(hasattr(pg, "view"))
        self.assertFalse(hasattr(self.open("tar"), "view"), "and the next time")
        self.assertTrue(hasattr(self.open("ls"), "view"), "only for that program")
        self.open("tar")
        self.press("Guided")
        self.assertTrue(hasattr(self.ready(), "view"))
        self.assertEqual(app.s["form_mode"], {})

    def test_a_file_from_the_files_page(self):
        app = self.app
        pg = self.open("tar")
        pg.change()
        self.pump(0.4)
        self.assertEqual(app.stack[-1][0], "files")
        app.stack[-1][1]["pick"]["done"](os.path.join(app.files_backend.root, "Documents"))
        self.pump(0.4)
        pg = app.current_page
        self.assertEqual((pg.view, pg.st["step"], pg.value_box.text), ("ask", 0, "Documents"))

    def test_subcommands_and_no_help(self):
        pg = self.open("git")
        self.assertTrue(pg.simple)
        self.assertFalse(self.open("nmtui").on_back())


class RunTests(GuideBase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(preview, "play_run", lambda *a, **k: None)     # it ends when the test says so
        p.start()
        self.addCleanup(p.stop)

    def card(self, name="ping", **values):
        pg = self.open(name)
        pg.values().update(values or {"destination": "a.b"})
        pg.move("card")
        return pg

    def test_done_in_front_and_run_again(self):
        app, heard = self.app, []
        app.click_sound = heard.append
        self.card()
        run = self.start()
        pg = app.current_page
        self.assertEqual(app.stack[-1][0], "run")
        self.assertTrue(pg.head.cget("text").startswith("Running"))
        self.assertTrue(key(app, "a", "a"), "keys go to the program")
        self.end(run, 0, "all good\r\n")
        self.assertTrue(pg.head.cget("text").startswith("Done in"))
        self.assertIn("done", heard)
        self.assertIsNone(getattr(app, "_banner", None), "you were looking at it")
        self.until(lambda: app.results().items())
        with open(app.results().path(app.results().items()[0]), encoding="utf-8") as fh:
            self.assertIn("all good", fh.read())
        n = len(app.stack)
        self.press("Run again")
        self.assertEqual((len(app.runs), len(app.stack), app.stack[-1][1]["n"]), (2, n, app.runs[-1].id))
        self.end(app.runs[-1])
        self.press("Change")
        self.pump(0.4)
        self.assertEqual((app.stack[-1][0], app.current_page.view), ("form", "card"))
        self.assertEqual([s[0] for s in app.stack], ["home", "form"])

    def test_failed_for_want_of_root(self):
        app = self.app
        self.card()
        self.end(self.start(), 2, "socket: Operation not permitted\r\n")
        self.assertEqual(app.current_page.head.cget("text"), "Failed (code 2)")
        self.press("Run as root")
        self.assertTrue(app.runs[-1].sess.command.startswith("sudo ping"))

    def test_enter_at_the_very_end_does_not_start_it_again(self):
        app = self.app
        self.card()
        run = self.start()
        run.sess.alive = False                        # it has ended, Tapdeck does not know yet
        self.assertTrue(key(app, "Return", "\r"))
        self.pump(0.2)
        self.assertEqual(len(app.runs), 1)
        run.sess.alive = True
        self.end(run)

    def test_the_end_leaves_the_keyboard_to_a_dialog(self):
        app = self.app
        self.card()
        run = self.start()
        app.ask_text("Name", "", lambda t, d: None)
        said = []
        with mock.patch.object(app.root, "focus_set", lambda: said.append(1)):
            self.end(run)
        self.assertEqual(said, [])
        app.close_overlay()

    def test_change_has_the_settings_of_that_run(self):
        app = self.app
        self.card(destination="host-a")
        first = self.start()
        self.end(first, 2, "Operation not permitted\r\n")
        self.press("Run as root")
        self.end(app.runs[-1], 1)
        self.press("Change")
        self.pump(0.4)
        self.assertTrue(app.current_page.command().startswith("sudo ping"))
        app.current_page.set("destination", "host-b")
        app.go("run", n=first.id)
        self.pump(0.3)
        app.run_change(first)
        self.pump(0.4)
        self.assertEqual(app.current_page.command(), "ping host-a")

    def test_saved_output_and_root_know_the_password(self):
        app = self.app
        folder = app.script_folders()[0]
        os.makedirs(folder)
        with open(os.path.join(folder, "p.sh"), "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\n# Title: P\n# Ask: PW | Password? | password\n")
        os.chmod(fh.name, 0o755)
        pg = self.open(os.path.join(folder, "p.sh"))
        pg.set("PW", "hunter22")
        got = []
        real = app.term_new
        app.term_new = lambda *a, **k: (got.append(k.get("env")), real(*a, **k))[1]
        run = self.start()
        with run.sess.lock:
            run.sess.stream.feed(b"it is hunter22\r\n")
        app.current_page._save()
        docs = os.path.join(app.files_backend.home(), "Documents")
        saved = [f for f in os.listdir(docs) if f.startswith("tapdeck-P")]
        with open(os.path.join(docs, saved[0]), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("it is •••", text)
        self.end(run)
        app.go("terminal")
        self.pump(0.3)
        app.current_page._elevate()
        self.pump(0.3)
        self.assertEqual((app.stack[-1][0], got), ("run", [{"PW": "hunter22"}] * 2))
        self.assertIn("sudo --preserve-env=PW", app.runs[-1].sess.command)
        # "Start again" after an install, when its tab is gone
        self.end(app.runs[-1])
        last = app.runs[-1].sess
        app.term_close(last)
        app.missing_restart(last)
        self.pump(0.3)
        self.assertEqual((app.stack[-1][0], got[-1]), ("run", {"PW": "hunter22"}))

    def test_missing_programs_are_offered_on_the_run_screen(self):
        app = self.app
        self.card()
        run = self.start()
        self.end(run, 127, "ping: helper: command not found\r\n")
        self.assertTrue(app.run_offer(run.sess, "request", "ping misses 1 program: helper"))
        gone = []
        app.go = lambda page, **kw: gone.append((page, kw))
        self.press("Install")
        self.assertEqual(gone, [("missing", {"req": "request"})])
        del app.go
        app.home()
        self.assertFalse(app.run_offer(run.sess, "request", "x"), "elsewhere it is a banner")

    def test_the_overview_of_open_windows_leads_to_the_run_screen(self):
        from tapdeck.switcher import Switcher
        app = self.app
        self.card()
        run = self.start()
        app.home()
        self.pump(0.3)
        Switcher.open(type("S", (), {"app": app, "_what": lambda s, i: run.sess, "close": lambda s: None})(), "tab")
        self.pump(0.3)
        self.assertEqual((app.stack[-1][0], app.current_page.run), ("run", run))

    def test_stop_asks_once(self):
        from tapdeck import pages_run
        app = self.app
        self.card()
        run = self.start()
        with mock.patch.object(pages_run, "STOP_MS", 50):
            app.current_page.ask_stop()
            self.assertIsNotNone(app.overlay)
            self.press("Stop")
            self.until(lambda: run.state == "stopped")
        self.assertTrue(app.current_page.head.cget("text").startswith("Stopped"))
        self.assertFalse(key(app, "Escape"), "after the end the keys are for the buttons again")
        self.assertEqual(app.stack[-1][0], "form")

    def test_the_question_goes_when_it_ended_by_itself(self):
        app = self.app
        self.card()
        run = self.start()
        app.current_page.ask_stop()
        self.end(run)
        self.assertIsNone(app.overlay)

    def test_in_the_background(self):
        app, heard = self.app, []
        app.click_sound = heard.append
        self.card()
        run = self.start()
        app.home()
        self.pump(0.3)
        texts = lambda: [app.status_bar.itemcget(i, "text") for i in app.status_bar.find_all()  # noqa: E731
                         if app.status_bar.type(i) == "text"]
        self.assertTrue(any("1 running" in t for t in texts()))
        self.end(run, 1)
        self.assertFalse(any("running" in t for t in texts()))
        self.assertIn("fail", heard)
        self.assertEqual(app.notice_log[0][1], "ping failed")
        self.press("Show")
        self.assertEqual((app.stack[-1][0], app.current_page.run), ("run", run))

    def test_password_is_not_kept_and_results_run_again(self):
        app = self.app
        pg = self.card("curl", **{"url": "https://example.com", "-u": "me:hunter22"})
        self.assertNotIn("hunter22", pg.line.cget("text"))
        run = self.start()
        self.assertIn("hunter22", run.sess.command)
        self.end(run, 0, "hello me:hunter22\r\n")
        self.until(lambda: app.results().items())
        item = app.results().items()[0]
        with open(app.results().path(item), encoding="utf-8") as fh:
            self.assertNotIn("hunter22", fh.read())
        n = len(app.runs)
        app.result_again(item)
        self.until(lambda: getattr(app.current_page, "view", None))
        self.assertEqual((len(app.runs), app.current_page.view), (n, "card"), "without its password it only opens")
        app.result_again(dict(item, secret=False))
        self.until(lambda: len(app.runs) > n)
        self.assertEqual(app.runs[-1].sess.command, "curl https://example.com")
        app.form_mode = lambda tool: "all"
        app.result_again(dict(item, secret=False))
        self.until(lambda: len(app.runs) > n + 1)

    def test_closing_tapdeck_keeps_what_was_printed(self):
        app = self.app
        self.card()
        run = self.start()
        with run.sess.lock:
            run.sess.stream.feed(b"halfway\r\n")
        app.stop_runs()
        item = app.results().items()[0]
        with open(app.results().path(item), encoding="utf-8") as fh:
            self.assertIn("halfway", fh.read())
        self.assertEqual(item["state"], "stopped")


class ListTests(GuideBase):
    def test_script_from_example_to_result(self):
        from tapdeck.ui import Row
        app = self.app
        app.go("forms", direction=0)
        self.pump(0.3)
        app.go("formlist", view="scripts", direction=0)
        self.pump(0.3)
        self.assertEqual(app.own_scripts(), [], "nothing is created by itself")
        self.press("Create an example")
        self.tap(self.find(Row, lambda r: r.title == "Disk space report"))
        pg = self.ready()
        self.assertEqual(pg.current()["question"], "Which folder should be measured?")
        self.assertEqual(pg.value_box.text, "Home folder")
        for _ in range(3):
            pg.next()
        self.assertEqual(pg.view, "card")
        with mock.patch("tapdeck.scripts.missing_programs", return_value=[]), mock.patch.object(preview, "RUN_SECS", 0.3):
            pg.set("COUNT", "3")
            pg.run()
        run = app.runs[-1]
        path = app.own_scripts()[0]["path"]
        self.assertEqual(shlex.split(run.sess.command)[1:3] + shlex.split(run.sess.command)[-2:], ["COUNT=3", "HIDDEN=no", "3", "no"])
        self.until(lambda: app.results().items())
        self.assertEqual(app.results().items()[0]["title"], "Disk space report")
        app.go("formlist", view="last", direction=0)
        self.pump(0.3)
        self.find(Row, lambda r: r.title == "Disk space report")
        # among the favourites, there and on the Favourites page
        app.s.set("form_favs", [path])
        for page, kw in (("formlist", {"view": "favs"}), ("favourites", {})):
            app.go(page, direction=0, **kw)
            self.pump(0.3)
            self.find(Row, lambda r: r.title == "Disk space report")
        app.go("formlist", view="results", direction=0)
        self.pump(0.3)
        app.current_page.menu(app.results().items()[0])
        self.press("Delete")
        self.assertEqual(app.results().items(), [])

    def test_script_that_needs_something(self):
        app = self.app
        folder = app.script_folders()[0]
        os.makedirs(folder)
        with open(os.path.join(folder, "x.sh"), "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\n# Title: X\n# Needs: no-such-program-here\n")
        os.chmod(fh.name, 0o755)
        with open(os.path.join(folder, "y.sh"), "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\n# Title: Y\n# Ask: ALL | All of it? | yes/no | yes\n")
        pg = self.open(os.path.join(folder, "y.sh"))
        self.assertEqual((pg.view, pg.value_box.text), ("ask", "Yes"), "the first time it asks, with its own answer filled in")
        pg = self.open(os.path.join(folder, "x.sh"))
        self.assertEqual(pg.view, "card", "it asks nothing")
        pg.run()
        self.assertEqual(app.runs, [], "says what is missing first")
        self.press("Run anyway")
        self.assertEqual(len(app.runs), 1)

    def test_yes_by_default(self):
        app = self.app
        folder = app.script_folders()[0]
        os.makedirs(folder)
        path = os.path.join(folder, "copy-all.sh")
        head = "#!/bin/sh\n# Title: Backup\n# Ask: NAME | Name? | text | x\n"
        ask = "# Ask: DRY | Only pretend? | yes/no | yes\n"
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(head + ask)
        os.chmod(path, 0o755)
        pg = self.open(path)
        pg.move(1)
        self.assertEqual((pg.value_box.text, pg.value_box.note), ("Yes", ""), "there was no last time")
        pg.set("DRY", False)
        pg.move("card")
        self.start()
        self.assertIn("DRY=no", app.runs[-1].sess.command)
        pg = self.open(path)
        self.assertIn("DRY=no", pg.command(), "a No is remembered")
        pg.clear()
        self.assertIn("DRY=yes", pg.command(), "an empty form is as the script has it")
        # the question is new in a script that was used before
        app.s.set("form_last", {path: {"tool": path, "sub": [], "values": {"NAME": "y"}, "cwd": ""}})
        self.assertIn("DRY=yes", self.open(path).command())
        # found by its file name, Enter opens it
        app.go("forms", direction=0)
        self.pump(0.5)
        page = app.current_page
        page.names = []
        page.entry.insert(0, "copy-al")
        page.open_first()
        self.assertEqual(self.ready().tool, path)

    def test_four_entries(self):
        from tapdeck.pages_form import BigEntry
        app = self.app
        for name in ("Favourites", "Used lately", "My scripts", "Results"):
            app.go("forms", direction=0)
            self.pump(0.3)
            self.tap(self.find(BigEntry, lambda b: b.label == name))
            self.until(lambda: app.stack[-1][0] == "formlist")


class AskerTests(GuideBase):
    def ask(self, kind, **kw):
        got = []
        self.app._last_touch = 0                      # (nobody touched anything for a while)
        req = dict({"kind": kind, "text": "Which one?", "default": ""}, **kw)
        self.app.asker.ask(req, None, got.append)
        self.pump(0.4)
        return req, got

    def test_questions(self):
        from tapdeck.ui import Row
        app = self.app
        _, got = self.ask("ask-text", default="Kali")
        self.type_in("Tux")
        _, n = self.ask("ask-number", default="4")
        self.type_in("5")
        _, pick = self.ask("pick", choices=["red", "blue"])
        self.pump(0.6)                                # (it takes no tap in its first moment)
        self.tap(self.find(Row, lambda r: r.title == "blue"))
        self.pump(0.2)
        self.assertEqual((got, n, pick), ([{"ok": True, "value": "Tux"}], [{"ok": True, "value": "5"}], [{"ok": True, "value": "blue"}]))
        _, yes = self.ask("confirm")
        self.press("Yes")
        _, no = self.ask("confirm")
        app.back()
        self.pump(0.2)
        _, seen = self.ask("alert")
        self.press("OK")
        self.pump(0.2)
        self.assertEqual((yes, no, seen), ([{"ok": True}], [{"ok": False}], [{"ok": True}]))

    def test_a_long_question_is_shown_whole(self):
        import tkinter as tk
        long = "Should the copies from last month really be deleted, although the server has not answered since yesterday evening?"
        for kind, kw in (("confirm", {}), ("pick", {"choices": ["a", "b"]}), ("ask-text", {}), ("ask-number", {})):
            self.ask(kind, text=long, **kw)
            said = " ".join(" ".join(w.cget("text").split()) for w in self._all(self.app.overlay) if isinstance(w, tk.Label))
            self.assertIn(long, said, kind)
            self.app.close_overlay()
            self.pump(0.4)

    def test_one_after_another_and_a_script_that_ends(self):
        app = self.app
        a, one = self.ask("confirm")
        b, two = self.ask("confirm")
        self.assertEqual((one, two), ([], []))
        app.asker.gone(a)
        self.until(lambda: app.overlay is not None)      # the second question comes
        self.press("Yes")
        self.assertEqual((one, two), ([], [{"ok": True}]))
        self.assertIsNone(app.overlay)

    def test_never_under_busy_fingers(self):
        from tapdeck import uiserver
        from tapdeck.ui import Button
        app, got = self.app, []
        app.touched()                                 # you are typing somewhere
        with mock.patch.object(uiserver, "QUIET", 60):
            app.asker.ask({"kind": "confirm", "text": "Delete?", "default": ""}, None, got.append)
            self.pump(0.5)
            self.assertIsNone(app.overlay)
        app._last_touch = 0
        self.until(lambda: app.overlay is not None)
        yes = self.find(Button, lambda b: b.text == "Yes")
        yes.armed_at = time.monotonic() + 5
        yes._down(None)
        self.assertFalse(yes.pressed, "it opened under a finger that was on its way")
        self.assertEqual(app.keynav.focus.text, "No")
        app.keynav.press()                            # a stray Enter
        self.until(lambda: got)
        self.assertEqual(got, [{"ok": False}])

    def test_keys_that_open_under_a_finger_type_nothing(self):
        from tapdeck.ui import Key
        self.ask("ask-number")
        key = self.find(Key, lambda k: k.text == "5")
        key.armed_at = time.monotonic() + 5
        key._down(None)
        self.assertEqual(key.master.master.winfo_exists(), 1)
        import tkinter as tk
        entry = next(w for w in self._all(self.app.overlay) if isinstance(w, tk.Entry))
        self.assertEqual(entry.get(), "")

    def test_a_list_of_files_scrolls_and_the_buttons_stay(self):
        from tapdeck.ui import Button, ScrollArea
        self.ask("confirm", text="Delete these files?\n" + "\n".join(f"file {i}" for i in range(60)))
        h = self.app.root.winfo_height()
        for name in ("Yes", "No"):
            b = self.find(Button, lambda b: b.text == name)
            self.assertLessEqual(b.winfo_rooty() - self.app.root.winfo_rooty() + b.winfo_height(), h)
        self.assertTrue(self.find(ScrollArea, lambda a: str(a).startswith(str(self.app.overlay))).scrollable())
        self.app.close_overlay()

    def test_only_own_terminals_may_ask(self):
        got = []
        self.app.ui_asked({"kind": "confirm", "text": "?"}, [1234], got.append)
        self.assertEqual((got, self.app.overlay), ([None], None))


if __name__ == "__main__":
    unittest.main()
