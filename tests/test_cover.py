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

from tests import press  # noqa: E402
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

    @unittest.skipUnless(os.name == "posix", "needs a POSIX shell")
    def test_a_rule_that_could_not_be_written_is_a_failure(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pb, "RULE", d + "/a.rules"):
            with open(d + "/udevadm", "w") as fh:
                fh.write("#!/bin/sh\nexit 1\n")                       # (a container without udev: not our problem)
            os.chmod(d + "/udevadm", 0o755)
            env = dict(os.environ, PATH=d + ":" + os.environ["PATH"])
            run = lambda: subprocess.run(["sh"], input=pb.rule_script(), text=True, capture_output=True, env=env)  # noqa: E731
            os.mkdir(d + "/a.rules.new")                              # the card is full or read-only
            r = run()
            self.assertEqual((r.returncode, os.path.exists(pb.RULE)), (1, False))
            self.assertIn("could not be written", r.stderr)
            os.rmdir(d + "/a.rules.new")
            self.assertEqual(run().returncode, 0)
            with open(pb.RULE) as fh:
                self.assertEqual(fh.read().count("uaccess"), len(pb.KNOWN) + len(pb.ONLY_POWER))
            self.assertEqual(sorted(os.listdir(d)), ["a.rules", "udevadm"])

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
            fh.write(f'#!/bin/sh\nf="{d}/v-$2-$3"\ncase $1 in get) cat "$f" ;; set) [ -e "$f" ] && echo "$4" > "$f" ;; range) [ ! -e "$f.gone" ] ;; esac\n')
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
        self.assertEqual(self.left(), [], "nothing stays behind")

    def left(self):
        """Files of the guard, without the lock."""
        time.sleep(0.3)
        return sorted(n for n in os.listdir(self.dir.name) if n.startswith("state.") and n != "state.lock")

    def power_cut(self, *more):
        """A Tapdeck that changed `a` and is gone together with the process that waits beside it."""
        code = ("import sys,time; sys.path.insert(0, %r); from tapdeck import guard; g = guard.Guard(%r); "
                "g.take({guard.GSetting('s', k): \"'nothing'\" for k in %r}); print(g.proc.pid, flush=True); time.sleep(60)"
                % (os.path.dirname(os.path.dirname(os.path.abspath(__file__))), self.dir.name + "/state.json", ["a", *more]))
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        os.killpg(int(p.stdout.readline()), 9)
        p.kill()
        p.wait()
        p.stdout.close()
        self.assertEqual(self.get("a"), "'nothing'")

    def log_in(self):
        """What the desktop does with the autostart entry."""
        import shlex
        with open(self.dir.name + "/state.desktop") as fh:
            line = next(x for x in fh if x.startswith("Exec="))
        return subprocess.Popen(shlex.split(line[5:]))

    def test_power_cut_is_repaired_at_login_without_tapdeck(self):
        self.power_cut()
        self.assertEqual(self.left(), ["state.desktop", "state.json", "state.sh"])
        self.assertEqual(self.log_in().wait(10), 0)
        self.assertEqual((self.get("a"), self.left()), ("'interactive'", []))

    def test_what_can_not_be_put_back_is_tried_again_at_the_next_login(self):
        self.power_cut()
        os.rename(self.dir.name + "/v-s-a", self.dir.name + "/away")
        self.assertNotEqual(self.log_in().wait(20), 0)
        self.assertEqual(self.left(), ["state.desktop", "state.json", "state.sh"])
        os.rename(self.dir.name + "/away", self.dir.name + "/v-s-a")
        self.assertEqual(self.log_in().wait(10), 0)
        self.assertEqual((self.get("a"), self.left()), ("'interactive'", []))

    def test_a_setting_that_is_gone_does_not_keep_the_entry_for_ever(self):
        """Its program was removed while Tapdeck ran."""
        self.power_cut("b")
        os.remove(self.dir.name + "/v-s-b")
        open(self.dir.name + "/v-s-b.gone", "w").close()
        self.assertEqual(self.log_in().wait(10), 0)
        self.assertEqual((self.get("a"), self.left()), ("'interactive'", []))

    def test_the_login_entry_leaves_a_running_tapdeck_alone(self):
        self.power_cut()
        g = guard.Guard(self.dir.name + "/state.json")
        g.take({self.a: "'nothing'"})
        self.assertNotEqual(self.log_in().wait(10), 0)
        self.assertEqual(self.get("a"), "'nothing'")
        g.take({self.b: "uint32 0"})                       # (another process waits now: it has the lock, too)
        self.assertNotEqual(self.log_in().wait(10), 0)
        self.assertEqual((self.get("a"), self.get("b")), ("'nothing'", "uint32 0"))
        g.release(wait=3)
        self.until("a", "'interactive'")
        self.until("b", "uint32 300")
        self.assertEqual(self.left(), [])

    def test_tapdeck_starts_while_the_login_entry_works(self):
        self.power_cut("b")
        with open(self.dir.name + "/gsettings") as fh:
            text = fh.read()
        with open(self.dir.name + "/gsettings", "w") as fh:
            fh.write(text.replace("set) ", "set) sleep 0.7; "))
        p = self.log_in()
        time.sleep(0.3)
        g = guard.Guard(self.dir.name + "/state.json")
        g.take({self.a: "'nothing'"})                      # waits for it
        self.assertEqual(p.wait(1), 0)
        self.assertEqual((self.get("a"), self.get("b")), ("'nothing'", "uint32 300"))
        self.assertEqual(list(g.before), [self.a.id])
        g.release(wait=5)
        self.until("a", "'interactive'")
        self.assertEqual(self.left(), [])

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

    def test_nothing_left_means_no_state_file(self):
        g = guard.Guard(self.dir.name + "/state.json")
        g.take({self.a: "'nothing'"})
        g.give_back([self.a.id])
        self.assertFalse(os.path.exists(g.state))
        self.put("a", "'suspend'")                         # the user's own new choice
        g.take({self.a: "'nothing'"})
        g.release(wait=3)
        self.until("a", "'suspend'")

    def test_switched_off_after_a_power_cut(self):
        state = self.dir.name + "/state.json"
        with open(state, "w") as fh:
            json.dump({"pid": 999999999, "before": {self.a.id: self.a.write("'interactive'")}}, fh)
        self.put("a", "'nothing'")
        guard.Guard(state).give_back([self.a.id])
        self.assertEqual(self.get("a"), "'interactive'")

    def test_logout_signals_do_not_stop_the_restoring(self):
        import signal
        g = guard.Guard(self.dir.name + "/state.json")
        g.take({self.a: "'nothing'"})
        time.sleep(0.2)
        os.killpg(g.proc.pid, signal.SIGTERM)
        time.sleep(0.2)
        g.release(wait=3)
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
    def test_router(self):
        head = "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
        rows = {"192.168.1.1": "wlan0 00000000 0101A8C0 0003 0 0 600 00000000 0 0 0\n",
                "10.0.0.1": "eth0 00000000 0100000A 0003 0 0 100 00000000 0 0 0\n"}
        vpn = "tun0 00000000 00000000 0001 0 0 50 00000080 0 0 0\ntun0 00000000 00000000 0001 0 0 50 00000000 0 0 0\n"
        with tempfile.TemporaryDirectory() as d:
            for text, want in ((head, None), (head + vpn, ""), (head + vpn + "".join(rows.values()), "10.0.0.1"),
                               (head + rows["192.168.1.1"], "192.168.1.1")):
                with open(d + "/route", "w") as fh:
                    fh.write(text)
                self.assertEqual(session._gateway(d + "/route"), want)

    def test_x11_timer_there_and_back(self):
        x = guard.XBlank()
        q = ("Screen Saver:\n  prefer blanking:  yes    allow exposures:  yes\n  timeout:  600    cycle:  300\n"
             "DPMS (Display Power Management Signaling):\n  Standby: 700    Suspend: 800    Off: 900\n  DPMS is Enabled\n")
        with mock.patch.object(guard.shutil, "which", lambda n: "/usr/bin/" + n), \
                mock.patch.dict(os.environ, {"DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"}), \
                mock.patch.object(guard, "run_user", lambda *a, **k: (0, q)):
            self.assertEqual(x.read(), "600 300 yes 700 800 900 on")
        self.assertIn("xset dpms 700 800 900; xset +dpms", x.write("600 300 yes 700 800 900 on")[-1])
        self.assertIn("xset -dpms", x.write(x.OFF)[-1])

    def test_biggest_partition(self):
        from tapdeck.app import biggest_partition
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(biggest_partition("sda", d), "sda")
            for n, size in (("sda1", 500), ("sda2", 90000), ("sda3", 7)):
                os.makedirs(f"{d}/sda/{n}")
                with open(f"{d}/sda/{n}/size", "w") as fh:
                    fh.write(str(size))
            self.assertEqual(biggest_partition("sda", d), "sda2")

    def test_display_power_per_desktop(self):
        with mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n):
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME", "XDG_SESSION_TYPE": "wayland"}):
                self.assertEqual(screen.display_power_command(False)[-1], "<int32 3>")
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland"}):
                self.assertEqual(screen.display_power_command(True), ["kscreen-doctor", "--dpms", "on"])
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "XFCE", "XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}):
                self.assertEqual(screen.display_power_command(False), ["xset", "dpms", "force", "off"])

    def test_sleep_keeps_the_x11_timer(self):
        ran, was = [], "600 300 yes 700 800 900 on"
        with mock.patch.object(screen, "display_power_command", lambda on: ["xset", "dpms", "force", "on" if on else "off"]), \
                mock.patch.object(screen, "run_user", lambda cmd, **k: (ran.append(cmd), (0, ""))[1]), \
                mock.patch.object(screen.XBlank, "read", lambda self: was):
            screen.display_power(False)
            screen.display_power(False)                    # (twice: still the first one counts)
            del ran[:]
            screen.display_power(True)
            self.assertEqual(ran, [["xset", "dpms", "force", "on"], guard.XBlank().write(was)])
            screen.display_power(True)
        self.assertEqual(len(ran), 3, "written back once")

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

    def test_leaves_no_trace(self):
        """Not above other windows afterwards, and the text field has the keyboard again."""
        a, c = self.app, self.app.cover
        a.ask_text("Name", "Your name", on_submit=lambda t, d: None)
        self.pump(0.2)
        # (the widget that gets the keys when the window is in front; another window may be right now)
        has = lambda: str(self.root.tk.call("focus", "-lastfor", "."))  # noqa: E731
        entry = has()
        self.assertIn("entry", entry)
        for show, end in ((c.show_saver, c.wake), (c.show_prompt, c.close_prompt), (c.show_lock, c.unlock)):
            show()
            self.pump(0.2)
            self.assertNotEqual(has(), entry)
            end()
            self.pump(0.2)
            self.assertFalse(bool(self.root.attributes("-topmost")))
            self.assertEqual(has(), entry)

    def test_keys_belong_to_the_power_window(self):
        a, c = self.app, self.app.cover
        a.go("terminal")
        self.pump(0.4)
        sent = []
        a.current_page.session().write = sent.append
        c.show_prompt()
        self.pump(0.3)
        press(c.prompt, "a", "Return")                         # Return chooses the first button
        self.assertEqual((sent, a.stack[-1][0]), ([], "terminal"))
        self.assertIs(a.keynav.focus, self.choice("Shut down"))
        press(c.prompt, "Right")
        self.assertIs(a.keynav.focus, self.choice("Sleep"))
        press(c.prompt, "BackSpace")
        self.assertIsNone(c.prompt)

    def test_dialog_under_the_saver(self):
        c = self.app.cover
        c.show_saver()
        self.app.confirm("From the background", "text", "OK", lambda: None)
        self.pump(0.2)
        self.assertEqual(self.root.winfo_children()[-1] is c.win or self.root.focus_get() is c.canvas, True)
        c.win.event_generate("<ButtonRelease-1>", x=5, y=5)
        self.assertIsNone(c.mode)

    def test_cancel_runs_once_however_a_dialog_goes(self):
        a, n = self.app, []
        def ask(**kw):  # noqa: E306
            return a.ask_text("t", "p", on_submit=lambda t, d: d.close(), on_cancel=lambda: n.append(1), **kw)
        for leave, times in ((lambda d: d.cancel(), 1), (lambda d: a.back(), 1), (lambda d: a.go("wifi"), 1),
                             (lambda d: a.confirm("x", "y", "z", lambda: None), 1), (lambda d: d.submit(), 0)):
            n.clear()
            leave(ask())
            self.pump(0.1)
            self.assertEqual(len(n), times)

    def test_on_screen_keys_type_at_the_cursor(self):
        d = self.app.ask_text("t", "p", on_submit=lambda t, d: None, initial="abcd")
        d.entry.icursor(2)
        d.key("X")
        d.key("\b")
        d.key("\b")
        self.assertEqual(d.var.get(), "acd")
        d.entry.selection_range(0, 2)
        d.key("Z")
        self.assertEqual(d.var.get(), "Zd")

    def test_keys_are_for_what_is_on_top(self):
        a = self.app
        has = lambda: str(self.root.tk.call("focus", "-lastfor", "."))  # noqa: E731
        a.go("search", initial="wi")
        self.pump(0.6)
        entry = has()
        self.assertIn("entry", entry)
        done = []
        for opens in (lambda: a.confirm("Sure?", "", "OK", lambda: done.append(1)), a.open_quick):
            opens()
            self.pump(0.5)
            self.assertEqual(has(), ".")
            a.back()
            self.pump(0.5)
            self.assertEqual(has(), entry)
        self.assertEqual(done, [])

    def test_same_page_twice_is_one_step(self):
        a = self.app
        a.go("home", reset=True)
        a.go("wifi")
        a.go("wifi")
        self.assertEqual([p for p, _ in a.stack], ["home", "wifi"])

    def test_hidden_quick_panel_never_peeks_out(self):
        from tapdeck.quick import panel
        q = panel(self.app)
        q.refresh()
        self.pump(1.5)
        self.assertTrue(q.perf.winfo_manager(), "the row that makes it taller is there")
        self.root.update_idletasks()
        self.assertLessEqual(q.winfo_y() + q.winfo_height(), 0)
        self.app.open_quick()
        for _ in range(50):
            self.pump(0.1)
            if q.state == "open":
                break
        self.assertEqual(q.winfo_y(), 0)
        self.app.close_overlay()
        self.pump(0.1)
        self.root.update_idletasks()
        self.assertLessEqual(q.winfo_y() + q.winfo_height(), 0)


if __name__ == "__main__":
    unittest.main()
