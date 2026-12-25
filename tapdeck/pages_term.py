"""Terminal page: renders a term.Session (pyte screen) on a Canvas, with session tabs, a touch
key row (Esc, Tab, Ctrl, Alt, arrows) and the on-screen keyboard. Physical keys go straight in."""
import functools
import re
import sys
import time
import tkinter as tk
import tkinter.font as tkfont

from . import anim, term
from .settings import brightness, contrast, shade, text_on
from .ui import Button

# Concept #1 "Graphite Gold" (picked from concepts/terminal-palettes.html): mid-grey background,
# yellow text. The shell colours a command green while you type once it knows it (zsh syntax
# highlighting) -> shown blue; unknown commands are red. [ OK ] stays green (bright green).
PLAIN = "#2b2d31", "#f2d36b", "#1f2023"
TBG, TFG, CHROME = PLAIN


def dress(p):
    """The terminal's own colours, or those of a launcher theme (its palette)"""
    global TBG, TFG, CHROME
    TBG, TFG, CHROME = (p["bg"], anim.mix(p["fg"], p["acc"], .22), p["bar"]) if p else PLAIN
PALETTE = {
    "black": "#3a3d42", "red": "#ff6b6b", "green": "#4d9bff", "brown": "#f2c200", "yellow": "#f2c200",
    "blue": "#8cc8ff", "magenta": "#ff79c6", "cyan": "#6fe3d6", "white": "#e8e6e1",
    "brightblack": "#80848c", "brightred": "#ff8a8a", "brightgreen": "#5fd38a", "brightbrown": "#ffe07a",
    "brightyellow": "#ffe07a", "brightblue": "#a9d6ff", "brightmagenta": "#ff9ad5", "brightcyan": "#9af0e6",
    "brightwhite": "#ffffff", "bfightmagenta": "#ff9ad5",       # (pyte's own spelling, for the background)
}
KEYROW = [("Esc", "Escape"), ("Tab", "Tab"), ("Ctrl", "ctrl"), ("Alt", "alt"), ("↑", "Up"), ("↓", "Down"),
          ("←", "Left"), ("→", "Right"), ("|", "|"), ("-", "-"), ("/", "/"), ("~", "~")]
ROOT = PALETTE["brightgreen"]                    # the word "root" in a prompt, and the tab it belongs to
# "cd /folder && " in front of a command
CD = re.compile(r"""(?:cd (?:'[^']*'|"[^"]*"|\\.|[^\s'"\\;&|])+ *(?:&&|;) *)*""")


def colour(value, default):
    if value in (None, "default"):
        return default
    if value in PALETTE:
        return PALETTE[value]
    if isinstance(value, str) and len(value) == 6:
        return "#" + value
    return default


