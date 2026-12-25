"""Tapdeck terminal: key translation always; screen behaviour when pyte is installed."""
import os
import sys
import time
import unittest
import unittest.mock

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

    def test_modifiers(self):
        for key, mods, want in (("Right", {"shift": 1}, "[1;2C"), ("Left", {"ctrl": 1, "shift": 1}, "[1;6D"), ("Delete", {"ctrl": 1}, "[3;5~"),
                                ("F4", {"shift": 1}, "[1;2S"), ("F5", {"shift": 1}, "[15;2~"), ("Next", {"ctrl": 1}, "[6;5~"),
                                ("Delete", {"alt": 1}, "[3;3~"), ("F1", {}, "OP"), ("ISO_Left_Tab", {"shift": 1}, "[Z")):
            self.assertEqual(term.key_bytes(key, "", **mods), b"\x1b" + want.encode(), (key, mods))
        self.assertEqual(term.key_bytes("space", "", ctrl=True), b"\x00")
        self.assertEqual(term.key_bytes("Return", "\r", shift=True), b"\r")
        self.assertEqual(term.key_bytes("A", "A", shift=True), b"A")

    def test_ctrl_with_an_umlaut_is_no_control_code(self):
        """Ctrl+ä was Ctrl+D (closes the shell), Ctrl+ß an error."""
        for ch, name in (("ä", "adiaeresis"), ("ü", "udiaeresis"), ("ß", "ssharp")):
            self.assertEqual(term.key_bytes(name, ch, ctrl=True), ch.encode())


@unittest.skipIf(term.pyte is None, "pyte not installed")
class TapTests(unittest.TestCase):
    def tap(self, phone=True, open_=False, marked=None, moved=False, alive=True, holding=False):
        """Does the keyboard come?"""
        from unittest import mock
        from tapdeck.pages_term import TerminalPage
        page = mock.Mock(_hold_job=None, _selecting=holding, _sel=marked, _moved=moved, _newest=None, _early=False, kb_on=open_)
        page.app.phone = phone
        page.session.return_value = mock.Mock(alive=alive)
        TerminalPage._release(page, mock.Mock(x=100, y=300))
        return page._toggle_kb.called

    def test_a_tap_on_a_phone_brings_the_keyboard(self):
        self.assertTrue(self.tap())
        for other in ({"phone": False}, {"open_": True}, {"marked": ((1, 2), (1, 5))}, {"moved": True}, {"alive": False}, {"holding": True}):
            self.assertFalse(self.tap(**other), other)


@unittest.skipIf(term.pyte is None, "pyte not installed")
class ScreenTests(unittest.TestCase):
    def test_colours_by_number(self):
        s = term._screen(30, 4)
        st = term._stream(s)
        st.feed(b"\x1b[38;5;4ma\x1b[48;5;9mb\x1b[0;38;5;8mc\x1b[1;38;5;196;4md\x1b[0;31;58;2;1;0;0me\x1b[0;38;2;1;2;3mf\x1b[38:5:2mg")
        cells = [s.buffer[0][x] for x in range(7)]
        self.assertEqual([c.fg for c in cells], ["blue", "blue", "brightblack", "ff0000", "red", "010203", "green"])
        self.assertEqual((cells[1].bg, cells[3].bold, cells[3].underscore, cells[4].underscore), ("brightred", True, True, False))
        self.assertIsNone(st.failed)

    def test_next_line_and_visual_bell(self):
        s = term._screen(30, 4)
        st = term._stream(s)
        st.feed(b"ab\x1bEcd \x1b[7mstatus\x1b[0m\x1b[?5h\x1b[?5l")
        self.assertEqual([x.rstrip() for x in s.display][:2], ["ab", "cd status"])
        self.assertEqual((s.buffer[0][0].reverse, s.buffer[1][3].reverse), (False, True))

    def test_an_older_pyte_on_the_system_is_not_used(self):
        """Kali's python3-pyte 0.8.0: window titles were printed as text after every prompt."""
        import subprocess
        import tempfile
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "pyte"))
            open(os.path.join(d, "pyte", "__init__.py"), "w").close()
            code = ("import sys; from tapdeck import term; s = term._screen(40, 3); st = term._stream(s); "
                    "st.feed(b'\\x1b]0;kali@pocketterm: ~\\x07$ '); print(repr(s.display[0].rstrip()), st.failed, '_vendor' in term.pyte.__file__, "
                    "any('_vendor' in x and 'shim' not in x for x in sys.path))")
            r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=root,
                               env=dict(os.environ, PYTHONPATH=os.pathsep.join([d, root])))
        self.assertEqual(r.stdout.split(), ["'$'", "None", "True", "False"], r.stderr)

    def test_shrink_keeps_top_and_cursor(self):
        s = term._screen(30, 10)
        st = term._stream(s)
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
        term._stream(s).feed(b"abc\nX")
        self.assertEqual(s.display[1].rstrip(), "   X")

    def test_resize_while_scrolled_back(self):
        s = term._screen(20, 6)
        st = term._stream(s)
        st.feed(b"".join(b"line%d\r\n" % i for i in range(30)) + b"$ ")
        s.prev_page()                               # looking at history ...
        self.assertNotEqual(s.back, 0)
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
        term._stream(fake.screen).feed(b"\x1b[?1h")      # vim / less turn it on
        self.assertTrue(term.Session.app_cursor(fake))

    def test_full_text_includes_scrollback(self):
        s = term._screen(30, 5)
        term._stream(s).feed(b"".join(b"line %d\r\n" % i for i in range(40)) + b"$ ")
        text = term.screen_text(s)
        self.assertTrue(text.startswith("line 0\n"), text[:40])     # the first line scrolled out long ago
        self.assertIn("line 39\n$", text)
        s.prev_page()                                                  # scrolled back: nothing is lost either
        self.assertEqual(term.screen_text(s), text)

    def test_full_text_keeps_wide_old_lines(self):
        s = term._screen(60, 4)
        st = term._stream(s)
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
        term._stream(s).feed(b"\x1b[97m[\x1b[92m OK \x1b[97m]")
        self.assertEqual(s.buffer[0][0].fg, "brightwhite")
        self.assertEqual(s.buffer[0][2].fg, "brightgreen")


def shown(screen):
    return [line.rstrip() for line in screen.display]


