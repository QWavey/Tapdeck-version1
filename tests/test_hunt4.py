"""Bugs of the fourth hunt (outside of the command forms, see test_ui_guide.py)."""
import argparse
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tapdeck import guard, pages_pkgs, setupwrap  # noqa: E402

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False


class NoWindowTests(unittest.TestCase):
    def test_no_name_is_used_that_nobody_defines(self):
        """A forgotten import shows only when its line runs, maybe first on the device."""
        import ast
        import builtins
        import glob
        folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tapdeck")
        bad = []
        for path in glob.glob(os.path.join(folder, "*.py")):
            with open(path, encoding="utf-8") as fh:
                nodes = list(ast.walk(ast.parse(fh.read())))
            names = set(dir(builtins)) | {"__file__", "__name__"}
            for n in nodes:
                if isinstance(n, (ast.Import, ast.ImportFrom)):
                    names |= {(a.asname or a.name).split(".")[0] for a in n.names}
                elif isinstance(n, (ast.FunctionDef, ast.ClassDef)):
                    names.add(n.name)
                elif isinstance(n, ast.arg):
                    names.add(n.arg)
                elif isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
                    names.add(n.id)
                elif isinstance(n, ast.ExceptHandler) and n.name:
                    names.add(n.name)
            bad += [f"{os.path.basename(path)}:{n.lineno} {n.id}" for n in nodes
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in names]
        self.assertEqual(bad, [])

    def test_a_setting_that_could_not_be_given_back_is_tried_again(self):
        g = guard.Guard.__new__(guard.Guard)
        g.proc, g.before, g.after, g.inhibit = object(), {"a": ["one"], "b": ["two"]}, [], None
        g._watch = lambda: None
        with mock.patch.object(guard, "run_user", lambda cmd, timeout: (0 if cmd == ["one"] else 124, "")):
            g.give_back(["a", "b"])
        self.assertEqual(g.before, {"b": ["two"]})

    def test_package_lists(self):
        with mock.patch.object(pages_pkgs, "run_user", lambda *a, **k: (124, "")):
            self.assertIsNone(pages_pkgs.upgradable())
        self.assertIn("remove other programs", pages_pkgs.reason("Reading…\nE: Packages need to be removed but remove is disabled.\n"))

    def test_never_locks_an_account_without_a_password(self):
        import getpass
        import subprocess
        from tapdeck import pam
        for out, want in (("kali P 2026-01-01 0 99999 7 -1\n", True), ("kali NP 2026-01-01\n", False), ("kali L 2026-01-01\n", False),
                          ("", True), (OSError(), True)):
            def run(*a, **k):
                if isinstance(out, Exception):
                    raise out
                return SimpleNamespace(stdout=out)
            pam.has_password.cache_clear()
            with mock.patch.object(subprocess, "run", run), mock.patch.object(getpass, "getuser", lambda: "kali"):
                self.assertIs(pam.has_password(), want, repr(out))
        pam.has_password.cache_clear()

    def test_two_quick_presses_of_a_volume_key(self):
        from tapdeck.volume import VolumeBar
        asked = []
        app = SimpleNamespace(ptos=False, bg=lambda fn, cb=None: asked.append(cb) if cb else fn(), audio=mock.Mock())
        bar = VolumeBar(app)
        bar._show = lambda *a: None
        bar.state, bar.at = {"tool": "wpctl", "volume": 0.8, "muted": False}, 0.0       # from long ago
        bar.key("XF86AudioRaiseVolume")
        bar.key("XF86AudioRaiseVolume")
        app.audio.set_volume.assert_not_called()
        asked[0]({"tool": "wpctl", "volume": 0.2, "muted": False})
        app.audio.set_volume.assert_called_once()
        self.assertAlmostEqual(app.audio.set_volume.call_args[0][1], 0.3)

    def test_a_card_in_monitor_mode_does_not_hide_the_other(self):
        from tapdeck import sysinfo

        def essid(card):
            if card == "wlan0":
                raise OSError("not supported")
            return "HomeNet"
        with mock.patch.object(sysinfo.glob, "glob", lambda p: ["/sys/class/net/wlan0/wireless", "/sys/class/net/wlan1/wireless"]), \
                mock.patch.object(sysinfo, "_essid", essid), mock.patch.object(sysinfo, "_ssid_from_tools") as tools:
            self.assertEqual(sysinfo.wifi_ssid(), "HomeNet")
            tools.assert_not_called()

    def test_second_network_service(self):
        for enabled, active, state, word in (("masked", "inactive", "ok", "off"), ("disabled", "inactive", "ok", "off"),
                                             ("disabled", "active", "warn", "running"), ("enabled", "inactive", "warn", "enabled")):
            def run(argv, **k):
                return {"is-enabled": enabled, "is-active": active}.get(argv[1], "")
            with mock.patch.object(setupwrap, "_run", run):
                got = next(c for c in setupwrap.checks() if c[1] == "Second network service")
            self.assertEqual(got[0], state, (enabled, active))
            self.assertIn(word, got[2])


