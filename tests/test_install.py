"""install.sh and uninstall.sh in a temporary home (no packages, no sudo), and Tapdeck's own update around them."""
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tapdeck import selfupdate as su, startup  # noqa: E402

# stands in for an open Tapdeck: holds its lock, writes its settings again and again, and runs "$@" in a terminal of its own
OPEN_TAPDECK = r'''
import fcntl, os, subprocess, sys, time
home = os.environ["HOME"]
os.makedirs(home + "/.cache/tapdeck", exist_ok=True)
lock = open(home + "/.cache/tapdeck/tapdeck.pid", "a+")
fcntl.flock(lock, fcntl.LOCK_EX)
lock.truncate(0); lock.write(str(os.getpid())); lock.flush()
master, slave = os.openpty()
if sys.argv[1:]:
    subprocess.Popen(["setsid", "-c"] + sys.argv[1:], stdin=slave, stdout=slave, stderr=slave)
os.close(slave)
print("open", flush=True)
while True:
    os.makedirs(home + "/.config/tapdeck", exist_ok=True)
    open(home + "/.config/tapdeck/settings.json", "w").write("{}")
    time.sleep(0.05)
'''
BASH = "/bin/bash" if os.name == "posix" else r"C:\Program Files\Git\bin\bash.exe"


@unittest.skipUnless(os.path.exists(BASH), "no bash")
@unittest.skipIf(os.name != "posix" and not os.environ.get("TAPDECK_SLOW_TESTS"),
                 "minutes per test in Git Bash: set TAPDECK_SLOW_TESTS=1 to run them")
class InstallTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="tapdeck home-").replace("\\", "/")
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

    def env(self, **more):
        env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")}
        return dict(env, HOME=self.home, FAKEBIN=self.home + "/bin", PYTHONDONTWRITEBYTECODE="1", **more)

    def sh(self, script, *args, root=ROOT, **more):
        r = subprocess.run([BASH, "-c", 'b=$FAKEBIN; command -v cygpath >/dev/null && b=$(cygpath -u "$b"); PATH="$b:$PATH"; '
                                        'exec bash "$@"', "x", root.replace("\\", "/") + "/" + script, *args],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", env=self.env(**more),
                           stdin=subprocess.DEVNULL, timeout=220)
        self.out = r.stdout
        return r.returncode

    def install(self, *args, **more):
        return self.sh("install.sh", "--no-deps", *args, **more)

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def old_version(self):
        self.write(self.app + "/tapdeck/__init__.py", "old")
        self.write(self.app + "/tapdeck/gone.py", "")
        self.write(self.home + "/.local/bin/tapdeck", "old launcher")

    def open_tapdeck(self, *command):
        self.write(self.home + "/open/tapdeck/__init__.py", "")
        self.write(self.home + "/open/tapdeck/__main__.py", OPEN_TAPDECK)
        p = subprocess.Popen([sys.executable, "-m", "tapdeck", *command], cwd=self.home + "/open", stdout=subprocess.PIPE,
                             env=self.env(PATH=self.home + "/bin:" + os.environ["PATH"]))
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.assertEqual(p.stdout.readline(), b"open\n")
        return p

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
        for path in (self.auto, self.home + "/Desktop/tapdeck.desktop", self.home + "/.local/share/applications/tapdeck.desktop"):
            self.assertIn(f'\nExec="{self.home}/.local/bin/tapdeck"\n', self.text(path), "(this home has a space in its name)")
        self.write(self.home + "/.cache/tapdeck/icons/x.png", "")
        self.write(self.home + "/.local/state/tapdeck/bars.lock", "")
        self.assertEqual(self.sh("uninstall.sh"), 0, self.out)
        self.assertIn("Tapdeck removed", self.out)
        for path in (self.app, self.home + "/.cache/tapdeck", self.home + "/.local/state/tapdeck", self.auto, self.home + "/.local/bin/tapdeck", self.home + "/Desktop/tapdeck.desktop"):
            self.assertFalse(os.path.exists(path), path)

    def test_without_packages_it_names_the_missing_ones(self):
        from tapdeck.selfupdate import problems
        self.tool("dpkg-query", "exit 1")
        self.tool("apt-get", f'touch "{self.home}/apt-ran"')
        self.assertEqual(self.install(), 0, self.out)
        self.assertIn("SUCCESS", self.out)
        self.assertFalse(os.path.exists(self.home + "/apt-ran"))
        self.assertIn("needs python3-tk, fonts-dejavu-core, python3-wcwidth", "\n".join(problems(self.out)))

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

    def test_cut_off_first_install_still_starts_after_login(self):
        self.write(self.app + "/tapdeck/__init__.py", "")            # copied, but no launcher yet
        self.assertEqual(self.install(), 0, self.out)
        self.assertTrue(os.path.isfile(self.auto))

    def test_git_clone_in_the_target_folder(self):
        for name in ("tapdeck", "data"):
            shutil.copytree(f"{ROOT}/{name}", f"{self.app}/{name}", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("install.sh", "CHANGELOG.md"):
            shutil.copy(f"{ROOT}/{name}", self.app)
        for _ in range(2):
            self.assertEqual(self.sh("install.sh", "--no-deps", root=self.app), 0, self.out)
            self.assertIn("SUCCESS", self.out)
            self.assertEqual(sorted(os.listdir(self.app + "/data")), sorted(os.listdir(ROOT + "/data")))
            self.assertIn("Exec=", self.text(self.home + "/Desktop/tapdeck.desktop"))
            self.assertTrue(os.path.isfile(self.auto))

    def test_full_storage_after_the_copy(self):
        self.old_version()
        self.write(self.auto, "[Desktop Entry]\nExec=mine\n")
        self.tool("sed", 'case "$1" in *@BIN@*) echo half; echo "sed: No space left on device" >&2; exit 4 ;; esac\nexec /usr/bin/sed "$@"')
        self.tool("install", "exit 1")
        self.assertEqual(self.install(), 0, self.out)
        self.assertIn("4 PROBLEM(S)", self.out)                       # icon, start after login, menu, Desktop
        self.assertNotIn("starts after login", self.out)
        self.assertEqual(self.text(self.auto), "[Desktop Entry]\nExec=mine\n", "the one that works stays")
        self.assertEqual(os.listdir(os.path.dirname(self.auto)), ["tapdeck.desktop"])

    def test_desktop_icon_is_trusted_by_gnome_and_xfce(self):
        self.tool("gio", 'echo "$*" >> "$HOME/gio-calls"')
        self.assertEqual(self.install(), 0, self.out)
        icon = self.home + "/Desktop/tapdeck.desktop"
        with open(icon, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        calls = self.text(self.home + "/gio-calls")
        self.assertIn(f"set {icon} metadata::trusted true", calls)
        self.assertIn(f"set -t string {icon} metadata::xfce-exe-checksum {digest}", calls)

    def test_boot_is_ok_only_when_it_was_saved(self):
        conf = self.home + "/.config/tapdeck/settings.json"
        self.assertEqual(self.install("--boot"), 0, self.out)
        self.assertIn('"on_top": true', self.text(conf))
        self.assertIn("SUCCESS", self.out)
        shutil.rmtree(os.path.dirname(conf))
        os.makedirs(conf + ".tmp")                                    # it can't be written
        self.assertEqual(self.install("--boot"), 0, self.out)
        self.assertIn("could not turn on on-top mode", self.out)
        self.assertNotIn("SUCCESS", self.out)

    def test_boot_on_gnome(self):
        conf = self.home + "/.config/tapdeck/settings.json"
        gnome = {"XDG_CURRENT_DESKTOP": "GNOME"}
        self.install("--boot", **gnome)                               # gsettings does not work
        self.assertIn("could not set up the GNOME extension", self.out)
        shutil.rmtree(os.path.dirname(conf))
        self.tool("gsettings", 'f="$HOME/gs-$3"\ncase "$1" in set) echo "$4" > "$f" ;; get) cat "$f" 2>/dev/null || echo "@as []" ;; esac')
        self.install("--boot", **gnome)
        self.assertIn("GNOME's bars stay away", self.out)
        self.assertIn("SUCCESS", self.out)
        os.remove(self.home + "/gs-enabled-extensions")
        self.write(conf, '{"kiosk": "off"}')
        self.install("--boot", **gnome)
        self.assertIn("as you chose", self.out)
        self.assertNotIn("bars stay away", self.out)

    @unittest.skipUnless(os.name == "posix", "needs Linux")
    def test_boot_while_tapdeck_is_open(self):
        p = self.open_tapdeck()
        self.assertEqual(self.install("--boot"), 0, self.out)
        self.assertIn("not set, Tapdeck is open", self.out)
        self.assertNotIn("SUCCESS", self.out)
        self.assertIsNone(p.poll(), "what runs in it goes on")

    @unittest.skipUnless(os.name == "posix", "needs Linux")
    def test_uninstall_in_tapdecks_own_terminal(self):
        self.assertEqual(self.install(), 0, self.out)
        p = self.open_tapdeck("bash", ROOT + "/uninstall.sh", "--purge")
        p.wait(timeout=60)                                            # it is ended, and its terminal with it
        icon, conf = self.home + "/Desktop/tapdeck.desktop", self.home + "/.config/tapdeck"
        end = time.monotonic() + 60
        while (os.path.exists(icon) or os.path.exists(conf)) and time.monotonic() < end:
            time.sleep(0.1)
        time.sleep(0.3)
        for path in (icon, conf, self.app, self.auto, self.home + "/.local/bin/tapdeck", self.home + "/.cache/tapdeck"):
            self.assertFalse(os.path.exists(path), path)

    @unittest.skipUnless(os.name == "posix", "needs Linux")
    def test_uninstall_after_a_power_cut(self):
        entry = self.home + "/.config/autostart/tapdeck-settings-restore.desktop"
        cache = self.home + "/.cache/tapdeck"
        for command, left in (('echo back > "$HOME/given"', []), ("exit 1", ["desktop-before.json", "desktop-before.sh"])):
            self.old_version()
            self.write(cache + "/desktop-before.json", json.dumps({"pid": 999999999, "before": {"x": ["sh", "-c", command]}}))
            self.write(cache + "/desktop-before.sh", "old")
            self.write(entry, "old")
            self.assertEqual(self.sh("uninstall.sh"), 0, self.out)
            self.assertEqual(sorted(os.listdir(cache)) if os.path.exists(cache) else [], left)
            self.assertEqual(os.path.exists(entry), bool(left), "what did not work is done at the next login")
        self.assertEqual(self.text(self.home + "/given"), "back\n")

    def test_uninstall_not_as_root(self):
        self.old_version()
        self.tool("id", "echo 0")
        self.assertEqual(self.sh("uninstall.sh"), 1)
        self.assertNotIn("Tapdeck removed", self.out)
        self.assertTrue(os.path.exists(self.app + "/tapdeck/gone.py"))

    @unittest.skipUnless(os.name == "posix", "needs Linux")
    def test_uninstall_takes_the_fan_profile_out(self):
        from tapdeck import fan
        with tempfile.TemporaryDirectory() as d:                      # its own /boot, /etc, /usr and /sys
            shutil.copytree(ROOT + "/tapdeck", d + "/tapdeck", ignore=shutil.ignore_patterns("__pycache__"))
            with open(ROOT + "/uninstall.sh", encoding="utf-8") as fh:
                self.write(d + "/uninstall.sh", re.sub(r"(?<![\w}.])/(boot|etc|usr)/", d + r"/\1/", fh.read()))
            cfg = d + "/boot/firmware/config.txt"
            self.write(cfg, "[all]\ndtparam=audio=on\n" + "\n".join(fan.config_lines("max")) + "\n")
            self.tool("sudo", f'[ "$*" = sh ] && sed "s|/sys/|{d}/sys/|g" | sh')
            self.assertEqual(self.sh("uninstall.sh", root=d), 0, self.out)
            self.assertEqual(self.text(cfg), "[all]\ndtparam=audio=on\n")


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
            s.set("osk_disabled", ["gnome"])
            startup.leave_desktop()
            self.assertEqual((Settings()["rescue_key"], Settings()["osk_disabled"]), ("", []))
        self.assertIn(["gsettings", "set", "org.gnome.desktop.a11y.applications", "screen-keyboard-enabled", "true"], calls)
        self.assertIn(["gsettings", "set", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings", "['/mine/']"], calls)


if __name__ == "__main__":
    unittest.main()
