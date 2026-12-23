"""What is running (switcher.py, windows.py): the list of windows on every desktop, and the sheet that shows it.
GNOME's side of it is tested in a real GNOME Shell, see tests/gnome."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tapdeck import bars, guard, switcher, windows  # noqa: E402
from tapdeck.catalog import App  # noqa: E402

try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))
except ImportError:
    HAVE_TK = False

XPROP = '''== 0x2a00007
WM_CLASS(STRING) = "xfce4-panel", "Xfce4-panel"
_NET_WM_NAME(UTF8_STRING) = "xfce4-panel"
WM_NAME(STRING) = "xfce4-panel"
_NET_WM_STATE(ATOM) = _NET_WM_STATE_STICKY
_NET_WM_WINDOW_TYPE(ATOM) = _NET_WM_WINDOW_TYPE_DOCK
== 0x3000003
WM_CLASS(STRING) = "tapdeck", "Tapdeck"
_NET_WM_NAME(UTF8_STRING) = "Tapdeck"
== 0x3a00003
WM_CLASS(STRING) = "Navigator", "firefox-esr"
_NET_WM_NAME(UTF8_STRING) = "Say \\"hi\\" — Mozilla Firefox"
WM_NAME(COMPOUND_TEXT) = "Say"
_NET_WM_STATE(ATOM) = _NET_WM_STATE_MAXIMIZED_VERT, _NET_WM_STATE_HIDDEN
_NET_WM_WINDOW_TYPE(ATOM) = _NET_WM_WINDOW_TYPE_NORMAL
== 0x4000001
WM_CLASS:  not found.
_NET_WM_NAME:  not found.
WM_NAME(STRING) = "old program"
_NET_WM_STATE:  not found.
'''


class ListTests(unittest.TestCase):
    def test_gnome(self):
        found = [{"id": "7", "title": "It's \"new\" — ü\n", "wm_class": "firefox", "app_id": "firefox.desktop", "app": "Firefox",
                  "icon": "firefox", "minimized": True, "workspace": 0}, {"id": "8", "title": "x", "wm_class": "Tapdeck"}]
        text = repr((json.dumps(found, ensure_ascii=False),))
        got = windows.parse_kiosk((0, text))
        self.assertEqual([(w["id"], w["title"], w["minimized"]) for w in got], [("7", "It's \"new\" — ü\n", True)])
        self.assertEqual(windows.parse_kiosk((0, "('[]',)")), [])
        for bad in ((1, "Error: no such object"), (0, "garbage"), (0, "('{',)"), (0, "()")):
            self.assertIsNone(windows.parse_kiosk(bad))

    def test_x11(self):
        got = windows.parse_xprop(XPROP)
        self.assertEqual([(w["id"], w["title"], w["minimized"]) for w in got],
                         [("x:0x3a00003", 'Say "hi" — Mozilla Firefox', True), ("x:0x4000001", "old program", False)])
        got = windows.parse_wmctrl("0x02a00007 -1 xfce4-panel.Xfce4-panel  kali xfce4-panel\n"
                                   "0x03a00003  0 Navigator.firefox-esr  kali Say hi - Firefox\n0x05  0 a.b  kali\n")
        self.assertEqual([(w["id"], w["title"]) for w in got], [("x:0x03a00003", "Say hi - Firefox"), ("x:0x05", "")])

    def test_kde(self):
        entry = "('0_{%s}', %s, '%s', 100, 0.8, {'subtext': <'Activate'>})"
        some = [entry % ("ab-1", "'Tapdeck'", ""), entry % ("ab-2", '"It\'s, (new)"', "firefox")]
        self.assertEqual([(w["id"], w["title"], w["icon"]) for w in windows.parse_krunner((0, "([" + ", ".join(some) + "],)"))],
                         [("k:{ab-2}", "It's, (new)", "firefox")])
        self.assertIsNone(windows.parse_krunner((0, "([" + some[1] + "],)")), "Tapdeck is missing: not the whole list")
        self.assertIsNone(windows.parse_krunner((1, "no KWin")))

    def ask(self, desktop, session, answer, tools=("gdbus",)):
        calls = []

        def run(cmd, timeout=None):
            calls.append(cmd)
            return answer
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desktop, "XDG_SESSION_TYPE": session, "DISPLAY": ":0"}), \
                mock.patch.object(windows, "run_user", run), \
                mock.patch.object(windows.shutil, "which", lambda n: n if n in tools else None):
            return windows.listing(), calls

    def test_says_why_it_knows_nothing(self):
        (found, note), calls = self.ask("GNOME", "wayland", (1, "no such object"))
        self.assertIsNone(found)
        self.assertIn("log out", note)
        self.assertEqual(len(calls), 2)              # (and whether the extension is switched on)
        self.assertIn("wmctrl", self.ask("XFCE", "x11", (0, ""), tools=())[0][1])
        self.assertEqual(self.ask("KDE", "wayland", (0, "([],)"))[0], (None, windows.NOT_KNOWN))
        self.assertEqual(self.ask("sway", "wayland", (0, ""))[0], (None, windows.NOT_KNOWN))
        self.assertEqual(self.ask("XFCE", "x11", (0, ""), tools=("wmctrl",))[0], ([], ""))

    def test_go_there_and_close(self):
        calls = []
        with mock.patch.object(windows, "run_user", lambda cmd, timeout=None: (calls.append(cmd), (0, "(true,)"))[1]), \
                mock.patch.object(windows.shutil, "which", lambda n: n == "wmctrl"):
            for ident in ("7", "x:0x3a", "k:{ab}"):
                self.assertTrue(windows.activate({"id": ident}))
                self.assertTrue(windows.close({"id": ident}))
        self.assertEqual([c[-1] for c in calls[:2]], ["7", "7"])
        self.assertEqual([c[-2].rsplit(".", 1)[-1] for c in calls[:2]], ["Activate", "Close"])
        self.assertEqual(calls[2:4], [["wmctrl", "-i", "-a", "0x3a"], ["wmctrl", "-i", "-c", "0x3a"]])
        self.assertEqual([c[-2] for c in calls[4:]], ["0_{ab}", "1_{ab}"])
        with mock.patch.object(windows, "run_user", lambda cmd, timeout=None: (0, "(false,)")):
            self.assertFalse(windows.activate({"id": "7"}), "it was closed meanwhile")

    def test_which_app(self):
        apps = [App("firefox-esr", "Firefox ESR", "", "/usr/lib/firefox-esr/firefox-esr %u", False, icon="firefox-esr"),
                App("org.gnome.Nautilus", "Files", "", "nautilus", False, icon="org.gnome.Nautilus")]
        d = lambda **kw: windows.describe(windows._window(1, **kw), apps)  # noqa: E731
        self.assertEqual(d(wm_class="Navigator.firefox-esr"), ("Firefox ESR", "firefox-esr"))
        self.assertEqual(d(app_id="org.gnome.Nautilus.desktop", app="Dateien"), ("Dateien", "org.gnome.Nautilus"))
        self.assertEqual(d(app_id="window:3", app="xterm", wm_class="XTerm"), ("Xterm", "xterm"))
        self.assertEqual(d(wm_class="xterm.XTerm", icon=". GThemedIcon utilities-terminal terminal")[1], "utilities-terminal")
        self.assertEqual(d(title="My page — Konqueror")[0], "Konqueror")
        self.assertEqual(d()[0], "Window")


class XfceKeysTests(unittest.TestCase):
    def test_alt_tab_and_nothing_else(self):
        out = ("/xfwm4/custom/<Alt>Tab                  cycle_windows_key\n/xfwm4/custom/<Alt><Shift>Tab   cycle_reverse_windows_key\n"
               "/xfwm4/custom/<Alt>F4   close_window_key\n/xfwm4/custom/<Super>Tab   switch_window_key\n/xfwm4/custom/override  true\n")
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "XFCE"}), mock.patch.object(bars.shutil, "which", lambda n: n), \
                mock.patch.object(bars, "run_user", lambda *a, **k: (0, out)):
            keys = bars.window_keys()
        self.assertEqual([k.prop.rsplit("/", 1)[1] for k in keys], ["<Alt>Tab", "<Alt><Shift>Tab", "<Super>Tab"])
        self.assertTrue(all(k.id.startswith(bars.WINDOW_KEYS) for k in keys))
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE"}):
            self.assertEqual(bars.window_keys(), {})


@unittest.skipUnless(os.name == "posix", "needs a POSIX shell")
class DockSettingTests(unittest.TestCase):
    """The dock's switch with a stand-in for gsettings: the list of disabled extensions in a file."""

    def test_off_and_on_again_leaves_the_others_alone(self):
        dock = guard.GnomeExtension("dash-to-dock@micxgx.gmail.com")
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/gsettings", "w") as fh:
                fh.write(f'#!/bin/sh\ncase $1 in get) cat "{d}/list";; set) echo "$4" > "{d}/list";; esac\n')
            os.chmod(d + "/gsettings", 0o755)
            env = dict(os.environ, PATH=d + ":" + os.environ["PATH"])
            for before, off, on in (("@as []", f"['{dock.uuid}']", "[]"), ("['a@b']", f"['a@b', '{dock.uuid}']", "['a@b']"),
                                    (f"['{dock.uuid}', 'a@b']", None, "['a@b']"), (f"['x', '{dock.uuid}', 'y']", None, "['x', 'y']")):
                with open(d + "/list", "w") as fh:
                    fh.write(before + "\n")
                for value, want in (("off", off or before), ("on", on)):
                    subprocess.run(dock.write(value), env=env, check=True)
                    with open(d + "/list") as fh:
                        self.assertEqual(fh.read().strip(), want)


