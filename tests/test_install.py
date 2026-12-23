"""install.sh and uninstall.sh in a temporary home (no packages, no sudo), and Tapdeck's own update around them."""
import http.client
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tapdeck import selfupdate as su, startup  # noqa: E402

BASH = "/bin/bash" if os.name == "posix" else r"C:\Program Files\Git\bin\bash.exe"


@unittest.skipUnless(os.path.exists(BASH), "no bash")
@unittest.skipIf(os.name != "posix" and not os.environ.get("TAPDECK_SLOW_TESTS"),
                 "minutes per test in Git Bash: set TAPDECK_SLOW_TESTS=1 to run them")
class InstallTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="tapdeck-home-").replace("\\", "/")
        self.addCleanup(shutil.rmtree, self.home, True)
        os.makedirs(self.home + "/bin")
        self.app = self.home + "/.local/share/tapdeck"
        self.auto = self.home + "/.config/autostart/tapdeck.desktop"
        # python3: the self-check and the login screen question are not what is tested here (and slow)
        self.tool("python3", 'case "$*" in *--doctor*|*logintheme*|*import*tkinter*|*import*pyte*) exit 0 ;; esac\n'
                             f'exec "{sys.executable.replace(chr(92), "/")}" "$@"')
        self.tool("id", "echo 1000")
        self.tool("xdg-user-dir", 'echo "$HOME/Desktop"')
        self.tool("fc-list", "echo 'DejaVu Sans'")
        self.tool("sudo", 'echo "$*" >> "$HOME/sudo-calls"')
        for name in ("sync", "gio", "update-desktop-database"):
            self.tool(name, "exit 0")
        for name in ("gsettings", "gnome-extensions", "xfconf-query"):      # never the tester's own desktop
            self.tool(name, "exit 1")

    def tool(self, name, text):
        path = f"{self.home}/bin/{name}"
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write("#!/bin/bash\n" + text + "\n")
        os.chmod(path, 0o755)

    def sh(self, script, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")}
        env.update(HOME=self.home, FAKEBIN=self.home + "/bin", PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run([BASH, "-c", 'b=$FAKEBIN; command -v cygpath >/dev/null && b=$(cygpath -u "$b"); PATH="$b:$PATH"; '
                                        'exec bash "$@"', "x", ROOT.replace("\\", "/") + "/" + script, *args],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", env=env,
                           stdin=subprocess.DEVNULL, timeout=220)
        self.out = r.stdout
        return r.returncode

    def install(self, *args):
        return self.sh("install.sh", "--no-deps", *args)

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def old_version(self):
        self.write(self.app + "/tapdeck/__init__.py", "old")
        self.write(self.app + "/tapdeck/gone.py", "")

    def text(self, path):
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def test_first_install_then_uninstall(self):
        self.assertEqual(self.install(), 0, self.out)
        self.assertIn("SUCCESS", self.out)
        self.assertTrue(os.path.isfile(self.auto), "a first install starts Tapdeck after login")
        self.assertIn("python3 -m tapdeck", self.text(self.home + "/.local/bin/tapdeck"))
        self.assertIn('python3 -m tapdeck.uicli "$@"', self.text(self.home + "/.local/bin/tapdeck-ui"))
        for part in ("tapdeck/app.py", "CHANGELOG.md", "data/sddm-tapdeck", "data/lightdm-tapdeck", "data/plymouth-tapdeck",
                     "data/gnome-tapdeck-kiosk/extension.js"):
            self.assertTrue(os.path.exists(f"{self.app}/{part}"), part)
        self.assertEqual(sorted(os.listdir(self.app)), ["CHANGELOG.md", "data", "tapdeck"])
        self.assertEqual(self.sh("uninstall.sh"), 0, self.out)
        for path in (self.app, self.auto, self.home + "/.local/bin/tapdeck", self.home + "/Desktop/tapdeck.desktop"):
            self.assertFalse(os.path.exists(path), path)

    def test_uninstall_keeps_own_scripts_and_results(self):
        self.write(self.app + "/scripts/mine.sh", "echo mine")
        self.write(self.app + "/results/index.json", "[]")
        self.write(self.app + "/tapdeck/__init__.py", "")
        self.assertEqual(self.sh("uninstall.sh"), 0, self.out)
        self.assertEqual(sorted(os.listdir(self.app)), ["results", "scripts"])
        self.assertEqual(self.sh("uninstall.sh", "--purge"), 0, self.out)
        self.assertFalse(os.path.exists(self.app))

    def test_update_keeps_start_after_login_off(self):
        self.old_version()
        self.assertEqual(self.install(), 0, self.out)
        self.assertFalse(os.path.exists(self.auto))
        self.assertFalse(os.path.exists(self.app + "/tapdeck/gone.py"), "files of the old version are gone")
        self.assertNotEqual(self.text(self.app + "/tapdeck/__init__.py"), "old")

    def test_update_keeps_what_the_desktop_switched_off_and_what_is_on(self):
        self.old_version()
        off = "[Desktop Entry]\nExec=tapdeck\nHidden=true\n"
        self.write(self.auto, off)
        self.assertEqual(self.install(), 0, self.out)
        self.assertEqual(self.text(self.auto), off)
        self.write(self.auto, "[Desktop Entry]\nExec=tapdeck\n")
        self.assertEqual(self.install(), 0, self.out)
        self.assertIn("X-GNOME-Autostart-enabled=true", self.text(self.auto))

    def test_failed_copy_keeps_the_old_version(self):
        self.old_version()
        self.write(self.home + "/.local/bin/tapdeck", "old launcher")
        # the storage gets full in the middle of the copy
        self.tool("cp", 'for last; do :; done\ncase "$last" in */new/*) mkdir -p "$last/tapdeck"; echo x > "$last/tapdeck/app.py"; '
                        'echo "cp: No space left on device" >&2; exit 1 ;; esac\nexec /usr/bin/cp "$@"')
        self.assertNotEqual(self.install(), 0)
        self.assertIn(" FAIL ", self.out)
        self.assertNotIn("SUCCESS", self.out)
        self.assertEqual(self.text(self.app + "/tapdeck/__init__.py"), "old")
        self.assertEqual(os.listdir(self.app), ["tapdeck"])
        self.assertEqual(self.text(self.home + "/.local/bin/tapdeck"), "old launcher")

    def test_power_cut_between_the_two_moves(self):
        self.old_version()
        os.rename(self.app + "/tapdeck", self.app + "/tapdeck.old")
        self.assertEqual(self.install(), 0, self.out)
        self.assertFalse(os.path.exists(self.auto), "still an update, not a first install")
        self.assertEqual(sorted(os.listdir(self.app)), ["CHANGELOG.md", "data", "tapdeck"])


class NetworkTests(unittest.TestCase):
    def test_a_stalled_gh_is_a_network_problem(self):
        def stalled(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, kw["timeout"])
        with mock.patch.object(su, "_gh_ready", lambda: True), mock.patch.object(su.subprocess, "run", stalled):
            for call in (su.latest_release, lambda: su._download_tarball("v9", None, os.devnull)):
                with self.assertRaises(su.UpdateError) as err:
                    call()
                self.assertEqual(err.exception.kind, "timeout")
                self.assertNotIn("Command", str(err.exception))

    def test_download_cut_off_halfway(self):
        answer = mock.MagicMock()
        answer.__enter__.return_value.read.side_effect = http.client.IncompleteRead(b"x")
        with mock.patch.object(su.urllib.request, "urlopen", lambda *a, **k: answer):
            with self.assertRaises(su.UpdateError) as err:
                su._get("https://api.github.com/x", None)
        self.assertEqual(err.exception.kind, "timeout")
        self.assertIn(err.exception.kind, su.NET_KINDS)


class AutologinTests(unittest.TestCase):
    """Automatic login that KDE's settings, or somebody by hand, turned on."""
    KDE = "[Theme]\nCurrent=breeze\nUser=no\n[Autologin]\nRelogin=false\nUser=kali\n[Users]\nUser=x\n"

    def status(self, dm, files):
        folders = lambda pattern: [f for f in files if os.path.dirname(f) == os.path.dirname(pattern)]
        with mock.patch.object(startup, "_read", files.get), mock.patch.object(startup.glob, "glob", folders), \
                mock.patch.object(startup, "display_manager", lambda: dm):
            return startup.autologin_status()

    def test_seen_wherever_it_is_set(self):
        kde = "/etc/sddm.conf.d/kde_settings.conf"
        self.assertEqual(self.status("sddm", {kde: self.KDE}), {"dm": "sddm", "enabled": True, "user": "kali", "file": kde})
        self.assertFalse(self.status("sddm", {kde: self.KDE, "/etc/sddm.conf": "[Autologin]\nUser=\n"})["enabled"])
        self.assertFalse(self.status("sddm", {kde: "[Autologin]\n#User=kali\n"})["enabled"])
        st = self.status("lightdm", {"/etc/lightdm/lightdm.conf": "[Seat:*]\n#autologin-user=\nautologin-user=kali\n"})
        self.assertEqual((st["enabled"], st["user"]), (True, "kali"))

    @unittest.skipUnless(os.path.exists(BASH), "no bash")
    def test_off_turns_it_off_there_too(self):
        for dm, name, text, gone in (
                ("sddm", "/etc/sddm.conf.d/kde_settings.conf", self.KDE, "\nUser=kali"),
                ("sddm", "/etc/sddm.conf", self.KDE, "\nUser=kali"),
                ("lightdm", "/etc/lightdm/lightdm.conf", "[Seat:*]\nautologin-user=kali\n", "\nautologin-user=kali")):
            with self.subTest(name), tempfile.TemporaryDirectory() as root:
                root = root.replace("\\", "/")
                os.makedirs(os.path.dirname(root + name), exist_ok=True)
                with open(root + name, "w", newline="") as fh:
                    fh.write(text)
                script = startup.autologin_script(dm, False, "kali").replace("/etc/", root + "/etc/")
                r = subprocess.run([BASH, "-c", script], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                with open(root + name, newline="") as fh:
                    now = fh.read()
                self.assertEqual(now, text.replace(gone, "\n#off-by-tapdeck " + gone.strip()))
                self.assertNotIn("#tapdeck-", now)       # the login screen's script would turn that on again


class LeaveDesktopTests(unittest.TestCase):
    def test_gnome_shortcut_goes_the_others_stay(self):
        from tapdeck.rescue import GNOME_PATH
        from tapdeck.settings import Settings
        calls = []

        def fake(cmd, timeout=None):
            calls.append(cmd)
            return 0, f"['/mine/', '{GNOME_PATH}']" if cmd[1:2] == ["get"] and "media-keys" in cmd[2] else ""
        with tempfile.TemporaryDirectory() as home, mock.patch("tapdeck.privileged.run_user", fake), \
                mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME", "HOME": home, "USERPROFILE": home,
                                             "XDG_CONFIG_HOME": home}), \
                mock.patch("shutil.which", lambda n: "/usr/bin/" + n):
            s = Settings()
            s.set("rescue_key", "1.0")
            startup.leave_desktop()
            self.assertEqual(Settings()["rescue_key"], "")
        self.assertIn(["gsettings", "set", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings", "['/mine/']"], calls)


if __name__ == "__main__":
    unittest.main()
