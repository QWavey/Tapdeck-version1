"""What was still missing from the owner's list: the way back from apps, really off, watching an update, buttons
for SDR and Flipper, missing programs of scripts and forms, green root tabs. (The window is the preview's.)"""
import argparse
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tapdeck import bars, osk, startup

try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))
except ImportError:
    HAVE_TK = False


class SwitchKeyTests(unittest.TestCase):
    """XFCE, "Stay on top": Alt+Tab is off in front of Tapdeck only."""

    def follow(self, desktop="XFCE", **kw):
        guard = mock.Mock()
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desktop}), \
                mock.patch.object(bars, "window_keys", lambda: {"alt-tab": "none"}):
            startup.follow_guarded(guard, True, True, "", **kw)
        return guard

    def test_off_in_front_of_tapdeck_and_back_behind_an_app(self):
        self.follow().take.assert_called_once_with({"alt-tab": "none"})
        guard = self.follow(aside=True)
        guard.take.assert_not_called()
        guard.give_back.assert_called_once_with(kind=bars.WINDOW_KEYS)

    def app(self, desktop="XFCE", on_top=True):
        from tapdeck.app import Tapdeck
        seen = []
        app = mock.Mock(preview=False, s={"on_top": on_top}, _aside=False, _aside_until=0, _left=True, _focused=True,
                        _guard_lock=threading.Lock())
        app.bg = lambda work, done=None: work()
        app.startup.follow_guarded = lambda guard, on, full, owner, aside: seen.append(aside)

        def switch_keys():
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desktop}):
                Tapdeck.switch_keys(app)
        app.switch_keys = switch_keys
        return Tapdeck, app, seen

    def test_follows_every_change(self):
        cls, app, seen = self.app()
        cls.step_aside(app)
        self.assertEqual(seen, [True])
        app._aside_until, app._left = 0, True
        cls._regain_top(app)
        self.assertEqual(seen, [True, False])
        cls._regain_top(app)
        self.assertEqual(len(seen), 2, "only when something changed")

    def test_only_there(self):
        for kw in ({"desktop": "KDE"}, {"desktop": "GNOME"}, {"on_top": False}):
            cls, app, seen = self.app(**kw)
            cls.step_aside(app)
            self.assertEqual(seen, [], kw)


class TouchKeyboardTests(unittest.TestCase):
    """GNOME's keyboard comes after a touch although it is off in GNOME's settings."""

    def found(self, off=(), desktop="gnome", on=True, others=()):
        with mock.patch.object(osk, "detect", lambda: list(others)), \
                mock.patch.object(startup, "edge_block_status", lambda: {"desktop": desktop, "on": on}):
            return osk.found(off)

    def test_counts_as_on_until_switched_off(self):
        self.assertEqual(self.found(), [osk.TOUCH])
        self.assertEqual(self.found([osk.TOUCH]), [])
        self.assertEqual(self.found(["gnome"]), [], "off since an older Tapdeck")
        self.assertEqual(self.found([osk.TOUCH], others=["gnome"]), ["gnome"], "switched on in GNOME itself")
        self.assertEqual(self.found(on=False), [], "without the extension nothing can be done")
        self.assertEqual(self.found(desktop="kde"), [])

    def test_off_and_on_changes_nothing_in_gnome(self):
        with mock.patch.object(osk, "run_user") as run, mock.patch.object(osk.shutil, "which", lambda n: n):
            self.assertEqual(osk.disable([osk.TOUCH]), (True, ""))
            self.assertEqual(osk.enable([osk.TOUCH]), (True, ""))
            run.assert_not_called()

    def test_the_extension_reads_it(self):
        with open(os.path.join(startup._kiosk_src(), "extension.js"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("saved.osk_disabled", text)
        self.assertTrue(osk.TOUCH.startswith("gnome"))


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tests  # noqa: F401  (hidden desktop, no sound)
        from tapdeck import __version__
        from tapdeck.app import Tapdeck
        from tapdeck.settings import Settings
        cls.cfg = tempfile.TemporaryDirectory()
        cls.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": cls.cfg.name})
        cls.env.start()
        s = Settings()
        s.data.update(welcomed=True, seen_version=__version__, osk_asked=True, animations=False)
        s.save()
        cls.root = tk.Tk()
        cls.errors = []
        cls.root.report_callback_exception = lambda *a: cls.errors.append(a[1])
        with mock.patch.object(Tapdeck, "_start_hotplug", lambda self: None):
            cls.app = Tapdeck(cls.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        cls.pump(0.5)

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        cls.env.stop()
        cls.cfg.cleanup()

    def setUp(self):
        self.errors.clear()

    def tearDown(self):
        self.app.close_overlay(animate=False)
        self.app.go("home", reset=True, direction=0)
        self.assertEqual(self.errors, [])

    @classmethod
    def pump(cls, seconds):
        cls.root.after(max(1, int(seconds * 1000)), cls.root.quit)
        cls.root.mainloop()

    def wait(self, test, seconds=20):
        end = time.monotonic() + seconds
        while not test():
            self.assertLess(time.monotonic(), end, "waited in vain")
            self.pump(0.03)

    def all(self, top=None):
        for w in (top or self.root).winfo_children():
            yield w
            yield from self.all(w)

    def button(self, text, top=None):
        return next((w for w in self.all(top) if getattr(w, "text", None) == text and hasattr(w, "command")), None)

    def texts(self, top=None):
        out = []
        for w in self.all(top):
            out.append(w.cget("text") if isinstance(w, tk.Label) else " ".join(
                str(getattr(w, k)) for k in ("title", "text", "sub", "label") if isinstance(getattr(w, k, None), str)))
        return "\n".join(filter(None, out))


class HouseTests(AppTests):
    """The small house at the edge of other programs: KDE and XFCE with "Stay on top"."""

    def aside(self, desktop, on_top):
        a = self.app
        a.s.data["on_top"] = on_top
        self.addCleanup(lambda: (a.s.data.update(on_top=False), vars(a).update(_aside=False), a.float_keys.update()))
        a._aside, a._focused = False, True
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desktop, "DISPLAY": os.environ.get("DISPLAY", ":0")}):
            a.float_keys.update()
            self.assertIsNone(a.float_keys.win, "nothing over Tapdeck itself")
            a._focused = False
            a.float_keys.update()
            self.assertIsNone(a.float_keys.win, "a lost focus is taken back, that needs no house")
            a._aside = True
            a.float_keys.update()
            return a.float_keys.kind

    def test_leads_back(self):
        for desktop in ("KDE", "XFCE"):
            self.assertEqual(self.aside(desktop, True), "home")
            self.app.float_keys.win.winfo_children()[0].command()
            self.assertFalse(self.app._aside)
            self.assertIsNone(self.app.float_keys.win)

    def test_not_where_there_is_another_way(self):
        self.assertIsNone(self.aside("KDE", False))
        self.assertIsNone(self.aside("GNOME", True), "the extension's pill")


del AppTests                    # (only the ones built on it are tests)

if __name__ == "__main__":
    unittest.main()
