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


if __name__ == "__main__":
    unittest.main()
