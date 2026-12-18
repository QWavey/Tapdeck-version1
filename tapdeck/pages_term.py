"""Terminal page: renders a term.Session (pyte screen) on a Canvas, with session tabs, a touch
key row (Esc, Tab, Ctrl, Alt, arrows) and the on-screen keyboard. Physical keys go straight in."""
import tkinter as tk
import tkinter.font as tkfont

from . import term
from .ui import Button, Keyboard

TBG, TFG = "#0f1012", "#e6e4df"
PALETTE = {
    "black": "#2a2c30", "red": "#f0524f", "green": "#2fbf71", "brown": "#f2c200", "yellow": "#f2c200",
    "blue": "#4d8dff", "magenta": "#e2397a", "cyan": "#1fb5a8", "white": "#d8d6d0",
    "brightblack": "#6b6f76", "brightred": "#ff7a75", "brightgreen": "#5fe39a", "brightbrown": "#ffd84d",
    "brightyellow": "#ffd84d", "brightblue": "#7fb0ff", "brightmagenta": "#ff6fa8", "brightcyan": "#52e0d3",
    "brightwhite": "#ffffff",
}
KEYROW = [("Esc", "Escape"), ("Tab", "Tab"), ("Ctrl", "ctrl"), ("Alt", "alt"), ("↑", "Up"), ("↓", "Down"),
          ("←", "Left"), ("→", "Right"), ("|", "|"), ("-", "-"), ("/", "/"), ("~", "~")]


def colour(value, default):
    if value in (None, "default"):
        return default
    if value in PALETTE:
        return PALETTE[value]
    if isinstance(value, str) and len(value) == 6:
        return "#" + value
    return default


