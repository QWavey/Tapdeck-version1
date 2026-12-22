"""Heat: Tapdeck must cost (almost) nothing while nothing happens, and power saver must really do something."""
import argparse
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tapdeck import hotplug, perf, sysinfo  # noqa: E402

PLACEHOLDER = """* balanced:
    PlatformDriver:	placeholder

  power-saver:
    PlatformDriver:	placeholder
"""
REAL = """  performance:
    CpuDriver:	intel_pstate
    Degraded:	no

* balanced:
    CpuDriver:	intel_pstate
    PlatformDriver:	placeholder
"""


class PerfTests(unittest.TestCase):
    def test_placeholder_driver_is_not_used(self):
        self.assertFalse(perf.ppd_works(PLACEHOLDER))
        self.assertTrue(perf.ppd_works(REAL))
        with mock.patch.object(perf.shutil, "which", lambda n: "/usr/bin/" + n), \
                mock.patch.object(perf, "run_user", lambda *a, **k: (0, PLACEHOLDER)), \
                mock.patch.object(perf, "_governor", lambda: "powersave"):
            self.assertEqual(perf.status(), {"how": "governor", "mode": "power-saver"})
        with mock.patch.object(perf.shutil, "which", lambda n: "/usr/bin/" + n), \
                mock.patch.object(perf, "run_user", lambda *a, **k: (0, REAL)), \
                mock.patch.object(perf, "_governor", lambda: "powersave"):
            self.assertEqual(perf.status(), {"how": "ppd", "mode": "balanced"})

    @unittest.skipUnless(os.name == "posix", "runs the script")
    def test_script_sets_every_core_and_reports_failure(self):
        with tempfile.TemporaryDirectory() as d:
            for i in (0, 4):
                os.makedirs(f"{d}/cpufreq/policy{i}")
                for f, v in (("scaling_available_governors", "ondemand powersave performance \n"), ("scaling_governor", "ondemand\n")):
                    with open(f"{d}/cpufreq/policy{i}/{f}", "w") as fh:
                        fh.write(v)
            for mode, want in (("power-saver", "powersave"), ("balanced", "ondemand"), ("performance", "performance")):
                sh = perf.governor_script(mode).replace("/sys/devices/system/cpu", d).replace(perf.UNIT, d + "/x.service") \
                    .replace("/run/systemd/system", d + "/none")
                r = subprocess.run(["bash", "-c", sh], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                for i in (0, 4):
                    with open(f"{d}/cpufreq/policy{i}/scaling_governor") as fh:
                        self.assertEqual(fh.read().strip(), want)
            for i in (0, 4):
                with open(f"{d}/cpufreq/policy{i}/scaling_available_governors", "w") as fh:
                    fh.write("userspace\n")
            r = subprocess.run(["bash", "-c", perf.governor_script("power-saver").replace("/sys/devices/system/cpu", d)
                                .replace(perf.UNIT, d + "/x.service")], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)

    def test_unit_escapes_dollars_and_keeps_the_mode(self):
        s = perf.governor_script("power-saver")
        unit = s[s.index("[Unit]"):s.index("TAPDECK_UNIT\n", s.index("[Unit]"))]
        self.assertIn("$$p/scaling_governor", unit)
        self.assertNotIn("$p", unit.replace("$$p", ""))
        self.assertIn("rm -f " + perf.UNIT, perf.governor_script("balanced"))


class QuietTests(unittest.TestCase):
    def test_no_wifi_card_starts_no_program(self):
        with mock.patch.object(sysinfo.glob, "glob", lambda p: []), \
                mock.patch.object(sysinfo.os.path, "isdir", lambda p: True), \
                mock.patch.object(sysinfo.subprocess, "run", side_effect=AssertionError("started a program")):
            self.assertIsNone(sysinfo.wifi_ssid())

    def test_slow_tools_at_most_twice_a_minute(self):
        calls = []
        sysinfo._ssid_tool[:] = [0.0, None]
        with mock.patch.object(sysinfo.glob, "glob", lambda p: ["/sys/class/net/wlan0/wireless"]), \
                mock.patch.object(sysinfo, "_essid", side_effect=OSError), \
                mock.patch.object(sysinfo, "_ssid_from_tools", lambda: calls.append(1) or "Net"):
            self.assertEqual([sysinfo.wifi_ssid() for _ in range(5)], ["Net"] * 5)
        self.assertEqual(len(calls), 1)

    def test_signature_changes_with_hardware(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + "/bus/usb/devices/1-1")
            a = hotplug.signature(d)
            self.assertEqual(a, hotplug.signature(d))
            os.makedirs(d + "/bus/usb/devices/1-2")
            b = hotplug.signature(d)
            self.assertNotEqual(a, b)
            os.makedirs(d + "/block/sda")
            with open(d + "/block/sda/size", "w") as fh:
                fh.write("0")
            c = hotplug.signature(d)
            with open(d + "/block/sda/size", "w") as fh:
                fh.write("1000")
            self.assertNotEqual(c, hotplug.signature(d), "a card was put into the reader")


@unittest.skipUnless(sys.platform.startswith("linux") and os.environ.get("DISPLAY"), "needs Linux with a display")
class IdleCpuTests(unittest.TestCase):
    """The real app (not the preview) with a real shell: processor time while nobody touches it."""
    LIMIT = 0.03            # share of one core

    def measure(self, page, seconds=12, aside=False):
        import tkinter as tk
        from tapdeck.app import Tapdeck
        cfg = tempfile.TemporaryDirectory()
        self.addCleanup(cfg.cleanup)
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": cfg.name}):
            root = tk.Tk()
            with mock.patch("tapdeck.rescue.claim_single_instance"):
                app = Tapdeck(root, argparse.Namespace(windowed=True, fullscreen=False, preview=False))
            app.s.set("welcomed", True)
            app.close_overlay()
            app.go(page)

            def pump(s):
                root.after(int(s * 1000), root.quit)
                root.mainloop()
            pump(7)                                        # start-up work is over
            if aside:
                app._aside, app._aside_until = True, time.monotonic() + 600
                pump(1)
            t = os.times()
            t0 = sum(t[:4])
            pump(seconds)
            used = (sum(os.times()[:4]) - t0) / seconds
            app.shutdown()
        print(f"\nidle on {page}{' behind an app' if aside else ''}: {used * 100:.2f} % of one core", file=sys.stderr)
        return used

    def test_home(self):
        self.assertLess(self.measure("home"), self.LIMIT)

    def test_terminal(self):
        self.assertLess(self.measure("terminal"), self.LIMIT)

    def test_behind_another_app(self):
        self.assertLess(self.measure("terminal", aside=True), 0.015)


if __name__ == "__main__":
    unittest.main()
