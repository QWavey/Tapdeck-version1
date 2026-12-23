"""Update → Packages: versions, one Install button each."""
import os
import re
import sys
import unittest
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_ui_taps as base  # noqa: E402
from tapdeck import pages_pkgs as pk  # noqa: E402


class LogicTests(unittest.TestCase):
    def test_script_takes_only_package_names(self):
        s = pk.install_script(["curl", "libstdc++6", "x; rm -rf /", "-o", "ab:arm64"])
        self.assertIn("work curl libstdc++6 ab:arm64 </dev/null", s)
        self.assertIn('HOW="--no-remove --only-upgrade"', s)

    def test_changed_part(self):
        for old, new, want in (("1.12.3", "1.13.0", "13.0"), ("2.42-7", "2.42-9", "9"), ("", "1.0", "1.0"), ("1.9", "1.19", "19")):
            self.assertEqual(new[pk.changed_part(old, new):], want)

    def test_reason(self):
        self.assertEqual(pk.reason("Reading…\nE: Unable to fetch some archives\nmore"), "Unable to fetch some archives")
        self.assertEqual(pk.reason(""), "it did not work")
        self.assertEqual(pk.reason("E: Failed to fetch x  404  Not Found\n@@REFRESH\n@@TRY 2\ndlstatus:1:50:x\nE: Something else"),
                         "Something else", "the last try counts")
        self.assertEqual(pk.reason("no luck\npmstatus:curl:10:x"), "no luck")

    def test_details(self):
        out = "Package: curl\nSize: 270123\nDescription-en: command line tool for transferring data\n more"
        with mock.patch.object(pk, "run_user", lambda *a, **k: (0, out)):
            self.assertEqual(pk.details("curl"), {"text": "command line tool for transferring data", "size": "0.3 MB"})

    def test_chain_follows_the_switches(self):
        from tapdeck.pages_conn import chain
        s = {"upd_full": True, "upd_autoremove": True, "upd_clean": True, "upd_reboot": True}
        self.assertEqual([c.split(" (")[0] for c in chain(s)], ["sudo apt update", "sudo apt full-upgrade -y", "sudo apt autoremove -y",
                                                                "sudo apt clean", "sudo reboot"])
        self.assertEqual(len(chain(dict(s, upd_autoremove=False, upd_clean=False))), 3)


@unittest.skipUnless(base.HAVE_TK, "needs Tk with a display")
class PageTests(unittest.TestCase):
    setUp, tearDown, pump = base.TapTests.setUp, base.TapTests.tearDown, base.TapTests.pump

    def until(self, cond):
        for _ in range(100):
            if cond():
                return
            self.pump(0.1)
        self.fail("timed out")

    def test_install_two_one_after_the_other(self):
        app = self.app
        app.root_runner.password = "test"
        order = []
        app.root_runner.run = lambda script, on_line=None, on_done=None, stdin_text=None, env=None: (
            order.append(re.search(r"^work (\S+) <", script, re.M).group(1)),
            app.root.after(150, on_done, 100 if "openssl" in script else 0, "E: no space left on device"))
        app.s.set("updates_available", 10)
        app.go("packages")
        page = app.current_page
        self.until(lambda: page.items)
        page.install(["curl"])
        page.install(["openssl", "curl"])                     # curl is at work already
        self.assertEqual((page.now, page.queue), ("curl", ["openssl"]))
        self.until(lambda: page.now is None and not page.queue)
        self.assertEqual(order, ["curl", "openssl"])
        self.assertEqual(page.state, {"curl": "done", "openssl": "no space left on device"})
        self.assertEqual(app.s["updates_available"], 9)
        page._filter("SSL")
        self.assertEqual([i[0] for i in page._visible()], ["openssl"])

    def open(self, items=None):
        """The Packages page, with an install that ends when the test says so: ended(rc, out)."""
        app = self.app
        app.root_runner.password = "test"
        self.runs = []
        app.root_runner.run = lambda script, on_line=None, on_done=None, stdin_text=None, env=None: self.runs.append(on_done)
        app.go("packages", items=items)
        self.until(lambda: app.current_page.items)
        return app.current_page

    def test_goes_on_without_the_page_and_is_there_again(self):
        app = self.app
        found = [("curl", "2", "1"), ("vlc", "2", "1"), ("gimp", "2", "1")]
        app.update_job = job = NS(state="done", kind="check", upgradable=list(found), progress=1)
        page = self.open(list(found))
        self.assertFalse(app.update_running())
        page.install(["curl", "vlc"])
        self.until(lambda: self.runs)
        self.assertTrue(app.update_running())
        app.go("home", reset=True)
        app.go("packages", items=list(found))
        page = app.current_page
        self.assertEqual((page.now, page.queue), ("curl", ["vlc"]))
        page.install(["curl"])                                # no second apt beside the first
        self.assertEqual((len(self.runs), page.queue), (1, ["vlc"]))
        self.runs[0](0, "")
        self.until(lambda: len(self.runs) == 2)
        self.assertTrue(app.update_running())
        self.runs[1](100, "E: no luck")
        self.assertFalse(app.update_running())
        self.assertEqual(page.state, {"curl": "done", "vlc": "no luck"})
        self.assertEqual([i[0] for i in job.upgradable], ["vlc", "gimp"])
        self.assertIn("2 packages", page.info.cget("text"))
        app.go("packages", items=[("curl", "2", "1"), ("vlc", "3", "1")])
        self.assertEqual(app.current_page.state, {"curl": "done"}, "vlc has a newer version since the failure")

    def test_the_system_update_takes_over_what_waits(self):
        app = self.app
        page = self.open()
        page.install(["curl", "vlc"])
        self.until(lambda: self.runs)
        app.update_job = NS(state="running", kind="update", progress=0, upgradable=None)
        self.runs[0](0, "")
        self.pump(0.3)
        self.assertEqual((len(self.runs), page.now, page.queue), (1, None, []))
        self.assertFalse(page.jobs.running)
        app.update_job = None

    def test_waits_for_the_extras_of_an_app(self):
        page, said = self.open(), []
        self.app.toast = said.append
        self.app._missing_job = NS(state="running")
        page.install(["curl"])
        self.assertEqual((page.now, len(said)), (None, 1))

    def test_late_details_leave_an_open_dialog_alone(self):
        app, page = self.app, self.open()
        page._details("curl", "1", "2")
        page._search()                                        # opened while apt-cache still works
        dialog = app.overlay
        self.pump(0.6)
        self.assertIs(app.overlay, dialog)
        app.close_overlay()
        page._details("curl", "1", "2")
        self.until(lambda: app.overlay is not None)


if __name__ == "__main__":
    unittest.main()
