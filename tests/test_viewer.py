"""File viewer: what counts as text, reading big files, pictures without Pillow."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import pages_viewer as v  # noqa: E402


class ViewerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def f(self, name, data):
        p = os.path.join(self.d, name)
        with open(p, "wb") as fh:
            fh.write(data)
        return {"name": name, "path": p, "dir": False, "size": len(data)}

    def test_what_can_be_viewed(self):
        self.assertEqual(v.viewable(self.f("notes.txt", b"hi")), "text")
        self.assertEqual(v.viewable(self.f("hosts", b"127.0.0.1 localhost\n")), "text")     # no extension
        self.assertIsNone(v.viewable(self.f("blob", b"\x00\x01\x02")))
        self.assertIsNone(v.viewable(self.f("x.img.xz", b"plain looking")))                    # never text
        self.assertEqual(v.viewable(self.f("a.png", b"")), "image")
        self.assertEqual(v.viewable(self.f("song.mp3", b"")), "media")
        self.assertTrue(v.is_text(self.f("utf8.txt", "grüße ✓".encode())["path"]))

    def test_big_text_is_cut(self):
        e = self.f("big.log", b"line\n" * 100_000)
        text, cut = v.read_text(e["path"], limit=1000)
        self.assertTrue(cut)
        self.assertEqual(len(text), 1000)

    def test_latin1_is_text(self):
        old = "Grüße aus Köln\n".encode("latin-1")
        e = self.f("NOTE", old * 50)
        self.assertEqual(v.viewable(e), "text")
        self.assertEqual(v.read_text(e["path"])[0], "Grüße aus Köln\n" * 50)
        self.assertIsNone(v.viewable(self.f("key", bytes(range(1, 256)))), "a key or program is no text")
        # one broken byte in a UTF-8 log: the other umlauts stay
        self.assertEqual(v.read_text(self.f("x.log", "Grüße ".encode() + b"\xfc!")["path"])[0], "Grüße \ufffd!")
        # cut in the middle of a character
        self.assertEqual(v.read_text(self.f("y.log", "aaaü".encode())["path"], limit=4), ("aaa", True))
        for i, coding in enumerate(("cp1252", "utf-16")):                       # from Windows
            e = self.f(f"windows{i}", "Größe – „5 €“".encode(coding))
            self.assertEqual((v.read_text(e["path"])[0], v.is_text(e["path"])), ("Größe – „5 €“", True), coding)

    def test_only_normal_files_are_opened(self):
        """A folder stands for "not a normal file" here; the pipe itself is tested on Linux."""
        for name in ("pipe", "pipe.log", "pipe.png"):
            path = os.path.join(self.d, name)
            os.mkfifo(path) if hasattr(os, "mkfifo") else os.mkdir(path)
            self.assertIsNone(v.viewable({"name": name, "path": path, "dir": False, "size": 0}))
        self.assertEqual(v.viewable({"name": "gone.txt", "path": os.path.join(self.d, "gone.txt"), "dir": False}), "text")


if __name__ == "__main__":
    unittest.main()
