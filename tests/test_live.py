"""The real app (not the preview) on a real X display: takes over the desktop's settings, shows its screen
saver when nobody touches anything, wakes up, locks, and leaves the desktop as it was."""
import argparse
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HAVE = os.name == "posix" and bool(os.environ.get("DISPLAY"))
KEYS = {"org.gnome.desktop.session-idle-delay": "uint32 300",
        "org.gnome.desktop.screensaver-lock-enabled": "true",
        "org.gnome.desktop.screensaver-idle-activation-enabled": "true",
        "org.gnome.desktop.interface-enable-animations": "true",
        "org.gnome.settings-daemon.plugins.power-power-button-action": "'interactive'"}


@unittest.skipUnless(HAVE, "needs Linux with a display")
class LiveTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = d.name
        for sub in ("bin", "config", "cache", "run"):
            os.mkdir(f"{self.d}/{sub}")
        with open(f"{self.d}/bin/gsettings", "w") as fh:
            fh.write(f'#!/bin/sh\nf="{self.d}/k-$2-$3"\n[ -e "$f" ] || exit 1\n'
                     'case $1 in get) cat "$f" ;; set) echo "$4" > "$f" ;; esac\n')
        os.chmod(f"{self.d}/bin/gsettings", 0o755)
        for k, v in KEYS.items():
            with open(f"{self.d}/k-{k}", "w") as fh:
                fh.write(v + "\n")
        env = mock.patch.dict(os.environ, {
            "PATH": f"{self.d}/bin:" + os.environ["PATH"], "XDG_CONFIG_HOME": f"{self.d}/config",
            "XDG_CACHE_HOME": f"{self.d}/cache", "XDG_RUNTIME_DIR": f"{self.d}/run",
            "XDG_CURRENT_DESKTOP": "GNOME", "XDG_SESSION_TYPE": "x11"})
        env.start()
        self.addCleanup(env.stop)
        from tapdeck import guard
        state = mock.patch.object(guard.Guard.__init__, "__defaults__", (f"{self.d}/cache/before.json",))
        state.start()
        self.addCleanup(state.stop)

    def values(self):
        out = {}
        for k in KEYS:
            with open(f"{self.d}/k-{k}") as fh:
                out[k] = fh.read().strip()
        return out

    def start(self):
        import tkinter as tk
        from tapdeck.app import Tapdeck
        self.root = tk.Tk()
        self.errors = []
        self.root.report_callback_exception = lambda *a: self.errors.append(a[1])
        with mock.patch("tapdeck.rescue.claim_single_instance"):
            app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=False))
        app.s.set("welcomed", True)
        app.close_overlay()
        return app

    def until(self, cond, seconds, what):
        end = time.monotonic() + seconds
        while not cond():
            self.assertLess(time.monotonic(), end, what)
            self.root.after(50, self.root.quit)
            self.root.mainloop()

    def test_saver_lock_and_restore(self):
        from tapdeck import cover, idle
        app = self.start()
        try:
            self.until(lambda: self.values()["org.gnome.desktop.session-idle-delay"] == "uint32 0", 10, "takes over")
            self.until(lambda: self.values()["org.gnome.desktop.screensaver-lock-enabled"] == "false", 5, "one after the other")
            self.until(lambda: self.values()["org.gnome.desktop.interface-enable-animations"] == "false", 14, "keep cool")
            # the X server's own idle time, not ours
            self.assertIsNotNone(idle._x11_idle(), "libXss answers")
            app.s.set("saver_secs", 1)
            self.assertLess(app._idle_watch.check(), 31)
            self.until(lambda: app.cover.mode == "saver", 5, "the saver came by itself")
            app.cover.canvas.event_generate("<ButtonRelease-1>", x=100, y=100)
            self.until(lambda: app.cover.mode is None, 3, "a touch ends it")
            app.s.set("saver_secs", 0)
            app.cover.lock_now()
            self.until(lambda: app.cover.entry.winfo_viewable(), 3, "lock screen")
            self.assertTrue(os.path.exists(cover.lock_file()))
            pw = os.environ.get("TAPDECK_TEST_PASSWORD")
            app.cover.var.set("wrong one")
            app.cover._try()
            self.until(lambda: "Wrong" in app.cover.msg.cget("text"), 15, "wrong password is refused")
            self.assertEqual(app.cover.mode, "lock")
            if pw:
                app.cover.var.set(pw)
                app.cover._try()
                self.until(lambda: app.cover.mode is None, 15, "the login password opens it")
                self.assertFalse(os.path.exists(cover.lock_file()))
        finally:
            app.shutdown()
        self.assertEqual(self.errors, [])
        end = time.monotonic() + 5
        while self.values() != KEYS and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(self.values(), KEYS, "everything is as it was")

    def test_restart_stays_locked(self):
        from tapdeck import cover
        with open(cover.lock_file(), "w") as fh:
            fh.write("1")
        login = mock.patch("tapdeck.pam.has_password", return_value=True)       # (whoever runs the tests may have none)
        login.start()
        self.addCleanup(login.stop)
        app = self.start()
        try:
            self.until(lambda: app.cover.mode == "lock", 3, "locked again right after the start")
        finally:
            app.shutdown()


if __name__ == "__main__":
    unittest.main()