@unittest.skipIf(term.pyte is None, "pyte not installed")
class EmulatorTests(unittest.TestCase):
    """What pyte itself lacks or gets wrong."""

    def make(self, data=b"", cols=20, rows=5):
        self.s = term._screen(cols, rows)
        self.st = term._stream(self.s)
        self.feed(data)
        return self.s

    def feed(self, data):
        self.st.feed(data if isinstance(data, bytes) else data.encode())
        self.assertIsNone(self.st.failed)

    # ---------------- full-screen programs
    def test_editor_gives_the_screen_back(self):
        for on, off in (("1049", "1049"), ("1047", "1047"), ("47", "47"), ("1049", "47")):
            with self.subTest(on):
                s = self.make(b"".join(b"line %d\r\n" % i for i in range(8)) + b"$ \x1b[31mnano")
                before, history = shown(s), len(s.history)
                self.feed("\x1b[?%sh\x1b[2J\x1b[HGNU nano\x1b[2;4r\x1b[4;1H\n\n\n\x1b[0m\x1b[?25l" % on)
                self.assertEqual(shown(s)[0], "GNU nano")
                s.prev_page()
                self.assertEqual(shown(s)[0], "GNU nano", "nothing to scroll back to in there")
                text = term.screen_text(s)
                self.assertTrue(text.startswith("line 0\nline 1\n"), text)      # saving shows both screens
                self.assertIn("$ nano\nGNU nano", text)
                self.feed("\x1b[?25h\x1b[?%sl" % off)
                self.assertEqual((shown(s), len(s.history), s.margins), (before, history, None))
                self.assertEqual((s.cursor.x, s.cursor.y, s.cursor.attrs.fg, s.cursor.hidden), (6, 4, "red", False))
                self.assertFalse(any((m << 5) in s.mode for m in term.ALT_SCREEN))

    def test_resize_inside_an_editor(self):
        s = self.make(b"1\r\n2\r\n3\r\n4\r\n$ vi")
        self.feed("\x1b[?1049h\x1b[2J\x1b[Hvi")
        term.resize_screen(s, 3, 12)                 # the on-screen keyboard opens
        self.feed("\x1b[?1049l")
        self.assertEqual((s.lines, s.columns, shown(s)), (3, 12, ["3", "4", "$ vi"]))
        self.assertEqual((s.cursor.x, s.cursor.y), (4, 2))
        self.assertEqual(term.screen_text(s), "1\n2\n3\n4\n$ vi\n")
        self.feed("\x1b[?1049h")
        term.resize_screen(s, 6, 30)
        self.feed("\x1b[?1049l")
        self.assertEqual((s.lines, s.columns, shown(s)[:3]), (6, 30, ["3", "4", "$ vi"]))

    def test_line_being_typed_after_an_editor(self):
        s = self.make(b"\x1b[?2004h$ ls")
        self.assertTrue(term.on_input_line(s))
        self.feed("\x1b[?1049h\x1b[?2004h")
        self.assertFalse(term.on_input_line(s))
        self.assertIsNone(term.replace_keys(s, (0, 2), (0, 3)))
        self.feed("\x1b[?1049l")
        self.assertTrue(term.on_input_line(s))
        self.assertEqual(term.replace_keys(s, (0, 2), (0, 3)), b"\x7f" * 2)

    def test_reset_leaves_the_second_screen(self):
        s = self.make(b"a\x1b[?1049hb\x1bc$ ")
        self.assertIsNone(s.main)
        self.assertEqual(shown(s)[0], "$")

    def test_coloured_background_has_no_holes(self):
        s = self.make(b"\x1b[?1049h\x1b[44m\x1b[2J\x1b[H\x1b[J")
        self.assertEqual({s.buffer[y][x].bg for y in range(5) for x in range(20)}, {"blue"})

    # ---------------- scrollback
    def test_reading_back_while_a_program_prints(self):
        s = self.make(b"".join(b"line %d\r\n" % i for i in range(20)))
        s.prev_page()
        view = shown(s)
        self.feed(b"".join(b"more %d\r\n" % i for i in range(7)))
        self.assertEqual(shown(s), view)
        self.assertFalse(term.on_input_line(s))
        for _ in range(9):
            s.next_page()
        self.assertEqual((s.back, shown(s)[3]), (0, "more 6"))
        for _ in range(99):
            s.prev_page()
        self.assertEqual(shown(s)[0], "line 0")
        text = term.screen_text(s)
        self.assertEqual(text.split("\n")[:27], ["line %d" % i for i in range(20)] + ["more %d" % i for i in range(7)])

    def test_marking_pins_the_view(self):
        s = self.make(b"".join(b"line %d\r\n" % i for i in range(20)))
        view = shown(s)
        s.hold_view(True)
        self.feed(b"x\r\ny\r\n")
        self.assertEqual(shown(s)[:4], view[:4])
        s.hold_view(False)
        self.assertEqual(shown(s)[-3:], ["x", "y", ""])
        s.hold_view(True)
        s.prev_page()                                # scrolled by hand meanwhile: stays there
        back = s.back
        s.hold_view(False)
        self.assertEqual(s.back, back)

    def test_scrolling_back_after_the_text_got_bigger(self):
        """pyte raised 'dictionary changed size during iteration' and lost the next output."""
        s = self.make(b"".join(b"%d %s\r\n" % (i, b"x" * 50) for i in range(20)), cols=60)
        term.resize_screen(s, 5, 40)
        s.prev_page()
        self.assertEqual(len(s.display[0]), 40)
        self.feed(b"hello world")
        s.next_page()
        self.assertEqual(shown(s)[-1], "hello world")

    def test_find_text(self):
        s = self.make("One 漢字 x\r\n".encode() + b"abcdefghij" * 3 + b"\r\none", cols=20)
        self.assertEqual(term.find_text(s, "ONE"), [((0, 0), (0, 2)), ((3, 0), (3, 2))])
        self.assertEqual(term.find_text(s, "漢字"), [((0, 4), (0, 7))])
        self.assertEqual(term.find_text(s, "jabc"), [((1, 9), (1, 12)), ((1, 19), (2, 2))], "over the end of a row")
        self.assertEqual((term.find_text(s, ""), term.find_text(s, "zz")), ([], []))

    def test_long_lines_go_on_in_the_next_row(self):
        text = "漢 " + "abcdefgh" * 5
        s = self.make(b"one\r\n" + text.encode() + b"\r\n\x1b[44mtwo\x1b[0m\r\n$ ls", cols=60)
        whole = term.screen_text(s)
        for cols in (20, 13, 33, 10, 60):
            term.resize_screen(s, 5, cols)
            self.assertEqual("".join(term.screen_text(s).split()), "".join(whole.split()), cols)
            self.assertEqual(shown(s)[s.cursor.y], "$ ls")
            self.assertTrue(all(len(line) <= cols for line in [*s.history, *s.view()]), cols)
        self.assertEqual((shown(s), len(s.history), s.cursor.y), (["one", text, "two", "$ ls", ""], 0, 3), "as before")
        self.feed(b" -l")
        self.assertEqual(shown(s)[3], "$ ls -l")

    def test_tabs_survive_another_width(self):
        s = self.make(b"12K\tDocs\taa\tbb\tcc\tdd\tEND\r\n$ ", cols=60)
        was = shown(s)[0]
        term.resize_screen(s, 5, 40)
        self.assertIn("END", term.screen_text(s))
        term.resize_screen(s, 5, 60)
        self.assertEqual(shown(s)[0], was)

    def test_the_prompt_stays_on_its_own_line(self):
        """zsh fills the row with blanks before each prompt, so that it wraps, and erases what follows."""
        s = self.make(b"x" * 15 + b"\x1b[7m%\x1b[27m" + b" " * 25 + b"\r \r\x1b[J$ ls", cols=20)
        term.resize_screen(s, 5, 60)
        self.assertEqual(shown(s)[s.cursor.y], "$ ls")
        s = self.make(b"a" * 70 + b"\x1b[H\x1b[2J$ ls", cols=20)            # Ctrl+L in the middle of a long line
        term.resize_screen(s, 5, 60)
        self.assertEqual(shown(s)[s.cursor.y], "$ ls")

    def test_one_endless_line_is_quick(self):
        s = self.make(b"y" * 150000 + b"\r\n$ ", cols=80)
        t = time.perf_counter()
        term.resize_screen(s, 5, 60)
        self.assertLess(time.perf_counter() - t, 1.5)

    def test_other_width_after_clear_and_in_a_program(self):
        s = self.make(b"".join(b"%d %s\r\n" % (i, b"x" * 50) for i in range(9)) + b"\x1b[H\x1b[2J$ ", cols=60)
        term.resize_screen(s, 5, 30)
        self.assertEqual(shown(s), ["$", "", "", "", ""], "the page stays clear")
        term.resize_screen(s, 5, 60)
        s = self.make(b"y" * 50 + b"\r\n$ vi\r\n\x1b[?1049h\x1b[H" + b"z" * 50, cols=60)
        term.resize_screen(s, 5, 30)
        self.assertEqual(shown(s)[:2], ["z" * 30, ""], "a program draws itself")
        self.feed(b"\x1b[?1049l")
        self.assertEqual(shown(s)[:3], ["y" * 30, "y" * 20, "$ vi"])

    def test_other_width_with_a_full_history_is_quick(self):
        import time
        s = self.make(b"".join(b"%d %s\r\n" % (i, b"x" * 90) for i in range(2100)) + b"$ ", cols=100)
        t = time.perf_counter()
        term.resize_screen(s, 5, 40)
        self.assertLess(time.perf_counter() - t, 2)
        self.assertEqual((len(s.history), shown(s)[-2:]), (s.history.maxlen, ["x" * 15, "$"]))

    def test_scrolling_up_in_a_program_leaves_nothing_behind(self):
        s = self.make(b"".join(b"line %d\r\n" % i for i in range(9)) + b"\x1b[H\x1bM\x1bM\x1b[5;1H\x1b[K$ ls")
        s.prev_page()
        s.next_page()
        self.assertEqual((s.back, shown(s)[-1], s.cursor.hidden), (0, "$ ls", False))
        self.assertTrue(term.screen_text(s).endswith("$ ls\n"))

    def test_only_whole_screen_scrolling_reaches_the_history(self):
        s = self.make(b"top\x1b[2;4r\x1b[4;1Ha\r\nb\r\nc\r\nd")
        self.assertEqual((len(s.history), shown(s)), (0, ["top", "b", "c", "d", ""]))

    def test_tab_stops_after_the_text_got_smaller(self):
        s = self.make(cols=20)
        term.resize_screen(s, 5, 60)
        self.feed(b"a\tb\tc\td\te\tf")
        self.assertEqual(shown(s)[0], "a       b       c       d       e       f")
        term.resize_screen(s, 5, 20)                 # narrower: none beyond the edge
        self.feed(b"\x1b[H\x1b[2Ja\tb\tc\td")
        self.assertEqual(shown(s)[0], "a       b       c  d")

    def test_smaller_width_keeps_the_cursor_on_the_screen(self):
        s = self.make(b"x" * 18, cols=20)
        term.resize_screen(s, 5, 10)
        self.feed(b"yz")
        self.assertEqual(shown(s)[1], "yz")

    # ---------------- sequences
    def test_scroll_and_repeat(self):
        s = self.make(b"1\r\n2\r\n3\r\n4\r\n5\x1b[2S")
        self.assertEqual(shown(s), ["3", "4", "5", "", ""])
        self.assertEqual([l[0].data for l in s.history], ["1", "2"])
        self.feed(b"\x1b[T")
        self.assertEqual(shown(s), ["", "3", "4", "5", ""])
        self.feed(b"\x1b[2;3r\x1b[S")
        self.assertEqual(shown(s), ["", "4", "", "5", ""])
        s = self.make(b"-\x1b[9bX\x1b[4b\x1b[ZY")
        self.assertEqual(shown(s)[0], "-" * 8 + "Y-XXXXX")
        self.feed(b"\x1b[9999b")                      # as much as the screen holds, not more

    def test_line_drawing(self):
        s = self.make("\x1b(0lqk\x1b(B qé✅ \x0eq".encode())
        self.assertEqual(shown(s)[0], "┌─┐ qé✅ q")
        self.make("\x1b)0\x0ex\x0fx".encode())      # the older way (vt100)
        self.assertEqual(shown(self.s)[0], "│x")

    def test_answers(self):
        s = self.make()
        got = []
        s.write_process_input = got.append
        self.feed(b"ab\x1b[6n\x1b[5n\x1b[c\x1b[>c\x1b[?6n\x1b[?1;2c" + b"x" * 18 + b"\x1b[6n")
        self.assertEqual(got, ["\x1b[1;3R", "\x1b[0n", "\x1b[?6c", "\x1b[1;20R"])

    def test_saved_cursor_stays_saved(self):
        for save, restore in (("\x1b7", "\x1b8"), ("\x1b[s", "\x1b[u")):
            with self.subTest(repr(save)):
                s = self.make("top\r\nup \x1b[31m" + save)
                for word in ("one", "second", "3"):
                    self.feed(restore + "\x1b[J" + word)
                self.assertEqual(shown(s)[:3], ["top", "up 3", ""])
                self.assertEqual(s.buffer[1][3].fg, "red")
                self.feed("\x1b[H" + save + "\x1b[4;4H" + restore + "T")        # the last save counts
                self.assertEqual(shown(s)[0], "Top")

    def test_apt_progress_line_overwrites_nothing(self):
        s = self.make(b"1\r\n2\r\n3\r\n4\r\n")                  # the cursor is on the last row
        self.feed(b"\n\x1b7\x1b[0;4r\x1b8\x1b[1A")                 # what apt sends to set it up
        self.assertEqual(s.cursor.y, 3)
        self.feed(b"\x1b7\x1b[5;0f[ 10%]\x1b8Unpacking\r\nSetting up\r\n")
        self.assertEqual(shown(s), ["4", "Unpacking", "Setting up", "", "[ 10%]"])

    def test_moving_up_and_down_outside_the_scroll_region(self):
        s = self.make(b"\x1b[2;3r\x1b[5;1H\x1b[B")
        self.assertEqual(s.cursor.y, 4)
        self.feed(b"\x1b[9A")
        self.assertEqual(s.cursor.y, 1, "stops at the region's top")
        self.feed(b"\x1b[1;1H\x1b[A")
        self.assertEqual(s.cursor.y, 0)
        self.feed(b"\x1b[9B")
        self.assertEqual(s.cursor.y, 2, "stops at the region's bottom")

    def test_scroll_region_without_numbers_is_the_whole_screen(self):
        for seq in (b"\x1b[r", b"\x1b[;r", b"\x1b[0;0r"):
            s = self.make(b"\x1b[2;3r" + seq + b"1\r\n2\r\n3\r\n4\r\n5\r\n6")
            self.assertEqual(shown(s), ["2", "3", "4", "5", "6"], seq)
        s = self.make(b"a\x1b[1;3r\x1b[2r\x1b[5;1H\n")               # only the top: down to the last row
        self.assertEqual(s._region(), (1, 4))

    def test_new_lines_get_the_background_colour(self):
        rows = lambda s: ["".join(sorted({s.buffer[y][x].bg for x in range(20)})) for y in range(5)]  # noqa: E731
        for seq, want in ((b"\x1b[5;1H\n", [4]), (b"\x1b[H\x1bM", [0]), (b"\x1b[2;1H\x1b[2L", [1, 2]),
                          (b"\x1b[2;1H\x1b[2M", [3, 4]), (b"\x1b[2;4r\x1b[S", [3]), (b"\x1b[9T", [0, 1, 2, 3, 4])):
            with self.subTest(seq):
                s = self.make(b"1\r\n2\r\n3\r\n4\r\n5\x1b[44m" + seq)
                self.assertEqual([y for y, bg in enumerate(rows(s)) if bg == "blue"], want)
                self.assertEqual(len(set(rows(s))), 1 if len(want) == 5 else 2)
        s = self.make(b"1\r\n2\r\n3\r\n4\r\n5\x1b[44m")
        term.resize_screen(s, 3, 20)
        self.assertEqual((shown(s), set(rows(s)[:3])), (["3", "4", "5"], {"default"}))

    def test_wrapped_rows_are_noted(self):
        s = self.make(b"x" * 25 + b"\r\n" + b"y" * 20 + b"\r\nz")
        noted = lambda: [getattr(line, "wrapped", 0) for line in s.view()]  # noqa: E731
        self.assertEqual(noted(), [20, 0, 0, 0, 0], "a line that just fits is a whole one")
        self.feed(b"\x1b[1;5H\x1b[K")
        self.assertEqual(noted()[0], 0, "its end was erased")

    def test_private_sequences(self):
        s = self.make(b"\x1b[?1049h\x1b[?1001r\x1b[?1049l$ ")          # Midnight Commander on exit
        self.assertEqual((shown(s)[0], s.main), ("$", None))
        self.feed(b"\x1b[>4;2mhello\x1b[?4m\x1b[<u\x1b[=1;1u\x1b[>1u\x1b[!p\x1b[2 q\x1b[?2026$p\x1bPzz\x1b\\.")
        self.assertEqual(shown(s)[0], "$ hello.")
        self.assertFalse(s.buffer[0][3].underscore)
        self.feed(b"\x1b[?3h\x1b[?3;4l")                              # `reset`: no 132 columns
        self.assertEqual((s.columns, shown(s)[0]), (20, "$ hello."))

    def test_colours_with_colons(self):
        s = self.make(b"\x1b[31;4:3ma\x1b[4:0mb\x1b[38:2::255:0:16mc\x1b[48:5:1md\x1b[58:2::1:2:3me")
        line = s.buffer[0]
        self.assertEqual([(line[x].underscore, line[x].fg) for x in range(3)],
                         [(True, "red"), (False, "red"), (False, "ff0010")])
        self.assertEqual((line[3].bg, line[4].fg, shown(s)[0]), ("red", "ff0010", "abcde"))

    def test_every_cut_gives_the_same_screen(self):
        data = ("\x1b[1;31mé✅\x1b[0m\x1b(0q\x1b(B\x1b]0;title\x07\x1b[>4;2mz\x1bPx\x1b\\"
                "\x1b[?1049hq\x1b[?1049l\x1b[2;3Hw").encode()
        whole = self.make(data)
        for i in range(1, len(data)):
            s = self.make(data[:i])
            self.feed(data[i:])
            self.assertEqual((shown(s), s.cursor.x, s.title), (shown(whole), whole.cursor.x, "title"), i)

    def test_an_error_loses_only_its_own_sequence(self):
        s = self.make()
        self.st.feed(b"a\x1b[1;2;3;4Hb\x1b[?1049h\x1b[1;2;3;4H\x1b[?1049l\r\n$ ")
        self.assertIn("TypeError", self.st.failed)          # kept for the log
        self.assertEqual(shown(s)[:2], ["ab", "$"])
        self.feed(b"ok")

    # ---------------- wide and invisible characters
    def test_emoji_selector_and_control_bytes_do_not_swallow_text(self):
        s = self.make("⚠️ Warning \x01ok\r\nﾡ👩‍💻.".encode())
        self.assertEqual(shown(s)[0], "⚠ Warning ok")
        self.assertTrue(shown(s)[1].endswith("👩💻."))

    def test_accents_join_their_letter(self):
        s = self.make("e\u0301 漢\u0301x".encode())
        self.assertEqual([s.buffer[0][x].data for x in range(5)], ["é", " ", "漢\u0301", "", "x"])

    def test_half_overwritten_wide_character(self):
        for what, want in (("\rX", "X scanning"), ("\r\x1b[1CX", " Xscanning"), ("\r\x1b[X", "  scanning"),
                           ("\r\x1b[P", " scanning"), ("\r\x1b[1C\x1b[P", " scanning"), ("\r\x1b[1C\x1b[K", ""),
                           ("\r\x1b[1C\x1b[@", "   scanning"), ("\r漢", "漢scanning"), ("\r\x1b[1C漢", " 漢canning")):
            with self.subTest(repr(what)):
                s = self.make(("🔍scanning" + what).encode())
                self.assertEqual(shown(s)[0], want)
                self.assertEqual(term.screen_text(s).rstrip("\n"), want)

    def test_wide_character_at_the_edge(self):
        s = self.make("\x1b[?2004h$ 1234567漢z".encode(), cols=10)
        self.assertEqual(shown(s)[:2], ["$ 1234567", "漢z"])
        self.assertEqual(term.replace_keys(s, (0, 8), (0, 8)), b"\x1b[D" * 2 + b"\x7f")
        self.make("\x1b[?7l123456789漢".encode(), cols=10)        # no line wrap
        self.assertEqual(shown(self.s)[0], "12345678漢")

    def test_random_bytes_never_break_it(self):
        import random
        rnd = random.Random(1)
        parts = [b"\x1b[", b"\x1b", b"?", b";", b"1049", b"h", b"l", b"r", b"S", b"T", b"b", b"@", b"P", b"L", b"M", b"X",
                 b"J", b"K", b"H", b"4h", b"2;4r", b"\n", b"\r", "漢".encode(), "🔍".encode(), b"abc", b"\x1bM", b"\t", b"m",
                 b"9", b"\x1b7", b"\x1b8", b"?6h", b"?7l"]
        s = self.make()
        for i in range(3000):
            self.st.feed(b"".join(rnd.choice(parts) for _ in range(rnd.randint(1, 12))) + b"\x1b[0m")
            if i % 7 == 0:
                term.resize_screen(s, rnd.randint(3, 9), rnd.randint(10, 30))
                rnd.choice((s.prev_page, s.next_page))()
            self.assertEqual(len(s.display), s.lines)
            self.assertTrue(0 <= s.cursor.y < s.lines and 0 <= s.cursor.x <= s.columns, (s, s.cursor.y, s.cursor.x))
        term.screen_text(s)

    def test_preview_session_goes_live_when_you_type(self):
        d = term.DemoSession("Shell", cols=40, rows=5)
        d.scroll(-1)
        self.assertTrue(d.screen.back)
        d.write(b"l")
        self.assertEqual(d.screen.back, 0)
        d.hold_view(True)                            # text is marked: typing ends that too
        d.write(b"s\r\r\r")
        self.assertEqual((d.screen.back, d.screen.held), (0, None))


