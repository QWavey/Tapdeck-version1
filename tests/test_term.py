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
        self.assertEqual(term.key_bytes("Left", "", ctrl=True), b"\x1b[1;5D")     # word left in shells
        self.assertEqual(term.key_bytes("Up", "", alt=True), b"\x1b[1;3A")
        self.assertEqual(term.key_bytes("Home", "", app_cursor=True), b"\x1bOH")
        self.assertEqual(term.key_bytes("ISO_Left_Tab", ""), b"\x1b[Z")
        self.assertEqual(term.key_bytes("KP_End", ""), b"\x1b[F")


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

    def test_bare_lf_keeps_column(self):
        """No LNM: vim/nano move down with a bare LF and expect the column to stay."""
        s = term._screen(20, 4)
        term.pyte.ByteStream(s).feed(b"abc\nX")
        self.assertEqual(s.display[1].rstrip(), "   X")

    def test_resize_while_scrolled_back(self):
        s = term._screen(20, 6)
        st = term.pyte.ByteStream(s)
        st.feed(b"".join(b"line%d\r\n" % i for i in range(30)) + b"$ ")
        s.prev_page()                               # looking at history ...
        self.assertNotEqual(s.history.position, s.history.size)
        term.resize_screen(s, 4, 20)                # ... when the on-screen keyboard opens
        self.assertEqual(s.display[-1].rstrip(), "$")
        self.assertEqual(s.display[-2].rstrip(), "line29")
        self.assertEqual(s.cursor.y, 3)

    def test_app_cursor_mode_of_a_real_session(self):
        """Regression (1.10.x): app_cursor() raised AttributeError (pyte has no modes.DECCKM), so every
        key in a real shell crashed and fell through to Tapdeck's type-to-search."""
        fake = type("S", (), {})()
        fake.screen = term._screen(20, 4)
        self.assertFalse(term.Session.app_cursor(fake))
        term.pyte.ByteStream(fake.screen).feed(b"\x1b[?1h")      # vim / less turn it on
        self.assertTrue(term.Session.app_cursor(fake))

    def test_full_text_includes_scrollback(self):
        s = term._screen(30, 5)
        term.pyte.ByteStream(s).feed(b"".join(b"line %d\r\n" % i for i in range(40)) + b"$ ")
        text = term.screen_text(s)
        self.assertTrue(text.startswith("line 0\n"), text[:40])     # the first line scrolled out long ago
        self.assertIn("line 39\n$", text)
        s.prev_page()                                                  # scrolled back: nothing is lost either
        self.assertEqual(term.screen_text(s), text)

    def test_full_text_keeps_wide_old_lines(self):
        s = term._screen(60, 4)
        st = term.pyte.ByteStream(s)
        st.feed(b"PORT     STATE SERVICE  VERSION 22/tcp open ssh OpenSSH 9.6\r\n" + b"x\r\n" * 6)
        term.resize_screen(s, 4, 30)                 # bigger text / rotation: fewer columns
        self.assertIn("OpenSSH 9.6", term.screen_text(s))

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


class PasteTests(unittest.TestCase):
    def test_hidden_end_mark_cannot_run_the_rest(self):
        evil = "ls\x1b[20\x1b[201~1~\nrm x\r\n"
        out = term.paste_bytes(evil, True)
        self.assertEqual(out.count(b"\x1b[201~"), 1)
        self.assertTrue(out.endswith(b"rm x\n\x1b[201~"))
        self.assertEqual(term.paste_bytes("a\r\nb", False), b"a\rb")


