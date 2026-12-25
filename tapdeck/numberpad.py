"""Numbers by touch: big digits, and − / + for one step up or down (hold them to go on)."""
import re
import tkinter as tk

from .keynav import type_into
from .ui import Button, Key, arm


def stepped(text, by):
    """The number one step on; "" starts at 0. Something that is no number (10M) keeps what follows it."""
    m = re.match(r"\s*(-?\d+)((?:\.\d+)?)(.*)$", text)
    if not m:
        return str(max(0, by)) if not text.strip() else text
    n = int(m[1]) + by
    if n < 0 and not m[1].startswith("-"):
        n = 0                              # below zero only when there is a minus already: a count has none
    return f"{n}{m[2]}{m[3]}"


class NumberPad:
    """Works like the text dialog: on_submit(text, dialog); as_text (optional) opens the full keyboard."""

    def __init__(self, app, title, prompt, on_submit, initial="", start="", validate=None, as_text=None, needed=False):
        self.app, self.on_submit, self.validate, self.needed = app, on_submit, validate, needed
        self.start = start                 # where − and + begin while the field is empty (the program's default)
        p = app.pal
        self.ov, ov, come = app.leaf(.62)
        top = tk.Frame(ov, bg=p["bar"])
        top.pack(fill="x", padx=10, pady=(8, 0))
        Button(top, p, "Cancel", command=app.close_overlay, font=app.f_bold, height=46, width=110, bg=p["bar"]).pack(side="left")
        tk.Label(top, text=title, bg=p["bar"], fg=p["fg"], font=app.f_bold).pack(side="left", padx=12)
        tk.Label(ov, text=prompt, bg=p["bar"], fg=p["mut"], font=app.f_small, anchor="w", justify="left",
                 wraplength=app.wrap(610)).pack(fill="x", padx=14, pady=(6, 2))
        row = tk.Frame(ov, bg=p["bar"])
        row.pack(fill="x", padx=12)
        self.var = tk.StringVar(value=initial)
        for text, by, side in (("−", -1, "left"), ("+", 1, "right")):
            Key(row, p, text, lambda by=by: self.step(by), sound="nav", repeat=True, font=app.f_title, height=58,
                width=96).pack(side=side)
        self.entry = tk.Entry(row, textvariable=self.var, font=app.f_title, bg=p["tile"], fg=p["fg"], justify="center",
                              insertbackground=p["acc"], relief="flat", highlightthickness=2, highlightcolor=p["acc"],
                              highlightbackground=p["line"])
        self.entry.pack(side="left", fill="both", expand=True, padx=8)
        self.msg = tk.Label(ov, text="", bg=p["bar"], fg="#f0524f", font=app.f_small, anchor="center")
        self.msg.pack(fill="x", padx=14)
        pad = tk.Frame(ov, bg=p["bar"])
        pad.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        for r, keys in enumerate(("123", "456", "789")):
            for c, k in enumerate(keys):
                self.put(pad, r, c, Key(pad, p, k, lambda k=k: self.key(k), font=app.f_title))
        self.put(pad, 0, 3, Key(pad, p, "⌫", lambda: self.key("\b"), sound="back", repeat=True, font=app.f_title))
        if as_text:
            self.put(pad, 1, 3, Key(pad, p, "abc", lambda: as_text(self.var.get()), sound="mod", now=False, font=app.f_bold))
        else:
            self.put(pad, 1, 3, Key(pad, p, "-", lambda: self.key("-"), font=app.f_title))
        self.put(pad, 3, 0, Key(pad, p, "Clear", lambda: self.var.set(""), sound="back", font=app.f_bold))
        self.put(pad, 3, 1, Key(pad, p, "0", lambda: self.key("0"), font=app.f_title))
        self.put(pad, 3, 2, Key(pad, p, ".", lambda: self.key("."), font=app.f_title))
        self.put(pad, 2, 3, Key(pad, p, "OK", self.submit, sound="enter", now=False, kind="primary", font=app.f_title), rows=2)
        for i in range(4):
            pad.columnconfigure(i, weight=1, uniform="k")
            pad.rowconfigure(i, weight=1, uniform="k")
        for seq in ("<Return>", "<KP_Enter>"):
            self.entry.bind(seq, lambda e: (self.submit(), "break")[1])
        self.entry.bind("<Escape>", lambda e: (app.close_overlay(), "break")[1])
        for seq, by in (("<Up>", 1), ("<Down>", -1)):
            self.entry.bind(seq, lambda e, by=by: (self.step(by), "break")[1])
        self.entry.focus_set()
        self.entry.icursor("end")
        arm(self.ov)
        come()

    @staticmethod
    def put(pad, r, c, key, rows=1):
        key.grid(row=r, column=c, rowspan=rows, sticky="nsew", padx=3, pady=3)

    def key(self, k):
        type_into(self.entry, k)
        self.msg.configure(text="")

    def step(self, by):
        self.var.set(stepped(self.var.get() or self.start, by))
        self.entry.icursor("end")

    def submit(self):
        text = self.var.get().strip()
        said = "Type a number" if self.needed and not text else self.validate(text) if self.validate and text else None
        if said:
            self.msg.configure(text=said)
            return
        self.on_submit(text, self)

    def close(self):
        if self.app.overlay is self.ov:
            self.app.close_overlay()
