"""Tapdeck's built-in terminal: a pty per session, interpreted by pyte (VT100/xterm emulation,
colours, full-screen apps like htop or nano). Closing a session hangs up its program, like
closing a terminal window. Needs a POSIX system; otherwise Tapdeck falls back
to the desktop's terminal."""
import collections
import copy
import functools
import importlib.util
import itertools
import os
import re
import signal
import sys
import threading
import time
import unicodedata

from .terminal import home_folder

# Always the copy that Tapdeck ships (tapdeck/_vendor): Stream below works with its inner parts, and Kali's
# python3-pyte 0.8.0 lacks one of them (every window title was printed as text after the prompt). A stand-in
# for wcwidth when that is missing, so the terminal works right after an update without apt.
_vendor = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_vendor")
if importlib.util.find_spec("wcwidth") is None:
    sys.path.append(os.path.join(_vendor, "wcwidth_shim"))
sys.path.insert(0, _vendor)
try:
    import pyte
except ImportError:
    pyte = None
finally:
    sys.path.remove(_vendor)
mo = pyte.modes if pyte else None

HISTORY = 2000
ALT_SCREEN = (47, 1047, 1049)       # private modes: full-screen programs (vim, less, htop) switch these on


def available():
    return pyte is not None and os.name == "posix"


@functools.lru_cache(maxsize=4096)
def _width(ch):
    """Cells a character takes (0: joins the one before it, -1: control character)."""
    return pyte.screens.wcwidth(ch)