class TerminalPage:
    def __init__(self, app):
        self.app = app
        p = app.pal
        self.ctrl = self.alt = False
        self.kb_on = False
        self.token = object()
        app._page_token = self.token
        size = app.s["term_font"]
        self.font = tkfont.Font(family=self._mono(), size=-size)
        self.bold = tkfont.Font(family=self._mono(), size=-size, weight="bold")
        self.cw = max(1, self.font.measure("M"))
        self.ch = max(1, self.font.metrics("linespace"))
        # top bar: tabs, new, keyboard, more
        self.top = tk.Frame(app.body, bg=p["bar"])
        self.top.pack(fill="x")
        self.canvas = tk.Canvas(app.body, bg=TBG, highlightthickness=0, takefocus=1)
        self.bottom = tk.Frame(app.body, bg=p["bar"])
        self.bottom.pack(side="bottom", fill="x")
        self.canvas.pack(fill="both", expand=True)
        self._keyrow()
        self.kb = Keyboard(self.bottom, p, self._osk, font=app.f_bold, small=app.f_small, key_h=36, enter_label="Enter")
        self.canvas.bind("<Configure>", lambda e: self._fit())
        self.canvas.bind("<Key>", self._key)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.focus_set()
        if not app.sessions:
            app.term_new("Shell", None, show=False)
        self._tabs()
        self._loop()

    @staticmethod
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
        a, p = self.app, self.app.pal
        for w in self.top.winfo_children():
            w.destroy()
        for i, s in enumerate(a.sessions[:4]):
            title = (s.title[:12] + "…") if len(s.title) > 13 else s.title
            if not s.alive:
                title += " ✓" if s.exit_code == 0 else " ✗"
            Button(self.top, p, title, kind="primary" if i == a.term_cur else "normal", font=a.f_small,
                   height=36, width=110, bg=p["bar"], command=lambda i=i: self._switch(i)).pack(side="left", padx=(4, 0), pady=3)
        Button(self.top, p, "+", font=a.f_bold, height=36, width=40, bg=p["bar"],
               command=lambda: (a.term_new("Shell", None, show=False), self._switch(len(a.sessions) - 1))).pack(side="left", padx=4)
        Button(self.top, p, "⋯", font=a.f_bold, height=36, width=44, bg=p["bar"], command=self._more).pack(side="right", padx=(0, 4))
        Button(self.top, p, "", icon="kbd", kind="primary" if self.kb_on else "normal", font=a.f_bold, height=36,
               width=50, bg=p["bar"], command=self._toggle_kb).pack(side="right", padx=4)

    def _keyrow(self):
        a, p = self.app, self.app.pal
        self.row = tk.Frame(self.bottom, bg=p["bar"])
        self.row.pack(fill="x", padx=2, pady=2)
        self.mods = {}
        for label, key in KEYROW:
            b = Button(self.row, p, label, font=a.f_small, height=38, width=44, bg=p["bar"],
                       command=lambda k=key: self._softkey(k))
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
        self.canvas.focus_set()

    def _switch(self, i):
        self.app.term_cur = i
        s = self.session()
        if s:
            s.dirty = True
        self._fit()
        self._tabs()
        self.canvas.focus_set()

    def _more(self):
        a = self.app
        s = self.session()
        acts = []
        if s is not None:
            acts.append(("Open this in the desktop's terminal", "normal", lambda: a.open_external(s.title, s.command)))
        acts += [("Bigger text", "normal", lambda: self._font(+2)), ("Smaller text", "normal", lambda: self._font(-2))]
        if s is not None:
            acts.append(("Close this session" if s.alive else "Remove this tab", "danger", lambda: a.term_close(s)))
        a.sheet("Terminal", "Apps from the menu open here. ⋯ → desktop terminal opens a normal one.", acts)

    def _font(self, d):
        a = self.app
        a.s.set("term_font", max(9, min(26, a.s["term_font"] + d)))
        a.refresh()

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

    def _key(self, e):
        ctrl = bool(e.state & 0x4) or self.ctrl
        alt = bool(e.state & 0x20000) or bool(e.state & 0x8) and e.keysym not in ("Alt_L", "Alt_R") or self.alt
        if e.keysym in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Caps_Lock"):
            return "break"
        s = self.session()
        data = term.key_bytes(e.keysym, e.char, ctrl=ctrl, alt=alt, app_cursor=bool(s and s.app_cursor()))
        if data:
            self._send(data)
            self._clear_mods()
        return "break"

    def _softkey(self, key):
        if key in ("ctrl", "alt"):
            setattr(self, key, not getattr(self, key))
            b = self.mods[key]
            b.kind = "primary" if getattr(self, key) else "normal"
            b.redraw()
            return
        s = self.session()
        if key in term.ARROWS or key in term.SPECIAL:
            data = term.key_bytes(key, "", app_cursor=bool(s and s.app_cursor()))
        else:
            data = term.key_bytes("", key, ctrl=self.ctrl, alt=self.alt)
        self._send(data)
        self._clear_mods()
        self.canvas.focus_set()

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

    # touch: drag scrolls history, a short tap focuses (and opens the keyboard if no physical one is used)
    def _press(self, e):
        self._y0, self._moved, self._acc = e.y, False, 0
        self.canvas.focus_set()

    def _drag(self, e):
        dy = e.y - self._y0
        self._y0 = e.y
        self._acc += dy
        if abs(self._acc) > self.ch * 3:
            s = self.session()
            if s:
                s.scroll(-1 if self._acc > 0 else 1)
            self._acc = 0
            self._moved = True

    def _release(self, e):
        s = self.session()
        if not self._moved and s is not None and not s.alive:
            self._ended_tap(e)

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
            size = (max(20, (w - 8) // self.cw), max(5, (h - 6) // self.ch))
            if not self.kb_on:
                self.app._term_size = size      # new sessions start at this size
            s.resize(*size)

    def _loop(self):
        if self.app._page_token is not self.token or not self.canvas.winfo_exists():
            return
        s = self.session()
        if s is not None and s.dirty:
            self._draw(s)
        if s is not None and not s.alive and getattr(self, "_shown_dead", None) is not s:
            self._shown_dead = s
            self._tabs()
        self.app.root.after(40, self._loop)

    def _draw(self, s):
        c = self.canvas
        with s.lock:
            s.dirty = False
            buf = s.screen.buffer
            rows, cols = s.screen.lines, s.screen.columns
            cur = s.screen.cursor
            lines = [[buf[y][x] for x in range(cols)] for y in range(rows)]
            cx, cy, hidden = cur.x, cur.y, cur.hidden
            at_bottom = not getattr(s.screen, "history", None) or s.screen.history.position >= s.screen.history.size
        c.delete("all")
        ox, oy = 4, 3
        for y, line in enumerate(lines):
            x = 0
            while x < cols:
                ch = line[x]
                fg, bg = colour(ch.fg, TFG), colour(ch.bg, TBG)
                if ch.reverse:
                    fg, bg = bg, fg
                bold = ch.bold
                start, text = x, [ch.data]
                x += 1
                while x < cols:
                    n = line[x]
                    nfg, nbg = colour(n.fg, TFG), colour(n.bg, TBG)
                    if n.reverse:
                        nfg, nbg = nbg, nfg
                    if (nfg, nbg, n.bold) != (fg, bg, bold):
                        break
                    text.append(n.data)
                    x += 1
                px, py = ox + start * self.cw, oy + y * self.ch
                if bg != TBG:
                    c.create_rectangle(px, py, px + (x - start) * self.cw, py + self.ch, fill=bg, outline="")
                t = "".join(text).rstrip()
                if t:
                    c.create_text(px, py, text=t, anchor="nw", fill=fg, font=self.bold if bold else self.font)
        if not hidden and s.alive and at_bottom:
            px, py = ox + cx * self.cw, oy + cy * self.ch
            c.create_rectangle(px, py, px + self.cw, py + self.ch, outline=self.app.pal["acc"], width=2)
        if not at_bottom:
            c.create_text(c.winfo_width() - 8, 6, text="scrolled back · drag down", anchor="ne",
                          fill=self.app.pal["acc"], font=self.app.f_small)
        if not s.alive:
            w, h = c.winfo_width(), c.winfo_height()
            c.create_rectangle(0, h - 56, w, h, fill="#1b1c1f", outline="")
            msg = "finished" if s.exit_code == 0 else f"ended (exit {s.exit_code})"
            c.create_text(12, h - 28, text=f"{s.title} {msg}", anchor="w", fill=TFG, font=self.app.f_bold)
            c.create_text(w * 0.62, h - 28, text="Restart", fill=self.app.pal["acc"], font=self.app.f_bold)
            c.create_text(w * 0.86, h - 28, text="Close", fill=self.app.pal["acc"], font=self.app.f_bold)