class ScriptTests(unittest.TestCase):
    def test_launch_script_deletes_itself_first(self):
        """A command with exec, or a closed window, never reaches the end of the script."""
        from tapdeck import terminal
        for hold in terminal.HOLD_MODES:
            lines = terminal.build_script("X", "exec true", hold).splitlines()
            self.assertEqual(next(l for l in lines[1:] if not l.startswith("#")), 'rm -f -- "$0"')

    @unittest.skipUnless(os.name == "posix", "needs a POSIX shell")
    def test_launch_script_runs_and_is_gone(self):
        import subprocess
        import tempfile
        from unittest import mock
        from tapdeck import terminal
        with tempfile.TemporaryDirectory() as d, mock.patch.object(terminal, "RUN_DIR", d):
            path = terminal.write_script("X", "exec echo hi", "close")
            out = subprocess.run([path], capture_output=True, text=True, timeout=20).stdout
            self.assertTrue(out.endswith("hi\n"), out)
            self.assertFalse(os.path.exists(path))


class HomeFolderTests(unittest.TestCase):
    """The launcher starts Tapdeck in its program folder: nothing a program saves may land there."""

    def test_desktop_terminal_and_apps(self):
        from unittest import mock
        from tapdeck import terminal
        home = os.path.expanduser("~")
        with mock.patch.object(terminal.subprocess, "Popen") as popen, \
                mock.patch.object(terminal, "write_script", lambda *a: "/x.sh"), \
                mock.patch.object(terminal, "syntax_error", lambda c: None), \
                mock.patch.object(terminal, "notify_launch"), \
                mock.patch.object(terminal, "pick_terminal", lambda p: "xterm"):
            terminal.open_in_terminal("X", "nmap")
            terminal.open_shell()
            terminal.run_detached(["firefox"])
        self.assertEqual([c.kwargs["cwd"] for c in popen.call_args_list], [home] * 3)
        with mock.patch.object(terminal.os.path, "expanduser", lambda p: "/no/such/home"):
            self.assertIsNone(terminal.home_folder())

    @unittest.skipUnless(os.name == "posix", "needs a POSIX shell")
    def test_launch_script(self):
        import subprocess
        import tempfile
        from unittest import mock
        from tapdeck import terminal
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as home, \
                mock.patch.object(terminal, "RUN_DIR", d):
            home = os.path.realpath(home)
            for command, want in (("pwd -P", home), ("cd / && pwd -P", "/")):
                path = terminal.write_script("X", command, "close")
                out = subprocess.run([path], capture_output=True, text=True, timeout=20, cwd=d, env=dict(os.environ, HOME=home))
                self.assertTrue(out.stdout.endswith("\007" + want + "\n"), out)

    @unittest.skipUnless(os.name == "posix" and term.pyte is not None, "needs a pty (Linux)")
    def test_sessions(self):
        import tempfile
        import time
        from unittest import mock
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as other:
            home, other = os.path.realpath(home), os.path.realpath(other)
            for has_setsid in (True, False):
                for command, cwd, want in (("pwd -P", None, home), ("pwd -P", other, other),
                                           (f"cd {other} && pwd -P", None, other)):
                    with self.subTest(command, cwd=cwd, setsid=has_setsid), mock.patch.dict(os.environ, HOME=home), \
                            mock.patch.object(term, "_which", term._which if has_setsid else lambda n: None):
                        s = term.Session("App", command, cols=200, rows=5, cwd=cwd)
                        end = time.monotonic() + 6
                        while s.alive and time.monotonic() < end:
                            time.sleep(0.05)
                        self.assertEqual(s.full_text().strip(), want)
            with self.assertRaises(OSError):
                term.Session("App", "pwd", cwd=other + "/gone")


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
        term._stream(screen).feed((before + self.PROMPT + text + tail).encode())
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

    def test_grey_suggestion_of_zsh_is_not_typed(self):
        for grey in ("\x1b[38;2;153;153;153m", "\x1b[90m"):
            tail = grey + "p 10.0.0.1\x1b[0m\x1b[10D"          # "nma" typed, the cursor behind it
            self.assertEqual(self.keys("nma", (1, 2), (1, 5), tail=tail), b"\x7f" * 3)
            self.assertIsNone(self.keys("nma", (1, 7), (1, 14), tail=tail), "only the suggestion")

    def test_output_and_programs_are_left_alone(self):
        self.assertIsNone(self.keys("ping", (0, 0), (0, 2)), "output")
        self.assertIsNone(self.keys("ping", (1, 8), (1, 12)), "only empty space")
        self.assertIsNone(self.keys("ping", (1, 2), (1, 5), tail="\x1b[?1049h"), "a full-screen program")
        self.assertIsNone(self.keys("ping", (1, 2), (1, 5), tail="\x1b[?2004l"), "a command is running")


