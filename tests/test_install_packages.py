"""install.sh with stand-ins for sudo, apt-get and dpkg: it must never wait for something nobody can see."""
import os
import shutil
import subprocess
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SUDO = r'''#!/bin/bash
echo "sudo $*" >> "$T/calls"
[ -n "$NOPASS" ] && exit 1
[ "$1" = -n ] && [ "$2" = true ] && exit 0
[ "$*" = sh ] && { cat >/dev/null; exit 0; }      # the power button's rule: never into the real /etc
while :; do case "$1" in -n|-v) shift;; -p) shift 2;; *=*) export "$1"; shift;; *) break;; esac; done
[ $# = 0 ] || exec "$@"
'''
# finishes an old install first and asks a question, like dpkg does for a changed settings file
APT = r'''#!/bin/bash
while [ "$1" = -o ]; do shift 2; done
echo "apt $*"
case "$1" in
 update) touch "$T/fresh";;
 install) echo "Keep the old file? [N]"; read -r answer && echo "$answer" > "$T/answer"
   [ -z "$LOCKED" ] || { echo "E: Sperre /var/lib/dpkg/lock-frontend konnte nicht gesetzt werden."; exit 100; }
   [ -e "$T/fresh" ] || exit 100
   shift 2; for p in "$@"; do [ "$p" = "$BAD" ] && exit 100; touch "$T/pkg-$p"; done;;
esac
'''
DPKG = r'''#!/bin/bash
for p in "$@"; do :; done
case "$p" in python3-tk|fonts-dejavu-core|python3-wcwidth) echo "install ok installed";;
*) [ -e "$T/pkg-$p" ] && echo "install ok installed" || exit 1;; esac
'''


@unittest.skipUnless(os.name == "posix", "needs Linux")
class InstallTests(unittest.TestCase):
    def run_install(self, t, terminal=False, **more):
        os.makedirs(t + "/bin")
        os.makedirs(t + "/home")
        for name, text in (("sudo", SUDO), ("apt-get", APT), ("dpkg-query", DPKG), ("udevadm", "#!/bin/sh\n"),
                           ("dpkg", '#!/bin/bash\necho "dpkg $*"; read -r a && echo "$a" > "$T/answer"; exit 0\n')):
            with open(f"{t}/bin/{name}", "w") as fh:
                fh.write(text)
            os.chmod(f"{t}/bin/{name}", 0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")}
        env.update(T=t, HOME=t + "/home", TMPDIR=t, PATH=f"{t}/bin:" + env["PATH"], BAD="brightnessctl", **more)
        master, slave = os.openpty() if terminal else (None, subprocess.PIPE)
        p = subprocess.Popen(["bash", ROOT + "/install.sh", "--no-autostart"], stdin=slave, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, env=env)
        stop = threading.Timer(120, p.kill)              # (stdin stays open: someone who types nothing)
        stop.start()
        try:
            out = p.stdout.read()
            p.wait()
        finally:
            stop.cancel()
            p.stdout.close()
            if terminal:
                os.close(master)
                os.close(slave)
            else:
                p.stdin.close()
        self.assertEqual(p.returncode, 0, out)
        return out

    def test_no_password_is_a_problem_only_when_someone_was_asked(self):
        for terminal in (True, False):
            with self.subTest(terminal=terminal), tempfile.TemporaryDirectory() as t:
                out = self.run_install(t, terminal, NOPASS="1")
                self.assertIn("skipped, no password", out)
                self.assertNotIn("apt install", out.replace("sudo apt install", ""))
                self.assertEqual(" FAIL " in [x for x in out.splitlines() if "skipped, no password" in x][0], terminal, out)
                if terminal:
                    self.assertNotIn("SUCCESS", out)

    def test_another_installer_holds_the_lock(self):
        with tempfile.TemporaryDirectory() as t:
            out = self.run_install(t, LOCKED="1")
            self.assertEqual(out.count("apt install -y"), 2, "not once more for every package")
            self.assertIn("another program is still installing", out)
            self.assertNotIn("SUCCESS", out)

    def test_packages_come_after_tapdeck_and_nothing_waits(self):
        with tempfile.TemporaryDirectory() as t:
            out = self.run_install(t)
            self.assertFalse(os.path.exists(t + "/answer"), "it reads nobody's keyboard")
            self.assertLess(out.index("app files in"), out.index("apt install"), "Tapdeck itself comes first")
            self.assertIn("Keep the old file?", out, "what apt says is visible")
            self.assertLess(out.index("--configure -a"), out.index("apt install"), "a cut-off install is finished first")
            self.assertTrue(os.path.isfile(t + "/home/.local/share/tapdeck/tapdeck/app.py"))
            if not shutil.which("brightnessctl"):
                self.assertIn("brightnessctl could not be installed", out)
                self.assertTrue(os.path.exists(t + "/pkg-network-manager") or shutil.which("nmcli"), "the others still are")


if __name__ == "__main__":
    unittest.main()
