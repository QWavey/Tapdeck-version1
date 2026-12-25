"""The run screen of command forms: what the program prints, under a bar that always says in what state it
is (gold = running, green = done, red = failed, grey = stopped). It is the terminal page with other bars, so
a program that asks something can be answered as usual. Starting runs and keeping their results: formstart.py."""
import time
import tkinter as tk

from . import anim, runs
from .pages_term import CHROME, TerminalPage
from .settings import text_on
from .ui import Button, Pressable, draw_icon, round_rect

COLOUR = {"running": "#f2c200", "done": "#2fbf71", "failed": "#d0433f", "stopped": "#5b5f66"}
STOP_MS = 2500                     # Ctrl+C first, so that the program can clean up; then it is ended
KEEP_RUNS = 4                      # finished ones whose screen stays in memory


class BarButton(Pressable):
    """A dark button on the coloured bar."""

    def __init__(self, master, app, icon, text, command, colour, width):
        self.app, self.icon, self.text = app, icon, text
        super().__init__(master, command=command, width=width, height=50, bg=colour)

    def draw(self, pressed):
        w, h = self.winfo_width(), self.winfo_height()
        round_rect(self, 0, 0, w, h, 14, fill=anim.mix("#17181b", "#3a3d42", self.press_t), outline="")
        if self.icon == "stop":
            self.create_rectangle(18, h / 2 - 9, 36, h / 2 + 9, fill="#ff6b6b", outline="")
        else:
            draw_icon(self, self.icon, (w - 28) / 2 if not self.text else 14, (h - 28) / 2, 28, "#ebe8e2")
        if self.text:
            self.create_text((w + 32) / 2, h / 2, text=self.text, fill="#ffffff", font=self.app.f_key)


