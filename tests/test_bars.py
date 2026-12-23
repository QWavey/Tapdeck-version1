"""The desktop's own bars: KDE and XFCE panels (bars.py), the GNOME extension (startup.py).
The extension itself is tested in a real GNOME Shell, see tests/gnome."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tapdeck import bars, startup  # noqa: E402


def which(name):
    return "/usr/bin/" + name


class StraightBackTests(unittest.TestCase):
    """Back in Tapdeck within the two seconds in which it lets an opened app's window come up."""

    def back(self, focus):
        from tapdeck.app import Tapdeck
        later = []
        app = mock.Mock(_aside=True, _aside_until=time.monotonic() + 2, s={"on_top": True})
        app.root.after = lambda ms, fn: later.append(fn)
        app._has_focus.return_value = focus
        app._regain_top = lambda: Tapdeck._regain_top(app)
        Tapdeck._regain_top(app, mock.Mock())
        self.assertTrue(app._aside, "not yet: it may be a blip")
        app._aside_until = 0
        later[0]()
        return app

    def test_counts_when_tapdeck_still_has_the_focus(self):
        app = self.back(True)
        self.assertFalse(app._aside)
        app.root.attributes.assert_called_with("-topmost", True)

    def test_a_blip_does_not(self):
        app = self.back(False)
        self.assertTrue(app._aside)
        app.root.attributes.assert_not_called()


class PlanTests(unittest.TestCase):
    def plan(self, desktop, answer):
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desktop}), \
                mock.patch.object(bars, "run_user", answer), mock.patch.object(bars.shutil, "which", which):
            return bars.plan()

    def test_kde_each_panel_gets_its_own_setting_back(self):
        take, restore = self.plan("KDE", lambda cmd, timeout=None: (0, "3=none;27=dodgewindows;30=autohide;"))
        self.assertEqual(len(take), 2, "the panel that hides already stays as it is")
        self.assertIn("panelById(3)", take[0])
        self.assertIn("autohide", take[0])
        self.assertIn("panelById(27)", restore[1])
        self.assertIn("dodgewindows", restore[1])

    def test_xfce(self):
        def answer(cmd, timeout=None):
            if "-l" in cmd:
                return 0, "/panels\n/panels/dark-mode\n/panels/panel-1/size\n/panels/panel-1/length\n/panels/panel-2/size"
            return (0, "1") if "panel-1" in cmd[-1] else (1, "Property does not exist")
        take, restore = self.plan("XFCE", answer)
        self.assertEqual(len(take), 2)
        self.assertTrue(all(c.endswith("-s 2") for c in take))
        self.assertTrue(restore[0].endswith("-s 1"))
        self.assertTrue(restore[1].endswith("-s 0"), "never set: back to the default")

    def test_nothing_elsewhere_or_without_an_answer(self):
        self.assertEqual(self.plan("GNOME", None), ([], []))
        self.assertEqual(self.plan("KDE", lambda cmd, timeout=None: (1, "no plasmashell")), ([], []))


XFCONF = r"""#!/bin/sh
# stands in for xfconf-query: one panel, its setting in a file
case "$*" in
  *-l*) echo /panels/panel-1/size;;
  *-s*) for v; do :; done; echo "$v" > "$STORE";;
  *) cat "$STORE";;
esac
"""


