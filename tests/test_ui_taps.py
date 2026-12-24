"""Real-tap UI test in preview mode: press/release events go through Tk like a finger.
Guards against callbacks owned by widgets that their own command destroys
("can't delete Tcl command"). Skipped where Tk has no display."""
import argparse
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))     # (opening a test window costs seconds)
except ImportError:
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

    def _overlay_texts(self):
        texts = []

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, tk.Label):
                    texts.append(c.cget("text"))
                elif getattr(c, "label", None):
                    texts.append(c.label)
                walk(c)
        if self.app.overlay is not None:
            walk(self.app.overlay)
        return texts

    def _overlay_button(self, label):
        from tapdeck.ui import Button
        return self.find(Button, lambda b: b.text == label and str(b).startswith(str(self.app.overlay)))

    def test_on_top_takes_focus_back_but_not_from_an_opened_app(self):
        app = self.app
        app.s.set("on_top", True)
        app._want_full = True
        calls = []
        app.root.focus_get = lambda: None                       # something else has focus
        app.root.focus_force = lambda: calls.append("focus")
        app._keep_front()
        self.assertEqual(calls, [], "one tick is a blip")
        app._keep_front()
        self.assertEqual(calls, ["focus"], "after ~3 s Tapdeck takes focus back (the top bar hides)")
        app.step_aside()                                        # you opened an app from Tapdeck
        for _ in range(4):
            app._keep_front()
        self.assertEqual(calls, ["focus"], "an app you opened keeps the focus")
        app._aside_until = 0
        app._regain_top()                                       # you came back to Tapdeck
        self.assertFalse(app._aside)
        app.s.set("on_top", False)

    def test_fullscreen_watchdog_schedules_refull(self):
        """Regression (1.10.6): the watchdog's own timer blocked the 'put full screen back' timer."""
        app = self.app
        called = []
        app._refull = lambda: (called.append(1), setattr(app, "_full_job", None))
        app._want_full = True                      # the window is not full screen in this test
        app._full_tick()                           # the watchdog has been running for a while ...
        app._full_tick()
        self.pump(0.6)
        self.assertTrue(called, "... and still puts full screen back")
        app._want_full = False

    def test_typing_on_terminal_page_goes_to_the_shell(self):
        from tapdeck import term
        if term.pyte is None:
            self.skipTest("pyte not installed")
        app = self.app
        app.open_terminal()
        self.pump(0.6)
        self.assertEqual(app.stack[-1][0], "terminal")
        sess = app.sessions[app.term_cur]
        got = []
        orig = sess.write
        sess.write = lambda data: (got.append(data), orig(data))
        app.root.focus_force()                     # the focus slipped to the window itself
        self.pump(0.2)
        # what Tk does when a key arrives with the focus on the window itself: the window's own
        # bindings run (called directly: generated events follow the desktop's focus on Windows)
        ev = lambda ks, ch: type("E", (), {"widget": app.root, "keysym": ks, "char": ch, "state": 0})()
        for ch in "ls":
            self.assertEqual(app._key(ev(ch, ch)), "break")
        self.assertTrue(app.terminal_key(ev("BackSpace", "\b")))   # what KeyNav's Backspace handler asks first
        self.pump(0.3)
        self.assertEqual(app.stack[-1][0], "terminal", "typing must not jump to Search or go Back")
        self.assertIn(b"l", got)
        self.assertIn(b"\x7f", got)

    def test_low_battery_warns_once_until_charged(self):
        app, shown = self.app, []
        app.notify = lambda text, *a, **k: shown.append(text)
        for pct in (40, 15, 14, 12):
            app._battery_check(pct, False)
        self.assertEqual(len(shown), 1, shown)                       # once at 15 %
        app._battery_check(5, False)
        app._battery_check(4, False)
        self.assertEqual(len(shown), 2, shown)                       # once at 5 %
        self.assertIn("switch off soon", shown[-1])
        app._battery_check(30, True)                                 # charged
        app._battery_check(14, False)
        self.assertEqual(len(shown), 3, shown)                       # warns again after charging

    def test_auto_install_notices(self):
        app, shown = self.app, []
        app.notify = lambda text, label=None, fn=None, **k: shown.append((text, label))
        app.selfupdate.install_release = lambda tag, token=None, log=None: "/tmp/src"
        app._auto_install("v9.9.9")
        self.pump(0.5)
        self.assertEqual(shown[-1], ("Tapdeck v9.9.9 is installed. Restart to use it.", "Restart"))
        def fail(*a, **k):
            raise RuntimeError("no network")
        app.selfupdate.install_release = fail
        app._auto_install("v9.9.10")
        self.pump(0.5)
        self.assertIn("could not be installed", shown[-1][0])
        self.assertFalse(app._auto_installing)

    def test_keep_screen_on_while_an_app_runs(self):
        import subprocess
        from unittest import mock
        app, calls = self.app, []
        fake = lambda cmd, alive=True: type("S", (), {"command": cmd, "alive": alive})()
        app.s.set("awake_apps", True)
        with mock.patch.object(app, "preview", False), mock.patch("os.name", "posix"), \
                mock.patch("shutil.which", lambda n: "/usr/bin/" + n), \
                mock.patch.object(subprocess, "Popen", lambda argv, **k: calls.append(argv[1])), \
                mock.patch.object(app.root, "wm_frame", lambda: "0x1a"):
            app.sessions = [fake(None)]                 # a plain shell: no need
            app.update_awake()
            app.sessions = [fake(None), fake("nmap -sV 10.0.0.1")]
            app.update_awake()
            app.update_awake()                          # no repeat
            app.sessions[1].alive = False
            app.update_awake()
        self.assertEqual(calls, ["suspend", "resume"])
        app.sessions = []
        app.s.set("awake_apps", False)

    def test_files_show_more_and_filter(self):
        import os
        from tapdeck.ui import Button, Row
        app = self.app
        app._hotplug_show = lambda *a: None         # the preview's USB stick would draw this page again
        big = os.path.join(app.files_backend.root, "many")
        os.makedirs(big, exist_ok=True)
        for i in range(120):
            open(os.path.join(big, f"scan-{i:03d}.txt"), "w").close()
        app.go("files", path=big, direction=0)
        rows = lambda: [w for w in self._all(app.body) if isinstance(w, Row) and w.title.startswith("scan-")]

        def complete():                             # (what is below the rows comes last)
            for _ in range(60):
                self.pump(0.1)
                if app.current_page._drawer is not None and app.current_page._drawer.winfo_manager():
                    return
        complete()
        self.assertEqual(len(rows()), 80)
        more = next(w for w in self._all(app.body) if isinstance(w, Button) and w.text.startswith("Show "))
        self.assertEqual(more.text, "Show 40 more")
        more._fire()
        complete()
        self.assertEqual(len(rows()), 120)
        ev = lambda ch: type("E", (), {"widget": app.root, "keysym": ch, "char": ch, "state": 0})()
        for ch in "11":
            app._key(ev(ch))
        complete()
        self.assertEqual(sorted(w.title for w in rows()), ["scan-011.txt", "scan-110.txt", "scan-111.txt",
                                                           "scan-112.txt", "scan-113.txt", "scan-114.txt",
                                                           "scan-115.txt", "scan-116.txt", "scan-117.txt",
                                                           "scan-118.txt", "scan-119.txt"])
        self.assertEqual(self.errors, [])

    def test_viewer_search_keys(self):
        import os
        app = self.app
        app.go("viewer", path=os.path.join(app.files_backend.root, "Downloads", "notes.txt"), direction=0)
        self.pump(0.4)
        ev = lambda ks, ch="": type("E", (), {"widget": app.root, "keysym": ks, "char": ch, "state": 0})()
        for ch in "busy":
            self.assertEqual(app._key(ev(ch, ch)), "break")
        pg = app.current_page
        self.assertEqual(len(pg.hits), 13)
        self.assertTrue(app.page_key(ev("Return")))
        self.assertEqual(pg.hit_i, 1)
        self.assertTrue(app.page_key(ev("Escape")))          # Esc clears the search first …
        self.assertEqual(pg.query, "")
        self.assertFalse(app.page_key(ev("Escape")))         # … then it is the normal Back again
        self.assertEqual(app.stack[-1][0], "viewer")

    def test_wizard_next_back_theme_skip(self):
        from tapdeck import wizard
        self.app.s.set("welcomed", False)
        wizard.run(self.app, 0)
        self.pump(0.3)
        self.assertIn("Welcome to Tapdeck", self._overlay_texts())
        self.tap(self._overlay_button("Let's go"))
        self.pump(0.4)
        self.assertIn("Look", self._overlay_texts())
        self.app._set("theme", "light")          # what the theme buttons do ...
        wizard.run(self.app, 1)                   # ... then the wizard reopens the same step
        self.pump(0.4)
        self.assertIn("Look", self._overlay_texts())
        self.assertEqual(self.app.s["theme"], "light")
        self.tap(self._overlay_button("Back"))
        self.pump(0.4)
        self.assertIn("Welcome to Tapdeck", self._overlay_texts())
        self.tap(self._overlay_button("Skip wizard"))
        self.pump(0.3)
        self.assertIsNone(self.app.overlay)
        self.assertTrue(self.app.s["welcomed"])
        self.assertEqual(self.errors, [])

    def test_whats_new_after_update_not_wizard(self):
        """An existing user (welcomed, older version seen) gets 'What's new', never the wizard;
        a fresh start the next time shows nothing."""
        from tapdeck.app import Tapdeck
        self.app.s.set("seen_version", "1.9.0")
        self.app.shutdown()
        self.root = tk.Tk()
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.pump(1.4)
        self.assertIsNotNone(self.app.overlay, "What's new is shown after an update")
        texts = []

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, tk.Label):
                    texts.append(c.cget("text"))
                walk(c)
        walk(self.app.overlay)
        self.assertTrue(any(t.startswith("Updated to Tapdeck") for t in texts), texts)
        self.assertFalse(any("Skip wizard" in t for t in texts))
        self.app.close_overlay()
        self.app.shutdown()
        self.root = tk.Tk()
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.pump(1.4)
        self.assertIsNone(self.app.overlay, "shown only once per version")

    def pump(self, seconds):
        """Run Tk's real main loop for a while (worker threads can only hand results to Tk
        while mainloop runs, exactly as in the app)."""
        self.root.after(int(seconds * 1000), self.root.quit)
        self.root.mainloop()

    def find(self, cls, pred, timeout=4.0):
        """Wait until a matching, visible widget exists (screens rebuild and slide in)."""
        end = time.monotonic() + timeout
        while True:
            res = []

            def walk(w):
                for c in w.winfo_children():
                    try:
                        if isinstance(c, cls) and pred(c) and c.winfo_ismapped():
                            res.append(c)
                    except tk.TclError:
                        pass
                    walk(c)
            walk(self.root)
            if res or time.monotonic() > end:
                break
            self.pump(0.1)
        self.assertTrue(res, f"no {cls.__name__} matched on page {self.app.stack[-1] if self.app.stack else None}, "
                             f"overlay={self.app.overlay is not None}")
        return res[0]

    def tap(self, w):
        x, y = w.winfo_width() // 2, w.winfo_height() // 2
        for ev in ("<ButtonPress-1>", "<ButtonRelease-1>"):
            w.event_generate(ev, x=x, y=y, rootx=w.winfo_rootx() + x, rooty=w.winfo_rooty() + y)
        self.pump(0.5)                      # (what this opened takes no tap for 0.4 s: ui.arm)

    def test_dead_brightness_slider_says_why(self):
        app = self.app
        with mock.patch.object(app.screen, "status", lambda *a: {"mode": None, "value": 1.0, "detail": "Log out and in once", "login": True}):
            app.open_quick()
            self.pump(1.2)
            q, said = app._quick, []
            self.assertFalse(q.bright.enabled)
            with mock.patch.object(app, "toast", said.append):
                self.tap(q.bright)
            self.assertEqual(said, ["Log out and in once"])
            app.close_overlay(animate=False)
            app.go("display", direction=0)
            self.pump(0.6)
            self.assertTrue([w for w in self._all(app.body) if w.winfo_class() == "Label" and w.cget("text") == "Log out and in once."])

    def test_taps_that_rebuild_the_screen(self):
        from tapdeck.pages_main import SysTile
        from tapdeck.ui import Button, NavButton, Row, Tile
        nav = lambda label: self.tap(self.find(NavButton, lambda b: b.label == label))
        for _ in range(2):
            self.tap(self.find(Tile, lambda t: t.label == "Update"))
            nav("Home")
            nav("System")
            self.tap(self.find(SysTile, lambda t: t.label == "Look & feel"))
            self.tap(self.find(Button, lambda b: b.text == "Graphite"))   # rebuilds the whole window
            self.tap(self.find(Button, lambda b: b.text == "Dark"))
            self.pump(0.6)                      # the theme change rebuilt the whole window
            self.root.update_idletasks()
            nav("System")
            self.pump(0.3)
            self.tap(self.find(SysTile, lambda t: t.label == "Power"))
            self.tap(self.find(Row, lambda r: r.title == "Reboot"))
            self.tap(self.find(Button, lambda b: b.text == "Cancel"))    # destroys the dialog it sits in
            nav("Home")
        self.assertEqual(self.errors, [])
        self.assertEqual(self.app.stack[-1][0], "home")


    def test_keyboard_navigation(self):
        from tapdeck.ui import Tile
        def key(k):
            # call the key's binding directly: generated key events follow the desktop's focus,
            # which another window of the full test run can hold for a moment
            ev = type("E", (), {"widget": self.root, "keysym": k, "char": "", "state": 0})()
            self.root.focus_force()
            fn = {"Down": lambda: self.app.keynav.move(0, 1), "Up": lambda: self.app.keynav.move(0, -1),
                  "Right": lambda: self.app.keynav.move(1, 0), "Left": lambda: self.app.keynav.move(-1, 0),
                  "Return": self.app.keynav.press, "BackSpace": self.app.back}.get(k)
            if fn and not self.app.terminal_key(ev):
                fn()
            self.pump(0.3)
        self.pump(0.5)                      # laid out, also on a busy computer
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


    def test_password_dialog_double_tap_and_cancel(self):
        runs = []
        app = self.app

        def ask(tag):
            app.root_runner.password = None
            app.as_root("test", None, None, then=lambda: runs.append(tag))
            for _ in range(50):
                self.pump(0.1)
                if app.overlay is not None:
                    break
            self.assertIsNotNone(app.overlay, "password dialog should open")
            e = next(w for w in self._all(app.overlay) if isinstance(w, tk.Entry))
            e.insert(0, "kali")
            return e

        def enter(entry):
            # run the entry's own <Return> binding (generated key events follow the desktop's focus,
            # which another test window can hold during the full run)
            import gc
            dlg = next(o for o in gc.get_objects() if type(o).__name__ == "TextDialog" and o.entry is entry)
            dlg.submit()                         # exactly what the entry's <Return> binding calls

        e = ask(1)
        enter(e)
        enter(e)                              # second tap on OK while checking
        for _ in range(40):                   # the password check runs in a thread: wait for it
            self.pump(0.1)
            if runs:
                break
        self.pump(0.5)                        # a duplicate run would land in this time
        self.assertEqual(runs, [1], "OK tapped twice must run the action once")

        e = ask(2)
        enter(e)
        app.back()                            # Cancel / Back during "Checking…"
        self.pump(1.2)
        self.assertEqual(runs, [1], "Cancel during the check must not run the action")
        self.assertEqual(self.errors, [])

    def test_on_top_steps_aside_and_comes_back(self):
        from tapdeck import terminal
        app = self.app

        def top(want):                       # (the window manager answers when it has time)
            for _ in range(60):
                if bool(self.root.attributes("-topmost")) == want:
                    return True
                self.pump(0.05)
            return False
        app.s.set("on_top", True)
        app.apply_on_top()
        self.pump(0.3)
        self.assertTrue(top(True), "on-top mode puts Tapdeck above everything")
        terminal.notify_launch()             # what happens when any app/terminal is opened
        self.pump(0.3)
        self.assertTrue(top(False), "it steps aside for the app")
        app._regain_top()                     # focus right after launching is ignored (app window still opening)
        self.assertFalse(bool(self.root.attributes("-topmost")))
        app._aside_until = 0                  # later: the user is back in Tapdeck (FocusIn)
        self.root.event_generate("<FocusIn>")
        self.pump(0.2)
        self.assertTrue(top(True), "it takes the top spot back")
        app.s.set("on_top", False)
        app.apply_on_top()
        self.assertTrue(top(False))
        self.assertEqual(self.errors, [])

    def test_terminal_hold_offers_paste_or_copy_and_replace(self):
        from types import SimpleNamespace as NS
        app = self.app
        app.open_terminal()
        self.pump(0.5)
        page = app.current_page
        sent = []
        sess = page.session()
        sess.write = sent.append
        app.root.clipboard_clear()
        app.root.clipboard_append("hello")
        rows = sess.screen.display
        empty = next(y for y, line in enumerate(rows) if not line.strip())
        at = lambda y, x: NS(x=int(4 + (x + .5) * page.cw), y=int(3 + (y + .5) * page.ch))  # noqa: E731
        page._press(at(empty, 10))
        self.pump(0.6)
        self.assertIsNotNone(page._paste_btn)
        self.assertIsNone(page._sel)
        page._drag(NS(x=at(empty, 10).x + 5, y=at(empty, 10).y))       # a finger is never still
        page._release(at(empty, 10))
        self.assertIsNotNone(page._paste_btn, "stays after the finger is up")
        page._paste_btn.command()
        self.assertEqual((sent, page._paste_btn), ([b"hello"], None))
        page._press(at(0, 2))
        self.pump(0.6)
        page._release(at(0, 2))
        self.assertIsNotNone(page._sel)
        self.assertTrue(page._mark_btn.winfo_ismapped() or page._mark_btn.winfo_manager())
        page._replace_mark()                                          # output: nothing is typed
        self.assertEqual((sent, page._sel), ([b"hello"], None))
        page._press(at(empty, 10))
        self.pump(0.6)
        page._press(at(empty, 3))                                     # a tap elsewhere closes Paste
        page._release(at(empty, 3))
        self.assertIsNone(page._paste_btn)

    def test_terminal_exit_closes_tab_and_root_marker(self):
        from tapdeck import term
        if term.pyte is None:
            self.skipTest("pyte not installed")
        app = self.app
        app.open_terminal()
        self.pump(0.6)
        self.assertEqual(len(app.sessions), 1)
        shell = app.sessions[0]
        with shell.lock:                       # the shell becomes root (as after `sudo -i`)
            shell.stream.feed(b"\r\nroot@pocketterm:~# ")
            shell.dirty = True
        self.pump(0.4)
        self.assertTrue(getattr(shell, "is_root", False), "root prompt is detected")
        with shell.lock:                       # Kali's zsh two-line prompt for root
            shell.stream.feed("\r\n┌──(root㉿kali)-[~]\r\n└─# ".encode())
            shell.dirty = True
        self.pump(0.4)
        self.assertTrue(shell.is_root, "Kali zsh root prompt is detected")
        shell.close()                          # like typing `exit`
        self.pump(0.6)
        self.assertEqual(app.sessions, [], "exit closes the shell's tab")
        self.assertNotEqual(app.stack[-1][0], "terminal", "and leaves the terminal page when it was the last tab")
        self.assertEqual(self.errors, [])

    def test_update_runs_in_tapdeck_terminal_even_with_desktop_setting(self):
        from tapdeck import term
        if term.pyte is None:
            self.skipTest("pyte not installed")
        app = self.app
        app.s.set("apps_in", "desktop")
        sess = app.term_new("Update v9", "bash /tmp/x/install.sh", force=True)
        self.pump(0.4)
        self.assertIsNotNone(sess, "forced sessions stay in the Tapdeck terminal")
        self.assertIn(sess, app.sessions)
        app.term_kill(sess)
        self.pump(0.3)
        self.assertFalse(sess.alive)
        self.assertEqual(self.errors, [])

    def _all(self, w):
        out = []
        for c in w.winfo_children():
            out.append(c)
            out += self._all(c)
        return out


if __name__ == "__main__":
    unittest.main()