class RunPage(TerminalPage):
    sets_size, bar_low = False, 0

    def __init__(self, app, run):
        self.run = run
        self.over = run.state != "running"       # then the keys are for the buttons, not for the program
        self.foot = self.asking = None
        super().__init__(app)
        if self.over:
            self.ended()
        self._tick()

    def session(self):
        return self.run.sess

    # ---------------- bars
    def _keyrow(self):
        """Esc, Tab, arrows …: together with the keyboard, most programs only want to be watched."""
        super()._keyrow()
        self.row.pack_forget()

    def _toggle_kb(self):
        self.kb_on = not self.kb_on
        for w in (self.row, self.kb):
            w.pack(fill="x") if self.kb_on else w.pack_forget()
        self._grab_keys()

    def _roots(self):
        return self._as_root                     # (no tabs here)

    def _tabs(self):
        """The state bar. Built once for each state; every second only its text changes."""
        if not self.top.winfo_exists():
            return
        self._alive = [s.alive for s in self.app.sessions]
        app, run = self.app, self.run
        for w in self.top.winfo_children():
            w.destroy()
        col = app.pal["acc"] if run.state == "running" else COLOUR[run.state]
        fg = text_on(col)
        bar = tk.Frame(self.top, bg=col)
        bar.pack(fill="x")
        if run.state == "running":
            b = BarButton(bar, app, "stop", "Stop", self.ask_stop, col, 124)
            b.pack(side="right", padx=(6, 8), pady=5)
            BarButton(bar, app, "kbd", "", self._toggle_kb, col, 60).pack(side="right", pady=5)
        from .pages_form import _font
        tall = _font(app.f_title).metrics("linespace") + _font(app.f_small).metrics("linespace")
        text = tk.Frame(bar, bg=col, height=max(60, tall + 8))
        text.pack(side="left", fill="both", expand=True, padx=(14, 0))
        text.pack_propagate(False)
        self.head = tk.Label(text, bg=col, fg=fg, font=app.f_title, anchor="w", pady=0, bd=0)
        self.head.pack(fill="x", pady=(3, 0))
        self.below = tk.Label(text, bg=col, fg=fg, font=app.f_small, anchor="w", pady=0, bd=0)
        self.below.pack(fill="x")
        self._say()

    def _say(self):
        from .pages_form import cut
        run = self.run
        self.head.configure(text=run.headline())
        note = "asks for your password: type it, then Enter" if run.state == "running" and self._password_wanted() else run.note
        room = self.app.wrap(420 if run.state == "running" else 600)
        self.below.configure(text=cut(f"{run.title}  ·  {note}" if note else run.title, self.app.f_small, room))

    def _password_wanted(self):
        s = self.run.sess
        with s.lock:
            line = s.screen.buffer[s.screen.cursor.y]
            text = "".join(line[x].data for x in range(min(s.screen.cursor.x, s.screen.columns)))
        return runs.asks_password(text + " ")

    def _tick(self):
        if self.app._page_token is not self.token or not self.canvas.winfo_exists() or self.run.state != "running":
            return
        if not self.app.is_away():
            self._say()
        self.app.root.after(1000, self._tick)

    # ---------------- stopping
    def ask_stop(self):
        run = self.run
        if run.stopping:
            return
        self.app.confirm(f"Stop {run.title}?", "The program is ended. What it printed so far stays.", "Stop",
                         lambda: self.app.stop_run(run), danger=True)
        self.asking = self.app.overlay

    # ---------------- after the end
    def ended(self):
        """The program ended: the bar takes its colour, and the buttons come."""
        app, p, run = self.app, self.app.pal, self.run
        self.over, self.kb_on = True, False
        if self.asking is not None and app.overlay is self.asking:
            app.close_overlay()                  # "Stop?" has no meaning any more
        self.row.pack_forget()
        self.kb.pack_forget()
        self._tabs()
        if self.foot is not None:
            self.foot.destroy()
        self.foot = tk.Frame(self.bottom, bg=CHROME)
        self.foot.pack(fill="x")
        first = []
        if run.offer or run.hint:
            text, help_ = run.hint[1] if run.hint else "", None
            if run.offer:
                text, help_ = run.offer[0], ("Install", lambda: app.go("missing", req=run.offer[1]))
            elif run.hint[0] == "root":
                help_ = "Run as root", lambda: app.run_again(run, root=True)
            line = tk.Frame(self.foot, bg=CHROME)
            line.pack(fill="x", padx=10, pady=(8, 0))
            if help_:
                b = Button(line, p, help_[0], kind="primary", font=app.f_bold, height=52, width=170, bg=CHROME, command=help_[1])
                b.pack(side="right")
                first.append(b)
            tk.Label(line, text=text, bg=CHROME, fg="#ebe8e2", font=app.f_bold, anchor="w", justify="left",
                     wraplength=app.wrap(430 if help_ else 610)).pack(side="left", fill="x")
        line = tk.Frame(self.foot, bg=CHROME)
        line.pack(fill="x", padx=8, pady=8)
        for i, (text, fn) in enumerate((("Run again", lambda: app.run_again(run)), ("Change", lambda: app.run_change(run)),
                                        ("Save output", self._save))):
            b = Button(line, p, text, kind="normal" if i or first else "primary", font=app.f_bold, height=60, width=190, bg=CHROME, command=fn)
            b.pack(side="left", expand=True, fill="x", padx=3)
            first.append(b)
        for b in first:                          # a tap meant for the program must not start it again
            b.armed_at = time.monotonic() + 0.6
        s = self.session()
        s.dirty = True
        try:
            if app.overlay is None and not app.cover.open():     # (else you may be typing in what lies on top)
                app.root.focus_set()
        except tk.TclError:
            pass

    def _ended_bar(self, s):
        pass                                     # the bar and the buttons say it

    def _ended_tap(self, e):
        pass

    # ---------------- keys
    def _send(self, data):
        """Never a restart: an Enter for a program that has just ended must not run it again."""
        if self.run.sess.alive:
            self.run.sess.write(data)
            self._wake()

    def _key(self, e):
        return None if self.over else super()._key(e)    # (None: the window's own keys: arrows, Enter, Back)

    def _grab_keys(self):
        if not self.over:
            super()._grab_keys()

    def handle_key(self, e):
        """Only asked once the program has ended: page through what it printed."""
        s = self.session()
        if e.keysym in ("Prior", "Next") and s is not None:
            s.scroll(-1 if e.keysym == "Prior" else 1)
            return True
        return False