@unittest.skipUnless(os.name == "posix", "needs a POSIX shell")
class LifeTests(unittest.TestCase):
    """With real processes: the panel comes back however Tapdeck ends."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        tool = os.path.join(d, "xfconf-query")
        with open(tool, "w") as fh:
            fh.write(XFCONF)
        os.chmod(tool, 0o755)
        self.store = os.path.join(d, "store")
        self.write("1")
        self.env = dict(os.environ, PATH=d + os.pathsep + os.environ["PATH"], STORE=self.store, HOME=d,
                        XDG_STATE_HOME=os.path.join(d, "state"), XDG_CONFIG_HOME=os.path.join(d, "conf"),
                        XDG_CURRENT_DESKTOP="XFCE", PYTHONPATH=ROOT)
        self.script = os.path.join(d, "state", "tapdeck", "bars-restore.sh")
        self.autostart = os.path.join(d, "conf", "autostart", "tapdeck-bars-restore.desktop")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, value):
        with open(self.store, "w") as fh:
            fh.write(value)

    def value(self):
        with open(self.store) as fh:
            return fh.read().strip()

    def start(self, then="time.sleep(60)"):
        proc = subprocess.Popen([sys.executable, "-c", "import time, sys\nfrom tapdeck import bars\n"
                                 f"print(bars.take_over(), flush=True)\n{then}"],
                                env=self.env, stdout=subprocess.PIPE, text=True)
        self.addCleanup(proc.stdout.close)
        self.assertEqual(proc.stdout.readline().strip(), "True")
        return proc

    def restored(self, value="1"):
        end = time.monotonic() + 10
        while time.monotonic() < end and (self.value() != value or os.path.exists(self.script)):
            time.sleep(0.05)
        self.assertEqual(self.value(), value)
        self.assertFalse(os.path.exists(self.script))
        self.assertFalse(os.path.exists(self.autostart))

    def test_killed(self):
        proc = self.start()
        self.assertEqual(self.value(), "2")
        self.assertTrue(os.path.exists(self.autostart), "for a power cut")
        proc.send_signal(signal.SIGKILL)
        proc.wait()
        self.restored()

    def test_switched_off(self):
        proc = self.start("bars.give_back()\nprint(open(__import__('os').environ['STORE']).read().strip(), flush=True)\n"
                          "time.sleep(60)")
        self.assertEqual(proc.stdout.readline().strip(), "1", "back while Tapdeck still runs")
        proc.kill()
        proc.wait()
        self.restored()

    def test_restarted_in_place(self):
        # Tapdeck restarts with exec: same process, and the user's own setting must survive that
        again = ("import os\nif len(sys.argv) < 2: os.execv(sys.executable, [sys.executable, '-c', "
                 "'import time\\nfrom tapdeck import bars\\nprint(bars.take_over(), flush=True)\\ntime.sleep(60)', 'x'])")
        proc = self.start(again)
        self.assertEqual(proc.stdout.readline().strip(), "True")
        self.assertEqual(self.value(), "2")
        proc.kill()
        proc.wait()
        self.restored()

    def test_after_a_power_cut_the_old_setting_is_not_forgotten(self):
        os.makedirs(os.path.dirname(self.script))
        self.write("2")                                  # still hidden from before the cut
        with mock.patch.dict(os.environ, self.env):
            script, _lock, autostart = bars._paths()
            put = "xfconf-query -c xfce4-panel -p /panels/panel-1/autohide-behavior -n -t uint -s 1"
            with open(script, "w") as fh:
                fh.write(bars.restore_script([put], script, autostart))
        proc = self.start()
        self.assertEqual(self.value(), "2")
        proc.kill()
        proc.wait()
        self.restored("1")


class GnomeExtensionTests(unittest.TestCase):
    """follow_on_top against a stand-in for gsettings and gnome-extensions."""

    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.lists = {"enabled-extensions": ["dock@x"], "disabled-extensions": []}
        self.known = True                                # GNOME has seen the extension (logged in since)
        self.info = "  State: ACTIVE\n  Version: 2"
        for p in (mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME", "HOME": self.home.name,
                                               "USERPROFILE": self.home.name}),
                  mock.patch("tapdeck.privileged.run_user", self.run_user), mock.patch("shutil.which", which)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.home.cleanup)

    def run_user(self, cmd, timeout=None):
        if cmd[:2] == ["gsettings", "get"]:
            return 0, str(self.lists[cmd[3]])
        if cmd[:2] == ["gsettings", "set"] and cmd[3] in self.lists:
            self.lists[cmd[3]] = [x.strip(" '") for x in cmd[4].strip("[]").split(",") if x.strip()]
        if cmd[:2] == ["gnome-extensions", "list"]:
            return 0, "\n".join(x for x in self.lists["enabled-extensions"] if x not in self.lists["disabled-extensions"])
        if cmd[0] == "gnome-extensions":
            if not self.known:
                return 2, "Extension does not exist"
            if cmd[1] == "info":
                return 0, self.info
            on = self.lists["enabled-extensions"]
            if cmd[1] == "enable" and cmd[2] not in on:
                on.append(cmd[2])
            if cmd[1] == "disable" and cmd[2] in on:
                on.remove(cmd[2])
        return 0, ""

    def on(self):
        return startup.KIOSK_UUID in self.lists["enabled-extensions"]

    def test_first_time_waits_for_the_next_login(self):
        self.known = False
        owner, msg = startup.follow_on_top(True, "")
        self.assertEqual(owner, "on_top")
        self.assertIn("next login", msg)
        self.assertTrue(self.on())
        self.assertIn("dock@x", self.lists["enabled-extensions"], "the others stay")
        self.assertIn("log out", startup.edge_block_status()["note"])
        self.assertEqual(startup.follow_on_top(True, owner), ("on_top", ""), "said once")
        self.assertEqual(startup.follow_on_top(False, owner), ("", ""))
        self.assertFalse(self.on())

    def test_full_screen_is_enough(self):
        owner, msg = startup.follow_on_top(False, "", full=True)
        self.assertEqual((owner, self.on()), ("on_top", True))
        self.assertEqual(startup.follow_on_top(False, "off", full=True)[0], "off")
        self.assertEqual(startup.follow_on_top(False, owner, full=True)[0], "on_top")
        self.assertEqual(startup.follow_on_top(False, owner)[0], "", "a window again: gone with it")
        self.assertFalse(self.on())

    def test_dock_goes_until_the_extension_runs(self):
        dock = "dash-to-dock@micxgx.gmail.com"
        self.lists["enabled-extensions"].append(dock)
        guard = mock.Mock()

        def took(on_top=False, full=True, owner="on_top"):
            guard.reset_mock()
            startup.follow_guarded(guard, on_top, full, owner)
            if guard.take.called:
                self.assertFalse(guard.give_back.called)
                return {st.uuid: v for st, v in guard.take.call_args[0][0].items()}
            guard.give_back.assert_called_once_with(kind="gnome-extension ")
        self.known = False                               # waits for the next login
        self.assertEqual(took(), {dock: "off"})
        self.known = True
        self.info = "  State: INACTIVE\n  Version: 4"
        self.assertEqual(took(on_top=True), {dock: "off"})
        self.info = "  State: ACTIVE\n  Version: 3"       # that one hides the bars in on-top mode only
        self.assertEqual(took(), {dock: "off"})
        self.assertIsNone(took(on_top=True))
        self.info = "  State: ACTIVE\n  Version: 4"
        self.assertIsNone(took())
        self.known = False
        self.assertIsNone(took(owner="off"), "you want GNOME left alone")
        self.assertIsNone(took(full=False), "Tapdeck is an ordinary window")

    def test_gnome_that_does_not_answer_is_no_choice(self):
        owner, _ = startup.follow_on_top(True, "")
        with mock.patch("tapdeck.privileged.run_user", lambda *a, **k: (124, "gsettings timed out")):
            self.assertEqual(startup.follow_on_top(True, owner), ("on_top", ""))

    def test_what_the_user_chose_stays(self):
        startup.edge_block(True)
        self.assertEqual(startup.follow_on_top(True, "")[0], "user", "was on before on-top mode")
        self.assertEqual(startup.follow_on_top(False, "user")[0], "user")
        self.assertTrue(self.on())
        startup.edge_block(False)
        self.assertEqual(startup.follow_on_top(True, "off")[0], "off")
        self.assertFalse(self.on())

    def test_disabled_in_gnomes_own_app_counts_too(self):
        owner, _ = startup.follow_on_top(True, "")
        self.lists["enabled-extensions"].remove(startup.KIOSK_UUID)
        self.assertEqual(startup.follow_on_top(True, owner)[0], "off")
        self.assertFalse(self.on())

    def test_update_refreshes_the_installed_copy(self):
        owner, _ = startup.follow_on_top(True, "")
        js = os.path.join(startup._kiosk_dest(), "extension.js")
        with open(js, "w") as fh:
            fh.write("// an old version")
        self.assertIn("next login", startup.follow_on_top(True, owner)[1])
        self.assertEqual(startup.follow_on_top(True, owner), ("on_top", ""), "said once")
        self.assertGreater(os.path.getsize(js), 1000)

    def test_status_in_words(self):
        startup.follow_on_top(True, "")
        note = lambda: startup.edge_block_status()["note"]  # noqa: E731
        with open(os.path.join(startup._kiosk_dest(), "metadata.json")) as fh:
            self.info = f"  State: ACTIVE\n  Version: {json.load(fh)['version']}"
        self.assertEqual(note(), "works")
        version = self.info.split()[-1]
        self.info = "  State: ACTIVE\n  Version: 1"
        self.assertIn("works; its update", note())
        self.info = "  State: OUT OF DATE"                  # the first version had no number at all
        self.assertIn("after your next login", note())
        self.info = "  State: OUT OF DATE\n  Version: " + version
        self.assertIn("too new", note())
        self.info = "  State: ERROR\n  Version: " + version
        self.assertIn("error", note())


if __name__ == "__main__":
    unittest.main()