class DockNameTests(unittest.TestCase):
    def test_no_strange_names_in_a_shell_script(self):
        for bad in ("a'; rm -rf ~; '", "a b", ""):
            self.assertRaises(ValueError, guard.GnomeExtension, bad)

    def test_state(self):
        dock = guard.GnomeExtension("dock@x")
        for answer, want in (((0, "a@b\ndock@x"), "on"), ((0, "a@b"), "off"), ((127, "not installed"), None)):
            with mock.patch.object(guard, "run_user", lambda *a, **k: answer):
                self.assertEqual(dock.read(), want)


class AskedTests(unittest.TestCase):
    def test_once_and_only_when_it_is_fresh(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": d}):
            path = os.path.join(d, "tapdeck-windows")
            self.assertFalse(switcher.asked())
            for age, want in ((0, True), (60, False)):
                with open(path, "w") as fh:
                    fh.write("open")
                os.utime(path, (time.time() - age,) * 2)
                self.assertIs(switcher.asked(), want)
                self.assertFalse(os.path.exists(path))


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class SheetTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.TemporaryDirectory()
        self.addCleanup(self.cfg.cleanup)
        os.environ["XDG_CONFIG_HOME"] = self.cfg.name
        from tapdeck import __version__, anim
        from tapdeck.app import Tapdeck
        from tapdeck.settings import Settings
        s = Settings()
        s.data.update(welcomed=True, seen_version=__version__, osk_asked=True, animations=False)     # nothing pops up
        s.save()
        self.addCleanup(setattr, anim, "ENABLED", True)
        self.root = tk.Tk()
        self.errors = []
        self.root.report_callback_exception = lambda *a: self.errors.append(a[1])
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.app._hotplug = lambda *a: None                  # no demo banner: it would take the tap beside the sheet
        self.pump(0.3)

    def tearDown(self):
        self.app.shutdown()
        self.assertEqual(self.errors, [])

    def pump(self, seconds):
        self.root.after(max(1, int(seconds * 1000)), self.root.quit)
        self.root.mainloop()

    def until(self, cond, what, seconds=20):
        end = time.monotonic() + seconds
        while not cond():
            self.assertLess(time.monotonic(), end, what)
            self.pump(0.05)

    @property
    def sheet(self):
        return getattr(self.app.overlay, "switcher", None)

    def open(self, keys=False, cards=3):
        switcher.toggle(self.app, keys=keys)
        self.until(lambda: self.sheet and self.sheet.spin is None and len(self.sheet.cards) == cards, "the windows are listed")
        self.pump(0.1)
        return self.sheet

    def titles(self):
        return [self.sheet.cards[i].title for i in self.sheet.order]

    def tap(self, w, x, y):
        self.until(lambda: w.winfo_height() > 50, "it is laid out")
        x = x % w.winfo_width()                                  # (negative: from the right)
        w.event_generate("<ButtonPress-1>", x=x, y=y)
        w.event_generate("<ButtonRelease-1>", x=x, y=y)
        self.pump(0.15)

    def key(self, keysym, shift=False, widget=None):
        """What the window's first look at every key does with it. True = nobody else gets it."""
        return self.app._key_sound(NS(widget=widget or self.root, keysym=keysym, char="\r", state=int(shift), time=0)) == "break"

    def drag(self, w, dy):
        w.event_generate("<ButtonPress-1>", x=20, y=60)
        for i in range(1, 6):
            w.event_generate("<B1-Motion>", x=20, y=60 + dy * i // 5)
        w.event_generate("<ButtonRelease-1>", x=20, y=60 + dy)
        self.pump(0.15)

    def test_lists_and_closes(self):
        app = self.app
        app.term_new("nmap", "nmap -h", show=False)
        self.open(cards=4)
        self.assertEqual(self.titles(), ["Firefox ESR", "GIMP", "Wireshark", "nmap"])
        self.assertTrue(self.sheet.cards["3"].sub.startswith("Minimised"))
        card = self.sheet.cards["2"]
        self.tap(card, -20, 50)
        self.until(lambda: not card.winfo_exists() or card.closing, "its X was tapped")
        self.until(lambda: "2" not in self.sheet.cards, "it closed")
        self.assertEqual(len(app.windows.open), 2)
        # a window that asks about unsaved work stays, and says so
        with mock.patch.object(app.windows, "close", lambda win: True):
            self.sheet.ask_close("1")
            self.sheet.closing["1"] -= 5
            self.sheet.render()
        self.assertEqual(self.sheet.cards["1"].sub, switcher.STILL_OPEN)
        # beside the sheet: closed
        win = app.overlay
        win.event_generate("<ButtonPress-1>", x=100, y=-20)
        self.assertIsNone(app.overlay)

    def test_a_running_tab_asks_and_the_sheet_comes_back(self):
        from tapdeck.ui import Button
        app = self.app
        app.term_new("nmap", "nmap -h", show=False)
        self.open(cards=4)

        def answer(label):
            asked = app.overlay
            self.assertFalse(hasattr(asked, "switcher"))
            found = []

            def walk(w):
                for c in w.winfo_children():
                    if isinstance(c, Button) and c.text == label:
                        found.append(c)
                    walk(c)
            walk(asked)
            found[0].command()
            self.until(lambda: self.sheet is not None, "the sheet is back")
        tab = self.sheet.order[-1]
        self.sheet.ask_close(tab)
        answer("Cancel")
        self.assertEqual(len(app.sessions), 1)
        self.sheet.ask_close(tab)
        answer("Close")
        self.assertEqual(app.sessions, [])
        self.sheet.ask_all()
        self.assertEqual(len(app.windows.open), 3, "nothing without an answer")
        answer("Close all")
        self.until(lambda: self.sheet.empty is not None, "nothing left")
        self.assertEqual(app.windows.open, [])

    def test_to_a_window_steps_aside(self):
        app = self.app
        self.open()
        app.s.set("on_top", True)
        shown = []
        with mock.patch.object(app, "preview", False), mock.patch.object(app, "windows", NS(activate=lambda w: shown.append(w["id"]) or True)):
            card = self.sheet.cards["2"]
            self.tap(card, 60, 50)
            self.until(lambda: shown, "asked for")
            self.assertEqual((shown, app._aside, app.overlay), (["2"], True, None))
            self.assertFalse(bool(self.root.attributes("-topmost")))
            for _ in range(4):
                app._keep_front()
            self.assertTrue(app._aside, "it doesn't jump back")
            app.windows.activate = lambda w: False
            switcher.show_window(app, {"id": "9"})
            self.until(lambda: not app._aside, "the window is gone: Tapdeck is in front again")
        app.s.set("on_top", False)

    def test_to_a_terminal_tab(self):
        app = self.app
        for name in ("one", "two"):
            app.term_new(name, name, show=False)
        self.open(cards=5)
        self.sheet.open(self.sheet.order[3])
        self.pump(0.2)
        self.assertEqual((app.stack[-1][0], app.sessions[app.term_cur].title), ("terminal", "one"))
        self.open(cards=5)
        self.sheet.open(self.sheet.order[4])
        self.assertEqual((app.overlay, app.current_page.session().title), (None, "two"))

    def test_swipe_up_from_the_bottom_bar(self):
        app = self.app
        app.go("wifi")
        self.pump(0.2)
        home = app._nav_btns["home"]
        self.drag(home, -45)
        self.assertEqual((app.overlay, app.stack[-1][0]), (None, "wifi"), "too short: neither a tap nor a swipe")
        self.drag(home, -100)
        self.assertIsNotNone(self.sheet)
        self.assertEqual(app.stack[-1][0], "wifi", "the button it started on stays quiet")
        app.back()
        self.tap(home, 20, 60)
        self.assertEqual(app.stack[-1][0], "home", "a tap is still a tap")
        self.drag(app.stage, -100)
        self.assertIsNone(app.overlay, "only from the bar")

    def test_shift_enter(self):
        app = self.app
        self.assertFalse(self.key("Return"))
        self.assertTrue(self.key("Return", shift=True))
        self.until(lambda: self.sheet and len(self.sheet.cards) == 3, "open")
        self.pump(0.1)
        self.assertIs(app.keynav.focus, self.sheet.cards["1"], "Enter goes to the app used last")
        app.keynav._held, app.keynav._up = ("Return", time.monotonic() - 0.6), None      # the first repeat comes late
        self.assertTrue(self.key("Return", shift=True), "held down: it repeats")
        self.assertIsNotNone(self.sheet)
        self.until(lambda: self.sheet.cards["2"].winfo_x() > 100, "laid out")
        app.keynav.move(1, 0)
        self.assertIs(app.keynav.focus, self.sheet.cards["2"])
        switcher.on_delete(app)
        self.until(lambda: "2" not in self.sheet.cards, "Delete closes the marked one")
        app.back()                                               # Esc
        self.assertIsNone(app.overlay)
        # typing in a question goes on; switched off it is an ordinary Enter
        dialog = app.ask_text("Name", "Your name", on_submit=lambda t, d: None)
        app.keynav._held = (None, 0.0)
        self.assertFalse(self.key("Return", shift=True, widget=dialog.entry))
        app.close_overlay()
        app.s.set("shift_enter", False)
        self.assertFalse(self.key("Return", shift=True))
        self.assertIsNone(app.overlay)

    def test_shift_enter_in_the_terminal(self):
        app = self.app
        app.go("terminal")
        self.pump(0.2)
        canvas = app.current_page.canvas
        self.assertFalse(self.key("Return", widget=canvas), "plain Enter is the shell's")
        self.assertTrue(self.key("Return", shift=True, widget=canvas))
        self.assertIsNotNone(self.sheet)

    def test_never_past_the_lock(self):
        app = self.app
        self.open()
        app.cover.lock_now()
        self.assertIsNone(app.overlay, "the lock takes the screen")
        app.keynav._held = (None, 0.0)
        self.key("Return", shift=True, widget=app.cover.entry)
        switcher.toggle(app)
        app.open_windows()
        with mock.patch.object(app, "preview", False), mock.patch.object(switcher, "asked", lambda: True):
            app._windows_asked()
        self.pump(0.2)
        self.assertIsNone(app.overlay)
        self.assertEqual((app.cover.mode, app.cover.locked), ("lock", True))
        app.cover.unlock()

    def test_nothing_open_or_not_known(self):
        self.app.windows.open = []
        self.open(cards=0)
        self.until(lambda: self.sheet.empty, "says so")
        self.app.close_overlay()
        self.app.windows.listing = lambda: (None, windows.LOGIN_FIRST)
        self.app.term_new("nmap", "nmap -h", show=False)
        self.open(cards=1)
        self.assertIsNone(self.sheet.empty)
        self.assertEqual(self.sheet.hint.cget("text"), windows.LOGIN_FIRST)

    def test_asked_for_from_another_app(self):
        app = self.app
        app.s.set("on_top", True)
        app.step_aside()
        with mock.patch.object(app, "preview", False), mock.patch.object(switcher, "asked", lambda: True):
            app._windows_asked()
            app._windows_asked()                                 # the timer and the focus, both
        self.assertFalse(app._aside)
        self.assertIsNotNone(self.sheet)
        app.s.set("on_top", False)


if __name__ == "__main__":
    unittest.main()