@unittest.skipIf(term.pyte is None, "needs pyte")
class ReplaceTests(unittest.TestCase):
    """Marked text on the line being typed is deleted with the keys a person would press."""
    PROMPT = "\x1b[?2004h$ "

    def keys(self, text, start, end, before="old output\r\n", cols=20, tail=""):
        screen = term._screen(cols, 6)
        term.pyte.Stream(screen).feed(before + self.PROMPT + text + tail)
        return term.replace_keys(screen, start, end)

    def test_word_in_the_middle(self):
        # "$ ping old now", cursor at the end (column 14), marked "old" (7-9)
        self.assertEqual(self.keys("ping old now", (1, 7), (1, 9)), b"\x1b[D" * 4 + b"\x7f" * 3)

    def test_last_word_and_marked_past_the_end(self):
        self.assertEqual(self.keys("ping old", (1, 7), (1, 9)), b"\x7f" * 3)
        self.assertEqual(self.keys("ping old", (1, 7), (1, 19)), b"\x7f" * 3)

    def test_cursor_left_of_the_marking(self):
        self.assertEqual(self.keys("ping old", (1, 7), (1, 9), tail="\x1b[8D"), b"\x1b[C" * 8 + b"\x7f" * 3)

    def test_wrapped_line(self):
        # 2 + 24 letters on a 20 wide screen: the last 6 are in the next row
        self.assertEqual(self.keys("a" * 24, (1, 18), (2, 1)), b"\x1b[D" * 4 + b"\x7f" * 4)

    def test_wide_letters_count_once(self):
        self.assertEqual(self.keys("a漢字 b", (1, 3), (1, 6)), b"\x1b[D" * 2 + b"\x7f" * 2)

    def test_output_and_programs_are_left_alone(self):
        self.assertIsNone(self.keys("ping", (0, 0), (0, 2)), "output")
        self.assertIsNone(self.keys("ping", (1, 8), (1, 12)), "only empty space")
        self.assertIsNone(self.keys("ping", (1, 2), (1, 5), tail="\x1b[?1049h"), "a full-screen program")
        self.assertIsNone(self.keys("ping", (1, 2), (1, 5), tail="\x1b[?2004l"), "a command is running")


@unittest.skipUnless(os.name == "posix" and term.pyte is not None, "needs a pty (Linux)")
class RealShellTests(unittest.TestCase):
    """A real shell in a pty, keys translated the way the terminal page does it (catches mistakes
    that preview mode's fake shell can't, like the 1.10 app_cursor crash)."""

    def test_type_and_run(self):
        import time
        sess = term.Session("Shell", "bash --norc --noprofile -i", cols=60, rows=10)
        try:
            time.sleep(0.4)
            for ch in "echo td-$((6*7))":
                sess.write(term.key_bytes(ch, ch, app_cursor=sess.app_cursor()))
            sess.write(term.key_bytes("Return", "\r", app_cursor=sess.app_cursor()))
            for _ in range(30):
                time.sleep(0.1)
                if any(line.strip() == "td-42" for line in sess.screen.display):
                    break
            self.assertTrue(any(line.strip() == "td-42" for line in sess.screen.display), sess.screen.display)
        finally:
            sess.close()

    def test_replace_a_marked_word(self):
        import shutil
        import time
        for shell in ("bash --norc --noprofile -i", "zsh -f -i"):
            if not shutil.which(shell.split()[0]):
                continue
            with self.subTest(shell):
                sess = term.Session("Shell", shell, cols=60, rows=10)

                def see(text):
                    end = time.monotonic() + 5
                    while not any(text in line for line in sess.screen.display):
                        self.assertLess(time.monotonic(), end, sess.screen.display)
                        time.sleep(0.05)
                    return next((y, line.index(text)) for y, line in enumerate(sess.screen.display) if text in line)
                try:
                    end = time.monotonic() + 5
                    while not sess.bracketed_paste() and time.monotonic() < end:
                        time.sleep(0.05)
                    sess.write(b"echo one two-$((40+2)) three")
                    y, x = see("two-")
                    see("three")
                    keys = term.replace_keys(sess.screen, (y, x), (y, x + 10), app_cursor=sess.app_cursor())
                    self.assertIsNotNone(keys)
                    sess.write(keys + term.paste_bytes("new-$((6*7))", True))
                    see("one new-$((6*7)) three")
                    sess.write(b"\r")
                    see("one new-42 three")
                    self.assertIsNone(term.replace_keys(sess.screen, (y, 0), (y, 3)), "the old line is output now")
                finally:
                    sess.close()


@unittest.skipUnless(os.name == "posix" and term.pyte is not None, "needs a pty (Linux)")
class HangupTests(unittest.TestCase):
    def test_programs_in_tabs_react_to_hangup(self):
        """Regression (1.12.3-1.12.5): taking over from an old Tapdeck ignored SIGHUP, and apps started in
        tabs inherited that, so closing a tab left them running."""
        import signal
        import tempfile
        import time
        from unittest import mock
        from tapdeck import rescue
        with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tempfile.mkdtemp()}):
            rescue.claim_single_instance()
        self.assertEqual(signal.getsignal(signal.SIGHUP), signal.SIG_DFL)
        s = term.Session("App", "sleep 30", cols=40, rows=5)
        try:
            time.sleep(0.3)
            with open(f"/proc/{s.pid}/status") as fh:
                ign = int(next(l for l in fh if l.startswith("SigIgn")).split()[1], 16)
            self.assertFalse(ign & 1, "the program ignores SIGHUP")
        finally:
            s.kill()
