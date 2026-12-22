"""Boot picture: the kernel's command line must never be damaged (the device would not start any more)."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tapdeck import bootsplash as b  # noqa: E402

KALI = "console=serial0,115200 console=tty1 root=PARTUUID=ab12-02 rootfstype=ext4 fsck.repair=yes rootwait net.ifnames=0 ds=nocloud"


@unittest.skipUnless(shutil.which("bash") and shutil.which("awk"), "needs a shell")
class CommandLineTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = d.name.replace("\\", "/")
        os.makedirs(self.root + "/boot/firmware")
        self.file = self.root + "/boot/firmware/cmdline.txt"

    def put(self, text):
        with open(self.file, "w", newline="\n") as fh:
            fh.write(text)

    def text(self, path=None):
        with open(path or self.file, newline="") as fh:
            return fh.read()

    def run_script(self, script):
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=300)

    def test_on_twice_and_off(self):
        self.put(KALI + "\n")
        for _ in range(2):
            r = self.run_script(b.enable_script(root=self.root))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(self.text(), f"{KALI} {b.WORDS}\n")
            self.assertEqual(self.text(self.root + b.EXTRA).split(), b.WORDS.split())
        self.assertEqual(self.text(self.file + ".tapdeck-backup"), KALI + "\n")
        self.assertTrue(os.path.isfile(self.root + b.THEME + "/tapdeck.script"))
        self.assertEqual(self.run_script(b.disable_script(root=self.root)).returncode, 0)
        self.assertEqual(self.text(), KALI + "\n")
        self.assertFalse(os.path.exists(self.root + b.EXTRA))

    def test_without_line_end_and_with_words_there(self):
        self.put("quiet " + KALI)
        self.assertEqual(self.run_script(b.enable_script(root=self.root)).returncode, 0)
        self.assertEqual(sorted(self.text().split()), sorted((KALI + " " + b.WORDS).split()))
        self.assertEqual(self.text().count("\n"), 1)

    def test_strange_files_are_left_alone(self):
        for text in ("", KALI + "\nsecond line\n"):
            self.put(text)
            r = self.run_script(b.enable_script(root=self.root))
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertEqual(self.text(), text)

    def test_theme_files_exist(self):
        for f in ("tapdeck.plymouth", "tapdeck.script", "logo.png", "name.png", "dot.png"):
            self.assertTrue(os.path.isfile(os.path.join(b.source(), f)), f)


if __name__ == "__main__":
    unittest.main()
