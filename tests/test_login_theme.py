"""The login screen's root script and check, on a copy of the system's folders (TAPDECK_ROOT)."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import logintheme, startup  # noqa: E402

BASH = "/bin/bash" if os.name == "posix" else r"C:\Program Files\Git\bin\bash.exe"
KALI = "[Theme]\nCurrent=breeze\n"         # what kali-themes puts into /etc/sddm.conf.d/kde_settings.conf
DATA = logintheme.data_dir().replace("\\", "/")


class Case(unittest.TestCase):
    def setUp(self):
        if not os.path.exists(BASH):
            self.skipTest("no bash")
        self.root = tempfile.mkdtemp(prefix="tapdeck-login-").replace("\\", "/")
        self.addCleanup(shutil.rmtree, self.root, True)

    def put(self, path, text="", mode=0o644):
        full = self.root + path
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.chmod(full, mode)

    def read(self, path):
        with open(self.root + path, encoding="utf-8", newline="") as fh:
            return fh.read()

    def has(self, path):
        return os.path.exists(self.root + path)

    def run_script(self, on, dm="sddm", ok=True):
        r = subprocess.run([BASH, "-c", logintheme.login_theme_script(on, DATA, dm)], capture_output=True,
                           text=True, encoding="utf-8", env=dict(os.environ, TAPDECK_ROOT=self.root))
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout

    def check(self, dm="sddm"):
        with mock.patch.object(logintheme, "login_screen", lambda root="": dm):
            return logintheme.login_theme_check(self.root, DATA)


class SddmTests(Case):
    def setUp(self):
        super().setUp()
        self.put("/usr/bin/sddm-greeter-qt6", "#!/bin/sh\n", 0o755)
        self.put("/usr/lib/aarch64-linux-gnu/qt6/qml/QtQuick/qmldir")
        self.put("/etc/sddm.conf.d/kde_settings.conf", KALI)

    def test_plain_kali(self):
        self.run_script(True)
        self.assertEqual(logintheme.effective("Current", self.root), ("tapdeck", logintheme.THEME_CONF))
        self.assertEqual(self.read("/etc/sddm.conf.d/kde_settings.conf"), KALI)     # read earlier: left alone
        self.assertIn("QtVersion=6", self.read("/usr/share/sddm/themes/tapdeck/metadata.desktop"))
        st = self.check()
        self.assertTrue(st["ok"] and st["on"], st)
        self.run_script(False)
        self.assertEqual(logintheme.effective("Current", self.root)[0], "breeze")
        self.assertFalse(self.has("/usr/share/sddm/themes/tapdeck") or self.has("/var/lib/tapdeck/login-theme"))

    def test_sddm_conf_wins_until_repaired_and_comes_back_exactly(self):
        # no newline at the end, Windows line end, a comment, the same key in another section
        old = "[Autologin]\nCurrent=x\n[Theme]\r\n  Current = breeze  # mine\r\nCursorTheme=c\n[Theme]\nCurrent=maui"
        self.put("/etc/sddm.conf", old)
        self.put(logintheme.THEME_CONF, "[Theme]\nCurrent=tapdeck\n")               # what older Tapdecks wrote
        shutil.copytree(DATA + "/sddm-tapdeck", self.root + "/usr/share/sddm/themes/tapdeck")
        st = self.check()
        self.assertEqual((st["ok"], st["action"]), (False, "repair"))
        self.assertIn("/etc/sddm.conf says “maui”", st["text"])
        for _ in range(2):                                                          # repairing twice changes nothing
            self.run_script(True)
            self.assertTrue(self.check()["ok"])
            new = self.read("/etc/sddm.conf")
            self.assertIn("#tapdeck-off   Current = breeze  # mine", new)
            self.assertIn("[Autologin]\nCurrent=x\n", new)
            self.assertIn("CursorTheme=c\n", new)
        self.run_script(False)
        self.assertEqual(self.read("/etc/sddm.conf"), old)

    def test_undo_keeps_what_others_changed_meanwhile(self):
        self.put("/etc/sddm.conf", "[Theme]\nCurrent=breeze\n")
        self.run_script(True)
        self.put("/etc/sddm.conf", self.read("/etc/sddm.conf") + "[Users]\nHideUsers=bob\n")
        self.run_script(False)
        self.assertEqual(self.read("/etc/sddm.conf"), "[Theme]\nCurrent=breeze\n[Users]\nHideUsers=bob\n")

    def test_later_file_and_other_themes_folder(self):
        self.put("/etc/sddm.conf.d/zzz.conf", "[Theme]\nCurrent=maya\nThemeDir=/opt/themes\n")
        self.put("/etc/sddm.conf.d/a.conf", "[Theme]\nThemeDir=/srv/themes\n")
        self.run_script(True)
        self.assertEqual(logintheme.effective("Current", self.root)[0], "tapdeck")
        self.assertEqual(logintheme.effective("ThemeDir", self.root)[0], logintheme.THEMES_DIR)
        self.assertTrue(self.check()["ok"])
        self.assertEqual(sorted(os.listdir(self.root + "/etc/sddm.conf.d")),       # no backups: SDDM would read them
                         ["a.conf", "kde_settings.conf", "zz-tapdeck-theme.conf", "zzz.conf"])
        self.run_script(False)
        self.assertEqual(self.read("/etc/sddm.conf.d/zzz.conf"), "[Theme]\nCurrent=maya\nThemeDir=/opt/themes\n")

    def test_missing_module_changes_nothing(self):
        shutil.rmtree(self.root + "/usr/lib/aarch64-linux-gnu")
        self.put("/etc/sddm.conf", KALI)
        out = self.run_script(True, ok=False)
        self.assertIn("qml6-module-qtquick", out.splitlines()[-1])
        self.assertEqual(self.read("/etc/sddm.conf"), KALI)
        self.assertFalse(self.has(logintheme.THEME_CONF) or self.has("/usr/share/sddm/themes/tapdeck"))

    def test_check_names_a_missing_module_and_old_files(self):
        self.run_script(True)
        self.put("/usr/share/sddm/themes/tapdeck/Main.qml", "old")
        self.assertIn("older", self.check()["text"])
        shutil.rmtree(self.root + "/usr/lib/aarch64-linux-gnu")
        self.assertIn("a Qt module is missing: qml6-module-qtquick", self.check()["text"])

    def test_qt5_greeter(self):
        os.remove(self.root + "/usr/bin/sddm-greeter-qt6")
        self.put("/usr/bin/sddm-greeter", "#!/bin/sh\n", 0o755)
        self.put("/usr/lib/aarch64-linux-gnu/qt5/qml/QtQuick.2/qmldir")
        self.run_script(True)
        self.assertNotIn("QtVersion", self.read("/usr/share/sddm/themes/tapdeck/metadata.desktop"))
        self.assertTrue(self.check()["ok"])
        self.put("/usr/bin/sddm-greeter-qt6", "#!/bin/sh\n", 0o755)                 # SDDM was updated since
        self.assertIn("Qt 6", self.check()["text"])

    @unittest.skipUnless(os.name == "posix", "file rights")
    def test_rights_do_not_depend_on_umask(self):
        old = os.umask(0o077)
        try:
            self.run_script(True)
        finally:
            os.umask(old)
        folder = self.root + "/usr/share/sddm/themes/tapdeck"
        self.assertEqual(os.stat(folder).st_mode & 0o777, 0o755)
        self.assertEqual({os.stat(os.path.join(folder, f)).st_mode & 0o777 for f in os.listdir(folder)}, {0o644})
        self.assertEqual(os.stat(self.root + logintheme.THEME_CONF).st_mode & 0o777, 0o644)


class OtherLoginScreenTests(Case):
    def test_lightdm_colours(self):
        old = ("[greeter]\nbackground = /usr/share/desktop-base/kali-theme/login/background\ntheme-name = Kali-Light\n"
               "keyboard = onboard\n")                                              # from kali-themes
        self.put(logintheme.LIGHTDM_CONF, old)
        self.assertIn("GTK", self.run_script(True, "lightdm", ok=False))
        self.put("/usr/share/xgreeters/lightdm-gtk-greeter.desktop")
        for _ in range(2):
            self.run_script(True, "lightdm")
            new = self.read(logintheme.LIGHTDM_CONF)
            self.assertEqual(new.count("\nbackground=#17181b\n"), 1)
            self.assertIn("#tapdeck-off theme-name = Kali-Light\nkeyboard = onboard\n", new)
            self.assertTrue(self.check("lightdm")["ok"])
        self.run_script(False)
        self.assertEqual(self.read(logintheme.LIGHTDM_CONF), old)
        self.assertFalse(self.has(logintheme.LIGHTDM_THEME))

    def test_gdm_offers_the_switch(self):
        st = self.check("gdm")
        self.assertEqual((st["ok"], st["action"]), (False, "switch"))
        self.assertIn("can't be themed", st["text"])
        with self.assertRaises(ValueError):
            logintheme.login_theme_script(True, DATA, "gdm")
        self.assertIn("systemctl enable --force sddm.service", logintheme.switch_to_sddm_script())

    @unittest.skipUnless(os.name == "posix", "links")
    def test_systemd_decides_which_login_screen_runs(self):
        os.makedirs(self.root + "/etc/systemd/system")
        self.put("/etc/X11/default-display-manager", "/usr/sbin/lightdm\n")         # left over
        os.symlink("/usr/lib/systemd/system/sddm.service", self.root + "/etc/systemd/system/display-manager.service")
        self.assertEqual(logintheme.login_screen(self.root), "sddm")

    def test_off_never_turns_autologin_on(self):
        for script in (startup.login_theme_script(True), startup.login_theme_script(False),
                       startup.switch_to_sddm_script()):
            self.assertNotIn("utologin", script)


class SwitchTests(Case):
    """From GDM to SDDM. The device must have a login screen after the next start, however it ends."""
    FAKES = r'''
LINK_=$TAPDECK_ROOT/etc/systemd/system/display-manager.service
systemctl() {
    echo "$1 $2 $(readlink "$LINK_")" >> "$TAPDECK_ROOT/calls"
    case "$1 $FAKE" in
        "is-enabled masked") echo masked ;;
        "enable works"|"enable fresh") ln -sfn /usr/lib/systemd/system/sddm.service "$LINK_" ;;
        "disable takes") rm -f "$LINK_" ;;
    esac
}
dpkg-query() { [ -e "$TAPDECK_ROOT/usr/bin/sddm" ] && printf "$([ "$FAKE" = half ] && echo half-configured || echo installed)"; }
debconf-set-selections() { read -r line; echo "$line" > "$TAPDECK_ROOT/debconf"; }
apt-get() {      # sddm's own install script already changes the login screen
    case "$FAKE $*" in
        offline*) return 100 ;;
        *install*) echo /usr/bin/sddm > "$TAPDECK_ROOT/etc/X11/default-display-manager"
                   ln -sfn /usr/lib/systemd/system/sddm.service "$LINK_"
                   echo "#!/bin/sh" > "$TAPDECK_ROOT/usr/bin/sddm"; chmod 755 "$TAPDECK_ROOT/usr/bin/sddm" ;;
    esac
}
'''
    GDM = "/usr/lib/systemd/system/gdm.service"

    def bash(self, script, fake=""):
        # MSYS: links in Git Bash, which otherwise makes copies
        env = dict(os.environ, TAPDECK_ROOT=self.root, FAKE=fake, BASH_ENV=self.root + "/fakes.sh", MSYS="winsymlinks:sys")
        return subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", env=env)

    def switch(self, fake, ok, sddm=True):
        self.setUp()
        self.put("/fakes.sh", self.FAKES)
        self.put("/etc/X11/default-display-manager", "/usr/sbin/gdm3\n")
        self.put("/usr/bin/sddm-greeter-qt6", "#!/bin/sh\n", 0o755)
        self.put("/usr/lib/aarch64-linux-gnu/qt6/qml/QtQuick/qmldir")
        self.put("/usr/lib/systemd/system/sddm.service")
        if sddm:
            self.put("/usr/bin/sddm", "#!/bin/sh\n", 0o755)
        link = '"$TAPDECK_ROOT/etc/systemd/system/display-manager.service"'
        self.bash(f'mkdir -p "$TAPDECK_ROOT/etc/systemd/system"; ln -s {self.GDM} {link}')
        with open(self.root + "/switch.sh", "w", encoding="utf-8", newline="") as fh:
            fh.write(logintheme.switch_to_sddm_script(DATA))      # a file: too long for a command line on Windows
        r = self.bash(f"bash '{self.root}/switch.sh'", fake)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        now = (self.read("/etc/X11/default-display-manager").strip(), self.bash(f"readlink {link}").stdout.strip())
        self.assertEqual(now, ("/usr/bin/sddm", "/usr/lib/systemd/system/sddm.service") if ok else ("/usr/sbin/gdm3", self.GDM))
        calls = self.read("/calls").splitlines() if self.has("/calls") else []
        off = [c for c in calls if c.startswith("disable")]
        self.assertEqual(len(off), 3 if ok else 0, "the old one is only switched off once SDDM is in place")
        if ok:
            self.assertTrue(off[0].endswith("/sddm.service"), off)
        elif self.has("/debconf"):
            self.assertTrue(self.read("/debconf").endswith("select gdm3\n"))
        return r.stdout

    def test_works(self):
        for fake, sddm in (("works", True), ("fresh", False), ("no alias", True), ("takes", True)):
            with self.subTest(fake):
                self.switch(fake, True, sddm)

    def test_failure_keeps_the_old_login_screen(self):
        for fake, sddm, text in (("offline", False, "online"), ("half", False, "installed"), ("masked", True, "masked")):
            with self.subTest(fake):
                self.assertIn(text, self.switch(fake, False, sddm))


class AutologinTests(Case):
    def test_an_empty_user_in_the_last_file_does_not_win(self):
        for dm, name, own, text, want in (
                ("sddm", startup.SDDM_CONF, startup.SDDM_FILE, "[Autologin]\nSession=\nUser=\n[Users]\nUser=\n",
                 "[Autologin]\n#off-by-tapdeck Session=\n#off-by-tapdeck User=\n[Users]\nUser=\n"),
                ("lightdm", startup.LIGHTDM_CONF, startup.LIGHTDM_FILE, "[Seat:*]\nautologin-user=\nautologin-user-timeout=5\n",
                 "[Seat:*]\n#off-by-tapdeck autologin-user=\nautologin-user-timeout=5\n"),
                ("sddm", startup.SDDM_CONF, startup.SDDM_FILE, None, None)):
            with self.subTest(dm=dm, text=text):
                self.setUp()
                if text is not None:
                    self.put(name, text)
                script = startup.autologin_script(dm, True, "kali", "plasma").replace("/etc/", self.root + "/etc/")
                r = subprocess.run([BASH, "-c", script], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("ser=kali\n", self.read(own))
                if text is not None:
                    self.assertEqual(self.read(name), want)


class KioskNoteTests(unittest.TestCase):
    def test_extensions_switched_off_in_gnome(self):
        for state in ("INACTIVE", "DISABLED", "INITIALIZED"):
            with mock.patch("tapdeck.privileged.run_user", lambda *a, **k: (0, f"  State: {state}\n  Version: 1")):
                self.assertIn("switched off in GNOME", startup._kiosk_note())


try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))
except ImportError:
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class PageTests(unittest.TestCase):
    """System > Startup > Advanced: says what is wrong with the login screen and offers the way out."""
    def setUp(self):
        import argparse
        from tapdeck.app import Tapdeck
        cfg = tempfile.TemporaryDirectory()
        self.addCleanup(cfg.cleanup)
        os.environ["XDG_CONFIG_HOME"] = cfg.name
        self.root = tk.Tk()
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.addCleanup(self.app.shutdown)
        self.app.close_overlay()
        self.app.go("sys_startup")
        self.body = tk.Frame(self.root)
        self.app._startup_advanced(self.body)
        self.scripts = []
        self.app.bg = lambda fn, done=None: done(fn())                  # at once instead of in a thread
        self.app.as_root = lambda reason, script, done, on_cancel=None, then=None: then()
        self.app.root_runner.run = lambda script, on_done=None, **k: (self.scripts.append(script), on_done(0, ""))

    def note(self, **state):
        """The text and the button under the switch for a state of the login screen."""
        from tapdeck.ui import Button
        with mock.patch.object(startup, "login_theme_check", lambda: state):
            self.app.preview = False
            try:
                self.app._check_login_theme()
            finally:
                self.app.preview = True
        found = self.app._theme_note.winfo_children()
        return ([w.cget("text") for w in found if isinstance(w, tk.Label)], [w for w in found if isinstance(w, Button)])

    def test_repair_and_switch(self):
        sw = self.app._theme_row.switch
        self.assertEqual(self.note(dm="sddm", on=True, ok=True, text="", action=None), ([], []))
        self.assertTrue(sw.value and not sw.disabled)
        texts, buttons = self.note(dm="sddm", on=True, ok=False, text="another setting wins", action="repair")
        self.assertEqual((texts, [b.text for b in buttons]), (["another setting wins"], ["Repair"]))
        self.app.preview = False
        fine = {"dm": "sddm", "on": True, "ok": True, "text": "", "action": None}
        with mock.patch.object(startup, "login_theme_check", lambda: fine):
            buttons[0].command()
        self.app.preview = True
        self.assertEqual(self.scripts, [startup.login_theme_script(True)])
        self.assertFalse(sw.busy)
        _, buttons = self.note(dm="gdm", on=False, ok=False, text="GDM", action="switch")
        self.assertTrue(sw.disabled)
        buttons[0].command()
        self.assertEqual(len(self.scripts), 1)                          # only asks; nothing is changed yet
        self.assertIsNotNone(self.app.overlay)


if __name__ == "__main__":
    unittest.main()
