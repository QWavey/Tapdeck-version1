"""System → Check keys & sound: shows live whether Tapdeck receives key presses (and where they
go), what the terminal sessions are doing, and runs a sound test that names the player and its
error. For finding problems on the device that can't be reproduced elsewhere."""
import os
import tkinter as tk

from .ui import Button, ScrollArea


def keyboards(path="/proc/bus/input/devices"):
    """Names of input devices the kernel sees as keyboards (None when it can't be read)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            blocks = fh.read().split("\n\n")
    except OSError:
        return None
    names = []
    for b in blocks:
        lines = b.splitlines()
        name = next((l.split("=", 1)[1].strip().strip('"') for l in lines if l.startswith("N: Name=")), "")
        handlers = next((l for l in lines if l.startswith("H: Handlers=")), "")
        ev = next((l.split("=", 1)[1].strip() for l in lines if l.startswith("B: EV=")), "0")
        try:
            real = int(ev, 16) & 0x100002 == 0x100002          # EV_KEY + EV_REP: a real keyboard
        except ValueError:
            real = False
        if "kbd" in handlers and real:
            names.append(name or "(no name)")
    return names


class DiagPage:
    def __init__(self, app):
        self.app = app
        p = app.pal
        app.header("Check keys & sound")
        self.token = object()
        app._page_token = self.token
        body = app.body
        self.keys, self.count = [], 0
        tk.Label(body, text="If you have connected a keyboard, type on it now. Every key shows up here:"
                 if app.phone else "Type on the keyboard now. Every key Tapdeck receives shows up here:", bg=p["bg"],
                 fg=p["mut"], font=app.f_small, anchor="w").pack(fill="x", padx=12, pady=(4, 0))
        # a canvas that takes the keyboard, like the terminal does
        self.pad = tk.Canvas(body, height=48, bg=p["tile"], highlightthickness=2, highlightbackground=p["line"],
                             highlightcolor=p["acc"], takefocus=1)
        self.pad.pack(fill="x", padx=12, pady=4)
        self.pad.bind("<Key>", self._key)
        self.pad.bind("<ButtonPress-1>", lambda e: self._focus())
        row = tk.Frame(body, bg=p["bg"])         # (first: the buttons keep their place, the text scrolls)
        row.pack(fill="x", padx=12, pady=(0, 8), side="bottom")
        Button(row, p, "Test sound", icon="speaker", kind="primary", font=app.f_small, height=50, width=200,
               command=self._sound).pack(side="left", expand=True, fill="x", padx=(0, 6))
        Button(row, p, "Show terminal log", icon="doc", font=app.f_small, height=50, width=200,
               command=self._log).pack(side="left", expand=True, fill="x")
        area = ScrollArea(body, bg=p["bg"])
        area.pack(fill="both", expand=True, padx=12)
        self.info = tk.Label(area.inner, text="", bg=p["bg"], fg=p["fg"], font=app.f_small, anchor="nw", justify="left",
                             wraplength=app.wrap(590))
        self.info.pack(fill="x")
        self.sound_text = "Sound: not tested yet"
        kbs = ["PocketTerm keyboard (sample)"] if app.preview else keyboards()
        if kbs is None:
            self.sys_text = "Keyboards the system sees: can't tell"
        elif not kbs and app.phone:
            self.sys_text = "Keyboards the system sees: none. Tapdeck has its own on the screen."
        elif not kbs:
            self.sys_text = ("Keyboards the system sees: NONE. The keyboard isn't detected: press the reset "
                             "button on the back of the PocketTerm keyboard, or reconnect it.")
        else:
            self.sys_text = "Keyboards the system sees: " + ", ".join(kbs) + (
                " (if keys still don't arrive anywhere: reset button on the back)" if app.pi else "")
        self._draw()
        self._focus()
        self._tick()

    def _focus(self):
        try:
            self.pad.focus_force()
        except tk.TclError:
            pass

    def _key(self, e):
        if self.app.overlay is not None or self.app.cover.open():
            return None                          # a question is open: the keys are for that
        if e.keysym == "Escape" and self.keys[-1:] == ["Escape"]:
            self.app.root.after_idle(self.app.back)      # (every key is shown here: twice Esc leads out)
            return "break"
        self.keys = (self.keys + [e.keysym])[-12:]
        self.count += 1
        self._draw()
        return "break"

    def _draw(self):
        c = self.pad
        c.delete("all")
        c.create_text(10, 24, anchor="w", text=" ".join(self.keys) or "(no keys yet)",
                      fill=self.app.pal["fg" if self.keys else "mut"],
                      font=self.app.f_bold, tags="keys")
        if c.bbox("keys")[2] > c.winfo_width() - 10:        # the newest ones count
            c.itemconfigure("keys", anchor="e")
            c.coords("keys", c.winfo_width() - 10, 24)

    def _tick(self):
        app = self.app
        if app._page_token is not self.token or not self.info.winfo_exists():
            return
        try:
            focus = app.root.focus_get()
        except (tk.TclError, KeyError):
            focus = "?"
        lines = [f"Keys received: {self.count}" + ("  ← if this stays 0 while you type, the desktop has "
                                                         "the keyboard, not Tapdeck" if not self.keys and not app.phone else ""),
                 "Keyboard goes to: " + ("this page" if focus is self.pad else "the desktop, not Tapdeck" if focus is None
                                         else "another part of Tapdeck"),
                 " · ".join(f"{k}: {'yes' if v else 'no'}" for k, v in (
                     ("Stays on top", app.s["on_top"]), ("full screen", getattr(app, "_want_full", False)),
                     ("app in front", getattr(app, "_aside", False))))]
        for s in app.sessions:
            q = getattr(s, "_out", None)
            lines.append(f"Terminal '{s.title}': {'running' if s.alive else 'ended'} · keys waiting: "
                         f"{q.qsize() if q is not None else '-'} · output problems: {getattr(s, 'errors', 0)}")
        if not app.sessions:
            lines.append("Terminal: no session open")
        from . import term
        lines.append(f"Terminal engine: {'OK' if term.pyte else 'missing'}")
        lines.append(self.sys_text)
        lines.append(self.sound_text)
        text = "\n".join(lines)
        if text != self.info.cget("text"):
            self.info.configure(text=text)
        app.root.after(2000 if app.is_away() else 500, self._tick)

    def _sound(self):
        from . import sound
        self.sound_text = "Sound: testing…"

        def done(res):
            if isinstance(res, list):
                self.sound_text = "Sound: " + " | ".join(f"{n}: {'OK' if ok else 'failed'} ({m})" for n, ok, m in res)
            else:
                self.sound_text = f"Sound test error: {res}"
        if os.name == "nt":
            sound.play(self.app.s["tap_sound"] if self.app.s["tap_sound"] != "off" else "medium")
            self.sound_text = "Sound: played with Windows' player"
            return
        self.app.bg(sound.test, done)

    def _log(self):
        path = os.path.join(os.path.expanduser("~"), ".cache", "tapdeck", "terminal.log")
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()[-3000:].strip()
        except OSError:
            text = ""
        if not text:
            self.app.sheet("Terminal log", "No terminal problems were logged.", [], close_label="Close")
            return
        # like a sheet, but the text scrolls: a log is longer than the screen is high
        app, p = self.app, self.app.pal
        box = tk.Frame(app._open_overlay(), bg=p["tile"], padx=16, pady=14)
        tk.Label(box, text="Terminal log", bg=p["tile"], fg=p["fg"], font=app.f_title, anchor="w").pack(fill="x")
        area = ScrollArea(box, bg=p["tile"])
        area.pack(fill="x", pady=(4, 0))
        lbl = tk.Label(area.inner, text=text, bg=p["tile"], fg=p["mut"], font=app.f_small, anchor="w", justify="left",
                       wraplength=app.wrap(600))
        lbl.pack(fill="x")
        area.canvas.configure(height=min(lbl.winfo_reqheight(), app.root.winfo_height() - 170))
        Button(box, p, "Close", command=app.close_overlay, font=app.f_bold, height=56, width=400,
               bg=p["tile"]).pack(fill="x", pady=(8, 0))
        app._slide_in(box, relx=0, rely=1.0, relwidth=1, anchor="sw")
        box.update_idletasks()
        area.canvas.yview_moveto(1)                    # the newest entry is at the end