try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))
except ImportError:
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK and term.pyte is not None, "needs Tk with a display")
class PageTests(unittest.TestCase):
    """The terminal page and its tabs in preview mode (one window for all tests: opening it is slow)."""

    @classmethod
    def setUpClass(cls):
        import argparse
        import tempfile
        cls.cfg = tempfile.TemporaryDirectory()
        os.environ["XDG_CONFIG_HOME"] = cls.cfg.name
        from tapdeck.app import Tapdeck
        cls.root = tk.Tk()
        cls.errors = []
        cls.root.report_callback_exception = lambda *a: cls.errors.append(a[1])
        cls.app = Tapdeck(cls.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        cls.app.s.set("welcomed", True)
        cls.pump(0.5)
        cls.app.close_overlay()

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        cls.cfg.cleanup()

    def filled(self, lines=60):
        """The terminal page, with numbered lines in it."""
        self.app.open_terminal()
        self.pump(0.4)
        page = self.app.current_page
        s = page.session()
        s.screen.reset()
        s.screen.history.clear()
        s.screen.back = 0
        term._stream(s.screen).feed(b"".join(b"line %d end\r\n" % i for i in range(lines)) + b"$ ")
        s.dirty = True
        page._draw(s)
        return page, s

    def test_menu_of_a_page_that_was_drawn_anew(self):
        page, s = self.filled()
        a, size = self.app, self.app.s["term_font"]
        page._more()
        acts = {name: page._act(*what) for name, what in (("bigger", ("_font", 2)), ("smaller", ("_font", -2)))}
        a.close_overlay(animate=False)
        a.refresh()
        self.pump(0.3)
        self.assertIsNot(a.current_page, page)
        acts["bigger"]()
        self.assertEqual(a.s["term_font"], size + 2)
        acts["smaller"]()
        a.go("home", direction=0)
        self.pump(0.2)
        acts["bigger"]()                         # no terminal there any more: nothing happens
        self.assertEqual((a.s["term_font"], self.errors), (size, []))

    def test_the_lines_go_with_the_finger(self):
        from types import SimpleNamespace as NS
        page, s = self.filled()
        top = lambda: "".join(c.data for _, c in sorted(s.screen.view()[0].items())).strip()  # noqa: E731
        at = lambda y: NS(x=60, y=y)  # noqa: E731
        n = len(s.screen.history)
        page._press(at(50))
        page._drag(at(58))
        self.assertEqual(s.screen.back, 0, "a tap that shakes is no drag")
        for y in range(58, 51 + 5 * page.ch, 4):
            page._drag(at(y))
        page._drag(at(51 + 5 * page.ch))
        self.assertEqual((s.screen.back, top()), (5, f"line {n - 5} end"))
        page._drag(at(49 + 2 * page.ch))
        self.assertEqual(s.screen.back, 2, "and back again")
        time.sleep(0.15)
        page._release(at(49 + 2 * page.ch))
        self.pump(0.2)
        self.assertEqual(s.screen.back, 2, "it was at rest: no rolling on")
        self.assertTrue(page.canvas.find_withtag("overlay"))
        spot = NS(x=page.canvas.winfo_width() - 40, y=page.canvas.winfo_height() - 25)
        page._press(spot)
        page._release(spot)
        self.assertEqual(s.screen.back, 0, "Newest")

    def test_it_rolls_on_and_a_finger_stops_it(self):
        from types import SimpleNamespace as NS
        page, s = self.filled(400)
        page._press(NS(x=60, y=40))
        for y in range(40, 200, 20):
            time.sleep(0.01)
            page._drag(NS(x=60, y=y))
        was = s.screen.back
        page._release(NS(x=60, y=180))
        self.pump(0.3)
        self.assertGreater(s.screen.back, was + 2)
        page._press(NS(x=60, y=40))
        was = s.screen.back
        self.pump(0.2)
        self.assertEqual(s.screen.back, was)
        page._release(NS(x=60, y=40))
        page._press(NS(x=60, y=200))
        for y in range(200, 0, -40):             # back down to the newest line, not further
            time.sleep(0.01)
            page._drag(NS(x=60, y=y))
        page._release(NS(x=60, y=40))
        self.pump(1.2)
        self.assertEqual(s.screen.back, 0)

    def test_rolling_ends_when_a_program_opens(self):
        from types import SimpleNamespace as NS
        page, s = self.filled(400)
        page._press(NS(x=60, y=40))
        for y in range(40, 200, 20):
            time.sleep(0.01)
            page._drag(NS(x=60, y=y))
        page._release(NS(x=60, y=180))
        sent = []
        with unittest.mock.patch.object(s, "write", sent.append):
            term._stream(s.screen).feed(b"\x1b[?1049hmenu")
            self.pump(0.4)
        self.assertEqual(sent, [])
        term._stream(s.screen).feed(b"\x1b[?1049l")

    def test_a_program_gets_the_arrow_keys(self):
        from types import SimpleNamespace as NS
        page, s = self.filled()
        term._stream(s.screen).feed(b"\x1b[?1049h\x1b[?1hman page")
        sent = []
        with unittest.mock.patch.object(s, "write", sent.append), unittest.mock.patch.object(s, "app_cursor", lambda: True, create=True):
            page._press(NS(x=60, y=40))
            page._drag(NS(x=60, y=40 + 3 * page.ch + 1))
            page._drag(NS(x=60, y=40 + 2 * page.ch))
            page._release(NS(x=60, y=40 + 2 * page.ch))
        self.assertEqual(sent, [b"\x1bOA" * 3, b"\x1bOB"])
        term._stream(s.screen).feed(b"\x1b[?1049l")

    def test_find_in_the_output(self):
        page, s = self.filled()
        a = self.app
        page._find()
        self.pump(0.2)
        a.close_overlay(animate=False)
        page._found = ["LINE 1", None, None]
        page._find_next(-1)                      # line 1, 10 to 19: the newest first
        where = lambda: ("".join(page._drawn(page._sel[0][0])).strip(), page._sel[0][1], page._sel[1][1], page._found[2].say.cget("text"))  # noqa: E731
        self.assertEqual(where(), ("line 19 end", 0, 5, "11 of 11"))
        self.assertGreater(s.screen.back, 0)
        self.assertFalse(getattr(page, "_mark_btn", None) and page._mark_btn.winfo_ismapped(), "no Copy for that")
        page._find_next(-1)
        self.assertEqual(where()[0], "line 18 end")
        page._find_next(1)
        page._find_next(1)
        self.assertEqual(where()[::3], ("line 1 end", "1 of 11"), "and around")
        self.pump(0.3)
        self.assertEqual(where()[0], "line 1 end", "the marking stays")
        page._find_end()
        self.assertIsNone(page._sel)
        page._found = ["nowhere", None, None]
        page._find_next(-1)
        self.assertIsNone(page._found)
        self.assertEqual(self.errors, [])

    def test_shortcuts_of_every_terminal(self):
        from types import SimpleNamespace as NS
        app = self.app
        app.open_terminal()
        self.pump(0.4)
        page, sent = app.current_page, []
        s = page.session()
        key = lambda name, state=0, char="": page._key(NS(keysym=name, state=state, char=char))  # noqa: E731
        real, s.write = s.write, sent.append
        try:
            app.root.clipboard_clear()
            app.root.clipboard_append("one two")
            key("V", 5, "\x16")
            key("Insert", 1)
            key("C", 5, "\x03")
            self.assertEqual(sent, [b"one two"] * 2, "Ctrl+Shift+C never stops a program")
            key("c", 4, "\x03")
            key("Next", 4)
            key("Right", 1)
            self.assertEqual(sent[2:], [b"\x03", b"\x1b[6;5~", b"\x1b[1;2C"])
        finally:
            s.write = real
        with s.lock:
            s.stream.feed(b"line\r\n" * 200)
        key("Prior", 1)
        self.assertGreater(s.screen.back, 0)
        key("Next", 1)
        self.assertEqual(s.screen.back, 0)

    def test_what_follows_odd_letters_stays_in_its_column(self):
        app = self.app
        app.open_terminal()
        self.pump(0.4)
        page = app.current_page
        s = page.session()
        real, page.font = page.font, None
        page.font = type("F", (), {"measure": lambda self, t: 15 if ord(t) > 0x2E80 else page.cw * len(t), "__str__": lambda self: str(real)})()
        page._widths = {}
        try:
            with s.lock:
                s.stream.feed("\x1b[2J\x1b[H\u4f60\u597dab \u00e4\u2500x".encode())
            page._rows = None
            page._draw(s)
            c = page.canvas
            got = [(c.itemcget(i, "text"), round((c.coords(i)[0] - 4) / page.cw)) for i in c.find_withtag("r0") if c.type(i) == "text"]
            self.assertEqual(got, [("\u4f60", 0), ("\u597d", 2), ("ab \u00e4\u2500x", 4)])
        finally:
            page.font, page._widths = real, {}
            page._rows = None

    def test_never_more_rows_than_fit(self):
        app = self.app
        app.open_terminal()
        self.pump(0.4)
        page = app.current_page
        real, page.ch = page.ch, max(20, (page.canvas.winfo_height() - 6) // 3)
        try:
            page._fit()
            self.assertLessEqual(page.session().rows * page.ch, page.canvas.winfo_height())
        finally:
            page.ch = real
            page._fit()

    @classmethod
    def pump(cls, secs):
        import time
        end = time.time() + secs
        while time.time() < end:
            cls.root.update()
            time.sleep(0.01)

    def setUp(self):
        app = self.app
        app.sessions.clear()
        app.home()
        app.term_cur = 0
        for name in "ABC":
            app.term_new(name, None, show=False)
        app.open_terminal()
        self.pump(0.4)
        self.page = app.current_page
        self.sent = []
        self.sess = self.page.session()
        self.sess.write = self.sent.append

    def tearDown(self):
        self.app.close_overlay(animate=False)
        self.assertEqual(self.errors, [])

    def feed(self, data):
        with self.sess.lock:
            self.sess.stream.feed(data.encode())
            self.sess.dirty = True
        self.page._draw(self.sess)

    def key(self, keysym, char=""):
        from types import SimpleNamespace as NS
        return self.page._key(NS(keysym=keysym, char=char, state=0, widget=self.page.canvas))

    def test_keys_belong_to_the_dialog_on_top(self):
        self.assertEqual((self.key("Return", "\r"), self.sent), ("break", [b"\r"]))
        self.page._kill()
        self.assertIsNone(self.key("Return", "\r"), "handed on to the dialog")
        self.app.close_overlay(animate=False)
        self.assertEqual(self.sent, [b"\r"])
        self.assertEqual(str(self.page.canvas.cget("takefocus")), "0", "Tab in a password dialog must not lead here")

    def test_touch_ctrl_and_alt_with_arrows(self):
        self.page._softkey("ctrl")
        self.page._softkey("Left")
        self.page._softkey("alt")
        self.page._softkey("Up")
        self.page._softkey("Up")
        self.assertEqual(self.sent, [b"\x1b[1;5D", b"\x1b[1;3A", b"\x1b[A"])

    def test_closing_another_tab_keeps_the_one_in_front(self):
        from unittest import mock
        app = self.app
        a, b, c = app.sessions
        self.page._switch(1)
        app.s.set("term_logs", True)
        try:
            with mock.patch.object(app, "_save_term_log") as save:
                app.term_close(a)
                self.pump(0.3)                       # its end is reported a moment later
                self.assertEqual(save.call_count, 1, "saved once")
        finally:
            app.s.set("term_logs", False)
        self.assertEqual((app.sessions, app.current_page.session()), ([b, c], b))
        app.term_close(c)
        self.assertIs(app.current_page.session(), b)

    def test_plus_with_six_tabs_and_a_finished_one(self):
        app = self.app
        for _ in range(3):
            app.term_new("Shell", None, show=False)
        app.sessions[0].killed = True
        app.sessions[0].kill()
        self.page._new_tab()
        self.assertEqual(len(app.sessions), 6)
        self.assertEqual(app.term_cur, 5)
        from tapdeck.ui import Button
        tabs = [w for w in app.current_page.top.winfo_children() if isinstance(w, Button) and w.kind == "primary"]
        self.assertEqual([t.text for t in tabs], ["Shell"])
        self.assertIs(tabs[0], [w for w in app.current_page.top.winfo_children() if isinstance(w, Button)][3])

    def tabs(self):
        from tapdeck.ui import Button
        return [w for w in self.app.current_page.top.winfo_children() if isinstance(w, Button)][:4]

    def test_every_tab_can_be_reached(self):
        for name in "DEF":
            self.app.term_new(name, None, show=False)
        self.page._switch(0)
        for side, goal in ((-1, 5), (0, 0)):
            for _ in range(6):
                self.tabs()[side].command()          # always the outermost one you can see
            self.assertEqual(self.app.term_cur, goal)

    def test_a_tab_that_ends_in_the_background_shows_it(self):
        self.app.sessions[0].killed = True
        self.app.sessions[0].kill()
        self.pump(0.3)
        self.assertEqual([t.text for t in self.tabs()[:3]], ["A ✓", "B", "C"])

    def test_last_shell_ends_under_a_dialog_or_the_saver(self):
        app = self.app
        for cover in (False, True):
            with self.subTest(cover=cover):
                app.sessions[1:] = []
                if cover:
                    app.cover.show_saver()
                else:
                    app.sheet("X", "", [])
                app.sessions[0].close()
                self.pump(0.3)
                self.assertEqual(app.cover.open(), cover, "what lies on top stays")
                app.cover.close()
                self.assertEqual((app.stack[-1][0], len(app.sessions)), ("terminal", 1))
                self.assertTrue(app.current_page.session().alive, "a new shell, not a dead page")

    def test_restart_can_be_the_sessions_own(self):
        from unittest import mock
        app, sess = self.app, self.app.sessions[0]
        sess.restart = mock.Mock()
        with mock.patch.object(app, "term_new") as new:
            app.term_restart(sess)
        sess.restart.assert_called_once_with()
        new.assert_not_called()
        self.assertNotIn(sess, app.sessions)

    def test_root_button(self):
        from unittest import mock
        self.feed("\r\n$ ")
        with mock.patch.object(self.sess, "at_shell", lambda: False):      # an editor is open
            self.page._elevate()
            self.assertEqual(self.sent, [])
        self.page._elevate()
        self.assertEqual(self.sent, [b"\x05\x15sudo -i\r"], "a half-typed command goes first")
        self.sess.kill()
        self.sess.is_root = True                     # it was; nothing runs now
        with mock.patch.object(self.app, "term_new") as new:
            self.page._elevate()
        new.assert_called_once_with("# " + self.sess.title, "sudo -i")

    def test_root_button_on_a_program(self):
        from unittest import mock
        s = self.sess
        for command, want in (("nmap -h", "sudo nmap -h"), ("cd '/home/x y' && tar -x", "cd '/home/x y' && sudo tar -x"),
                              ("cd 'it'\"'\"'s' && ./x", "cd 'it'\"'\"'s' && sudo ./x"),
                              ("cd /a && cd b; ./x", "cd /a && cd b; sudo ./x"), ("cdparanoia -B", "sudo cdparanoia -B")):
            with self.subTest(command), mock.patch.object(self.app, "term_new") as new:
                s.command, s.alive = command, True
                self.page._elevate()
                new.assert_called_once_with("# " + s.title, want)
                new.reset_mock()
                s.command = want                     # a second tap: it runs as root already
                self.page._elevate()
                new.assert_not_called()
                s.alive = False                      # ended: start it again
                self.page._elevate()
                new.assert_called_once_with("# " + s.title, want)

    def test_root_mark_not_from_comments(self):
        self.feed("\r\n# ")
        self.assertTrue(self.sess.is_root)
        self.feed("nano")
        self.assertTrue(self.sess.is_root, "while a command is typed")
        self.feed("\r\n$ \x1b[?1049h\x1b[H# ")
        self.assertTrue(self.sess.is_root, "unknown while an editor is open")
        self.feed("\x1b[?1049l")
        self.assertFalse(self.sess.is_root)
        self.feed("\r\n#!/bin/bash")
        self.assertFalse(self.sess.is_root)

    def test_marking_uses_cells_and_goes_when_the_text_changes(self):
        page = self.page
        self.feed("\x1b[2J\x1b[H✅ token: abc\r\n┌──(root㉿kali)-[~]")
        page._start_mark((0, 11))
        self.assertEqual(page._sel, ((0, 10), (0, 12)))
        page._sel = ((0, 3), (0, 12))
        page._copy_mark()
        self.assertEqual(self.root.clipboard_get(), "token: abc")
        page._selecting = False
        page._sel = ((1, 10), (1, 13))
        page._copy_mark()
        self.assertEqual(self.root.clipboard_get(), "kali")
        page._sel = ((0, 3), (0, 12))
        page._show_mark()
        self.feed("\r\nmore")
        self.assertIsNotNone(page._sel, "output elsewhere")
        self.feed("\x1b[H\x1b[2Kother")
        self.assertIsNone(page._sel)

    def test_marking_stays_on_its_text_while_a_program_prints(self):
        page = self.page
        self.feed("".join(f"line {i}\r\n" for i in range(60)))
        page._start_mark((3, 6))
        page._selecting = False
        want = "".join(page._drawn(3)[5:7])
        self.feed("".join(f"more {i}\r\n" for i in range(5)))
        self.assertIsNotNone(page._sel)
        page._copy_mark()
        self.assertEqual(self.root.clipboard_get(), want)
        self.assertEqual(self.sess.screen.back, 0, "live again")

    def test_typing_ends_the_marking(self):
        page = self.page
        self.feed("".join(f"line {i}\r\n" for i in range(60)))
        page._start_mark((3, 6))
        page._selecting = False
        self.key("Return", "\r")
        self.feed("password: \r\n" * 3 + "$ ")
        self.assertEqual((page._sel, self.sess.screen.back), (None, 0), "the answer is in view")
        page._start_mark((3, 6))
        self.assertTrue(self.sess.screen.held, "the next marking pins the view again")

    def test_a_wrapped_line_is_copied_as_one(self):
        page, cols = self.page, self.sess.screen.columns
        url = "https://" + "a b" * cols
        self.feed("\x1b[2J\x1b[H" + url[:cols + 9] + "\r\n" + "=" * cols + "\r\nend")
        page._sel = ((0, 0), (3, 2))
        page._copy_mark()
        want = url[:cols + 9].rstrip() + "\n" + "=" * cols + "\nend"
        self.assertEqual(self.root.clipboard_get(), want)
        page._copy()
        self.assertEqual(self.root.clipboard_get(), want)

    def test_an_error_while_drawing_does_not_stop_the_terminal(self):
        from unittest import mock
        with mock.patch.object(self.page, "_draw", side_effect=ValueError("odd")):
            self.sess.dirty = True
            self.pump(0.2)
        self.assertIn("odd", str(self.errors.pop(0)))
        self.errors.clear()
        self.sess.dirty = True
        self.pump(0.3)
        self.assertFalse(self.sess.dirty, "drawn again")

    def test_all_saved_commands_can_be_reached(self):
        from unittest import mock
        with mock.patch.object(self.app, "sheet") as sheet:
            for count, pages in ((8, 1), (9, 2), (20, 3)):
                snips = [f"cmd {i}" for i in range(count)]
                self.app.s.set("snippets", snips)
                for show in (self.page._snippets, self.page._remove_snippet):
                    seen = []
                    show()
                    for i in range(pages):
                        acts = sheet.call_args[0][2]
                        self.assertLessEqual(len(acts), 10)
                        seen += [a[0] for a in acts if a[0].startswith("cmd")]
                        if pages > 1:
                            next(a for a in acts if a[0] == "More…")[2]()
                    self.assertEqual(seen, snips)
            self.app.s.set("snippets", [])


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

    def test_root_button_clears_a_half_typed_line(self):
        """Ctrl+E, Ctrl+U empty the line in every shell, also with the cursor in the middle."""
        import shutil
        import time
        for shell in ("bash --norc --noprofile -i", "zsh -f -i"):
            if not shutil.which(shell.split()[0]):
                continue
            with self.subTest(shell):
                sess = term.Session("Shell", shell, cols=60, rows=10)
                try:
                    end = time.monotonic() + 5
                    while not sess.bracketed_paste() and time.monotonic() < end:
                        time.sleep(0.05)
                    sess.write(b"echo half typed\x1b[D\x1b[D\x05\x15echo ok-$((40+2))\r")
                    end = time.monotonic() + 5
                    while not any(line.strip() == "ok-42" for line in sess.screen.display):
                        self.assertLess(time.monotonic(), end, sess.screen.display)
                        time.sleep(0.05)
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
                    keys = term.replace_keys(sess.screen, (y, x), (y, x + 12), app_cursor=sess.app_cursor())
                    self.assertIsNotNone(keys)
                    sess.write(keys + term.paste_bytes("new-$((6*7))", True))
                    see("one new-$((6*7)) three")
                    sess.write(b"\r")
                    see("one new-42 three")
                    self.assertIsNone(term.replace_keys(sess.screen, (y, 0), (y, 3)), "the old line is output now")
                finally:
                    sess.close()


@unittest.skipUnless(os.name == "posix" and term.pyte is not None, "needs a pty (Linux)")
class SessionEndTests(unittest.TestCase):
    def wait(self, what, secs=6):
        import time
        end = time.monotonic() + secs
        while not what() and time.monotonic() < end:
            time.sleep(0.05)
        self.assertTrue(what())

    def test_exit_with_a_job_left_in_the_background(self):
        """The job keeps the pty open; the tab stayed 'running' until it ended."""
        ended = []
        s = term.Session("Shell", "(trap '' HUP; exec sleep 20) & echo last words; exit 3", cols=40, rows=5, on_exit=ended.append)
        self.wait(lambda: not s.alive)
        self.assertEqual((s.exit_code, ended), (3, [s]))
        self.assertIn("last words", s.full_text())

    def test_all_output_of_a_quick_program(self):
        s = term.Session("App", "seq 1 1500", cols=40, rows=5)
        self.wait(lambda: not s.alive)
        self.assertEqual(s.exit_code, 0)
        self.assertEqual(s.full_text().split(), [str(i) for i in range(1, 1501)])

    def test_program_that_lets_go_of_the_terminal_runs_on(self):
        s = term.Session("App", "exec sleep 1 <&- >&- 2>&-", cols=40, rows=5)
        self.wait(lambda: not s.alive)
        self.assertEqual(s.exit_code, 0, "not hung up early")

    def test_closing_hangs_up_a_program_we_may_not_signal(self):
        """sudo runs as root: our signals fail, only the closed terminal reaches it."""
        from unittest import mock
        for how in ("close", "kill"):
            with self.subTest(how):
                s = term.Session("App", "exec sleep 30", cols=40, rows=5)
                self.wait(s.at_shell)                              # it has its terminal now
                denied = mock.Mock(side_effect=PermissionError)
                with mock.patch.object(term.os, "kill", denied), mock.patch.object(term.os, "killpg", denied):
                    self.assertIn(getattr(s, how)(), (None, False))
                self.wait(lambda: not s.alive)
                self.assertEqual(s.exit_code, -1)                  # SIGHUP

    def test_closing_while_nothing_reads_the_keys(self):
        s = term.Session("App", "stty raw; exec sleep 30", cols=40, rows=5)
        s.write(b"x" * 300000)
        s.close()
        self.wait(lambda: not s.alive)

    def test_program_gets_the_cursor_position(self):
        s = term.Session("App", "stty raw -echo; printf 'ab\\033[6n'; head -c 6 | od -An -c; stty sane", cols=60, rows=5)
        self.wait(lambda: not s.alive)
        self.assertIn("[ 1 ; 3 R", " ".join(s.full_text().split()))

    def test_at_shell(self):
        s = term.Session("Shell", "bash --norc --noprofile -i", cols=60, rows=5)
        try:
            self.wait(s.bracketed_paste)
            self.assertTrue(s.at_shell())
            s.write(b"sleep 20\r")
            self.wait(lambda: not s.at_shell())
            s.write(b"\x03")
            self.wait(s.at_shell)
        finally:
            s.close()

    def test_editor_gives_the_screen_back(self):
        import shutil
        if not shutil.which("less"):
            self.skipTest("no less")
        s = term.Session("Shell", "bash --norc --noprofile -i", cols=60, rows=8)
        try:
            self.wait(s.bracketed_paste)
            s.write(b"echo keep-$((40+2)); seq 100 | LESS= less\r")
            self.wait(lambda: s.screen.main is not None and s.screen.display[0].strip() == "1")
            s.write(b"q")
            self.wait(lambda: s.screen.main is None and any("keep-42" in line for line in s.screen.display))
        finally:
            s.close()


@unittest.skipUnless(os.name == "posix" and term.pyte is not None, "needs a pty (Linux)")
class HangupTests(unittest.TestCase):
    def test_kill_reaches_what_runs_in_the_background(self):
        import time
        s = term.Session("Shell", "bash -mc 'sleep 987 & sleep 986 & echo up; sleep 985'", cols=40, rows=5)
        try:
            end = time.time() + 8
            while len(jobs := term._session_members(s.pid)) < 2 and time.time() < end:
                time.sleep(0.05)
            self.assertGreaterEqual(len(jobs), 2)       # (bash itself becomes the last one)
        finally:
            self.assertTrue(s.kill())
        end = time.time() + 5
        while term._session_members(s.pid) and time.time() < end:
            time.sleep(0.05)
        self.assertEqual(term._session_members(s.pid), [])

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
