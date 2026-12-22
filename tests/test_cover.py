"""Screen saver, lock screen, power button, and the desktop settings that go back when Tapdeck ends."""
import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tapdeck import cool, guard, idle, pam, powerbutton as pb, screen, session  # noqa: E402

try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))
except ImportError:
    HAVE_TK = False

PI_BUTTON = "10000000000000 0"                                   # Raspberry Pi 5 pwr_button: only KEY_POWER
KEYBOARD = "1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe"


class PowerButtonTests(unittest.TestCase):
    def fake(self, d):
        for i, (name, keys) in enumerate((("pwr_button", PI_BUTTON), ("USB Keyboard", KEYBOARD), ("Touch", "400 0 0 0 0 0"))):
            os.makedirs(f"{d}/event{i}/device/capabilities")
            for f, v in (("name", name), ("capabilities/key", keys)):
                with open(f"{d}/event{i}/device/{f}", "w") as fh:
                    fh.write(v + "\n")

    def test_finds_the_button_and_never_opens_up_a_keyboard(self):
        with tempfile.TemporaryDirectory() as d:
            self.fake(d)
            devs = pb.devices(d, d)
            self.assertEqual([(x["name"], x["only_power"]) for x in devs], [("pwr_button", True), ("USB Keyboard", False)])
            script = pb.rule_script(devs + [{"name": 'bad"name', "only_power": True}, {"name": "My switch", "only_power": True}])
        self.assertIn('ATTRS{name}=="pwr_button"', script)
        self.assertIn('ATTRS{name}=="My switch"', script)
        self.assertNotIn("USB Keyboard", script)
        self.assertNotIn("bad", script)

    @unittest.skipUnless(os.name == "posix", "needs a fifo")
    def test_listener_hears_each_press_once(self):
        with tempfile.TemporaryDirectory() as d:
            path = d + "/event0"
            os.mkfifo(path)
            keep = os.open(path, os.O_RDWR)
            got = []
            li = pb.Listener(lambda: got.append(1), find=lambda: [{"path": path, "readable": True}])
            li.start()
            ev = lambda code, value: pb.EVENT.pack(0, 0, 1, code, value)  # noqa: E731
            time.sleep(0.2)
            os.write(keep, ev(116, 1) + struct.pack("llHHi", 0, 0, 0, 0, 0) + ev(116, 0))
            os.write(keep, ev(30, 1))
            time.sleep(0.6)
            os.write(keep, ev(116, 1) + ev(116, 0))
            time.sleep(0.3)
            li.stop()
            time.sleep(0.2)
            os.close(keep)
            self.assertEqual(len(got), 2)


class IdleTests(unittest.TestCase):
    def test_sleeps_until_it_can_happen(self):
        fired = []
        w = idle.IdleWatch(lambda: 300, lambda: fired.append(1), own=lambda: 10)
        with mock.patch.object(idle, "seconds", lambda: 40.0), mock.patch.object(idle, "kept_awake", lambda: False):
            self.assertEqual(w.check(), 120)
        with mock.patch.object(idle, "seconds", lambda: 290.0), mock.patch.object(idle, "kept_awake", lambda: False):
            self.assertAlmostEqual(w.check(), 10.2)
        self.assertEqual(fired, [])
        with mock.patch.object(idle, "seconds", lambda: 301.0), mock.patch.object(idle, "kept_awake", lambda: True):
            w.check()
        self.assertEqual(fired, [], "a film is playing")
        with mock.patch.object(idle, "seconds", lambda: 301.0), mock.patch.object(idle, "kept_awake", lambda: False):
            w.check()
        self.assertEqual(fired, [1])

    def test_unknown_or_switched_off_never_fires(self):
        for limit, own, blocked in ((0, 999, False), (60, None, False), (60, 999, True)):
            w = idle.IdleWatch(lambda: limit, lambda: self.fail("fired"), own=lambda: own, blocked=lambda: blocked)
            with mock.patch.object(idle, "seconds", lambda: None):
                self.assertEqual(w.check(), 30)


