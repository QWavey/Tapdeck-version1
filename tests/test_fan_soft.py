"""Fan readings/profiles on a fake /sys, and the Soft Brightness Plus path with a fake gsettings."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import fan, screen  # noqa: E402


def w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


class FanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sys = self.tmp.name
        hw = os.path.join(self.sys, "class", "hwmon", "hwmon2")
        w(os.path.join(hw, "name"), "pwmfan")
        w(os.path.join(hw, "fan1_input"), "3120")
        w(os.path.join(hw, "pwm1"), "128")
        cd = os.path.join(self.sys, "class", "thermal", "cooling_device0")
        w(os.path.join(cd, "type"), "pwm-fan")
        w(os.path.join(cd, "cur_state"), "2")
        w(os.path.join(cd, "max_state"), "4")
        z = os.path.join(self.sys, "class", "thermal", "thermal_zone0")
        for i, (t, typ) in enumerate([(110000, "critical"), (50000, "active"), (60000, "active")]):
            w(os.path.join(z, f"trip_point_{i}_type"), typ)
            w(os.path.join(z, f"trip_point_{i}_temp"), str(t))
        self.cfg = os.path.join(self.sys, "config.txt")
        w(self.cfg, "[all]\ndtoverlay=vc4-kms-v3d\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_status(self):
        st = fan.status(self.sys, self.cfg)
        self.assertEqual((st["present"], st["rpm"], st["percent"], st["profile"]), (True, 3120, 50, "auto"))
        self.assertEqual(fan.describe(st), "Fan 3120 rpm · 50 %")

    def test_profile_lines_and_detection(self):
        lines = fan.config_lines("cool")
        self.assertIn("dtparam=fan_temp0=40000", lines)
        self.assertEqual((lines[0], lines[-1]), (fan.BEGIN, fan.END))
        with open(self.cfg, "a") as fh:
            fh.write("\n".join(lines) + "\n")
        self.assertEqual(fan.current_profile(self.cfg), "cool")
        self.assertEqual(fan.config_lines("auto"), [])

    def test_script_moves_only_active_trips(self):
        s = fan.profile_script("quiet", self.cfg, self.sys)
        self.assertIn("echo 60000 >", s)
        self.assertIn("trip_point_1_temp", s)
        self.assertNotIn("trip_point_0_temp", s)          # critical trip untouched
        self.assertIn("sed -i", s)

    def test_unwritable_config_is_reported(self):
        """The live trip points always "work"; a config.txt that was not written must still be a failure."""
        import subprocess
        bash = "/bin/bash" if os.name == "posix" else r"C:\Program Files\Git\bin\bash.exe"
        if not os.path.exists(bash):
            self.skipTest("no bash")
        run = lambda s: subprocess.run([bash, "-c", s.replace("\\", "/")], capture_output=True).returncode
        self.assertNotEqual(run(fan.profile_script("quiet", self.cfg + "/missing/config.txt", self.sys)), 0)
        self.assertEqual(run(fan.profile_script("quiet", self.cfg, self.sys)), 0)
        self.assertEqual(fan.current_profile(self.cfg), "quiet")


class SoftBrightnessTests(unittest.TestCase):
    def test_found_and_set(self):
        calls = []

        def fake(cmd, timeout=None):
            calls.append(cmd)
            if cmd[:3] == ["gsettings", "get", "org.gnome.shell"]:
                return 0, "['soft-brightness-plus@joelkitching.com']"
            if cmd[-2:] == [screen.SOFT_SCHEMA, screen.SOFT_KEY] and cmd[1] == "get":
                return 0, "0.6\n"
            return 0, ""
        with mock.patch.object(screen, "run_user", fake), mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n):
            st = screen.status()
            self.assertEqual((st["mode"], st["value"]), ("soft", 0.6))
            ok, _, _ = screen.set_level("soft", 0.4)
        self.assertTrue(ok)
        self.assertEqual(calls[-1], ["gsettings", "set", screen.SOFT_SCHEMA, screen.SOFT_KEY, "0.400"])

    def test_not_enabled_falls_through(self):
        with mock.patch.object(screen, "run_user", lambda cmd, timeout=None: (0, "['other@x']")), \
                mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n):
            self.assertIsNone(screen._soft_args())


    def test_switched_on_but_too_old_for_this_gnome(self):
        """The slider moved its setting, and the screen stayed as it was."""
        for state, mode in (("OUT OF DATE", None), ("ERROR", None), ("ACTIVE", "soft"), ("ENABLED", "soft")):
            def fake(cmd, timeout=None, state=state):
                if cmd[0] == "gnome-extensions":
                    return 0, f"soft-brightness-plus@joelkitching.com\n  Version: 34\n  State: {state}\n"
                if cmd[:3] == ["gsettings", "get", "org.gnome.shell"]:
                    return 0, "['a@b', 'soft-brightness-plus@joelkitching.com']"
                return 0, "0.6"
            with mock.patch.object(screen, "run_user", fake), mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n):
                st = screen._det_soft()
            self.assertEqual(st and st["mode"], mode, state)

    def test_backlight_that_is_only_on_or_off(self):
        with tempfile.TemporaryDirectory() as d:
            for name, now, most in (("a-gpio", 1, 1), ("b-coarse", 7, 15), ("c-fine", 100, 255)):
                os.makedirs(os.path.join(d, name))
                for f, v in (("brightness", now), ("max_brightness", most)):
                    with open(os.path.join(d, name, f), "w") as fh:
                        fh.write(f"{v}\n")
            found = [os.path.join(d, n) for n in sorted(os.listdir(d))]
            with mock.patch.object(screen.glob, "glob", lambda p: found):
                self.assertEqual(screen._backlight(), (found[2], 100, 255))
            with mock.patch.object(screen.glob, "glob", lambda p: found[:1]):
                self.assertIsNone(screen._backlight())

    def test_doctor_names_every_way(self):
        def fake(cmd, timeout=None):
            if cmd[0] == "gnome-extensions":
                return 0, f"{cmd[-1]}\n  Name: x\n  Version: 34\n  State: OUT OF DATE\n"
            return (0, "['soft-brightness-plus@joelkitching.com', 'tapdeck-kiosk@tapdeck']") if "enabled-extensions" in cmd else (1, "")
        with mock.patch.object(screen, "run_user", fake), mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n), \
                mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME", "XDG_SESSION_TYPE": "wayland"}):
            out = "\n".join(screen.ways())
        self.assertIn("soft-brightness-plus@joelkitching.com: Version: 34, State: OUT OF DATE", out)
        self.assertTrue(all(name in out for name, _ in screen.METHODS), out)

    def test_says_that_a_login_is_needed(self):
        def fake(on):
            return lambda cmd, timeout=None: (0, "['tapdeck-kiosk@tapdeck']" if on else "[]") if cmd[0] == "gsettings" else (1, "")
        with mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n if n in ("gsettings", "gdbus") else None), \
                mock.patch.object(screen, "_backlight", lambda: None), mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME", "XDG_SESSION_TYPE": "wayland"}):
            for on in (True, False):
                with mock.patch.object(screen, "run_user", fake(on)):
                    st = screen.status()
                self.assertEqual((st["mode"], st.get("login", False), "Log out" in st["detail"]), (None, on, on))

    def test_tapdecks_own_extension_dims(self):
        calls, answer = [], ["('{\"version\":6,\"dim\":0.5}',)"]

        def fake(cmd, timeout=None):
            calls.append(cmd)
            return 0, answer[0]
        with mock.patch.object(screen, "run_user", fake), mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n), \
                mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME"}):
            self.assertEqual(screen._det_own(), {"mode": "own", "value": 0.5, "detail": "Tapdeck"})
            self.assertTrue(screen.set_level("own", 0.01)[0])
            self.assertEqual(calls[-1][-2:], ["io.github.qwavey.Tapdeck.Kiosk.Dim", "0.080"], "never quite black")
            answer[0] = "('{\"version\":5}',)"
            self.assertIsNone(screen._det_own(), "the old one can't do that yet")
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE"}):
            self.assertIsNone(screen._det_own())


class BrightnessMethodTests(unittest.TestCase):
    def test_preferred_method_first_then_fallback(self):
        dets = {n: (lambda n=n: {"mode": n, "value": 0.5, "detail": n}) for n, _ in screen.METHODS}
        dets["kscreen"] = lambda: None                      # not available here
        with mock.patch.object(screen, "METHODS", [(n, dets[n]) for n, _ in screen.METHODS]):
            self.assertEqual(screen.status()["mode"], "soft")
            self.assertEqual(screen.status("xrandr")["mode"], "xrandr")
            self.assertEqual(screen.status("kscreen")["mode"], "soft")   # falls back to the automatic order


class ScreenshotTests(unittest.TestCase):
    def test_portal_fallback_and_clear_message(self):
        from tapdeck import session
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "shot.png")
            with mock.patch.object(session, "screenshot_path", lambda: path), \
                    mock.patch.object(session.shutil, "which", lambda n: None), \
                    mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME", "XDG_SESSION_TYPE": "wayland"}):
                with mock.patch.object(session, "_portal_screenshot", lambda p: (False, "no desktop screenshot service")):
                    ok, msg = session.screenshot()
                self.assertFalse(ok)
                self.assertIn("gnome-screenshot", msg)
                def fake_portal(p):
                    open(p, "wb").close()
                    return True, ""
                with mock.patch.object(session, "_portal_screenshot", fake_portal):
                    self.assertEqual(session.screenshot(), (True, path))


class EdgeBlockTests(unittest.TestCase):
    def test_gnome_installs_and_enables_extension(self):
        from tapdeck import startup
        calls = []

        def fake(cmd, timeout=None):
            calls.append(cmd)
            if cmd[:2] == ["gnome-extensions", "list"]:
                return 0, ""
            return 0, ""
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "HOME": home, "USERPROFILE": home}), \
                mock.patch("tapdeck.privileged.run_user", fake), \
                mock.patch("shutil.which", lambda n: "/usr/bin/" + n):
            ok, msg = startup.edge_block(True)
            dest = os.path.join(home, ".local", "share", "gnome-shell", "extensions", startup.KIOSK_UUID)
            self.assertTrue(ok, msg)
            self.assertTrue(os.path.isfile(os.path.join(dest, "extension.js")))
        self.assertIn(["gnome-extensions", "enable", startup.KIOSK_UUID], calls)

    def test_kde_top_edge(self):
        from tapdeck import startup
        calls = []
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE"}), \
                mock.patch("tapdeck.privileged.run_user", lambda cmd, timeout=None: (calls.append(cmd), (0, ""))[1]), \
                mock.patch("shutil.which", lambda n: "/usr/bin/" + n):
            ok, _ = startup.edge_block(True)
            self.assertTrue(ok)
            startup.edge_block(False)
        writes = [c for c in calls if "kwriteconfig6" in c[0]]
        self.assertEqual(writes[0][-1], "None")
        self.assertEqual(writes[1][-1], "--delete")


if __name__ == "__main__":
    unittest.main()