class TerminalPage:
    sets_size = True                             # new sessions start at the size of this page (the run page: no)
    _early = False
    _flow = 0                                    # looks in a row that found something new
    _y0, _moved = None, True                     # no finger down yet (it can still rest there from the page before)

    def __init__(self, app):
        self.app = app
        p = app.pal
        self.ctrl = self.alt = False
        self.kb_on = False
        self._armed = time.monotonic() + 0.4     # a tab was closed: the second tap of a double tap is not for this one
        self.token = object()
        app._page_token = self.token
        size = app.s["term_font"]
        self.font = tkfont.Font(family=self._mono(), size=-size)
        self.bold = tkfont.Font(family=self._mono(), size=-size, weight="bold")
        self._measure()
        # top bar: tabs, new, keyboard, more
        self.top = tk.Frame(app.body, bg=CHROME)
        self.top.pack(fill="x")
        # takefocus=0: Tab in a dialog over this page must not lead here (a password would go to the shell)
        self.canvas = tk.Canvas(app.body, bg=TBG, highlightthickness=0, takefocus=0)
        self.bottom = tk.Frame(app.body, bg=CHROME)
        self.bottom.pack(side="bottom", fill="x")
        self.canvas.pack(fill="both", expand=True)
        self._keyrow()
        self.kb = app.keyboard(self.bottom, self._osk, "Enter")
        self.canvas.bind("<Configure>", lambda e: self._fit())
        self.canvas.bind("<Key>", self._key)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self._grab_keys()
        for s in app.sessions:
            s.hold_view(False)                   # a marking ends with the page it was made on
        if self.session() is None:
            app.term_new("Shell", None, show=False)
        self._tabs()
        self._loop()

    @staticmethod
    @functools.lru_cache(maxsize=1)              # (Tk lists every font for this)
    def _mono():
        fams = set(tkfont.families())
        for f in ("DejaVu Sans Mono", "Noto Sans Mono", "Liberation Mono", "Consolas", "Courier New"):
            if f in fams:
                return f
        return "TkFixedFont"

    def session(self):
        a = self.app
        if not a.sessions:
            return None
        a.term_cur = max(0, min(a.term_cur, len(a.sessions) - 1))
        return a.sessions[a.term_cur]

    # ---------------- bars
    def _tabs(self):
        if not self.top.winfo_exists():
            return                               # asked for by _draw just before the page was left
        a, p = self.app, self.app.pal
        if a.recents:
            a.recents.soon()
        for w in self.top.winfo_children():
            w.destroy()
        self._alive, self._as_root = [s.alive for s in a.sessions], self._roots()
        green = dict(p, fg=ROOT, acc=ROOT, acc_dn=shade(ROOT, 0.8), on_acc=text_on(ROOT))
        while contrast(green["fg"], p["tile2"]) < 3.1 and brightness(p["tile2"]) > 0.5:       # (a light theme)
            green["fg"] = shade(green["fg"], 0.94)
        # up to 4 tabs fit: the current one with a neighbour on each side, so every tab can be reached
        first = max(0, min(a.term_cur - 1, len(a.sessions) - 4))
        for i, s in list(enumerate(a.sessions))[first:first + 4]:
            title = (s.title[:12] + "…") if len(s.title) > 13 else s.title
            root = self._as_root[i]
            if not s.alive:
                title += " ✓" if s.exit_code == 0 else " ✗"
            elif root and not title.startswith("# "):
                title = "# " + title
            Button(self.top, green if root else p, title, kind="primary" if i == a.term_cur else "normal", font=a.f_small,
                   height=40, width=92, bg=CHROME, command=lambda i=i: self._switch(i),
                   on_long=lambda s=s: self._tab_menu(s)).pack(side="left", padx=(4, 0), pady=1)
        Button(self.top, p, "+", font=a.f_bold, height=40, width=40, bg=CHROME,
               command=self._new_tab).pack(side="left", padx=4)
        Button(self.top, p, "⋯", font=a.f_bold, height=40, width=44, bg=CHROME, command=self._more).pack(side="right", padx=4)
        Button(self.top, p, "Kill", kind="danger", font=a.f_small, height=40, width=52, bg=CHROME,
               command=self._kill).pack(side="right", padx=(4, 0))
        Button(self.top, p, "Root", font=a.f_small, height=40, width=56, bg=CHROME,
               command=self._elevate).pack(side="right", padx=(4, 0))
        Button(self.top, p, "", icon="kbd", kind="primary" if self.kb_on else "normal", font=a.f_bold, height=40,
               width=50, bg=CHROME, command=self._toggle_kb).pack(side="right", padx=(4, 0))
        for w in self.top.winfo_children():
            w.armed_at = self._armed             # (the row moves on a tap: the second one of a double tap is not meant)

    _look_again, _as_root = 0.0, []

    def _roots(self):
        """For each tab: does something run as root there? (Then it is green.)"""
        self._look_again = time.monotonic() + 0.7
        return [s.alive and (getattr(s, "is_root", False) or s.root_in_front()) for s in self.app.sessions]

    def _new_tab(self):
        a = self.app
        a.term_new("Shell", None, show=False)
        # (with six tabs the oldest finished one was closed, and that built this page anew)
        a.current_page._switch(a.term_cur)

    def _keyrow(self):
        a, p = self.app, self.app.pal
        self.row = tk.Frame(self.bottom, bg=CHROME)
        self.row.pack(fill="x", padx=2, pady=2)
        self.mods = {}
        for label, key in KEYROW:
            b = Button(self.row, p, label, font=a.f_small, height=a.key_h(38), width=min(44, (a.root.winfo_width() or 640) // len(KEYROW) - 5), bg=CHROME,
                       command=lambda k=key: self._softkey(k))
            b.sound = "nav" if key in term.ARROWS else ("key" if len(key) == 1 else "mod")
            b.pack(side="left", expand=True, fill="x", padx=1)
            if key in ("ctrl", "alt"):
                self.mods[key] = b

    def _toggle_kb(self):
        self.kb_on = not self.kb_on
        if self.kb_on:
            self.kb.pack(fill="x")
        else:
            self.kb.pack_forget()
        self._tabs()
        self._grab_keys()

    def _tab_menu(self, sess):
        """Hold a tab: manage it without switching to it."""
        a = self.app
        if sess not in a.sessions:
            return
        acts = [("Rename…", "normal", lambda: a.ask_text(
            "Tab name", "A short name for this tab", initial=sess.title, ok_label="Rename",
            on_submit=lambda t, d: (d.close(), setattr(sess, "title", t.strip()[:24] or sess.title), self._tabs())))]
        if sess.alive:
            acts.append(("Kill (force-stop)", "danger", lambda: a.term_kill(sess)))
        else:
            acts.append(("Restart", "primary", lambda: a.term_restart(sess)))
        acts.append(("Close tab", "normal", lambda: a.term_close(sess)))
        a.sheet(sess.title, "running" if sess.alive else "ended", acts)

    def _switch(self, i):
        self._sel = None                         # a marking belongs to the tab it was made in
        self._find_end()
        self._paste_btn_hide()
        self._show_mark()
        self.app.term_cur = i
        s = self.session()
        if s:
            s.dirty = True
        self._fit()
        self._armed = time.monotonic() + 0.4
        self._tabs()
        self._grab_keys()

    def _act(self, name, *args):
        """For the menu: the page may have been drawn anew while it was open (a tab ended). Then the new one does it"""
        def run():
            page = self if self.canvas.winfo_exists() else self.app.current_page
            if isinstance(page, TerminalPage) and page.canvas.winfo_exists():
                getattr(page, name)(*args)
        return run

    def _more(self):
        a = self.app
        s = self.session()
        acts = []
        if s is not None:
            acts.append(("Open this in the desktop's terminal", "normal", lambda: a.open_external(s.title, s.command)))
        acts += [("Paste", "normal", self._act("_paste")), ("Copy visible text", "normal", self._act("_copy")),
                 ("Save output to a file", "normal", self._act("_save")),
                 ("Find in the output", "normal", self._act("_find")), ("Saved commands", "normal", self._act("_snippets")),
                 ("Bigger text", "normal", self._act("_font", +2)), ("Smaller text", "normal", self._act("_font", -2))]
        req = getattr(s, "missing", None)        # the offer whose banner is gone
        if req and req.items:                    # (what is installed is taken out of them)
            def offer():
                if req.job and req.job.state == "done":
                    req.job = None               # a part of them is there: choose from the rest
                a.go("missing", req=req)
            acts.append(("Install what it misses", "normal", offer))
        if s is not None and a.phone:            # (otherwise only by holding the tab, and nothing says so)
            acts.append(("Rename or restart this tab…", "normal", lambda: self._tab_menu(s)))
        if s is not None:
            acts.append(("Close tab", "danger", lambda: a.term_close(s)))
        a.sheet("Terminal", "Apps from the menu open here. “Open this in the desktop's terminal” opens a normal one.", acts)

    def _elevate(self):
        """Run as root: in a shell, become root right here (sudo -i asks for the password in the
        terminal); for an app, open it again with sudo in a new tab."""
        a, s = self.app, self.session()
        if s is None:
            return
        # sudo goes behind a "cd": that is no program, sudo can't run it
        cmd = "sudo -i" if s.command is None else s.command
        cd = CD.match(cmd).group()
        sudo = cmd.startswith("sudo ", len(cd))
        if s.alive and (getattr(s, "is_root", False) or sudo and s.command):
            a.toast("This session already runs as root")
            return
        if s.command is None and s.alive:
            if not (s.at_shell() or term.on_input_line(s.screen)):       # (the second: a shell in a shell)
                a.toast("A program is running here. Leave it first, or open a new tab.")
                return
            s.write(b"\x05\x15sudo -i\r")       # Ctrl+E, Ctrl+U: a half-typed command goes first
            self._wake()
            self._grab_keys()
            return
        if getattr(s, "as_root", None):          # started from a form: it knows the whole command
            s.as_root()
            return
        if not sudo:
            cmd = cd + "sudo " + cmd[len(cd):]
        a.term_new(s.title if s.title.startswith("# ") else f"# {s.title}", cmd)

    def _kill(self):
        a, s = self.app, self.session()
        if s is None or not s.alive:
            a.toast("Nothing is running in this tab")
            return
        a.confirm(f"Kill {s.title}?", "Stops everything running in this tab right away (unsaved work in it is lost). "
                  "For a gentler stop use Ctrl+C.", "Kill", lambda: a.term_kill(s), danger=True)

    def _clipboard(self, quiet=False):
        try:
            text = self.app.root.clipboard_get()
        except tk.TclError:
            text = ""
        if not text and not quiet:
            self.app.toast("Nothing is copied yet")
        return text

    def _paste(self):
        self._paste_btn_hide()
        text = self._clipboard()
        if not text:
            return
        s = self.session()
        if s is not None and s.alive:
            # (bracketed only when the program asked for it: a password prompt would get the marks as text)
            s.write(term.paste_bytes(text, s.bracketed_paste()))
            self._wake()
        self._grab_keys()

    @staticmethod
    def _snippet_page(snips, start, kind, tap, turn):
        """8 commands fit in the window; with more: 7 and a button that shows the next ones."""
        shown = snips if len(snips) <= 8 else snips[start:start + 7]
        acts = [(c if len(c) <= 34 else c[:33] + "…", kind, lambda c=c: tap(c)) for c in shown]
        if len(snips) > 8:
            acts.append(("More…", "normal", lambda: turn(start + 7 if start + 7 < len(snips) else 0)))
        return acts

    def _snippets(self, start=0):
        """Your own saved commands: tap one to type it (no Enter, so you can still edit it)."""
        a = self.app
        snips = list(a.s["snippets"])
        acts = self._snippet_page(snips, start, "normal", self._type, self._snippets)
        acts.append(("Save a new command…", "primary", self._add_snippet))
        if snips:
            acts.append(("Remove one…", "normal", self._remove_snippet))
        a.sheet("Saved commands", "Tap one to type it into the terminal (then edit or press Enter)." if snips else
                "Save commands you type often, e.g. long ones with options.", acts, close_label="Close")

    def _type(self, text):
        s = self.session()
        if s is not None and s.alive:
            s.write(text.encode("utf-8"))
            self._wake()
        self._grab_keys()

    def _add_snippet(self):
        a = self.app

        def done(text, dlg):
            text = text.strip()
            dlg.close()
            if text:
                a.s.set("snippets", ([text] + [x for x in a.s["snippets"] if x != text])[:20])
                a.toast("Saved: Terminal ⋯ → Saved commands")
        a.ask_text("Save a command", "The command, exactly as you would type it", on_submit=done, ok_label="Save")

    def _remove_snippet(self, start=0):
        a = self.app

        def remove(c):
            a.s.set("snippets", [x for x in a.s["snippets"] if x != c])
            a.toast("Removed")
        acts = self._snippet_page(list(a.s["snippets"]), start, "danger", remove, self._remove_snippet)
        a.sheet("Remove a saved command", "", acts, close_label="Cancel")

    def _save(self):
        """Scrollback + screen into ~/Documents (or home) as a text file, e.g. to keep a scan's output."""
        import os
        import time as _t
        a, s = self.app, self.session()
        if s is None:
            return
        text = s.full_text() if hasattr(s, "full_text") else "\n".join(l.rstrip() for l in s.screen.display)
        text = getattr(s, "clean", lambda t: t)(text)       # (a form's run: without the passwords filled in)
        folder = os.path.join(a.files_backend.home(), "Documents")
        if not os.path.isdir(folder):
            folder = a.files_backend.home()
        safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in s.title)[:24] or "terminal"
        path = os.path.join(folder, f"tapdeck-{safe}-{_t.strftime('%Y%m%d-%H%M%S')}.txt")
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        except OSError as exc:
            a.toast(f"Could not save: {exc.strerror or exc}")
            return
        a.notify(f"Saved {text.count(chr(10))} lines to {path.replace(a.files_backend.home(), '~', 1)}", "Open",
                 lambda: a.go("viewer", path=path), seconds=8)

    def _copy(self):
        s = self.session()
        if s is None:
            return
        text = self._text(s, (0, 0), (s.screen.lines - 1, s.screen.columns - 1)).strip("\n")
        r = self.app.root
        r.clipboard_clear()
        r.clipboard_append(text)
        self.app.toast("Copied the visible text")

    def _measure(self):
        # with a part of a pixel where one of ours is several of the screen's (PocketTerm OS): else a long word ends before its last cell
        self.cw = max(1, self.font.measure("M" * 64) / 64 if hasattr(tk, "PTOS_SCALE") else self.font.measure("M"))
        self.ch = max(1, self.font.metrics("linespace"))

    def _font(self, d):
        """Bigger or smaller letters, only they change: no new page, or it flickers with every step of two fingers"""
        a = self.app
        size = max(9, min(26, a.s["term_font"] + d))
        if size == a.s["term_font"]:
            return
        a.s.set("term_font", size)
        self.font.configure(size=-size)
        self.bold.configure(size=-size)
        self._measure()
        self._rows, self._widths = None, {}      # every row is drawn anew
        self._fit()
        s = self.session()
        if s is not None:
            s.dirty = True
        self._wake()

    # ---------------- input
    def _send(self, data):
        s = self.session()
        if s is None:
            return
        if not s.alive:
            if data in (b"\r",):
                self.app.term_restart(s)
            return
        s.write(data)
        self._wake()

    def _key(self, e):
        if self.app.overlay is not None or self.app.cover.prompt is not None:
            return None                          # the keys belong to the dialog on top (KeyNav, Esc)
        # always "break": if anything in here failed, Tk would hand the key on to Tapdeck's
        # "type to search" (that is how typing ended up in Search instead of the shell)
        try:
            self._key_inner(e)
        except Exception as exc:                 # report, but keep the key in the terminal
            import traceback
            traceback.print_exc()
            self.app.toast(f"Terminal key error: {exc}"[:90])
        return "break"

    def _key_inner(self, e):
        ctrl = bool(e.state & 0x4) or self.ctrl
        # Alt is Mod1 (0x8) on X11; on Windows Tk reports Alt as 0x20000 and 0x8 means NumLock
        alt_mask = 0x20000 if sys.platform == "win32" else 0x8
        alt = bool(e.state & alt_mask) or self.alt
        if e.keysym in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Caps_Lock"):
            return "break"
        s, shift = self.session(), bool(e.state & 0x1)
        if shift and self._shortcut(e.keysym, ctrl, s):
            return "break"
        if ctrl and e.keysym in ("plus", "KP_Add", "minus", "KP_Subtract"):          # like every terminal. A phone sends it for two fingers
            self._font(1 if e.keysym in ("plus", "KP_Add") else -1)
            return "break"
        if e.keysym in ("Escape", "BackSpace"):
            last, now = getattr(self.app, "_closed_by", (None, 0.0)), time.monotonic()
            if last[0] == e.keysym and now - last[1] < 0.6:       # held, or a double press: it closed one tab, not the next too
                self.app._closed_by = e.keysym, now
                return "break"
            if s is not None and not s.alive and now >= self._armed:
                self.app._closed_by = e.keysym, now
                self.app.root.after_idle(self.app.term_close, s)      # "Close" in the bar below
                return "break"
        data = term.key_bytes(e.keysym, e.char, ctrl=ctrl, alt=alt, app_cursor=bool(s and s.app_cursor()), shift=shift)
        if data:
            self._send(data)
            self._clear_mods()
        return "break"

    def _shortcut(self, key, ctrl, s):
        """What terminals keep for themselves: Ctrl+Shift+C / V, Shift+Insert, Shift+PgUp / PgDn, Ctrl+Shift+F = find (G: the next one). And ours: Shift+Esc = back,
        Ctrl+Shift+M = the menu."""
        if ctrl and key in ("V", "v") or not ctrl and key in ("Insert", "KP_Insert"):
            self._paste()
        elif ctrl and key in ("C", "c"):
            self._copy_mark() if getattr(self, "_sel", None) else self.app.toast("Hold on the text and drag to mark it first")
        elif not ctrl and key in ("Prior", "Next", "KP_Prior", "KP_Next") and s is not None and s.screen.main is None:
            s.scroll(-1 if "Prior" in key else 1)
            self._idle = 0
        elif not ctrl and key == "Escape":       # the only key that leads out of here: all others are for the program
            self.app.root.after_idle(self.app.back)
        elif ctrl and key in ("F", "f"):
            self._find()
        elif ctrl and key in ("G", "g") and self._found:
            self._find_next(-1)
        elif ctrl and key in ("M", "m") and hasattr(self, "_more"):
            self._more()
        else:
            return False
        return True

    def _softkey(self, key):
        if key in ("ctrl", "alt"):
            setattr(self, key, not getattr(self, key))
            b = self.mods[key]
            b.kind = "primary" if getattr(self, key) else "normal"
            b.redraw()
            return
        s = self.session()
        if key in term.ARROWS or key in term.SPECIAL:
            data = term.key_bytes(key, "", ctrl=self.ctrl, alt=self.alt, app_cursor=bool(s and s.app_cursor()))
        else:
            data = term.key_bytes("", key, ctrl=self.ctrl, alt=self.alt)
        self._send(data)
        self._clear_mods()
        self._grab_keys()

    def _osk(self, k):
        if k == "\b":
            data = b"\x7f"
        elif k == "\n":
            data = b"\r"
        else:
            data = term.key_bytes("", k, ctrl=self.ctrl, alt=self.alt)
        self._send(data)
        self._clear_mods()

    def _clear_mods(self):
        for k in ("ctrl", "alt"):
            if getattr(self, k):
                setattr(self, k, False)
                self.mods[k].kind = "normal"
                self.mods[k].redraw()

    # touch: drag scrolls history, a short tap focuses; hold (~0.45 s) then drag marks text to copy
    def _grab_keys(self):
        """Keyboard to the terminal, also from the desktop (focus_force): every caller is a tap or
        the page opening because you tapped Terminal."""
        if self.app.cover.open():
            return                               # a shell ended under the lock screen: the keys stay there
        try:
            if self.canvas.winfo_ismapped():
                self.canvas.focus_force()
            else:
                self.canvas.focus_set()
                self.app.root.after(300, lambda: self.canvas.winfo_exists() and self.app.overlay is None
                                    and not self.app.cover.open() and self.canvas.focus_force())
        except tk.TclError:
            pass

    def _cell(self, e):
        s = self.session()
        cols, rows = (s.screen.columns, s.screen.lines) if s else (80, 24)
        return (max(0, min(rows - 1, int((e.y - 3) // self.ch))), max(0, min(cols - 1, int((e.x - 4) // self.cw))))

    def _press(self, e):
        self._y0, self._ystart, self._moved, self._acc = e.y, e.y, False, 0
        self._rolling, self._way = None, []      # (a finger on it stops it)
        self._xstart = e.x
        self._early = time.monotonic() < self._armed
        # force: also takes the keyboard back from the desktop if it moved there (a tap on the
        # terminal means "I want to type here")
        try:
            self.canvas.focus_force()
        except tk.TclError:
            pass
        self._selecting = False
        self._paste_btn_hide()
        if getattr(self, "_hold_job", None):
            self.app.root.after_cancel(self._hold_job)
        start = self._cell(e)
        self._hold_job = self.app.root.after(450, lambda: self._start_mark(start))

    def _drawn(self, r):
        """The cells of a row as they are on the display right now (what you see is what you mark). Cells,
        not a string: a wide character has an empty second one."""
        rows = getattr(self, "_rows", None) or []
        return [cell[0] for cell in rows[r]] if r < len(rows) and rows[r] else []

    _sel_found = False                           # the marking is what "Find" shows

    def _start_mark(self, cell):
        self._hold_job, self._sel_found = None, False
        if not self.canvas.winfo_exists():
            return                               # the page was left meanwhile
        # mark the whole word under the finger at once, so you see the hold worked; on empty space: Paste
        r, c = cell
        self._blank = False
        s = self.session()
        a = b = c
        if s is not None:
            line = self._drawn(r)
            if c < len(line) and not line[c].isspace():
                while a > 0 and not line[a - 1].isspace():
                    a -= 1
                while b + 1 < len(line) and not line[b + 1].isspace():
                    b += 1
            else:
                self._blank = True
        if self._blank:
            self._selecting, self._sel, self._word = True, None, (cell, cell)
            self.app.click_sound("nav")
            self._show_mark()
            self._paste_btn_show(cell)
            return
        self._paste_btn_hide()
        self._selecting, self._sel = True, ((r, a), (r, b))
        self._word = ((r, a), (r, b))
        if hasattr(self.app, "click_sound"):
            self.app.click_sound("nav")
        self._show_mark()

    def _show_mark(self):
        c = self.canvas
        c.delete("selbox")
        sel = getattr(self, "_sel", None)
        s = self.session() if sel else None
        held = getattr(self, "_held", None)
        if held is not s:                        # the lines stay in view as long as something is marked
            self._held = s
            for x, on in ((held, False), (s, True)):
                if x is not None:
                    x.hold_view(on)
        if not sel:
            self._copy_mark_btn(False)
            return
        (r1, c1), (r2, c2) = sorted(sel)
        cols = s.screen.columns if s else 80
        for r in range(r1, r2 + 1):
            a = c1 if r == r1 else 0
            b = c2 if r == r2 else cols - 1
            c.create_rectangle(4 + a * self.cw, 3 + r * self.ch, 4 + (b + 1) * self.cw, 3 + (r + 1) * self.ch,
                               fill=self.app.pal["acc"], outline="", stipple="gray50", tags="selbox")
        self._copy_mark_btn(not self._sel_found)

    def _copy_mark_btn(self, show):
        """Copy and Replace, in the corner away from the marking."""
        box = getattr(self, "_mark_btn", None)
        copied = show and bool(self._clipboard(quiet=True))
        if show and box is not None and box.winfo_exists() and box.copied != copied:
            box.destroy()                                      # something was copied meanwhile: now there is a Paste too
        if show and (box is None or not box.winfo_exists()):
            box = self._mark_btn = tk.Frame(self.canvas.master, bg=self.app.pal["line"], padx=2, pady=2)
            box.copied = copied
            for text, fn in (("Copy", self._copy_mark),) + ((("Paste", self._paste), ("Replace", self._replace_mark)) if copied else ()):
                Button(box, self.app.pal, text, kind="primary" if text == "Copy" else "normal", font=self.app.f_small,
                       height=46, width=96, bg=self.app.pal["line"], command=fn).pack(side="left", padx=1)
        if box is not None and box.winfo_exists():
            if show:
                low = min(self._sel)[0] * self.ch < 70         # the marking is at the top: buttons below
                box.place(in_=self.canvas, relx=1.0, x=-8, rely=1.0 if low else 0.0, y=-8 if low else 8,
                          anchor="se" if low else "ne")
                tk.Misc.tkraise(box)
            else:
                box.place_forget()

    def _paste_btn_show(self, cell):
        """Held on empty space: Paste, next to the finger."""
        self._paste_btn_hide()
        b = self._paste_btn = Button(self.canvas.master, self.app.pal, "Paste", icon="doc", kind="primary",
                                     font=self.app.f_small, height=48, width=116, command=self._paste)
        x = max(4, min(self.canvas.winfo_width() - 120, int(4 + cell[1] * self.cw - 58)))
        y = int(3 + cell[0] * self.ch - 62)
        b.place(in_=self.canvas, x=x, y=y if y > 4 else y + 62 + self.ch + 14)
        tk.Misc.tkraise(b)

    def _paste_btn_hide(self):
        b, self._paste_btn = getattr(self, "_paste_btn", None), None
        if b is not None and b.winfo_exists():
            b.destroy()

    def _replace_mark(self):
        """The marked part of the line you are typing makes way for the copied text."""
        s, sel = self.session(), getattr(self, "_sel", None)
        if s is None or not sel or not s.alive:
            return
        text = self._clipboard()
        if not text:
            return
        with s.lock:
            keys = term.replace_keys(s.screen, *sel, app_cursor=s.app_cursor())
        self._sel = None
        self._show_mark()
        if keys is None:
            self.app.toast("That is output. Only the line you are typing can be changed.")
        else:
            s.write(keys + term.paste_bytes(text, True))
            self._wake()
        self._grab_keys()

    def _text(self, s, start, end):
        """The text from one cell to another as it is on the display. A line that was too long for one row
        stays one line."""
        (r1, c1), (r2, c2) = start, end
        with s.lock:
            wrapped = [getattr(line, "wrapped", 0) for line in s.screen.view()]
        text = ""
        for r in range(r1, r2 + 1):
            row, a = self._drawn(r), c1 if r == r1 else 0
            if r == r2:
                text += "".join(row[a:c2 + 1]).rstrip()
            elif r < len(wrapped) and wrapped[r]:
                text += "".join(row[a:wrapped[r]])
            else:
                text += "".join(row[a:]).rstrip() + "\n"
        return text

    def _copy_mark(self):
        s, sel = self.session(), getattr(self, "_sel", None)
        if s is None or not sel:
            return
        text = self._text(s, *sorted(sel))
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(text)
        self._sel = None
        self._show_mark()
        self._grab_keys()
        self.app.toast(f"Copied {len(text)} characters")

    def _drag(self, e):
        if getattr(self, "_selecting", False):
            if self._blank:
                if abs(e.x - self._xstart) < 14 and abs(e.y - self._ystart) < 14:
                    return                              # a finger is never perfectly still
                self._blank = False
                self._paste_btn_hide()
            pts = sorted(list(getattr(self, "_word", self._sel)) + [self._cell(e)])
            self._sel = (pts[0], pts[-1])               # grows from the held word, never cuts it
            self._show_mark()
            return
        if max(abs(e.y - getattr(self, "_ystart", e.y)), abs(e.x - getattr(self, "_xstart", e.x))) > 16 and getattr(self, "_hold_job", None):
            self.app.root.after_cancel(self._hold_job)       # moving: it's a scroll, not a hold
            self._hold_job = None
        if self._y0 is None:
            return
        self._acc += e.y - self._y0
        self._y0 = e.y
        self._way = [*self._way[-5:], (time.monotonic(), e.y)]
        if not self._moved and abs(self._acc) < 12:
            return                               # (a finger is never perfectly still)
        self._moved = True
        self._roll()

    def _roll(self):
        """The lines go with the finger. In a full-screen program (less, man, nano) it is the arrow keys, as with a mouse wheel in other
        terminals. False: there is nothing more in that direction"""
        n, s = int(self._acc / self.ch), self.session()
        if not n or s is None:
            return True
        self._acc -= n * self.ch
        if s.screen.main is not None:
            if s.alive:
                s.write(term.key_bytes("Up" if n > 0 else "Down", "", app_cursor=s.app_cursor()) * min(abs(n), 20))
                self._wake()
            return False
        moved = s.scroll_lines(n)
        if moved:
            self._idle = 0
            self.look_now()
        return moved == n

    def _fling(self):
        """Let go while moving: it rolls on and slows down."""
        way = [p for p in self._way if time.monotonic() - p[0] < 0.12]
        s = self.session()
        if len(way) < 2 or way[-1][0] <= way[0][0] or s is None or s.screen.main is not None:
            return
        v = (way[-1][1] - way[0][1]) / (way[-1][0] - way[0][0])                    # px in a second
        if abs(v) < 250:
            return
        me = self._rolling = object()
        v, last = max(-6000, min(6000, v)), time.monotonic()

        def step(v, last):
            if s.screen.main is not None or self._rolling is not me or not self.canvas.winfo_exists() or self.app._page_token is not self.token or self.session() is not s:
                return
            now = time.monotonic()
            self._acc += v * min(.1, now - last)
            v *= .05 ** min(.1, now - last)      # (a second later a twentieth is left)
            if self._roll() and abs(v) > 60:
                self.app.root.after(30, step, v, now)
        self.app.root.after(30, step, v, last)

    def _release(self, e):
        if getattr(self, "_hold_job", None):
            self.app.root.after_cancel(self._hold_job)
            self._hold_job = None
        if getattr(self, "_selecting", False):
            self._selecting = False
            return                                  # keep the marking; Copy is shown
        marked = getattr(self, "_sel", None)
        if not self._moved and marked:
            self._sel = None                        # a tap clears the marking
            self._show_mark()
        s = self.session()
        if self._moved:
            self._fling()
        elif self._newest and s is not None and s.screen.back and e.x > self._newest[0] and e.y > self._newest[1]:
            s.to_live()
            self.look_now()
            return
        if not self._moved and s is not None and not s.alive and not self._early:
            self._ended_tap(e)
        elif not self._moved and s is not None and s.alive and not marked and not self._early and self.app.phone and not self.kb_on:
            self._toggle_kb()                       # a phone has no other keys: a tap means "I want to type here"

    def _ended_tap(self, e):
        h = self.canvas.winfo_height()
        if e.y > h - 60:
            w = self.canvas.winfo_width()
            if e.x >= w * 0.74:
                self.app.term_close(self.session())
            elif e.x >= w * 0.5:
                self.app.term_restart(self.session())

    # ---------------- drawing
    def _fit(self):
        s = self.session()
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if s and w > 20 and h > 20:
            size = (max(20, int((w - 8) // self.cw)), max(2, (h - 6) // self.ch))     # (never more than fit)
            if size != (s.cols, s.rows) and getattr(self, "_sel", None):
                self._sel = None                 # rows moved (keyboard opened/closed): drop the marking
                self._show_mark()
            if not self.kb_on and self.sets_size:
                self.app._term_size = size      # new sessions start at this size
            s.resize(*size)
            s.dirty = True                       # the bar of a finished one is placed by the size of the page

    def _loop(self):
        if self.app._page_token is not self.token or not self.canvas.winfo_exists():
            return
        s = self.session()
        self._idle = 0 if s is not None and s.dirty else getattr(self, "_idle", 0) + 1
        unseen = False
        try:
            unseen = getattr(self.app, "_saver_on", False) or self.app.is_away() and not self.app._focused
            if unseen:
                return                           # (dark, or behind another app: drawn after coming back)
            self._flow = self._flow + 1 if self._idle == 0 else 0
            if self._idle == 0:
                self._draw(s)
            if self._alive != [x.alive for x in self.app.sessions] or \
                    time.monotonic() > self._look_again and self._as_root != self._roots():
                self._tabs()                     # one ended, maybe in another tab: ✓ or ✗; or sudo began or ended
        finally:
            # (also after an error in there, or the terminal would stand still from then on)
            # 25 looks per second while something happens; after half a quiet second 8 (a key press wakes it at once),
            # and 11 when a program prints on and on: nobody reads faster, and the processor stays cool.
            # Behind another app 1 or 2
            ms = 1000 if unseen else 500 if self.app.is_away() else 90 if self._flow > 25 else 40 if self._idle < 12 else 125
            self._loop_job = self.app.root.after(ms, self._loop)

    def _wake(self):
        """Something was typed: look for the answer right away, not at the next slow round. A marking ends,
        or it would hold the view while the answer comes in below."""
        if getattr(self, "_sel", None):
            self._sel = None
            self._show_mark()
        if getattr(self, "_idle", 0) >= 12 or self._flow > 25:
            self.look_now()
        self._idle = self._flow = 0

    def look_now(self):
        if getattr(self, "_loop_job", None):
            self.app.root.after_cancel(self._loop_job)
            self._loop_job = self.app.root.after(15, self._loop)

    def _draw(self, s):
        """Redraw only rows that changed since the last frame (smooth on the Pi)."""
        c = self.canvas
        with s.lock:
            s.dirty = False
            rows, cols = s.screen.lines, s.screen.columns
            cur = s.screen.cursor
            lines = [[(ch.data, ch.fg, ch.bg, ch.bold, ch.reverse, ch.underscore) for ch in (row[x] for x in range(cols))]
                     for row in s.screen.view()]
            # a root shell (after sudo -i / sudo su): paint 'root' green and mark the tab.
            # Prompts: bash 'root@host:~#', Kali zsh '┌──(root㉿kali)-[~]' on the line above the cursor.
            def mark(line):
                text = "".join(c[0] for c in line)
                for start in ((0,) if text.startswith("root@") else ()) + tuple(
                        i + 1 for i in [text.find("(root㉿"), text.find("(root@")] if i >= 0):
                    for i in range(start, min(start + 4, len(line))):
                        d = line[i]
                        line[i] = (d[0], "brightgreen", d[2], True, False, False)
                    return True
                return False
            rootish = [mark(line) for line in lines]
            at_bottom = not s.screen.back
            was_root = getattr(s, "is_root", False)
            # (a full-screen program or old lines say nothing about the shell: '#' starts comments too)
            if at_bottom and s.screen.main is None and 0 <= cur.y < rows:
                near = [y for y in (cur.y, cur.y - 1) if y >= 0]
                before = "".join(c[0] for c in lines[cur.y][:cur.x])
                # the bare '# ' prompt of sh, and what is typed after it
                bare = before.strip() == "#" or was_root and before.startswith("# ") and "@" not in before
                s.is_root = any(rootish[y] for y in near) or bare
            if getattr(s, "is_root", False) != was_root:
                self.app.root.after(0, self._tabs)
            cx, cy, hidden = cur.x, cur.y, cur.hidden
        cache = getattr(self, "_rows", None)
        if cache is None or getattr(self, "_rows_for", None) is not s or len(cache) != rows:
            c.delete("all")
            cache = self._rows = [None] * rows
            self._rows_for = s
        ox, oy = 4, 3
        sel, gone = sorted(getattr(self, "_sel", None) or ()), False
        for y, line in enumerate(lines):
            sig = tuple(line)
            if cache[y] == sig:
                continue
            if sel and cache[y] and sel[0][0] <= y <= sel[1][0] and [d[0] for d in cache[y]] != [d[0] for d in sig]:
                gone = True
            cache[y] = sig
            tag = f"r{y}"
            c.delete(tag)
            x = 0
            while x < cols:
                data, fgv, bgv, bold, rev, under = line[x]
                fg, bg = colour(fgv, TFG), colour(bgv, TBG)
                if rev:
                    fg, bg = bg, fg
                start, text = x, [data]
                x += 1
                odd = self._odd(data, bold)
                while x < cols:
                    d2, f2, b2, bo2, r2, u2 = line[x]
                    if odd and d2:
                        break                    # what follows it stands in its own column again
                    nfg, nbg = colour(f2, TFG), colour(b2, TBG)
                    if r2:
                        nfg, nbg = nbg, nfg
                    if (nfg, nbg, bo2, u2) != (fg, bg, bold, under):
                        break
                    text.append(d2)
                    odd = odd or self._odd(d2, bold)
                    x += 1
                px, py = ox + start * self.cw, oy + y * self.ch
                if bg != TBG:
                    c.create_rectangle(px, py, px + (x - start) * self.cw, py + self.ch, fill=bg, outline="", tags=tag)
                t = "".join(text).rstrip()
                if t:
                    c.create_text(px, py, text=t, anchor="nw", fill=fg, font=self.bold if bold else self.font, tags=tag)
                    if under:
                        n = len(text)            # in cells: a wide letter has two
                        while text[n - 1] == " ":
                            n -= 1
                        c.create_line(px, py + self.ch - 2, px + n * self.cw, py + self.ch - 2, fill=fg, tags=tag)
        if gone and not getattr(self, "_selecting", False):
            self._sel = None                     # other text is there now: the marking would copy that
            self._show_mark()
        c.delete("cursor", "overlay")
        c.tag_raise("selbox")
        if not hidden and s.alive and at_bottom:
            px, py = ox + cx * self.cw, oy + cy * self.ch
            c.create_rectangle(px, py, px + self.cw, py + self.ch, fill=TFG, outline="", stipple="gray50", tags="cursor")
        if not at_bottom:
            self._newest_btn(0 if s.alive else self.bar_low)
        if not s.alive:
            self._ended_bar(s)

    bar_low = 56                                 # px: the bar once the program has ended
    _newest = _rolling = None
    _way = ()

    def _newest_btn(self, low):
        """Scrolled back: a tap leads to the newest line."""
        c, p = self.canvas, self.app.pal
        w, y = c.winfo_width(), c.winfo_height() - low - 48
        x = c.bbox(c.create_text(w - 24, y + 19, text="Newest", anchor="e", fill=p["fg"], font=self.app.f_small, tags=("overlay", "newest")))[0] - 34
        wide = w - 10 - x
        c.create_line(x + 19, y + 19, x + wide - 19, y + 19, width=38, capstyle="round", fill=p["line"], tags="overlay")
        c.create_line(x + 16, y + 17, x + 21, y + 22, x + 26, y + 17, width=2.4, capstyle="round", joinstyle="round", fill=p["acc"], tags="overlay")
        c.tag_raise("newest")
        self._newest = x - 8, y - 8

    # ---------------- find
    _found = None                                # (what, the line and column of the hit that is shown, the box with the buttons)

    def _find(self):
        a, s = self.app, self.session()
        if s is None:
            return

        def go(text, dlg):
            dlg.close()
            self._grab_keys()
            if text:
                self._find_end()
                self._found = [text, None, None]
                self._find_next(-1)
        a.ask_text("Find in the output", "Also in what has scrolled away", on_submit=go, ok_label="Find", initial=self._found[0] if self._found else a.__dict__.get("_term_find", ""))

    def _find_next(self, way):
        """way -1: further up, 1: further down. The newest one comes first."""
        a, s = self.app, self.session()
        if s is None or not self._found:
            return
        text, now, _ = self._found
        a._term_find = text
        with s.lock:                             # (looked for and shown in one go: what a program prints in between would move the lines)
            screen = s.screen
            hits = term.find_text(screen, text)
            old = 0 if screen.main is not None else len(screen.history)
            rows = [*list(screen.history)[len(screen.history) - old:], *(screen.buffer[y] for y in range(screen.lines))]
            hits = [((r1 - len(screen.history) + old, c1), (r2 - len(screen.history) + old, c2)) for (r1, c1), (r2, c2) in hits]
            hits = [h for h in hits if h[0][0] >= 0]
            at = next((i for i, h in enumerate(hits) if now and rows[h[0][0]] is now[0] and h[0][1] == now[1]), None)
            at = (len(hits) - 1 if at is None else (at + way) % len(hits)) if hits else None
            if at is not None:
                (r1, c1), (r2, c2) = hits[at]
                self._found[1] = rows[r1], c1
                top = max(0, min(old, r1 - screen.lines // 3))
                screen.back, screen.held = old - top, screen.held and "back"
                s.dirty = True
        if at is None:
            self._find_end()
            a.toast(f"“{text[:24]}” is not in the output" + (" of this program's page" if screen.main is not None else ""))
            return
        self._sel, self._rows = None, None       # (all rows anew, then the marking on them)
        self._show_mark()
        self._draw(s)
        last = (screen.lines - 1, screen.columns - 1)
        self._sel, self._sel_found = ((r1 - top, min(c1, last[1])), min((r2 - top, min(c2, last[1])), last)), True
        self._show_mark()
        self._find_box(f"{at + 1} of {len(hits)}")

    def _find_box(self, text):
        box = self._found[2]
        if box is None or not box.winfo_exists():
            p = self.app.pal
            box = self._found[2] = tk.Frame(self.canvas.master, bg=p["line"], padx=2, pady=2)
            for icon, title, fn in (("up", "Further up", lambda: self._find_next(-1)), ("down", "Further down", lambda: self._find_next(1))):
                b = Button(box, p, {"up": "▲", "down": "▼"}[icon], font=self.app.f_small, height=46, width=52, bg=p["line"], command=fn)
                b.title = title
                b.pack(side="left", padx=1)
            box.say = tk.Label(box, bg=p["line"], fg=p["fg"], font=self.app.f_small, padx=8)
            box.say.pack(side="left")
            b = Button(box, p, "✕", font=self.app.f_small, height=46, width=46, bg=p["line"], command=self._find_end)
            b.title = "Close"
            b.pack(side="left", padx=1)
            box.place(in_=self.canvas, x=8, rely=1.0, y=-8, anchor="sw")
        box.say.configure(text=text)
        tk.Misc.tkraise(box)

    def _find_end(self):
        found, self._found = self._found, None
        if found and found[2] is not None and found[2].winfo_exists():
            found[2].destroy()
        if self._sel_found and getattr(self, "_sel", None):
            self._sel = None
            self._show_mark()
        self._grab_keys()

    def _odd(self, char, bold):
        """Does the font draw this character wider or narrower than its cells (Chinese, emoji, many symbols)?"""
        if char.isascii():
            return False
        known = self.__dict__.setdefault("_widths", {})
        if (char, bold) not in known:
            known[char, bold] = abs((self.bold if bold else self.font).measure(char) - self.cw * (2 if term._wide(char) else 1)) >= 1
        return known[char, bold]

    def _ended_bar(self, s):
        """What is shown at the bottom once the program has ended."""
        c, w, h = self.canvas, self.canvas.winfo_width(), self.canvas.winfo_height()
        c.create_rectangle(0, h - 56, w, h, fill=CHROME, outline="", tags="overlay")
        msg = "finished" if s.exit_code == 0 else "ended" if s.exit_code is None else f"ended (exit {s.exit_code})"
        c.create_text(12, h - 28, text=f"{s.title} {msg}", anchor="w", fill=TFG, font=self.app.f_bold, tags="overlay")
        c.create_text(w * 0.62, h - 28, text="Restart", fill="#4d9bff", font=self.app.f_bold, tags="overlay")
        c.create_text(w * 0.86, h - 28, text="Close", fill="#4d9bff", font=self.app.f_bold, tags="overlay")