@unittest.skipUnless(os.name == "posix", "needs a POSIX shell")
class GuardTests(unittest.TestCase):
    """A fake gsettings: one file per key."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        d = self.dir.name
        with open(d + "/gsettings", "w") as fh:
            fh.write(f'#!/bin/sh\nf="{d}/v-$2-$3"\ncase $1 in get) cat "$f" ;; set) [ -e "$f" ] && echo "$4" > "$f" ;; esac\n')
        os.chmod(d + "/gsettings", 0o755)
        p = mock.patch.dict(os.environ, {"PATH": d + ":" + os.environ["PATH"]})
        p.start()
        self.addCleanup(p.stop)
        self.put("a", "'interactive'")
        self.put("b", "uint32 300")
        self.a, self.b, self.gone = guard.GSetting("s", "a"), guard.GSetting("s", "b"), guard.GSetting("s", "missing")

    def put(self, k, v):
        with open(f"{self.dir.name}/v-s-{k}", "w") as fh:
            fh.write(v + "\n")

    def get(self, k):
        with open(f"{self.dir.name}/v-s-{k}") as fh:
            return fh.read().strip()

    def until(self, k, v):
        end = time.monotonic() + 4
        while self.get(k) != v:
            self.assertLess(time.monotonic(), end, f"{k} is {self.get(k)}, not {v}")
            time.sleep(0.03)

    def test_change_and_put_back(self):
        g = guard.Guard(self.dir.name + "/state.json")
        self.assertEqual(g.take({self.a: "'nothing'", self.gone: "1"}), [self.a.id])
        g.take({self.b: "uint32 0"})
        self.assertEqual((self.get("a"), self.get("b")), ("'nothing'", "uint32 0"))
        g.give_back([self.b.id])
        self.assertEqual((self.get("a"), self.get("b")), ("'nothing'", "uint32 300"))
        g.release(wait=3)
        self.until("a", "'interactive'")
        self.assertFalse(os.path.exists(g.state))

    def test_killed_tapdeck_leaves_nothing_changed(self):
        code = ("import sys,time; sys.path.insert(0, %r); from tapdeck import guard; g = guard.Guard(%r); "
                "g.take({guard.GSetting('s','a'): \"'nothing'\"}); print('ready', flush=True); time.sleep(60)"
                % (os.path.dirname(os.path.dirname(os.path.abspath(__file__))), self.dir.name + "/state.json"))
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        self.assertEqual(p.stdout.readline().strip(), "ready")
        self.assertEqual(self.get("a"), "'nothing'")
        p.kill()
        p.wait()
        p.stdout.close()
        self.until("a", "'interactive'")

    def test_power_cut_keeps_the_real_old_value(self):
        state = self.dir.name + "/state.json"
        with open(state, "w") as fh:
            json.dump({"pid": 999999999, "before": {self.a.id: self.a.write("'interactive'")}}, fh)
        self.put("a", "'nothing'")                         # as the last Tapdeck left it
        g = guard.Guard(state)
        g.take({self.a: "'nothing'"})
        g.release(wait=3)
        self.until("a", "'interactive'")


class CoolTests(unittest.TestCase):
    def test_service_only_paused_when_there(self):
        u = cool.UserService("localsearch-3.service")
        with mock.patch.object(cool.shutil, "which", lambda n: "/usr/bin/" + n):
            for out, want in (("LoadState=loaded\nActiveState=active", "on"), ("LoadState=masked\nActiveState=inactive", "off"),
                              ("LoadState=not-found\nActiveState=inactive", None), ("", None)):
                with mock.patch.object(cool, "run_user", lambda *a, **k: (0, out)):
                    self.assertEqual(u.read(), want)
        self.assertIn("--runtime", u.write("off"))
        self.assertIn("unmask", u.write("on")[-1])

    def test_per_desktop(self):
        for d, n in (("GNOME", 4), ("KDE", 1), ("XFCE", 0)):
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": d}):
                self.assertEqual(len(cool.settings()), n)


class SessionTests(unittest.TestCase):
    def test_display_power_per_desktop(self):
        with mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n):
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME", "XDG_SESSION_TYPE": "wayland"}):
                self.assertEqual(screen.display_power_command(False)[-1], "<int32 3>")
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland"}):
                self.assertEqual(screen.display_power_command(True), ["kscreen-doctor", "--dpms", "on"])
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "XFCE", "XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}):
                self.assertEqual(screen.display_power_command(False), ["xset", "dpms", "force", "off"])

    def test_gnome_without_gdm_cannot_lock(self):
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME"}):
            with mock.patch("tapdeck.startup.display_manager", lambda: "sddm"):
                self.assertFalse(session.desktop_can_lock())
            with mock.patch("tapdeck.startup.display_manager", lambda: "gdm"):
                self.assertTrue(session.desktop_can_lock())

    @unittest.skipUnless(os.environ.get("TAPDECK_TEST_PASSWORD"), "needs a test account")
    def test_real_password_check(self):
        import getpass
        self.assertTrue(pam.available())
        self.assertIs(pam.check(getpass.getuser(), os.environ["TAPDECK_TEST_PASSWORD"]), True)
        self.assertIs(pam.check(getpass.getuser(), "not it"), False)
        self.assertIs(pam.check(getpass.getuser(), ""), False)


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class CoverTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.TemporaryDirectory()
        os.environ["XDG_CONFIG_HOME"] = self.cfg.name
        from tapdeck.app import Tapdeck
        self.root = tk.Tk()
        self.errors = []
        self.root.report_callback_exception = lambda *a: self.errors.append(a[1])
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.pump(0.8)                                             # the first-start wizard opens by itself
        self.app.s.set("welcomed", True)
        self.app.close_overlay()
        self.did = []
        self.app._power = lambda what: self.did.append(what)

    def tearDown(self):
        self.app.shutdown()
        self.cfg.cleanup()
        self.assertEqual(self.errors, [])

    def pump(self, s):
        self.root.after(int(s * 1000), self.root.quit)
        self.root.mainloop()

    def choice(self, text):
        from tapdeck.cover import BigChoice

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, BigChoice) and c.text == text:
                    return c
                r = walk(c)
                if r:
                    return r
        return walk(self.app.cover.prompt)

    def test_power_button_asks_and_remembers(self):
        c = self.app.cover
        c.power_pressed()
        c.power_pressed()                                          # a second press opens no second window
        self.assertIsNotNone(c.prompt)
        c.close_prompt()
        self.assertEqual((self.did, c.prompt), ([], None))
        c.power_pressed()
        self.choice("Reboot").command()
        self.assertEqual((self.did, self.app.s["power_button"]), (["reboot"], "ask"))
        c.power_pressed()
        c.remember.toggle()
        self.choice("Shut down").command()
        self.assertEqual((self.did[-1], self.app.s["power_button"]), ("poweroff", "poweroff"))
        c.power_pressed()                                          # remembered: no question
        self.assertIsNone(c.prompt)
        self.assertEqual(self.did, ["reboot", "poweroff", "poweroff"])

    def test_sleep_and_wake_with_the_button(self):
        c = self.app.cover
        c.power_pressed()
        self.choice("Sleep").command()
        self.pump(0.6)
        self.assertEqual(c.mode, "off")
        self.assertTrue(self.app.is_away())
        c.power_pressed()                                          # only wakes, does not ask
        self.assertEqual((c.mode, c.prompt, self.did), (None, None, []))
        self.assertFalse(self.app.is_away())

    def test_lock_needs_the_password(self):
        a, c = self.app, self.app.cover
        a.go("terminal")
        self.pump(0.4)
        c.lock_now()
        key = types.SimpleNamespace(widget=a.current_page.canvas, keysym="a", char="a", state=0)
        self.assertEqual(a._key_sound(key), "break", "no key gets past the lock")
        self.assertTrue(c.allows(c.entry))
        a.confirm("Something", "from the background", "OK", lambda: None)      # opens while locked
        a.close_overlay()
        a._set("theme", "light")                                   # rebuilds the whole window
        self.pump(0.3)
        self.assertEqual((c.mode, c.locked), ("lock", True))
        for _ in range(3):
            c.var.set("wrong")
            c._try()
            self.pump(0.6)
        self.assertEqual(c.mode, "lock")
        self.assertGreater(c.blocked_until, time.monotonic(), "slows down guessing")
        c.var.set("right")
        c._try()
        self.pump(0.6)
        self.assertEqual(c.mode, "lock", "not before the pause is over")
        c.blocked_until = 0
        c.show_saver()
        c.wake()
        self.assertEqual(c.mode, "lock", "the screen saver does not open the lock")
        c.var.set("right")
        c._try()
        self.pump(0.6)
        self.assertEqual((c.mode, c.locked, c.win), (None, False, None))
        self.assertTrue(c.allows(self.root))

    def test_saver_password_only_after_the_grace_time(self):
        c = self.app.cover
        self.app.s.set("saver_lock", True)
        c.show_saver()
        c.wake()
        self.assertIsNone(c.mode)
        c.show_saver()
        c.since -= 60
        c.wake()
        self.assertEqual(c.mode, "lock")
        c.unlock()

    def test_hidden_quick_panel_never_peeks_out(self):
        from tapdeck.quick import panel
        q = panel(self.app)
        q.refresh()
        self.pump(1.5)
        self.assertTrue(q.perf.winfo_manager(), "the row that makes it taller is there")
        self.assertLessEqual(q.winfo_y() + q.winfo_height(), 0)
        self.app.open_quick()
        self.pump(0.6)
        self.assertEqual(q.winfo_y(), 0)
        self.app.close_overlay()
        self.pump(0.1)
        self.assertLessEqual(q.winfo_y() + q.winfo_height(), 0)


if __name__ == "__main__":
    unittest.main()