class Screen(pyte.Screen if pyte else object):
    """pyte's screen plus what real programs need and pyte 0.8 lacks: a scrollback you can look at while
    a program prints, the second screen of full-screen programs, clean wide characters, SU/SD/REP.
    (Not pyte's HistoryScreen: it moves the live lines away to show old ones, so any output has to jump
    back first, and it wraps every single call in Python code, which is slow.)"""
    main = None                                  # the shell's screen, kept while a full-screen program runs
    back = 0                                     # lines scrolled back from the live screen
    held = None                                  # a marking pins the view (see hold_view)
    last = " "                                   # last printed character, for REP

    def __init__(self, cols, rows, history=HISTORY):
        self.history = collections.deque(maxlen=history)     # lines that left at the top, oldest first
        super().__init__(cols, rows)

    # ---------------- what is shown
    def view(self):
        """The lines on the display: the live screen, or older ones while scrolled back."""
        live = [self.buffer[y] for y in range(self.lines)]
        if not self.back:
            return live
        start = len(self.history) - self.back
        return (list(itertools.islice(self.history, start, start + self.lines)) + live)[:self.lines]

    @property
    def display(self):
        # joined cell by cell: the second cell of a wide character is empty (pyte's own version fails when
        # only one half of such a character is left)
        return ["".join(line[x].data for x in range(self.columns)) for line in self.view()]

    def prev_page(self):
        if self.main is None:                    # a full-screen program has no scrollback
            self.back = min(self.back + (self.lines + 1) // 2, len(self.history))
            self.held = self.held and "back"

    def next_page(self):
        self.back = max(0, self.back - (self.lines + 1) // 2)
        self.held = self.held and "back"

    def scroll_lines(self, n):
        """n lines back (below 0: towards the newest). How many it really were"""
        if self.main is not None:
            return 0
        was, self.back = self.back, max(0, min(self.back + n, len(self.history)))
        self.held = self.held and "back"
        return self.back - was

    def hold_view(self, on):
        """Keep showing the same lines while text is marked, even when a program prints more. Afterwards the
        view is live again, unless you had scrolled back."""
        if on:
            self.held = self.held or ("back" if self.back else "live")
        else:
            if self.held == "live":
                self.back = 0
            self.held = None

    # ---------------- the second screen
    def _to_alt(self):
        if self.main is not None:
            return
        self.main = (self.buffer, self.lines, self.columns, self.margins, self.savepoints, copy.copy(self.cursor),
                     self.g0_charset, self.g1_charset, self.charset)
        self.buffer = collections.defaultdict(self.buffer.default_factory)
        self.margins, self.savepoints, self.back = None, [], 0

    def _to_main(self):
        if self.main is None:
            return
        rows, cols, hidden = self.lines, self.columns, self.cursor.hidden
        (self.buffer, self.lines, self.columns, self.margins, self.savepoints, self.cursor,
         self.g0_charset, self.g1_charset, self.charset) = self.main
        self.main = None
        self.cursor.hidden = hidden
        resize_screen(self, rows, cols)          # the size may have changed meanwhile

    def set_mode(self, *modes, **kwargs):
        if kwargs.get("private"):
            # 3, 132 columns: like xterm, not unless asked for (`reset` sends it; it would clear the screen)
            # 5, the whole screen reversed (a visual bell): pyte lost what was reversed before
            modes = [m for m in modes if m not in (3, 5)]
            if any(m in ALT_SCREEN for m in modes):
                self._to_alt()
        super().set_mode(*modes, **kwargs)

    def reset_mode(self, *modes, **kwargs):
        if kwargs.get("private"):
            modes = [m for m in modes if m not in (3, 5)]
            if any(m in ALT_SCREEN for m in modes):
                modes += ALT_SCREEN
                self._to_main()
        super().reset_mode(*modes, **kwargs)

    def reset(self):
        self.main, self.back, self.savepoints = None, 0, []
        self.history.clear()
        super().reset()
        self.g1_charset = self.g0_charset        # both plain, like xterm: a stray SO byte garbles nothing

    def save_cursor(self):
        self.savepoints.clear()                  # one place, like xterm (pyte stacks them)
        super().save_cursor()

    def restore_cursor(self):
        hidden = self.cursor.hidden              # visible or not is a mode, not part of the saved cursor
        saved = self.savepoints[-1] if self.savepoints else None
        if saved:                                # stays saved: status lines restore it again and again
            saved = saved._replace(cursor=copy.copy(saved.cursor))
        super().restore_cursor()
        if saved:
            self.savepoints.append(saved)
            if mo.DECOM not in self.mode:        # (pyte moves it into the scroll region; apt saves it below)
                self.cursor.y = min(saved.cursor.y, self.lines - 1)
        self.cursor.hidden = hidden

    def set_margins(self, top=None, bottom=None):
        if top is None:                          # pyte itself, after a resize
            super().set_margins()
        else:                                    # 0 or left out = the edge of the screen (ESC[;r, ESC[r)
            super().set_margins(top or 1, bottom or self.lines)

    def cursor_up(self, count=None):
        # the region only stops a cursor that is inside it (pyte pulled one from outside into it)
        top, y = self._region()[0], self.cursor.y
        self.cursor.y = max(y - (count or 1), top if y >= top else 0)

    def cursor_down(self, count=None):
        bottom, y = self._region()[1], self.cursor.y
        self.cursor.y = min(y + (count or 1), bottom if y <= bottom else self.lines - 1)

    # ---------------- moving lines
    def _region(self):
        return self.margins or (0, self.lines - 1)

    def _shift(self, top, bottom, n):
        """Lines top..bottom move up by n (down when negative); empty ones come in."""
        rows = [self.buffer.pop(y, None) for y in range(top, bottom + 1)]
        n = max(-len(rows), min(len(rows), n))
        rows = rows[n:] + [None] * n if n >= 0 else [None] * -n + rows[:n]
        for y, line in enumerate(rows, top):
            if line is not None:
                self.buffer[y] = line
        bg = self.cursor.attrs.bg
        if bg != "default":                      # new lines get the background colour (vim relies on it)
            blank = self.default_char._replace(bg=bg)
            for y in range(bottom + 1 - n, bottom + 1) if n > 0 else range(top, top - n):
                self.buffer[y].update(dict.fromkeys(range(self.columns), blank))

    def scroll_up(self, count=1):
        top, bottom = self._region()
        n = min(count or 1, bottom - top + 1)
        if top == 0 and self.main is None:
            self.history.extend(self.buffer[y] for y in range(n))
            if self.back or self.held:           # you are reading: the same lines stay in view
                self.back = min(self.back + n, len(self.history))
        self._shift(top, bottom, n)

    def scroll_down(self, count=1, *mouse):
        if not mouse:                            # (with more numbers it is an old mouse command)
            self._shift(*self._region(), -(count or 1))

    def index(self):
        if self.cursor.y == self._region()[1]:
            self.scroll_up()
        else:
            self.cursor.y = min(self.cursor.y + 1, self.lines - 1)

    def next_line(self):
        self.linefeed()
        self.carriage_return()

    def reverse_index(self):
        if self.cursor.y == self._region()[0]:
            self.scroll_down()
        else:
            self.cursor.y = max(self.cursor.y - 1, 0)

    def insert_lines(self, count=None):
        top, bottom = self._region()
        if top <= self.cursor.y <= bottom:
            self._shift(self.cursor.y, bottom, -(count or 1))
            self.carriage_return()

    def delete_lines(self, count=None):
        top, bottom = self._region()
        if top <= self.cursor.y <= bottom:
            self._shift(self.cursor.y, bottom, count or 1)
            self.carriage_return()

    def back_tab(self, count=1):
        stops = [0] * (count or 1) + sorted(x for x in self.tabstops if x < self.cursor.x)
        self.cursor.x = stops[-(count or 1)]

    # ---------------- text
    def draw(self, data):
        data = data.translate(self.g1_charset if self.charset else self.g0_charset)
        cur, cols, wrap, insert = self.cursor, self.columns, mo.DECAWM in self.mode, mo.IRM in self.mode
        line, x, cells = self.buffer[cur.y], cur.x, {}
        for ch in data:
            w = _width(ch)
            if w <= 0:
                # joins the character before it, or is invisible; never a reason to drop what follows
                if w == 0 and x:
                    self._join(line, x - 1, ch)
                continue
            if x + w > cols:
                if wrap:
                    if x < cols:                 # one cell left, too small for a wide character: stays empty
                        line[x] = cur.attrs._replace(data="")
                    line.wrapped = cols          # goes on in the next row: copied as one line
                    self.carriage_return()
                    self.linefeed()
                    line, x = self.buffer[cur.y], 0
                else:
                    x = cols - w
            if insert:
                cur.x = x
                self.insert_characters(w)
            # writing over one half of a wide character: the other half becomes a space
            old = line.get(x)
            if old is not None and old.data == "" and x and _wide(line[x - 1].data):
                line[x - 1] = line[x - 1]._replace(data=" ")
            old = line.get(x + w)
            if old is not None and old.data == "":
                line[x + w] = old._replace(data=" ")
            cell = cells.get(ch)
            if cell is None:
                cell = cells[ch] = cur.attrs._replace(data=ch)
            line[x] = cell
            if w == 2:
                line[x + 1] = cur.attrs._replace(data="")
            x += w
            self.last = ch
        cur.x = x

    @staticmethod
    def _join(line, x, ch):
        """Accents and vowel signs belong to the character before them. Joiners and emoji selectors are
        left out: the font shows the plain character."""
        if unicodedata.category(ch) == "Cf" or "\ufe00" <= ch <= "\ufe0f" or ch >= "\U000e0000":
            return
        if line[x].data == "" and x:
            x -= 1
        if len(line[x].data) < 8:
            line[x] = line[x]._replace(data=unicodedata.normalize("NFC", line[x].data + ch))

    def repeat(self, count=1):
        self.draw(self.last * min(count or 1, self.columns * self.lines))

    def _mend(self):
        """After cells were erased or moved: halves of wide characters become spaces."""
        line = self.buffer[self.cursor.y]
        line.pop(self.columns, None)             # (pyte moves one cell too many to the right)
        text = "".join([c.data for c in line.values()])
        if len(text) == len(line) and text.isascii():
            return
        for x in range(self.columns):
            data = line[x].data
            if data == "":
                broken = x < self.columns - 1 and not (x and _wide(line[x - 1].data))
            else:
                broken = _wide(data) and (x + 1 >= self.columns or line[x + 1].data != "")
            if broken:
                line[x] = line[x]._replace(data=" ")

    def insert_characters(self, count=None):
        super().insert_characters(count)
        self._mend()

    def delete_characters(self, count=None):
        super().delete_characters(count)
        self._mend()

    def erase_characters(self, count=None):
        super().erase_characters(count)
        self._mend()

    def erase_in_line(self, how=0, *args, **kwargs):
        super().erase_in_line(how)
        line = self.buffer[self.cursor.y]
        if how != 1 and getattr(line, "wrapped", 0):
            line.wrapped = 0                     # its end is gone
        self._mend()

    def erase_in_display(self, how=0, *args, **kwargs):
        if how == 3:                             # only the scrollback, like xterm
            self.history.clear()
            self.back = 0
            return
        y = self.cursor.y
        if how == 2 or how == 0 and self.cursor.x == 0:          # the line above does not go on here any more (zsh does this before each prompt)
            top = 0 if how == 2 else y
            above = self.buffer[top - 1] if top else self.history[-1] if self.history and self.main is None else None
            if above is not None and getattr(above, "wrapped", 0):
                above.wrapped = 0
        # whole new lines in the background colour (pyte colours only cells that were used before, which
        # leaves holes in the coloured background of a program that starts on an empty screen)
        blank = self.default_char._replace(bg=self.cursor.attrs.bg)
        for row in {0: range(y + 1, self.lines), 1: range(y), 2: range(self.lines)}.get(how, ()):
            self.buffer.pop(row, None)
            if blank.bg != "default":
                self.buffer[row].update(dict.fromkeys(range(self.columns), blank))
        if how in (0, 1):
            self.erase_in_line(how)

    # ---------------- answers to the program (Session connects write_process_input to the pty)
    def report_device_status(self, mode=0):
        if mode == 6:
            top = self._region()[0] if mo.DECOM in self.mode else 0
            self.write_process_input(f"\x1b[{self.cursor.y - top + 1};{min(self.cursor.x + 1, self.columns)}R")
        else:
            super().report_device_status(mode)


def _wide(data):
    return data != "" and _width(data[0]) == 2


# one whole control sequence (private mark, numbers, intermediate, command), or a device string to skip
_SEQ = re.compile(r"\x1b(?:\[([<=>?]?)([0-9;:]*)([ -/]*)([@-~])|[PX^_][^\x00-\x1f]*(?:\x1b\\|\x07)|[=>])")       # ESC= and ESC>: the number keys. Some pyte draws the "="
# the beginning of one, cut off at the end of a chunk
_CUT = re.compile(r"\x1b(?:\[[<=>?]?[0-9;:]*[ -/]*|[PX^_][^\x00-\x1f]{0,4096}\x1b?)?\Z")


class Stream(pyte.ByteStream if pyte else object):
    """pyte's parser, with whole control sequences taken in one step. pyte goes letter by letter, and it
    calls the normal command for private ones (ESC[>4;2m = "underline") or stops with an error.
    An error in one sequence never loses the text after it: it is kept in `failed`."""
    failed = None
    if pyte:
        escape = dict(pyte.ByteStream.escape, E="next_line")
        events = pyte.ByteStream.events | {"next_line"}

    def __init__(self, screen):
        super().__init__(screen)
        self.use_utf8 = False                    # only so that pyte honours ESC(0, the line drawing letters
        self._rest = ""
        self._basic = {ch: getattr(screen, name) for ch, name in self.basic.items()}
        self._commands = {ch: getattr(screen, name) for ch, name in dict(
            self.csi, S="scroll_up", T="scroll_down", b="repeat", Z="back_tab").items()}
        self._commands["s"] = lambda *numbers: screen.save_cursor()            # the other way to write ESC 7
        self._commands["u"] = lambda *numbers: screen.restore_cursor()         # and ESC 8

    def select_other_charset(self, code):
        pass                                     # always UTF-8

    def feed(self, data):
        text = self._rest + self.utf8_decoder.decode(data)
        self._rest, self.failed = "", None
        draw, plain, basic = self.listener.draw, self._text_pattern.match, self._basic
        pos, end = 0, len(text)
        while pos < end:
            try:
                if self._taking_plain_text:      # not inside a sequence that pyte's own parser reads
                    m = plain(text, pos)
                    if m:
                        pos = m.end()
                        draw(m.group())
                        continue
                    char = text[pos]
                    if char in basic:
                        pos += 1
                        basic[char]()
                        continue
                    m = _SEQ.match(text, pos)
                    if m:
                        pos = m.end()
                        self._command(*m.groups())
                        continue
                    if _CUT.match(text, pos):
                        self._rest = text[pos:]
                        return
                pos += 1
                self._taking_plain_text = self._send_to_parser(text[pos - 1])
            except Exception:
                import traceback
                self.failed = self.failed or traceback.format_exc()

    def _command(self, private, numbers, extra, final):
        if final is None or extra:
            return                               # a device string, or something like the cursor's shape
        if private:
            if private == "?" and final in "hlJK":
                numbers = [min(int(n or 0), 9999) for n in numbers.split(";")]
                kind = {"private": True} if final in "hl" else {}
                self._commands[final](*numbers, **kind)
            return
        fn = self._commands.get(final)
        if fn and (final == "m" or ":" not in numbers):
            fn(*(_style(numbers) if final == "m" and (":" in numbers or "8;" in numbers) else [min(int(n or 0), 9999) for n in numbers.split(";")]))


def _style(numbers):
    """Colours in the plain form pyte knows: also those written with colons (38:2::255:0:0, 4:3 = wavy
    underline). 38;5;0 to 15 are the normal colours, in our own shades. 58 (colour of the underline) is left out."""
    out, parts, i = [], [[int(n or 0) for n in part.split(":")] for part in numbers.split(";")], 0
    while i < len(parts):
        sub, i = parts[i], i + 1
        if sub in ([38], [48], [58]) and i < len(parts) and parts[i] in ([2], [5]):
            n = 4 if parts[i] == [2] else 2
            sub, i = sub + [x[0] for x in parts[i:i + n]], i + n
        if len(sub) == 1:
            out.append(min(sub[0], 9999))
        elif sub[0] in (38, 48) and len(sub) > 2:
            if sub[1] == 5 and sub[2] < 16:
                out.append(sub[0] - 8 + sub[2] + (52 if sub[2] > 7 else 0))
            else:
                out += sub[:2] + (sub[-3:] if sub[1] == 2 else sub[2:3])
        elif sub[0] == 4:
            out.append(4 if sub[1] else 24)
    return out or [10]                           # nothing known in it: a number pyte ignores (none = reset all)


def _screen(cols, rows):
    # no LNM: like xterm, a bare LF keeps the column. The pty's ONLCR already turns program
    # output into CR+LF; vim/nano switch ONLCR off and rely on LF moving straight down.
    return Screen(cols, rows)


def _stream(screen):
    return Stream(screen)


def _reflow(screen, cols):
    """Another width: long lines go on in the next row instead of being cut, and come together again when there is room.
    Only what stands above the line with the cursor: that one belongs to the shell, which draws it anew itself."""
    old, y0 = [*screen.history, *(screen.buffer[y] for y in range(screen.lines))], len(screen.history)
    at = first = y0 + screen.cursor.y
    while first and getattr(old[first - 1], "wrapped", 0):
        first -= 1
    if not any(getattr(row, "wrapped", 0) or max(row, default=-1) >= cols for row in old[:first]):       # (a tab leaves its cells out: len says little)
        return                                   # (the usual case: nothing to do)
    full = at == len(old) - 1                    # the page is filled down to its last row
    new, top, i = [], None, 0
    while i < first:
        start, cells = i, []
        while True:                              # one line, as the program wrote it
            row, wide = old[i], getattr(old[i], "wrapped", 0)
            i += 1
            if not wide:
                wide = max((x for x, c in row.items() if c.data != " "), default=-1) + 1
            elif row[wide - 1].data == "" and not (wide > 1 and _wide(row[wide - 2].data)):
                wide -= 1                        # (left empty because a wide character did not fit)
            cells += [row[x] for x in range(wide)]
            if i >= first or not getattr(row, "wrapped", 0):
                break
        if start <= y0 < i:
            top = len(new)
        if i == start + 1 and len(cells) <= cols:
            new.append(old[start])               # (as it is, with its background)
            continue
        pos = 0
        while pos < len(cells):
            n = min(cols, len(cells) - pos)
            if pos + n < len(cells) and cells[pos + n].data == "" and _wide(cells[pos + n - 1].data):
                n -= 1                           # a wide character stays in one piece
            row = screen.buffer.default_factory()
            row.update(enumerate(cells[pos:pos + n]))
            pos += n
            if pos < len(cells):
                if n < cols:
                    row[n] = row[n - 1]._replace(data="")
                row.wrapped = cols
            new.append(row)
    cursor = len(new) + at - first
    top = cursor - screen.cursor.y if top is None else top
    if full or cursor - top >= screen.lines:
        top = max(0, cursor - screen.lines + 1)
    new += old[first:]
    screen.history.clear()
    screen.history.extend(new[:top])
    screen.buffer.clear()
    screen.buffer.update(enumerate(new[top:top + screen.lines]))
    screen.cursor.y = cursor - top


def resize_screen(screen, rows, cols):
    """Resize like a real terminal: when it gets shorter, keep the top and drop empty lines at the
    bottom; only if the cursor would fall off, scroll that many lines into the history.
    (pyte's own resize always deletes from the top and leaves the cursor misplaced.)"""
    if (rows, cols) == (screen.lines, screen.columns):
        return
    if cols != screen.columns and screen.main is None and screen.margins is None:
        _reflow(screen, cols)
    screen.back, screen.margins = 0, None
    if rows < screen.lines:
        extra = max(0, screen.cursor.y - (rows - 1))
        if extra:
            screen.scroll_up(extra)
            screen.cursor.y -= extra
        for yy in range(rows, screen.lines):
            screen.buffer.pop(yy, None)
        screen.lines = rows
    # pyte sets tab stops only for the first width
    screen.tabstops = {x for x in screen.tabstops if x < cols} | set(range((screen.columns + 7) // 8 * 8, cols, 8))
    screen.resize(rows, cols)
    screen.cursor.x = min(screen.cursor.x, cols)


_LOG_MAX = 1024 * 1024


def screen_text(screen, lock=None):
    """Plain text of a screen: the scrollback above it, then the screen, trailing blanks cut. While a
    full-screen program runs also the shell's screen behind it."""
    import contextlib

    def row(line):
        # old lines keep their width when the terminal got narrower: use all their cells
        width = max(screen.columns, max(line, default=-1) + 1)
        return "".join(line[x].data for x in range(width)).rstrip()

    def text(lines):
        lines = [row(line) for line in lines]
        while lines and not lines[-1]:
            lines.pop()
        return lines
    with (lock or contextlib.nullcontext()):
        shown = [screen.buffer[y] for y in range(screen.lines)]
        if screen.main is None:
            lines = text([*screen.history, *shown])
        else:
            buffer, rows = screen.main[:2]
            lines = text([*screen.history, *(buffer[y] for y in range(rows))]) + text(shown)
    return "\n".join(lines) + "\n"


def find_text(screen, text, lock=None):
    """Where a text stands, old lines included: [((row, column), (row, column))], both ends included, rows counted from the oldest line.
    Capitals make no difference, and a line that goes on in the next row is one line."""
    import contextlib
    want, out = text.lower(), []
    if not want:
        return out
    with (lock or contextlib.nullcontext()):
        rows = [*screen.history, *(screen.buffer[y] for y in range(screen.lines))]
        line, at = [], []                        # its letters, and the cell of each
        for r, row in enumerate(rows):
            goes_on = getattr(row, "wrapped", 0)
            for x in range(goes_on or max(row, default=-1) + 1):
                for ch in row[x].data.lower():
                    line.append(ch)
                    at.append((r, x))
            if goes_on and r + 1 < len(rows):
                continue
            whole, i = "".join(line), 0
            while (i := whole.find(want, i)) >= 0:
                end = at[i + len(want) - 1]
                if _wide(rows[end[0]][end[1]].data):
                    end = end[0], end[1] + 1
                out.append((at[i], end))
                i += len(want)
            line, at = [], []
    return out


def _which(name):
    import shutil
    return shutil.which(name)


def _log_error(what, data=b"", tb=""):
    """Terminal problems go to ~/.cache/tapdeck/terminal.log (with the bytes that caused them).
    Kept under 1 MB: an endless stream of odd output must not fill the SD card."""
    try:
        path = os.path.join(os.path.expanduser("~"), ".cache", "tapdeck", "terminal.log")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > _LOG_MAX:
            os.replace(path, path + ".old")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("\n=== %Y-%m-%d %H:%M:%S ") + what + "\n" + tb + "bytes: " + repr(data[:400]) + "\n")
    except OSError:
        pass


class _View:
    """What the terminal page does with a tab's screen, the same for a real and a preview session."""

    def full_text(self):
        """Everything still in this terminal: the scrollback history and the screen, as plain text."""
        return screen_text(self.screen, self.lock)

    def scroll(self, lines):
        with self.lock:
            if lines < 0:
                self.screen.prev_page()
            else:
                self.screen.next_page()
            self.dirty = True

    def scroll_lines(self, n):
        with self.lock:
            moved = self.screen.scroll_lines(n)
            self.dirty = self.dirty or bool(moved)
        return moved

    def hold_view(self, on):
        with self.lock:
            self.screen.hold_view(on)
            self.dirty = True

    def to_live(self):
        """You typed: show the place where it appears, and what comes next (a marking pins the view)."""
        if self.screen.back or self.screen.held:
            with self.lock:
                self.screen.back, self.screen.held = 0, None
                self.dirty = True


class Session(_View):
    """One running program in a pty. `dirty` is set whenever the screen changed."""

    def __init__(self, title, command=None, cols=80, rows=24, cwd=None, on_exit=None, on_output=None, env=None):
        import fcntl
        import pty
        import socket
        import struct
        import termios
        self.title, self.command = title, command
        self.cols, self.rows = cols, rows
        self.on_exit = on_exit
        self.on_output = on_output               # gets the raw bytes, in the reader thread (missing.py)
        cwd = cwd or home_folder()
        self.lock = threading.Lock()
        self.screen = _screen(cols, rows)
        self.stream = _stream(self.screen)
        self.dirty, self.alive, self.exit_code = True, True, None
        self.started = time.time()
        env = {**os.environ, **(env or {}), "TERM": "xterm-256color", "COLORTERM": "truecolor", "TAPDECK_TERMINAL": "1"}
        shell = env.get("SHELL") or "/bin/bash"
        argv = [shell, "-l"] if command is None else ["/bin/bash", "-c", command]
        self._proc = None
        setsid = _which("setsid")
        if setsid:
            # Spawn from C (subprocess), not with pty.fork(): Tapdeck runs several threads, and a fork
            # that runs Python code in the child can deadlock there (the shell then never starts).
            # `setsid -c` gives the shell its own session with this pty as controlling terminal.
            import subprocess
            master, slave = os.openpty()
            try:
                self._proc = subprocess.Popen([setsid, "-c"] + argv, stdin=slave, stdout=slave, stderr=slave,
                                              env=env, cwd=cwd, close_fds=True)
            except BaseException:
                os.close(master)                  # e.g. the folder is gone (USB stick unplugged)
                raise
            finally:
                os.close(slave)
            pid, fd = self._proc.pid, master
        else:
            pid, fd = pty.fork()
            if pid == 0:                        # child: becomes the program
                try:
                    if cwd:
                        os.chdir(cwd)
                    os.execvpe(argv[0], argv, env)
                finally:
                    os._exit(127)
        self.pid, self.fd = pid, fd
        self._winsize = lambda c, r: fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", r, c, 0, 0))
        self._winsize(cols, rows)
        import queue
        self._out = queue.Queue()
        # answers to questions like "where is the cursor?" (ESC[6n) go to the program like keys
        self.screen.write_process_input = lambda text: self._out.put(text.encode("utf-8"))
        os.set_blocking(fd, False)               # a program that reads nothing must not hold up the writer
        self._poke, self._poked = socket.socketpair()        # wakes the reader when the tab is closed
        self._over = False                       # the pty is being closed: its fd must not be used any more
        self.errors = 0
        threading.Thread(target=self._reader, daemon=True).start()
        threading.Thread(target=self._writer, daemon=True).start()

    def _reader(self):
        """Shows the output until the program ends or the tab is closed. The end is seen on the process
        itself: a program left in the background can keep the pty open long after the shell is gone."""
        import select
        watch = select.poll()
        watch.register(self.fd, select.POLLIN)
        watch.register(self._poked, select.POLLIN)
        try:
            pidfd = os.pidfd_open(self.pid)
            watch.register(pidfd, select.POLLIN)
        except (AttributeError, OSError):
            pidfd = None                         # old kernel: look twice a second instead
        reading, until, hung_up = True, None, False          # until: the program has ended, read on till then
        while True:
            ready = [fd for fd, _ in watch.poll(100 if until else 500 if pidfd is None else None)]
            if self._poked.fileno() in ready:
                hung_up = True
                break
            if until is None and (pidfd is None or pidfd in ready) and self._ended():
                until = time.monotonic() + 0.5   # its last output may still be on the way
                if pidfd is not None:
                    watch.unregister(pidfd)
                if reading:
                    continue
            if reading and self.fd in ready:
                try:
                    data = os.read(self.fd, 65536)
                except BlockingIOError:
                    continue
                except OSError:
                    data = b""
                if data:
                    self._show(data)
                else:                            # nobody has the pty open any more
                    reading = False
                    watch.unregister(self.fd)
            elif until:
                break
            if until and (not reading or time.monotonic() > until):
                break
        self._over = True
        self._out.put(None)                      # the writer closes the pty when it stops
        ended = until is not None
        if hung_up and not ended:
            # closing the pty makes the kernel hang up what still runs on it, root programs too
            for _ in range(30):
                ended = self._ended()
                if ended:
                    break
                time.sleep(0.1)
        if pidfd is not None:
            os.close(pidfd)
        self._poke.close()
        self._poked.close()
        if self._proc is not None and ended:
            self._proc.returncode = self.exit_code if self.exit_code is not None else -1   # reaped above
        self.alive = False
        self.dirty = True
        if self.on_exit:
            self.on_exit(self)

    def _ended(self):
        """True once the program itself has ended (its exit code is then known)."""
        try:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            return True
        if pid:
            self.exit_code = os.waitstatus_to_exitcode(status) if hasattr(os, "waitstatus_to_exitcode") \
                else (status >> 8)
        return bool(pid)

    def _show(self, data):
        with self.lock:
            try:
                self.stream.feed(data)
                failed = self.stream.failed
            except Exception:
                # never let odd output kill the reader: the shell would block on its output, and then
                # on our keys (the terminal looked dead / Tapdeck hung)
                import traceback
                failed = traceback.format_exc()
                self.stream = _stream(self.screen)                 # fresh parser state
            self.dirty = True
        if failed:
            self.errors += 1
            _log_error("pyte could not show some output", data, failed)     # disk I/O outside the lock
        if self.on_output:
            self.on_output(data)

    def write(self, data):
        """Queue keys for the shell. Never blocks the UI: a separate thread does the writing."""
        if self.alive:
            self.to_live()
            self._out.put(data if isinstance(data, bytes) else data.encode("utf-8"))

    def _writer(self):
        """The only place that writes to (and finally closes) the pty: the fd number can't be reused
        by another file while keys are still queued for it."""
        try:
            while True:
                data = self._out.get()
                if data is None:
                    return
                view = memoryview(data)
                while view and not self._over:
                    try:
                        n = os.write(self.fd, view)
                        view = view[n:]
                    except BlockingIOError:
                        time.sleep(0.05)         # the program is not reading: try again
                    except OSError:
                        break
        finally:
            try:
                os.close(self.fd)
            except OSError:
                pass

    def resize(self, cols, rows):
        if (cols, rows) == (self.cols, self.rows) or cols < 10 or rows < 2:
            return
        self.cols, self.rows = cols, rows
        with self.lock:
            resize_screen(self.screen, rows, cols)
            self.dirty = True
        if self.alive and not self._over:
            try:
                self._winsize(cols, rows)
                os.kill(self.pid, signal.SIGWINCH)
            except OSError:
                pass

    def bracketed_paste(self):
        """True when the program turned on bracketed paste (mode 2004)."""
        return (2004 << 5) in self.screen.mode

    def app_cursor(self):
        """True when the app asked for 'application cursor keys' (DECCKM), e.g. vim, less."""
        # private mode 1 (DECCKM); pyte stores private modes shifted left by 5 and has no constant for it
        return (1 << 5) in self.screen.mode

    def at_shell(self):
        """True when the shell itself is in front, not a program started from it."""
        try:
            return self._over or os.tcgetpgrp(self.fd) == self.pid
        except OSError:
            return True

    def in_front(self):
        """The name of the program in front (the shell itself, or what was started from it), "" when it is not known"""
        try:
            with open(f"/proc/{os.tcgetpgrp(self.fd)}/comm", encoding="utf-8", errors="replace") as fh:
                return "" if self._over else fh.read().strip()
        except OSError:
            return ""

    def root_in_front(self):
        """Does the program in front run as root (sudo, a root shell)?"""
        if self._over:
            return False
        try:
            with open(f"/proc/{os.tcgetpgrp(self.fd)}/status", encoding="ascii", errors="replace") as fh:
                return re.search(r"^Uid:\s+\d+\s+0\s", fh.read(), re.M) is not None
        except OSError:
            return False

    def _hang_up(self):
        """Close the pty (the reader and writer do it), like a terminal window that goes away."""
        try:
            self._poke.send(b"x")
        except OSError:
            pass                                 # already over

    def kill(self):
        """Force-stop everything in this session (SIGKILL to its process group). False when that is not
        allowed (a program running as root): then its terminal is closed, which stops most programs."""
        if self.alive and not self._over:
            self.killed = True
            # the job in front (a program started from the shell has its own process group) ...
            try:
                fg = os.tcgetpgrp(self.fd)
                if fg > 0 and fg != self.pid:
                    os.killpg(fg, signal.SIGKILL)
            except OSError:
                pass
            # ... what runs behind it (started with &) ...
            for pid in _session_members(self.pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            # ... then the shell / program itself
            for target in (lambda: os.killpg(self.pid, signal.SIGKILL), lambda: os.kill(self.pid, signal.SIGKILL)):
                try:
                    target()
                    break
                except OSError:
                    continue
            else:
                self._hang_up()
                return False
        return True

    def close(self):
        """Hang up the program (like closing a terminal window)."""
        if self.alive and not self._over:
            self.closed = True                   # whatever it exits with now: it was closed
            try:
                os.killpg(self.pid, signal.SIGHUP)
            except OSError:
                try:
                    os.kill(self.pid, signal.SIGHUP)
                except OSError:
                    pass
            self._hang_up()                      # reaches also programs we may not signal (sudo)


def _session_members(leader):
    """Every process of the session that `leader` started, without itself."""
    out = []
    for name in os.listdir("/proc") if os.path.isdir("/proc") else ():
        if name.isdigit() and int(name) != leader:
            try:
                with open(f"/proc/{name}/stat", "rb") as fh:
                    stat = fh.read().rsplit(b")", 1)[1].split()
                if int(stat[3]) == leader and stat[0] != b"Z":      # (Z: ended already, nobody has asked for its result)
                    out.append(int(name))
            except (OSError, ValueError, IndexError):
                pass                             # just ended
    return out


class DemoSession(_View):
    """Preview mode (and tests): a fake shell that echoes input, so the terminal UI can be tried
    on any PC. Nothing is executed."""

    def __init__(self, title, command=None, cols=80, rows=24, cwd=None, on_exit=None, on_output=None, env=None):
        self.title, self.command, self.cols, self.rows = title, command, cols, rows
        self.lock = threading.Lock()
        self.screen = _screen(cols, rows)
        self.stream = _stream(self.screen)
        self.dirty, self.alive, self.exit_code, self.on_exit = True, True, None, on_exit
        self.line, self.on_output = "", on_output
        self.started = time.time()
        intro = (b"\x1b[1;32mkali@pocketterm\x1b[0m:\x1b[1;34m~\x1b[0m$ " + (command or "").encode() + b"\r\n"
                 if command else b"")
        if command and "install.sh" in command:
            intro += (b"\x1b[97mTapdeck install\x1b[0m\r\n"
                      b"\x1b[97m[\x1b[92m  OK  \x1b[97m]\x1b[0m python3 3.13.7\r\n"
                      b"\x1b[97m[\x1b[92m  OK  \x1b[97m]\x1b[0m all system packages already installed\r\n"
                      b"\x1b[97m[\x1b[92m  OK  \x1b[97m]\x1b[0m terminal emulator (python3-pyte)\r\n"
                      b"\x1b[97m[\x1b[91m FAIL \x1b[97m]\x1b[0m example of a failed check (preview)\r\n"
                      b"\x1b[97m[\x1b[92m SUCCESS \x1b[97m]\x1b[0m Tapdeck is installed.\r\n")
        else:
            P = b"\x1b[1;33mkali@pocketterm\x1b[0m:\x1b[34m~\x1b[0m$ "
            intro += (b"Preview terminal: typing works, commands are not run.\r\n"
                      + P + b"\x1b[32mls\x1b[0m -la Downloads\r\n"
                      b"\x1b[34mdrwxr-xr-x\x1b[0m  kali  4096  \x1b[34mcaptures/\x1b[0m\r\n"
                      b"-rw-r--r--  kali   420  notes.txt\r\n"
                      + P + b"\x1b[4;31mlss\x1b[0m\r\nzsh: command not found: lss\r\n"
                      b"\x1b[97m[\x1b[92m  OK  \x1b[97m]\x1b[0m network-manager\r\n"
                      b"\x1b[97m[\x1b[91m FAIL \x1b[97m]\x1b[0m python3-pyte\r\n")
            if command and on_output:
                from .preview import PreviewPackages
                intro += PreviewPackages.printed(command)
        if on_output:
            on_output(intro)
        self.stream.feed(intro + b"\x1b[1;32mkali@pocketterm\x1b[0m:\x1b[1;34m~\x1b[0m$ ")

    def write(self, data):
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.to_live()
        with self.lock:
            for b in data:
                c = bytes([b])
                if c == b"\r":
                    self.stream.feed(b"\r\n(preview) " + self.line.encode() + b"\r\n\x1b[1;32mkali@pocketterm"
                                     b"\x1b[0m:\x1b[1;34m~\x1b[0m$ ")
                    self.line = ""
                elif c == b"\x7f":
                    if self.line:
                        self.line = self.line[:-1]
                        self.stream.feed(b"\b \b")
                elif b >= 32:
                    self.line += c.decode("latin-1")
                    self.stream.feed(c)
            self.dirty = True

    def resize(self, cols, rows):
        if (cols, rows) != (self.cols, self.rows) and cols >= 10 and rows >= 2:
            self.cols, self.rows = cols, rows
            with self.lock:
                resize_screen(self.screen, rows, cols)
                self.dirty = True

    def bracketed_paste(self):
        return False

    def app_cursor(self):
        return False

    def at_shell(self):
        return True

    def root_in_front(self):
        return (self.command or "").startswith("sudo ")

    def kill(self):
        self.killed = True
        self.close()
        return True

    def close(self):
        if not self.alive:
            return
        self.alive = False
        self.exit_code = 0
        self.dirty = True
        if self.on_exit:
            self.on_exit(self)


# ---------------------------------------------------------------- keys -> bytes
SPECIAL = {
    "Return": b"\r", "KP_Enter": b"\r", "BackSpace": b"\x7f", "Tab": b"\t", "Escape": b"\x1b",
    "Delete": b"\x1b[3~", "Insert": b"\x1b[2~", "Prior": b"\x1b[5~", "Next": b"\x1b[6~",
    "ISO_Left_Tab": b"\x1b[Z", "KP_Prior": b"\x1b[5~", "KP_Next": b"\x1b[6~",
    "KP_Delete": b"\x1b[3~", "KP_Insert": b"\x1b[2~",
    "F1": b"\x1bOP", "F2": b"\x1bOQ", "F3": b"\x1bOR", "F4": b"\x1bOS", "F5": b"\x1b[15~", "F6": b"\x1b[17~",
    "F7": b"\x1b[18~", "F8": b"\x1b[19~", "F9": b"\x1b[20~", "F10": b"\x1b[21~", "F11": b"\x1b[23~", "F12": b"\x1b[24~",
}
ARROWS = {"Up": "A", "Down": "B", "Right": "C", "Left": "D", "Home": "H", "End": "F",
          "KP_Up": "A", "KP_Down": "B", "KP_Right": "C", "KP_Left": "D", "KP_Home": "H", "KP_End": "F"}


def on_input_line(screen):
    """A shell (or another line editor) waits for input right now, so arrow keys and backspace edit its
    line. Only line editors ask for bracketed paste while they wait; full-screen programs also switch to
    the alternate screen. Scrolled back, the live line is not what you see."""
    return (2004 << 5) in screen.mode and screen.main is None and not screen.back


def replace_keys(screen, start, end, app_cursor=False):
    """The key presses that delete the marked cells (row, column; both included) from the line being typed
    and leave the cursor there. None when they are not part of that line (program output, for example)."""
    if not on_input_line(screen):
        return None
    cols, cy, cx = screen.columns, screen.cursor.y, min(screen.cursor.x, screen.columns)

    def cell(y, x):
        return screen.buffer[y][x].data

    def filled(y):                                     # the line goes on in the next row
        return cell(y, cols - 1) != " "
    first = last = cy
    while first > 0 and filled(first - 1):
        first -= 1
    while last < screen.lines - 1 and filled(last):
        last += 1
    (r1, c1), (r2, c2) = sorted((start, end))
    if r1 < first or r2 > last:
        return None
    cells = [(y, x) for y in range(first, last + 1) for x in range(cols)]
    a, b, cur = ((y - first) * cols + x for y, x in ((r1, c1), (r2, c2), (cy, cx)))
    # (grey: zsh's suggestion for the rest of the line. It is not typed, and Right would accept all of it)
    typed = max([i for i, (y, x) in enumerate(cells) if cell(y, x) != " " and
                 screen.buffer[y][x].fg not in ("999999", "brightblack")] + [cur - 1]) + 1
    b = min(b + 1, typed)                              # not behind the end of the text
    if b <= a:
        return None
    count = lambda i, j: sum(1 for y, x in cells[i:j] if cell(y, x) != "")  # noqa: E731  (wide letters: 2 cells)
    arrow = key_bytes("Right" if b > cur else "Left", "", app_cursor=app_cursor)
    return arrow * count(min(cur, b), max(cur, b)) + b"\x7f" * count(a, b)


def paste_bytes(text, bracketed):
    """Clipboard text the way a terminal hands it over. In bracketed paste the shell shows it and waits for
    Enter; an end mark hidden in the text must not end that early (the rest would run at once)."""
    text = text.replace("\r\n", "\n")
    if bracketed:
        while "\x1b[201~" in text or "\x1b[200~" in text:
            text = text.replace("\x1b[201~", "").replace("\x1b[200~", "")
        return b"\x1b[200~" + text.encode("utf-8") + b"\x1b[201~"
    return text.replace("\n", "\r").encode("utf-8")


def key_bytes(keysym, char, ctrl=False, alt=False, app_cursor=False, shift=False):
    """Bytes a terminal sends for a key press."""
    mod = 1 + (1 if shift else 0) + (2 if alt else 0) + (4 if ctrl else 0)
    if keysym in ARROWS:
        if mod > 1:                                   # xterm: Ctrl+Left = ESC[1;5D, Alt+Up = ESC[1;3A
            return b"\x1b[1;%d%s" % (mod, ARROWS[keysym].encode())
        return (b"\x1bO" if app_cursor else b"\x1b[") + ARROWS[keysym].encode()
    if keysym in SPECIAL:
        out = SPECIAL[keysym]
        if mod > 1 and out[-1:] == b"~":              # Ctrl+Delete = ESC[3;5~, Shift+F5 = ESC[15;2~
            return out[:-1] + b";%d~" % mod
        if mod > 1 and out[:2] == b"\x1bO":           # Shift+F4 = ESC[1;2S
            return b"\x1b[1;%d" % mod + out[2:]
    elif ctrl and keysym == "space":                  # (X11 sends no character with it)
        out = b"\x00"
    elif ctrl and char and len(char) == 1 and char.isascii() and (char.isalpha() or char in "@[\\]^_ "):
        out = bytes([ord(char.upper()) & 0x1F]) if char != " " else b"\x00"
    elif ctrl and keysym and len(keysym) == 1 and keysym.isascii() and keysym.isalpha():
        out = bytes([ord(keysym.upper()) & 0x1F])
    elif char:
        out = char.encode("utf-8")
    else:
        return b""
    return b"\x1b" + out if alt else out
