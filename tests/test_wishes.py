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
        app.cover.open.return_value = app.cover.locked = False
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

    def test_locked(self):
        """Alt+Tab is off while the lock is there, also without "Stay on top", and an app does not come up over it."""
        cls, app, seen = self.app(on_top=False)
        app.cover.locked = app.cover.open.return_value = True
        app._aside = True
        app.startup.follow_guarded = lambda guard, on, full, owner, aside: seen.append((on, aside))
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "XFCE"}):
            cls.switch_keys(app, force=True)
            app._aside = False
            cls.step_aside(app)
            self.assertIs(app._aside, False)
            app.cover.locked = False
            cls.switch_keys(app, force=True)
        self.assertEqual(seen, [(True, False), (False, False)])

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


@unittest.skipUnless(os.name == "posix", "needs a POSIX shell")
class RealOffScriptTests(unittest.TestCase):
    """The root script, with stand-ins for apt and the Pi's tool."""
    TOOL = '#!/bin/sh\n[ "$1" = --apply ] && { cp "$2" "$T/applied"; exit 0; }\nprintf "[all]\\nBOOT_UART=1\\nWAKE_ON_GPIO=1\\n"\n'
    APT = '#!/bin/sh\necho "$*" >> "$T/apt"\n[ -z "$NONE" ] || { echo "E: Unable to locate package rpi-eeprom"; exit 100; }\n' \
          'cp "$T/tool" "$T/bin/rpi-eeprom-config"\n'

    def run_it(self, there, **env):
        import subprocess
        from tapdeck.pages_main import MainPages
        t = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, t, True)
        os.makedirs(t + "/bin")
        for name, text in (("tool", self.TOOL), ("bin/apt-get", self.APT), *([("bin/rpi-eeprom-config", self.TOOL)] if there else [])):
            with open(f"{t}/{name}", "w") as fh:
                fh.write(text)
            os.chmod(f"{t}/{name}", 0o755)
        r = subprocess.run(["bash", "-c", MainPages._eeprom_script()], capture_output=True, text=True, timeout=60, env=dict(
            os.environ, PATH=t + "/bin:" + os.environ["PATH"], T=t, TMPDIR=t, TAPDECK_RUN_DIR=t + "/run", TAPDECK_SYSTEMD=t + "/no", **env))
        read = lambda n: open(f"{t}/{n}").read() if os.path.exists(f"{t}/{n}") else ""  # noqa: E731
        return r, read("applied"), read("apt")

    def test_sets_it(self):
        r, applied, apt = self.run_it(True)
        self.assertEqual((r.returncode, apt), (0, ""), r.stdout + r.stderr)
        self.assertEqual(applied, "[all]\nBOOT_UART=1\nPOWER_OFF_ON_HALT=1\nWAKE_ON_GPIO=0\n")

    def test_brings_its_package(self):
        r, applied, apt = self.run_it(False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("install rpi-eeprom", apt)
        self.assertIn("POWER_OFF_ON_HALT=1", applied)

    def test_no_such_package(self):
        r, applied, _ = self.run_it(False, NONE="1")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(applied, "")
        from tapdeck.pages_pkgs import reason
        self.assertIn("Unable to locate", reason(r.stdout))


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


class RealOffTests(AppTests):
    """Pi 5, the first Shut down: one question, and it shuts down whatever comes of it."""
    ASK = "Really off from now on?"

    def setUp(self):
        super().setUp()
        a, self.did = self.app, []
        a.s.data["real_off_asked"] = False
        a.close_overlay(animate=False)
        for p in (mock.patch.object(a, "pi5", True), mock.patch.object(a, "_power", self.did.append),
                  mock.patch.object(a, "_real_off_state", lambda: "ask"),
                  mock.patch.object(a, "_eeprom_poweroff", lambda then=None: (self.did.append("set"), then()))):
            p.start()
            self.addCleanup(p.stop)

    def ask(self):
        self.app._confirm_power("Shut down", "poweroff")
        self.button("Shut down", self.app.overlay).command()
        self.wait(lambda: self.did or self.app.overlay is not None and self.ASK in self.texts(self.app.overlay))

    def test_no_is_respected(self):
        self.ask()
        self.assertEqual(self.did, [])
        self.button("No, just shut down").command()
        self.wait(lambda: self.did)
        self.pump(0.2)
        self.assertEqual(self.did, ["poweroff"])
        self.ask()
        self.assertEqual(self.did, ["poweroff"] * 2, "asked once")

    def test_yes(self):
        self.ask()
        self.button("Yes, set it and shut down").command()
        self.pump(0.3)
        self.assertEqual(self.did, ["set", "poweroff"])

    def test_nobody_answers(self):
        with mock.patch.object(self.app, "REAL_OFF_SECS", 1):
            self.ask()
        self.wait(lambda: self.did)
        self.assertEqual(self.did, ["poweroff"])

    def test_escape_is_a_no_too(self):
        self.ask()
        self.app.back()
        self.wait(lambda: self.did)
        self.assertEqual(self.did, ["poweroff"])

    def test_only_when_there_is_something_to_ask(self):
        for change in ({"pi5": False}, {"_real_off_state": lambda: "no"}, {"_real_off_state": lambda: "set"}):
            self.did.clear()
            with mock.patch.multiple(self.app, **change):
                self.ask()
            self.assertEqual((self.did, self.app.overlay), (["poweroff"], None))
        self.assertTrue(self.app.s["real_off_asked"], "set already: never asked")

    def test_reboot_asks_nothing(self):
        self.app._confirm_power("Reboot", "reboot")
        self.button("Reboot", self.app.overlay).command()
        self.assertEqual(self.did, ["reboot"])

    def test_the_power_buttons_window(self):
        from tapdeck.cover import BigChoice
        a = self.app
        a.cover.show_prompt()
        next(w for w in self.all(a.cover.prompt) if isinstance(w, BigChoice) and w.text == "Shut down").command()
        self.wait(lambda: a.overlay is not None)
        self.assertEqual(self.did, [])
        self.button("No, just shut down").command()
        self.wait(lambda: self.did)
        a.s.data["real_off_asked"] = False
        a.s.data["power_button"] = "poweroff"                      # remembered: at once
        self.addCleanup(a.s.data.update, power_button="ask")
        a.cover.power_pressed()
        self.assertEqual((self.did, a.overlay), (["poweroff"] * 2, None))


@unittest.skipUnless(os.name == "posix", "needs a POSIX shell")
class WatchTests(unittest.TestCase):
    """The terminal tab that follows the log of a running update."""
    LOG = ("@@STEP 1 4 Refreshing package lists\n@@TRY 1\ndlstatus:1:50.0:Retrieving file 1\nHit:1 http://kali\n"
           "@@HEAL Repairing dependencies\n@@TRY 2\n@@DONE\n")
    SHOWN = "== Refreshing package lists ==\nHit:1 http://kali\n-- repairing: Repairing dependencies\n-- trying again (2 of 4)\n"

    def test_follows_and_ends_with_it(self):
        import subprocess
        from tapdeck import updater
        with tempfile.TemporaryDirectory() as t:
            t += "/it's here"
            os.mkdir(t)
            with open(t + "/update.log", "w") as fh:
                fh.write(self.LOG)
            update = subprocess.Popen(["sleep", "60"])
            with open(t + "/pid", "w") as fh:
                fh.write(f"{update.pid}\n")
            tab = subprocess.Popen(["bash", "-c", updater.watch_command(t)], stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual("".join(tab.stdout.readline() for _ in range(4)), self.SHOWN)
                with open(t + "/update.log", "a") as fh:
                    fh.write("Setting up curl\n")
                self.assertEqual(tab.stdout.readline(), "Setting up curl\n", "live")
            finally:
                update.kill()
                update.wait()
            self.assertEqual(tab.communicate(timeout=20)[0], "-- it has ended\n")
            # opened a moment too late
            os.remove(t + "/pid")
            with open(t + "/rc", "w") as fh:
                fh.write("0\n")
            out = subprocess.run(["bash", "-c", updater.watch_command(t)], capture_output=True, text=True, timeout=20)
            self.assertEqual(out.stdout, self.SHOWN + "Setting up curl\n-- it has ended\n", out.stderr)

    def test_root_is_seen_from_outside(self):
        from tapdeck import term
        s = term.Session("x", "sleep 20", cwd="/")
        try:
            time.sleep(0.5)
            self.assertEqual(s.root_in_front(), os.geteuid() == 0)
        finally:
            s.kill()


class SilentInstallTests(unittest.TestCase):
    OK, FAIL, INFO = "\x1b[97m[\x1b[92m  OK  \x1b[97m]\x1b[0m ", "\x1b[97m[\x1b[91m FAIL \x1b[97m]\x1b[0m ", "\x1b[97m[\x1b[93m .... \x1b[97m]\x1b[0m "

    def test_reads_what_the_installer_says(self):
        from tapdeck.selfupdate import problems
        self.assertEqual(problems(f"Tapdeck install\n{self.OK}python3\n{self.INFO}login screen (up to a minute)\n"), [])
        self.assertEqual(problems(f"{self.OK}icon\n{self.FAIL}could not place the Desktop icon\n"
                                  f"{self.INFO}missing, not installed because of --no-deps: wmctrl python3-pil\n"),
                         ["could not place the Desktop icon", "needs wmctrl, python3-pil"])

    def test_the_installer_says_it_like_that(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "install.sh"), encoding="utf-8") as fh:
            self.assertIn("not installed because of --no-deps:$WANT", fh.read())


class TabTests(AppTests):
    def tabs(self):
        return {w.text: w.pal["acc"] for w in self.app.current_page.top.winfo_children() if getattr(w, "on_long", None)}

    def close_all(self):
        while self.app.sessions:
            s = self.app.sessions[0]
            s.command = "x"                                        # (a shell that ends closes its tab itself)
            self.app.term_close(s)

    def test_root_is_green_in_the_tab(self):
        from tapdeck.pages_term import ROOT
        a = self.app
        self.addCleanup(self.close_all)
        a.term_new("nmap", "sudo nmap -h")
        a.term_new("Shell", None)
        self.pump(0.3)
        self.assertEqual(self.tabs(), {"# nmap": ROOT, "Shell": a.pal["acc"]})
        a.sessions[1].root_in_front = lambda: True                 # sudo was typed there
        self.wait(lambda: self.tabs().get("# Shell") == ROOT)
        a.sessions[1].root_in_front = lambda: False
        self.wait(lambda: "Shell" in self.tabs())

    def test_watch_an_update(self):
        from tapdeck.updater import UpdateJob
        a = self.app
        self.addCleanup(self.close_all)
        self.addCleanup(setattr, a, "update_job", None)
        a.update_job = UpdateJob()
        a.go("update", direction=0)
        self.button("Watch in terminal").command()
        self.assertEqual((a.stack[-1][0], len(a.sessions)), ("terminal", 1))
        self.assertIn("update.log", a.sessions[0].command)
        a.back()
        self.button("Watch in terminal").command()
        self.assertEqual((a.stack[-1][0], len(a.sessions)), ("terminal", 1), "the same tab again")
        a.term_close(a.sessions[0])
        self.assertEqual(a.update_job.state, "running")


class SilentInstallNoticeTests(AppTests):
    def test_offers_the_visible_install(self):
        from tapdeck.pages_conn import UpdatePage
        from tapdeck.selfupdate import Installed
        a, said = self.app, []
        here = Installed("/x")
        here.problems = ["needs wmctrl"]
        a.selfupdate.install_release = lambda *x: here
        self.addCleanup(a.selfupdate.__dict__.pop, "install_release")
        with mock.patch.object(a, "notify", lambda *x, **k: said.append(x)), mock.patch("tapdeck.selfupdate.load_all_parts"), \
                mock.patch.object(UpdatePage, "_tapdeck_install") as install:
            a._auto_install("v9.9.9")
            self.wait(lambda: said)
            self.assertIn("needs wmctrl", said[0][0])
            self.assertEqual(said[0][1], "Install")
            said[0][2]()
            install.assert_called_once_with("v9.9.9")
        a._auto_installed = None


class DeviceAppTests(unittest.TestCase):
    def test_found_by_what_the_menu_entry_says(self):
        from tapdeck import catalog, hotplug
        entries = {"gqrx": "Name=Gqrx\nComment=Receiver\nCategories=AudioVideo;Audio;HamRadio;\nKeywords=SDR;Radio;\n",
                   "cubic": "Name=CubicSDR\nCategories=Audio;\n", "kali": "Name=rtl\nCategories=06-04-software-defined-radio;\n",
                   "vlc": "Name=VLC\nCategories=AudioVideo;Player;\nKeywords=Player;Radio;\n",
                   "gtkterm": "Name=GTKTerm\nComment=Simple serial port terminal\n",
                   "ff": "Name=Files\nComment=Browse the file system\n"}
        with tempfile.TemporaryDirectory() as t:
            for name, text in entries.items():
                with open(f"{t}/{name}.desktop", "w") as fh:
                    fh.write(f"[Desktop Entry]\nType=Application\nExec={name}\n{text}")
            apps = catalog.load_apps([t])
            fits = lambda kind: sorted(a.id for a in hotplug.apps_for(kind, apps))  # noqa: E731
            self.assertEqual(fits("sdr"), ["cubic", "gqrx", "kali"])
            self.assertEqual(fits("flipper"), ["gtkterm"], "it talks to a serial terminal too")
            apps.append(catalog.App("q", "qFlipper", "", "qFlipper", False))
            self.assertEqual(fits("flipper"), ["q"])
            self.assertEqual(fits("usb"), [])


class DeviceBannerTests(AppTests):
    def test_button_only_when_something_fits(self):
        from tapdeck.catalog import App
        a, started = self.app, []
        sdr = {"usb:1": {"kind": "sdr", "name": "RTL-SDR", "detail": ""}}
        one, two = App("g", "Gqrx", "", "gqrx", False, ["HamRadio"]), App("s", "SDR++", "", "sdrpp", False)
        with mock.patch.object(a, "launch", started.append):
            for apps, label in (([], None), ([one], "Open"), ([one, two], "Open")):
                with mock.patch.object(a, "apps", apps):
                    a._hotplug(sdr, {})
                self.assertIn("RTL-SDR", self.texts(a._banner))
                button = self.button("Open", a._banner)
                self.assertEqual(button and button.text, label)
                if button:
                    button.command()
            self.assertEqual(started, [one])
            self.button("SDR++", a.overlay).command()              # with two you choose
            self.assertEqual(started, [one, two])


class InstallWhatIsMissingTests(AppTests):
    """(The preview's package lists know arp-scan, and iwpriv in wireless-tools.)"""

    def setUp(self):
        super().setUp()
        self.app._packages = None

    def page(self):
        self.wait(lambda: self.app.stack[-1][0] == "missing")
        return self.app.stack[-1][1]["req"]

    def installed(self, req):
        """As if the install had just gone well."""
        from tapdeck.missing import InstallJob
        req.job = InstallJob([i.package for i in req.items])
        self.app._missing_end(req, 0)

    def test_typed_program(self):
        a = self.app
        a.go("forms", direction=0)
        page = a.current_page
        self.wait(lambda: page.names is not None)
        page.var.set("iwpriv")
        self.wait(lambda: any(getattr(w, "title", "") == "Install iwpriv" for w in page.rows()))
        page.enter()
        req = self.page()
        self.assertEqual([i.package for i in req.items], ["wireless-tools"])
        self.installed(req)
        self.button("Open the form of iwpriv").command()
        self.assertEqual([p for p, _ in a.stack[-2:]], ["forms", "form"])

    def test_typed_nonsense(self):
        a, said = self.app, []
        a.go("forms", direction=0)
        page = a.current_page
        self.wait(lambda: page.names is not None)
        with mock.patch.object(a, "toast", said.append):
            page.var.set("no-such-thing")
            page.enter()
            self.wait(lambda: len(said) > 1)
        self.assertIn("No package was found that has no-such-thing", said)
        self.assertEqual(a.stack[-1][0], "forms")
        page.var.set("rm -rf /")
        page.render()
        self.assertEqual(page.rows(), [], "that is no name of a program")

    def test_form_of_a_program_that_is_gone(self):
        a = self.app
        gone = {"tool": "arp-scan", "sub": [], "ok": False, "why": "There is no program called arp-scan on this device.",
                "text": "", "spec": None, "short": [], "gone": True}
        with mock.patch.object(a.cli, "load", lambda *x, **k: gone):
            a.open_form("arp-scan")
            self.wait(lambda: self.button("Install arp-scan"))
            self.button("Install arp-scan").command()
            self.assertEqual([i.package for i in self.page().items], ["arp-scan"])

    def script(self):
        a = self.app
        folder = a.script_folders()[0]
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "scan.sh")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\n# Title: Scan\n# Needs: arp-scan, no-such-thing\n")
        os.chmod(path, 0o755)
        a.open_form(path)
        self.wait(lambda: getattr(a.current_page, "spec", None))
        a.current_page.spec["runnable"] = True                     # (Windows knows no such right)
        return a.current_page

    def test_script_that_needs_programs(self):
        a = self.app
        page = self.script()
        page.spec["runnable"] = False                              # (a copy from a USB stick)
        page.run()
        with mock.patch("tapdeck.scripts.allow"):
            self.button("Allow and run", a.overlay).command()
        self.button("Install what is missing", a.overlay).command()
        req = self.page()
        self.assertEqual(([i.package for i in req.items], [w.name for w in req.unknown]), (["arp-scan"], ["no-such-thing"]))
        self.installed(req)
        with mock.patch("tapdeck.scripts.missing_programs", lambda spec: []), mock.patch.object(a, "form_start") as start:
            self.button("Start Scan").command()
            self.wait(lambda: start.called)
        self.assertEqual(a.stack[-1][0], "form")

    def test_switched_off(self):
        a = self.app
        a.s.data["offer_missing"] = False
        self.addCleanup(a.s.data.update, offer_missing=True)
        self.script().run()
        self.assertIsNone(self.button("Install what is missing", a.overlay))
        self.assertIsNotNone(self.button("Run anyway", a.overlay))


class RealOffSettingTests(AppTests):
    def test_goes_on_when_it_does_not_work(self):
        a, then = self.app, mock.Mock()
        for rc, out in ((0, ""), (1, "E: Unable to locate package rpi-eeprom")):
            then.reset_mock()
            a.s.data["real_off_asked"] = False
            with mock.patch.object(a, "preview", False), mock.patch.object(a, "update_running", lambda: False), \
                    mock.patch.object(a, "_root_work", lambda why, script, done, on_cancel, tell: done(rc, out)), \
                    mock.patch.object(a, "notify") as notify, mock.patch.object(a.root, "after", lambda ms, fn: fn()), \
                    mock.patch.object(a, "toast"):
                a._eeprom_poweroff(then=then)
            then.assert_called_once_with()
            self.assertEqual((a.s["real_off_asked"], notify.called), (rc == 0, rc != 0))


del AppTests                    # (only the ones built on it are tests)

if __name__ == "__main__":
    unittest.main()
