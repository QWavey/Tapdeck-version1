"""Pages in preview mode: search, reset, monitor, rotation, long names, and taps that come too late.
Skipped where Tk has no display."""
import argparse
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import press  # noqa: E402

try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))
except ImportError:
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class PageTests(unittest.TestCase):
    """One window for all tests: opening one costs seconds."""

    @classmethod
    def setUpClass(cls):
        cls.cfg = tempfile.TemporaryDirectory()
        os.environ["XDG_CONFIG_HOME"] = cls.cfg.name
        from tapdeck.app import Tapdeck
        cls.root = tk.Tk()
        cls.errors = []
        cls.root.report_callback_exception = lambda *a: cls.errors.append(a[1])
        cls.app = Tapdeck(cls.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        cls.pump(0.8)
        cls.app.s.set("welcomed", True)

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        cls.cfg.cleanup()

    def setUp(self):
        self.errors.clear()
        self.app.close_overlay()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    @classmethod
    def pump(cls, seconds):
        cls.root.after(int(seconds * 1000), cls.root.quit)
        cls.root.mainloop()

    def wait(self, cond, seconds=5.0):
        for _ in range(int(seconds / 0.05)):
            if cond():
                return
            self.pump(0.05)
        self.fail("did not happen in time")

    def all(self, w=None):
        out = []
        for c in (w or self.app.body).winfo_children():
            out += [c] + self.all(c)
        return out

    def rows(self):
        from tapdeck.ui import Row
        return [w for w in self.all() if isinstance(w, Row)]

    def text_of(self, canvas):
        return [canvas.itemcget(i, "text") for i in canvas.find_all() if canvas.type(i) == "text"]

    # ------------------------------------------------------------ search
    def search(self, text, files):
        """Search page whose file index arrives only when the returned function is called."""
        app = self.app
        self.arrive = None

        def bg(fn, done=None):
            self.arrive = lambda: done(files)
        with mock.patch.object(app, "bg", bg):
            app.go("search", initial=text, direction=0)
        self.pump(0.1)
        return next(w for w in self.all() if isinstance(w, tk.Entry))

    def labels(self):
        return [w.cget("text") for w in self.all() if isinstance(w, tk.Label)]

    def test_search_files_and_enter(self):
        app = self.app
        entry = self.search("zqreport", [("zqreport.pdf", "/home/kali/zqreport.pdf")])
        self.assertIn("No match.", self.labels())
        self.arrive()
        self.assertNotIn("No match.", self.labels())
        self.assertEqual([r.title for r in self.rows()], ["zqreport.pdf"])
        opened = []
        with mock.patch.object(app, "_open_found", opened.append):
            entry.focus_force()
            entry.event_generate("<Return>")
        self.assertEqual(opened, ["/home/kali/zqreport.pdf"])

    def test_search_enter_opens_a_setting_when_no_app_matches(self):
        app = self.app
        entry = self.search("hotspot", [])
        ran = []
        with mock.patch.object(app, "run_action", ran.append):
            entry.focus_force()
            entry.event_generate("<Return>")
        self.assertEqual([a[1] for a in ran], ["Hotspot"])

    def test_search_arrow_keys_walk_the_results(self):
        app = self.app
        entry = self.search("re", [("report.txt", "/home/kali/report.txt")])
        press(entry, "Down")
        press(entry, "Down")
        rows = self.rows()
        self.assertIs(app.keynav.focus, rows[1])
        self.arrive()                                       # the file index: nothing jumps
        self.assertIs(app.keynav.focus, rows[1])
        self.assertTrue(rows[1].winfo_exists())
        self.assertEqual(self.rows()[-1].title, "report.txt")
        fired = []
        rows[1].command = lambda: fired.append(1)
        press(entry, "Return")
        self.pump(0.2)
        self.assertEqual(fired, [1])
        press(entry, "Up")
        press(entry, "Up")
        self.assertIsNone(app.keynav.focus, "above the first result is the text again")

    # ------------------------------------------------------------ settings
    def test_reset_applies_to_what_runs(self):
        app, calls = self.app, []
        app.s.set("on_top", True)
        with mock.patch.object(app, "apply_settings", lambda: calls.append(app.s["on_top"]), create=True):
            app._reset()
        self.assertEqual(calls, [False], "called once, with the new values")

    def test_reset_gives_the_desktop_its_things_back(self):
        app, on = self.app, []
        for before, after in (("user", "on_top"), ("on_top", "on_top"), ("off", ""), ("", "")):
            app.s.set("kiosk", before)
            app.s.set("osk_disabled", ["gnome"])
            with mock.patch.object(app, "apply_settings"), mock.patch.object(app, "set_system_osk", on.append):
                app._reset()
            self.assertEqual(app.s["kiosk"], after)         # ("on_top": goes with on-top mode, which is off now)
        self.assertEqual(on, [True] * 4)
        app.s.set("osk_disabled", [])
        app.s.set("kiosk", "")

    def switch(self, title):
        from tapdeck.ui import SwitchRow
        return next(w for w in self.all() if isinstance(w, SwitchRow) and w.title.cget("text") == title)

    def test_look_page_tells_the_truth(self):
        from tapdeck import osk
        app, said, now = self.app, [], lambda fn, done=None: done and done(fn())
        app.go("home", direction=0)
        with mock.patch.object(app, "preview", False), mock.patch.object(app, "bg", now), \
                mock.patch.object(app, "toast", said.append), mock.patch.object(app, "apply_on_top"):
            with mock.patch.object(osk, "detect", lambda: []):
                app.go("sys_look", direction=0)
            row = self.switch("System on-screen keyboard")
            self.assertFalse(row.switch.value, "there is none")
            row.switch._toggle()
            self.assertFalse(row.switch.value)
            self.assertIn("not turned off by Tapdeck", said.pop())
            app.s.set("osk_disabled", ["gnome"])
            with mock.patch.object(osk, "detect", lambda: ["gnome"]):
                app.go("sys_look", direction=0)
            self.assertTrue(self.switch("System on-screen keyboard").switch.value, "somebody switched it on again")
            app.s.set("osk_disabled", [])
            from tapdeck.ui import Segmented
            full = next(w for w in self.all() if isinstance(w, Segmented) and "Window" in [b.text for _, b in w.btns])
            full._pick("off")
            self.assertEqual(said, [])
            app.s.set("on_top", True)
            full._pick("auto")
            full._pick("off")
            self.assertIn("always full screen", said.pop())
            app.s.set("on_top", False)
            app.s.set("fullscreen", "auto")
        with mock.patch.object(app, "_want_full", True):
            app._apply_cursor()
            self.assertEqual(str(self.root["cursor"]), "none")
            self.switch("Hide the mouse pointer in full screen").switch._toggle()
            self.assertEqual((str(self.root["cursor"]), app.s["hide_cursor"]), ("", False))
        app.s.set("hide_cursor", True)
        app._apply_cursor()

    def test_display_page_follows_what_worked(self):
        app, said, now = self.app, [], lambda fn, done=None: done and done(fn())
        level = {"mode": "backlight", "value": 0.4, "detail": ""}
        scr = NS(status=lambda how="auto": dict(level), rotation=lambda: {"how": None, "output": None, "value": "normal"},
                 blanking=lambda: {"supported": True, "seconds": 0}, set_blanking=lambda s: (s != 300, "xset failed"),
                 set_level=lambda mode, v: (False, "", "root script"))
        secs = app.s["saver_secs"]
        app.s.set("saver_secs", 0)
        cancel = lambda why, script, done, on_cancel=None: on_cancel()  # noqa: E731
        with mock.patch.object(app, "bg", now), mock.patch.object(app, "toast", said.append), \
                mock.patch.object(app, "screen", scr), mock.patch.object(app, "as_root", cancel):
            app.go("display", direction=0)
            page = app.current_page
            keep = lambda: self.switch("Keep screen on").switch.value  # noqa: E731
            self.assertTrue(keep())
            page.adv.toggle(animate=False)
            page._blank(600)
            self.assertEqual((keep(), page.adv.is_open), (False, True))
            page._blank(300)
            self.assertEqual((page.blank["seconds"], said[-1]), (600, "xset failed"))
            page._bright(0.9, True)
            self.assertEqual(page.bri["value"], 0.4, "the password was cancelled: as bright as before")
            app.as_root = lambda why, script, done, on_cancel=None: done(1, "no such device")
            page._bright(0.9, True)
            self.assertEqual((page.bri["value"], said[-1]), (0.4, "no such device"))
            with mock.patch.object(app, "can_check_password", lambda: False):
                app.go("display", direction=0)
            self.assertTrue(self.switch("Ask for the password afterwards").switch.disabled)
        app.s.set("saver_secs", secs)

    def test_hotspot_belongs_to_one_adapter(self):
        from tapdeck.net import HOTSPOT
        app = self.app
        wifi = [{"name": n, "mode": "managed", "monitor_ok": False, "state": "connected", "connection": c, "ssid": c,
                 "channel": "6", "ip": None, "signal": 80} for n, c in (("wlan0", "HomeNet"), ("wlan1", HOTSPOT))]
        app.go("wifi", direction=0)
        page = app.current_page
        page.st = {"nm": True, "radio": True, "wifi": wifi, "ethernet": [],
                   "hotspot": {"exists": True, "active": True, "ssid": "Mine"}}
        for iface, sub in (("wlan0", "on, from the other adapter"), ("wlan1", 'sharing "Mine" from wlan1')):
            page.iface = iface
            page.render()
            self.assertEqual((page.hs_row.sub.cget("text"), page.hs_row.switch.value), (sub, True))
            labels = [w.cget("text") for w in self.all() if isinstance(w, tk.Label)]
            self.assertEqual('Hotspot "Mine" is on' in labels, iface == "wlan1")

    def test_keep_cool_only_where_it_does_something(self):
        from tapdeck import cool
        app = self.app
        with mock.patch.object(cool, "settings", lambda: {}), mock.patch.object(app, "preview", False), \
                mock.patch.object(app, "bg"):
            app.go("monitor", direction=0)
            with self.assertRaises(StopIteration):
                self.switch("Keep cool")
        app.go("home", direction=0)

    def test_updates_install_by_themselves_without_the_check_notices(self):
        from tapdeck import selfupdate
        app, did = self.app, []
        now = lambda fn, done=None: done(fn())  # noqa: E731
        with mock.patch.object(app, "preview", False), mock.patch.object(app, "bg", now), mock.patch.object(app, "online", lambda: True), \
                mock.patch.object(app.root, "after"), mock.patch.object(app, "notify", lambda *a, **k: did.append("notice")), \
                mock.patch.object(app, "_auto_install", did.append), \
                mock.patch("tapdeck.privileged.run_user", lambda *a, **k: (0, "")), \
                mock.patch.object(selfupdate, "latest_release", lambda t: {"tag": "v99.0"}):
            for check, install, want in ((True, False, ["notice"]), (True, True, ["v99.0"]), (False, True, ["v99.0"]), (False, False, [])):
                del did[:]
                app.s.set("auto_update", check)
                app.s.set("auto_install", install)
                app._auto_update_tick()
                self.assertEqual(did, want, (check, install))
        app.s.set("auto_update", True)

    def test_autostart_failure_is_told_and_switches_go_back(self):
        app, said = self.app, []
        from tapdeck import autostart
        app.s.set("on_top", False)
        app.go("sys_startup", direction=0)
        with mock.patch.object(app, "preview", False), mock.patch.object(app, "toast", said.append), \
                mock.patch.object(autostart, "set_enabled", lambda on: (False, "disk full")), \
                mock.patch.object(autostart, "enabled", lambda: False):
            app._kiosk_all()
            self.assertEqual((said, app.s["on_top"]), (["disk full"], False))
            app._login_row.switch._toggle()
            self.assertFalse(app._login_row.switch.value)

    def test_edge_swipe_error_text(self):
        app, said = self.app, []
        app._edge_row = NS(switch=NS(winfo_exists=lambda: True, set=said.append))
        with mock.patch.object(app, "preview", False), mock.patch.object(app, "toast", said.append), \
                mock.patch.object(app, "bg", lambda fn, done: done((False, "No space left", False))):
            app._edge_block(True)
        self.assertEqual(said, [False, "No space left"])

    def test_screenshot_install_button_names_the_package(self):
        app, acts = self.app, []
        msg = ("No screenshot tool found, and python3-gi is missing (sudo apt install python3-gi). "
               "Install one: sudo apt install scrot")
        with mock.patch.object(app, "preview", False), mock.patch.object(app.root, "after", lambda ms, fn: fn()), \
                mock.patch.object(app, "bg", lambda fn, done: done((False, msg))), \
                mock.patch.object(app, "sheet", lambda t, s, a, **k: acts.extend(a)):
            app.take_screenshot()
        self.assertEqual([a[0] for a in acts], ["Install python3-gi"])

    def test_power_off_warns_while_an_update_runs(self):
        app, asked = self.app, []
        with mock.patch.object(app, "confirm", lambda title, text, *a, **k: asked.append(text)):
            app._confirm_power("Reboot", "reboot")
            for kind in ("update", "check"):
                app.update_job = NS(state="running", kind=kind, progress=0.5)
                app._confirm_power("Reboot", "reboot")
            app.update_job = None
            app._missing_job = NS(state="running")                       # extras of an app
            app._confirm_power("Reboot", "reboot")
            app._missing_job, app.pkg_installs = NS(state="done"), NS(running=True)      # Update → Packages
            app._confirm_power("Reboot", "reboot")
            app.pkg_installs = None
            app._confirm_power("Reboot", "reboot")
        self.assertEqual(["still running" in t for t in asked], [False, True, False, True, True, False])

    def test_installs_from_before_a_restart_count_too(self):
        from tapdeck import updater
        with mock.patch.object(self.app, "preview", False), mock.patch.object(updater, "running", lambda: "check"):
            self.assertFalse(self.app.update_running())
            with mock.patch.object(updater, "installing", lambda: True):
                self.assertTrue(self.app.update_running())

    def test_power_button_asks_while_something_is_installed(self):
        app, done = self.app, []
        app.s.set("power_button", "poweroff")
        self.addCleanup(app.s.set, "power_button", "ask")
        with mock.patch.object(app, "_power", done.append):
            app._missing_job = NS(state="running")
            app.cover.power_pressed()
            self.assertIsNotNone(app.cover.prompt)
            self.assertTrue(any("being installed" in w.cget("text") for w in self.all(app.cover.prompt) if isinstance(w, tk.Label)))
            app.cover.close_prompt()
            app._missing_job = None
            self.assertEqual(done, [])
            app.cover.power_pressed()
        self.assertEqual(done, ["poweroff"])

    def test_closing_tapdeck_asks_while_files_are_copied(self):
        app, asked, did = self.app, [], []
        self.addCleanup(setattr, app, "paste_busy", False)
        with mock.patch.object(app, "_restart", lambda: did.append("restart")), \
                mock.patch.object(app, "shutdown", lambda: did.append("quit")), \
                mock.patch.object(app, "confirm", lambda title, text, *a, **k: asked.append((title, "being copied" in text))):
            app.go("sys_power", direction=0)
            rows = {r.title: r for r in self.rows()}
            for app.paste_busy in (False, True):
                for name in ("Restart Tapdeck", "Quit Tapdeck", "Log out"):
                    rows[name].command()
        self.assertEqual(did, ["restart", "quit"])
        self.assertEqual(asked, [("Log out?", False), ("Restart Tapdeck?", True), ("Quit Tapdeck?", True), ("Log out?", True)])

    # ------------------------------------------------------------ restart after an update
    def countdown(self):
        """Opens the question of the automatic restart. Returns tick(n): n seconds pass, the title after them."""
        app, real, ticks = self.app, self.app.root.after, []
        patch = mock.patch.object(app.root, "after", lambda ms, fn=None, *a: ticks.append(fn) if ms == 1000 and
                                  getattr(fn, "__name__", "") == "tick" else real(ms, fn, *a))
        patch.start()
        self.addCleanup(patch.stop)
        app.s.set("upd_reboot", True)
        self.addCleanup(app.s.set, "upd_reboot", False)
        app._focused = True                      # (the test window may not get the focus)
        app._needs_reboot()

        def tick(n=1):
            for _ in range(n):
                ticks.pop()()
            return next(w.cget("text") for w in self.all(app.overlay) if isinstance(w, tk.Label)) if app.overlay else None
        return tick

    def test_countdown_waits_until_somebody_can_see_it(self):
        app, done = self.app, []
        with mock.patch.object(app, "_power", done.append):
            tick = self.countdown()
            self.assertEqual(tick(5), "Rebooting in 25 s")
            for thing, name, away in ((app, "_aside", True), (app.cover, "was_aside", True), (app, "_focused", False)):
                with mock.patch.object(thing, name, away, create=True):
                    self.assertEqual(tick(40), "Rebooting in 30 s", name)
            with mock.patch.object(app, "_saver_on", True, create=True):     # the saver alone, with no app behind it
                self.assertEqual(tick(29), "Rebooting in 1 s")
                self.assertEqual(done, [])
                tick()
        self.assertEqual(done, ["reboot"])

    def test_countdown_waits_for_copies_and_installs(self):
        app, done = self.app, []
        self.addCleanup(setattr, app, "paste_busy", False)
        with mock.patch.object(app, "_power", done.append):
            tick = self.countdown()
            app.paste_busy = True
            self.assertEqual(tick(40), "Rebooting when the copy is done")
            app.paste_busy, app._missing_job = False, NS(state="running")
            self.assertEqual(tick(40), "Rebooting when the install is done")
            app._missing_job = None
            self.assertEqual(tick(), "Rebooting in 29 s")
            tick(29)
        self.assertEqual(done, ["reboot"])

    def test_restart_banner_asks_first(self):
        app, acts, asked = self.app, [], []
        with mock.patch.object(app, "notify", lambda text, label=None, action=None, seconds=0: acts.append(action)), \
                mock.patch.object(app, "_power", lambda what: self.fail("at once")), \
                mock.patch.object(app, "confirm", lambda title, *a, **k: asked.append(title)):
            app._needs_reboot()
            acts[0]()
        self.assertEqual(asked, ["Reboot?"])

    def test_command_list_follows_the_switches(self):
        app = self.app
        app.go("update", direction=0)
        page = app.current_page
        shown = lambda: [w.cget("text").split("  ")[1] for w in page.cmds.winfo_children()]
        body = tk.Frame(page.box)
        page._advanced(body)
        from tapdeck.pages_conn import chain
        from tapdeck.ui import SwitchRow
        before = shown()
        for row in [w for w in body.winfo_children() if isinstance(w, SwitchRow)][:4]:
            row.switch._toggle()
            self.assertEqual(shown(), chain(app.s))
            self.assertNotEqual(shown(), before)
            row.switch._toggle()
        self.assertEqual(shown(), before)

    # ------------------------------------------------------------ monitor
    def test_monitor_rests_and_keeps_its_rows(self):
        from tapdeck.ui import Expander
        app = self.app
        app.go("monitor", direction=0)
        self.wait(lambda: any(isinstance(w, Expander) for w in self.all()))
        ex = next(w for w in self.all() if isinstance(w, Expander))
        page = ex.build.__self__
        self.wait(lambda: page.sampler is not None and page.fan_lbl is not None)
        ex.toggle(animate=False)
        self.wait(lambda: page.adv["rows"])
        first = list(page.adv["rows"])
        procs = [{"pid": 9, "user": "kali", "cpu": 50.0, "mem": 1.0, "name": "hashcat"}] + app.monitor.procs[:2]
        first[0].pressed = True
        page._show_procs(procs)
        self.assertNotEqual(first[0].title, "hashcat", "not while a finger is on a row")
        first[0].pressed = False
        page._show_procs(procs)
        self.assertEqual(page.adv["rows"], first[:3])
        self.assertEqual((first[0].title, first[0].right_text), ("hashcat", "50% cpu"))
        # drawer closed: the hidden part is not drawn
        ex.toggle(animate=False)
        self.pump(0.1)
        with mock.patch.object(page, "_adv_update") as upd:
            page._show(page.sampler.sample())
            self.assertFalse(upd.called)
        # away: nothing is read
        reads = []
        with mock.patch.object(app, "is_away", lambda: True), mock.patch.object(app, "bg", lambda *a: reads.append(a)):
            page._tick()
            page._fan_tick()
        self.assertEqual(reads, [])

    def test_fan_is_polled_by_one_timer(self):
        from tapdeck.pages_extra import MonitorPage
        jobs, stopped = [], []
        root = NS(after=lambda ms, fn: jobs.append(fn) or len(jobs), after_cancel=stopped.append)
        page = NS(alive=lambda: True, app=NS(root=root, pal={}), fan_lbl=mock.Mock(), _fan_job=None, _fan_tick=None)
        st = {"present": True, "rpm": 0, "level": 0, "max": 4, "percent": 0, "profile": "auto"}
        for _ in range(3):
            MonitorPage._fan_show(page, st)
        self.assertEqual((len(jobs), stopped), (3, [1, 2]))

    # ------------------------------------------------------------ rotation
    def rotation_page(self):
        from tapdeck.pages_extra import DisplayPage
        app = self.app
        app.go("display", direction=0)
        page = DisplayPage.__new__(DisplayPage)
        page.app, page.alive, page.render = app, lambda: True, mock.Mock()
        page.rot = {"how": "xrandr", "output": "DPI-1", "value": "normal"}
        page.rot_seg = mock.Mock()
        return page

    def test_failed_rotation_and_failed_way_back(self):
        app, said = self.app, []
        page = self.rotation_page()
        now = lambda fn, done: done(fn())                                     # noqa: E731
        with mock.patch.object(app, "bg", now), mock.patch.object(app, "toast", said.append), \
                mock.patch.object(app.screen, "set_rotation", lambda i, v: (False, "xrandr failed")):
            page._rotate("left")
            page.rot_seg.set_value.assert_called_with("normal")
            page.rot["value"], page._revert_old = "left", "normal"
            page._revert()
        self.assertEqual(page.rot["value"], "left", "the picture is still turned")
        self.assertEqual(said, ["xrandr failed", "xrandr failed"])

    def test_rotation_turns_back_when_another_window_takes_over(self):
        app = self.app
        page = self.rotation_page()
        page._revert = mock.Mock()
        page._ask_keep("normal")
        app.sheet("Something else", "", [])
        self.wait(lambda: page._revert.called, 3)

    def test_kept_rotation_is_set_again_at_start(self):
        app, done = self.app, []
        page = self.rotation_page()
        page.rot["value"] = "left"
        scr = NS(rotation=lambda: {"how": "xrandr", "output": "DPI-1", "value": "normal"},
                 set_rotation=lambda i, v: (done.append((i["output"], v)), (True, ""))[1])
        with mock.patch.object(app, "preview", False), mock.patch.object(app, "screen", scr), \
                mock.patch.object(app, "bg", lambda fn, cb: cb(fn())), mock.patch.object(app, "_geometry") as geo:
            app.restore_rotation()
            self.assertEqual(done, [], "nothing was kept yet")
            page._kept()
            app.restore_rotation()
        self.assertEqual((done, geo.call_count), ([("DPI-1", "left")], 1))
        app.s.set("rotation", "")

    # ------------------------------------------------------------ widgets
    def test_long_names_end_with_dots(self):
        from tapdeck.ui import Row, Tile
        app = self.app
        app.go("home", direction=0)
        name = "a-very-long-download-name-" * 5 + ".tar.gz"
        r = Row(app.body, app.pal, name, "sub", font=app.f_bold, small=app.f_small, right_text="12 MB")
        r.place(x=0, y=0, width=600, height=60)
        t = Tile(app.body, app.pal, "wifi", "Wi-Fi", "A-network-with-a-32-letter-name", font=app.f_tile, small=app.f_small)
        t.place(x=0, y=70, width=147, height=140)
        self.root.update()
        title = self.text_of(r)[0]
        self.assertTrue(title.endswith("…"), title)
        self.assertEqual(r.title, name, "the full name stays known")
        x0, _, x1, _ = r.bbox(next(i for i in r.find_all() if r.type(i) == "text"))
        self.assertLess(x1, 600 - 34)
        self.assertTrue(self.text_of(t)[1].endswith("…"))

    def test_switch_row_ignores_a_finger_that_slid_off(self):
        from tapdeck.ui import SwitchRow
        app, got = self.app, []
        app.go("home", direction=0)
        row = SwitchRow(app.body, app.pal, "Title", "sub", False, got.append, font=app.f_bold, small=app.f_small)
        row.place(x=0, y=0, width=500)
        self.root.update()
        x, y = row.winfo_rootx() + 30, row.winfo_rooty()
        row._row_tap(NS(x_root=x, y_root=y + 200))
        self.assertEqual(got, [])
        row._row_tap(NS(x_root=x, y_root=y + 20))
        self.assertEqual(got, [True])

    def test_late_taps_on_a_page_that_leaves(self):
        from tapdeck.ui import Button, Pressable
        app, got = self.app, []
        app.go("home", direction=0)
        b = Button(app.body, app.pal, "Open", command=lambda: got.append("tap"), on_long=lambda: got.append("long"))
        b.pressed = True
        Pressable.leaving = str(app.body)
        b._fire()
        b._fire_long()
        self.assertEqual(got, [])
        Pressable.leaving = None
        b._fire()
        self.assertEqual(got, ["tap"])
        b.destroy()
        b._fire_long()                              # held while its page was replaced
        self.assertEqual(got, ["tap"])

    def test_finger_that_rests_does_not_throw_the_list(self):
        from tapdeck.ui import Pressable
        g, thrown = Pressable.gestures, []
        area = NS(fling=thrown.append)
        for rest, want in ((20, 1), (300, 1)):       # lifted at once: thrown; after a rest: not again
            g.start, g.dragging, g.sheeting, g.area, g.vel, g.t_last = (0, 0), True, False, area, 1.0, 1000
            g._release(NS(time=1000 + rest, y_root=0))
            self.assertEqual(len(thrown), want)
        g.dragging, g.area = False, None

    def test_progress_bar_stands_still(self):
        from tapdeck.ui import ProgressBar
        app = self.app
        awake = mock.patch("tapdeck.ui.resting", lambda *a: False)      # (another test's window may be in front)
        awake.start()
        self.addCleanup(awake.stop)
        app.go("home", direction=0)
        bar = ProgressBar(app.body, app.pal)
        bar.place(x=0, y=0, width=300)
        bar.set(0.5)
        self.wait(lambda: bar._job is None)
        with mock.patch.object(bar, "_draw") as draw:
            self.pump(0.2)
            self.assertFalse(draw.called, "nothing moves, nothing is drawn")
        bar.set(0.6)
        self.assertIsNotNone(bar._job)
        self.wait(lambda: bar._job is None)
        self.assertAlmostEqual(bar.shown, 0.6, places=2)

    def test_terminal_log_fits_the_screen(self):
        from tapdeck.pages_diag import DiagPage
        app = self.app
        home = tempfile.mkdtemp()
        os.makedirs(os.path.join(home, ".cache", "tapdeck"))
        with open(os.path.join(home, ".cache", "tapdeck", "terminal.log"), "w", encoding="utf-8") as fh:
            fh.write("Traceback: something went wrong here\n" * 200)
        with mock.patch("os.path.expanduser", lambda p: home):
            DiagPage._log(NS(app=app))
        box = app.overlay.winfo_children()[0]
        for _ in range(100):                                  # it slides in, on a busy computer slowly
            self.pump(0.1)
            if box.winfo_height() > 1 and box.winfo_y() + box.winfo_height() <= app.root.winfo_height() + 1:
                break
        self.assertGreaterEqual(box.winfo_y(), 0)
        self.assertLessEqual(box.winfo_y() + box.winfo_height(), app.root.winfo_height() + 1)


if __name__ == "__main__":
    unittest.main()
