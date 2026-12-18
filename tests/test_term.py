"""Tapdeck terminal: key translation always; screen behaviour when pyte is installed."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import term  # noqa: E402


class KeyTests(unittest.TestCase):
    def test_keys(self):
        self.assertEqual(term.key_bytes("Return", "\r"), b"\r")
        self.assertEqual(term.key_bytes("BackSpace", "\b"), b"\x7f")
        self.assertEqual(term.key_bytes("Up", ""), b"\x1b[A")
        self.assertEqual(term.key_bytes("Up", "", app_cursor=True), b"\x1bOA")
        self.assertEqual(term.key_bytes("c", "c", ctrl=True), b"\x03")
        self.assertEqual(term.key_bytes("x", "x", alt=True), b"\x1bx")
        self.assertEqual(term.key_bytes("F5", ""), b"\x1b[15~")
        self.assertEqual(term.key_bytes("", "ü"), "ü".encode())


@unittest.skipIf(term.pyte is None, "pyte not installed")
class ScreenTests(unittest.TestCase):
    def test_shrink_keeps_top_and_cursor(self):
        s = term._screen(30, 10)
        st = term.pyte.ByteStream(s)
        st.feed(b"a\r\nb\r\nc\r\n$ ")
        term.resize_screen(s, 6, 30)
        self.assertEqual([l.rstrip() for l in s.display][:4], ["a", "b", "c", "$"])
        self.assertEqual((s.cursor.x, s.cursor.y), (2, 3))
        term.resize_screen(s, 3, 30)               # cursor would fall off: top scrolls into history
        self.assertEqual([l.rstrip() for l in s.display], ["b", "c", "$"])
        self.assertEqual(s.cursor.y, 2)

    def test_demo_session_echo(self):
        d = term.DemoSession("Shell", cols=40, rows=8)
        d.write(b"ls\r")
        text = "\n".join(d.screen.display)
        self.assertIn("(preview) ls", text)
        d.close()
        self.assertFalse(d.alive)

    def test_colours_parsed(self):
        s = term._screen(20, 2)
        term.pyte.ByteStream(s).feed(b"\x1b[97m[\x1b[92m OK \x1b[97m]")
        self.assertEqual(s.buffer[0][0].fg, "brightwhite")
        self.assertEqual(s.buffer[0][2].fg, "brightgreen")
