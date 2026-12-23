"""Update → Packages: versions, one Install button each."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_ui_taps as base  # noqa: E402
from tapdeck import pages_pkgs as pk  # noqa: E402


class LogicTests(unittest.TestCase):
    def test_script_takes_only_package_names(self):
        s = pk.install_script(["curl", "libstdc++6", "x; rm -rf /", "-o", "a:arm64"])
        self.assertIn("--only-upgrade curl libstdc++6 a:arm64 </dev/null", s)

    def test_changed_part(self):
        for old, new, want in (("1.12.3", "1.13.0", "13.0"), ("2.42-7", "2.42-9", "9"), ("", "1.0", "1.0"), ("1.9", "1.19", "19")):
            self.assertEqual(new[pk.changed_part(old, new):], want)

    def test_reason(self):
        self.assertEqual(pk.reason("Reading…\nE: Unable to fetch some archives\nmore"), "Unable to fetch some archives")
        self.assertEqual(pk.reason(""), "it did not work")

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
            order.append(script.split("--only-upgrade ")[1].split()[0]),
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


if __name__ == "__main__":
    unittest.main()