@unittest.skipUnless(os.name == "posix", "needs bash and Linux tools")
class KeyTests(unittest.TestCase):
    """The repair for Kali's signing key takes nothing but Kali's keys."""
    KALI = "827C8569F2518CC677FECA1AED65462EC8D5E4C5"

    def run_with(self, prints, loads=True):
        import subprocess
        from tapdeck.pages_conn import KEY_SCRIPT
        with tempfile.TemporaryDirectory() as d:
            listing = "".join(f"pub:-:4096:1:X:1:::-:::scESC::::::23::0:\nfpr:::::::::{f}:\nsub:-:4096:1:Y:1::::::e::::::23:\nfpr:::::::::SUB{n}:\n"
                              for n, f in enumerate(prints))
            for name, text in (("wget", 'while [ "$1" != -O ]; do shift; done; echo data > "$2"' if loads else "exit 4"),
                               ("gpg", f"cat <<'X'\n{listing}X")):
                with open(os.path.join(d, name), "w") as fh:
                    fh.write("#!/bin/bash\n" + text + "\n")
                os.chmod(os.path.join(d, name), 0o755)
            target = os.path.join(d, "ring.gpg")
            r = subprocess.run(["bash", "-c", KEY_SCRIPT], capture_output=True, text=True,
                               env=dict(os.environ, PATH=d + ":" + os.environ["PATH"], TAPDECK_KEYRING=target))
            return r.returncode, r.stdout, os.path.exists(target)

    def test_only_known_keys(self):
        self.assertEqual(self.run_with([self.KALI]), (0, "", True))
        self.assertEqual(self.run_with([self.KALI, "44C6513A8E4FB3D30875F758ED444FF07D8D0BF6"]), (0, "", True))
        for prints in (["A" * 40], [self.KALI, "A" * 40], []):
            rc, said, there = self.run_with(prints)
            self.assertEqual((rc, there), (1, False), prints)
            self.assertIn("Nothing was changed", said)
        self.assertEqual(self.run_with([self.KALI], loads=False)[::2], (1, False))


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class WindowBugTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.TemporaryDirectory()
        os.environ["XDG_CONFIG_HOME"] = self.cfg.name
        from tapdeck.app import Tapdeck
        self.root = tk.Tk()
        self.errors = []
        self.root.report_callback_exception = lambda *a: self.errors.append(a[1])
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.app._hotplug = lambda *a: None
        self.pump(0.8)
        self.app.s.set("welcomed", True)
        self.app.close_overlay()

    def tearDown(self):
        self.app.shutdown()
        self.cfg.cleanup()
        self.assertEqual(self.errors, [])

    def pump(self, s):
        self.root.after(int(s * 1000), self.root.quit)
        self.root.mainloop()

    def until(self, ok, what, seconds=30):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if ok():
                return
            self.pump(0.05)
        self.fail("never: " + what)

    def test_restart_key_leaves_the_lock_alone(self):
        app = self.app
        with mock.patch.object(app, "_restart") as again:
            app.cover.lock_now()
            self.pump(0.3)
            for seq in ("<Control-Alt-r>",):
                self.root.event_generate(seq)
            again.assert_not_called()
            app.cover.unlock()

    def test_the_night_counts_for_the_password(self):
        from tapdeck import cover
        app = self.app
        app.s.set("saver_lock", True)
        app.cover.show_saver()
        with mock.patch.object(cover, "awake_clock", lambda: app.cover.since + 8 * 3600):
            self.assertTrue(app.cover.will_lock())
        app.cover.wake()

    def test_a_row_drawn_too_early_keeps_its_height(self):
        from tapdeck.ui import Row
        app = self.app
        box = app.scroll().inner
        r = Row(box, app.pal, "python3", "pid 1234 · kali · mem 1.2%", font=app.f_bold, small=app.f_small, height=56, width=500)
        r.pack(fill="x")
        r.redraw()
        self.assertEqual(int(r["height"]), 56)
        self.until(lambda: r.winfo_width() > 100, "laid out")
        self.assertLess(r.winfo_height(), 70)
        long = Row(box, app.pal, "Name", "a long text " * 20, font=app.f_bold, small=app.f_small, height=56, width=500)
        long.pack(fill="x")
        self.until(lambda: long.winfo_height() > 70, "a text of several lines still gets its room")

    def test_keys_reach_a_cover_that_opens_right_after_going_back(self):
        app = self.app
        app._aside = app._aside_cover = True
        app._aside_until = time.monotonic() + 2
        app.cover.show_prompt()
        self.assertTrue(app.cover.was_aside, "the app behind is remembered")
        e = SimpleNamespace(widget=app.cover.prompt, keysym="Escape", char="", state=0, time=0)
        self.assertNotEqual(app._key_sound(e), "break")
        app.cover.close_prompt()

    def test_lock_screen_follows_a_turned_screen(self):
        app = self.app
        shape = [False]
        with mock.patch.object(app, "tall", lambda: shape[0]):
            app.cover.lock_now()
            self.until(lambda: app.cover.win.winfo_width() > 100, "there")
            first = app.cover.win
            shape[0] = True
            first.event_generate("<Configure>", width=300, height=600)
            self.until(lambda: app.cover.win is not first, "drawn anew for the upright screen")
            self.assertEqual((app.cover.mode, app.cover.locked), ("lock", True))
            self.pump(0.3)
        app.cover.unlock()

    def test_rests_while_nobody_looks(self):
        from tapdeck import ui
        app = self.app
        self.assertFalse(ui.resting())
        with mock.patch.object(app, "_want_full", True):
            app._focused = False                             # behind an app you went to with Alt+Tab
            self.assertTrue(ui.resting())
            app.s.set("on_top", True)
            self.assertFalse(ui.resting(), "on top it stays visible")
            app.s.set("on_top", False)
            with mock.patch.object(app, "_back_again") as fresh:
                app._regain_top()
            fresh.assert_called_once_with()
        app._saver_on = True
        app.go("terminal")
        page = app.current_page
        with mock.patch.object(page, "_draw") as draw:
            page.session().dirty = True
            page._loop()
            draw.assert_not_called()
            app._saver_on = False
            page._loop()
            draw.assert_called()

    def test_kde_does_not_raise_the_wrong_window(self):
        app, did = self.app, []
        with mock.patch.object(app, "windows", SimpleNamespace(activate=lambda w: did.append(w["id"]))), \
                mock.patch.object(app, "bg", lambda fn, cb=None: fn()):
            for ids in (["k:1", "k:2"], ["k:1"], ["x:7", "x:8"]):
                app._aside = app._aside_cover = True
                app.cover._hand_over(([{"id": i, "minimized": False} for i in ids], ""))
        self.assertEqual(did, ["k:1", "x:7"])

    def test_a_page_with_a_bug_does_not_stay_on_top(self):
        app = self.app
        app.go("home", reset=True)
        self.pump(0.3)

        def broken():
            raise ValueError("bug")
        app.page_broken = broken
        with self.assertRaises(ValueError):
            app.go("broken")
        self.assertEqual([p for p, _ in app.stack], ["home"])
        self.pump(0.3)
        app.go("sys_about")
        self.until(lambda: len(app.stage.winfo_children()) == 1, "only the new page is left")
        self.assertEqual(app.stack[-1][0], "sys_about")

    def test_swipe_that_ends_on_a_banner(self):
        from tapdeck.ui import Pressable
        app, did = self.app, []
        app.notify("Installed", "Restart", lambda: did.append(1), seconds=30)
        self.until(lambda: app._banner.winfo_y() > 0, "it slid in")
        b = next(w for w in app._banner.winfo_children() if hasattr(w, "command"))
        e = SimpleNamespace(x_root=b.winfo_rootx() + 5, y_root=b.winfo_rooty() + 5)
        with mock.patch.object(app.root, "winfo_containing", lambda x, y: b):
            Pressable.gestures.dragging = True
            app.banner_tap(e)
            self.assertEqual((did, bool(app._banner.winfo_exists())), ([], True))
            Pressable.gestures.dragging = False
            app.banner_tap(e)
        self.assertEqual(did, [1])

    def test_power_off_knows_about_other_installs(self):
        app, scripts = self.app, []
        app.as_root = lambda reason, script, done, on_cancel=None, then=None, **k: then()
        app.root_runner = SimpleNamespace(run=lambda script, on_done=None, **k: scripts.append((script, on_done)))
        self.assertFalse(app.update_running())
        app._root_work("change the boot picture", "x", lambda rc, out: None)
        self.assertTrue(app.update_running())
        app.go("update")
        app.current_page.start("update")
        self.assertEqual(len(scripts), 1, "no second install beside it")
        scripts[0][1](0, "")
        self.assertFalse(app.update_running())

    def test_packages_page(self):
        app = self.app
        app.pkg_backend = SimpleNamespace(upgradable=lambda: None)
        app.go("packages")
        page = app.current_page
        self.until(lambda: "could not be read" in page.info.cget("text"), "says so")
        app.go("packages", items=[("curl", "2", "1")])
        with mock.patch.object(app, "confirm", lambda *a, **k: a[3]()):
            app.current_page._all()
        self.assertIn(("packages", {}), app.stack, "Back reads the list anew")

    def test_choosing_a_terminal_stays_where_you_are(self):
        from tapdeck import terminal
        with mock.patch.object(terminal, "installed_terminals", lambda: ["xterm", "konsole"]):
            self.app.go("sys_term")
        body = self.app.body
        from tapdeck.ui import Row

        def rows(w):
            for c in w.winfo_children():
                if isinstance(c, Row):
                    yield c
                yield from rows(c)
        r = {x.title: x for x in rows(body)}
        r["konsole"].command()
        self.assertIs(self.app.body, body)
        self.assertEqual((self.app.s["terminal"], r["konsole"].hot, r["Automatic"].hot), ("konsole", True, False))


if __name__ == "__main__":
    unittest.main()
