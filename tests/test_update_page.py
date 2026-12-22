"""The Update page's own-update, key and restart parts, and the first-start wizard's Startup step (preview mode)."""
import argparse
import os
import sys
import tempfile
import time
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))
except ImportError:
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class UpdatePageTests(unittest.TestCase):
    def setUp(self):
        cfg = tempfile.TemporaryDirectory()
        self.addCleanup(cfg.cleanup)
        os.environ["XDG_CONFIG_HOME"] = cfg.name
        from tapdeck.app import Tapdeck
        self.root = tk.Tk()
        self.errors = []
        self.root.report_callback_exception = lambda *a: self.errors.append(a[1])
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.addCleanup(self.app.shutdown)
        self.pump(0.8)
        self.app.s.set("welcomed", True)
        self.app.close_overlay()

    def pump(self, seconds):
        self.root.after(int(seconds * 1000), self.root.quit)     # worker threads need the real main loop
        self.root.mainloop()

    def wait(self, what):
        end = time.time() + 20
        while time.time() < end and not what():
            self.pump(0.05)
        self.assertTrue(what())

    def all(self, w):
        for c in w.winfo_children():
            yield c
            yield from self.all(c)

    def labels(self, w):
        return [str(getattr(c, "text", "") or (c.cget("text") if isinstance(c, tk.Label) else "")) for c in self.all(w)]

    def page(self):
        from tapdeck.pages_conn import UpdatePage
        self.app.go("update", direction=0)
        self.pump(0.3)
        page = UpdatePage.__new__(UpdatePage)
        page.app, page.box, page.show_log, page.online, page.reboot = self.app, tk.Frame(self.root), False, None, False
        return page

    def test_own_update_runs_once_and_says_when_it_failed(self):
        app, page, fetched, started = self.app, self.page(), [], []
        app.term_usable = lambda: True
        app.selfupdate.prepare_release = lambda tag, token=None: fetched.append(tag) or "/tmp/x"
        app.term_new = lambda title, cmd, on_done=None, force=False: started.append(on_done) or types.SimpleNamespace()
        ended = lambda code: started[-1](type("S", (), {"exit_code": code})())
        page._tapdeck_install("v9.9.9")
        page._tapdeck_install("v9.9.9")
        self.wait(lambda: started)
        page._tapdeck_install("v9.9.9")
        self.pump(0.3)
        self.assertEqual((fetched, len(started)), (["v9.9.9"], 1))
        ended(1)
        self.assertIn("Tapdeck update failed", self.labels(app.overlay))
        self.assertFalse(app._auto_installing)
        self.assertNotEqual(getattr(app, "_auto_installed", None), "v9.9.9")
        page._tapdeck_install("v9.9.9")                                    # it can be tried again
        self.wait(lambda: len(started) == 2)
        ended(0)
        self.assertIn("Tapdeck updated", self.labels(app.overlay))
        self.assertEqual((app._auto_installing, app._auto_installed), (False, "v9.9.9"))
        app.term_new = lambda *a, **k: None                                # no terminal after all
        page._tapdeck_install("v9.9.10")
        self.wait(lambda: not app._auto_installing)
        self.assertEqual(self.errors, [])

    def test_signing_key_runs_once_and_always_says_something(self):
        app, page, runs, said = self.app, self.page(), [], []
        app.toast = said.append
        app.as_root = lambda reason, script, done, then=None, **k: then()
        app.root_runner.run = lambda script, on_done=None, **k: runs.append(on_done)
        page._fix_key()
        page._fix_key()
        self.assertEqual((len(runs), len(said)), (1, 1))
        runs[0](1, "")
        self.assertTrue(said[-1])
        page._fix_key()
        self.assertEqual(len(runs), 2)

    def test_reboot_button_keeps_its_width_with_large_text(self):
        from tapdeck.ui import Button
        app = self.app
        app._set("text_size", "L")
        self.pump(0.3)
        app.reboot_required = lambda: True
        app.go("update", direction=0)
        find = lambda: [b for b in self.all(app.body) if isinstance(b, Button) and b.text == "Reboot"]
        self.wait(find)
        self.pump(0.5)
        self.assertGreaterEqual(find()[0].winfo_width(), 110)

    def test_wizard_startup_step(self):
        from tapdeck import wizard
        from tapdeck.ui import SwitchRow
        app = self.app
        app.s.set("welcomed", False)
        app.s.set("on_top", False)
        app._autostart_on = lambda: True                    # what a normal ./install.sh leaves
        for size in ("M", "L"):
            app._set("text_size", size)
            wizard.run(app, wizard.STEPS.index("startup"))
            self.pump(0.5)
            rows = [r for r in self.all(app.overlay) if isinstance(r, SwitchRow)]
            self.assertEqual([r.switch.value for r in rows[:2]], [True, False])
            for r in rows:                                  # the texts are not cut off either
                self.assertLessEqual(r.sub.winfo_y() + r.sub.winfo_reqheight(), r.winfo_height())
            self.assertLessEqual(app.overlay.winfo_children()[0].winfo_reqheight(), 480, f"fits at size {size}")
        app.back()                                          # Esc
        self.assertIsNone(app.overlay)
        self.assertTrue(app.s["welcomed"], "it does not come back at the next start")
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
