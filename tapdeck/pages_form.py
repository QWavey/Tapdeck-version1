"""A touch form for any command-line program, made from its own help text (cliform.py), and the page
that lists programs and saved forms."""
import os
import shlex
import tkinter as tk
import tkinter.font as tkfont

from . import cliform, runs, scripts
from .keynav import type_into
from .numberpad import NumberPad
from .pages_files import held_backspace
from .pages_run import RunMixin
from .ui import Button, Expander, Keyboard, Pressable, Row, ScrollArea, Segmented, Spinner, SwitchRow, arm, draw_icon, switch_off, \
    round_rect
from . import anim

WARN = "#f2a200"
BATCH = 24                 # options drawn at once in the Advanced drawer ("Show more" adds the rest)
KEEP_LAST = 40             # programs whose last values are remembered


def _font(spec):
    """The font to measure with, kept on the window: it is gone together with it."""
    kept = tk._default_root.__dict__.setdefault("_form_fonts", {})
    if spec not in kept:
        kept[spec] = tkfont.Font(font=spec)
    return kept[spec]


def _measure(spec):
    """Width of a text. (The window is named, or Tk takes a text like "-d" for its own option -displayof.)"""
    f = _font(spec)
    return lambda text: f.measure(text, displayof=tk._default_root)


def cut(text, font, width):
    """`text` shortened with … so that it is at most `width` px wide."""
    f = _measure(font)
    if f(text) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if f(text[:mid] + "…") <= width else (lo, mid - 1)
    return text[:lo].rstrip() + "…"


def wrap(text, font, width, lines=2):
    """At most `lines` lines; the last one ends in … when there is more."""
    f, out, words = _measure(font), [], text.split()
    while words and len(out) < lines - 1:
        n = 1
        while n < len(words) and f(" ".join(words[:n + 1])) <= width:
            n += 1
        out.append(cut(" ".join(words[:n]), font, width))
        words = words[n:]
    return out + ([cut(" ".join(words), font, width)] if words else [])


def row_height(app, sub):
    """A Row (ui.py) with two lines puts them at 38 % and 70 % of its height: large text needs a higher one."""
    if not sub:
        return 56
    return max(62, round((_font(app.f_bold).metrics("linespace") + _font(app.f_small).metrics("linespace")) / 2 / 0.32) + 2)


class Field(Pressable):
    """One option or argument: name, what it does (two lines), and its value or a switch on the right.
    A single canvas each, so that forms with a hundred options stay quick on the Pi."""

    def __init__(self, master, app, title, sub, value, command, on_long=None, switch=False, width=600):
        self.app, self.pal = app, app.pal
        self.title, self.value, self.switch, self.needed = title, value, switch, False
        self.lines = wrap(sub, app.f_small, width - (100 if switch else 210)) if sub else []
        line = _font(app.f_small).metrics("linespace")
        height = max(56, 20 + _font(app.f_bold).metrics("linespace") + line * len(self.lines))
        super().__init__(master, command=command, on_long=on_long, width=width, height=height)

    def show(self, value, needed=False):
        self.value, self.needed = value, needed
        self.redraw()

    def draw(self, pressed):
        p, a = self.pal, self.app
        w, h, k = self.winfo_width(), self.winfo_height(), self.press_t
        round_rect(self, 0, 2, w, h - 2, 12, fill=anim.mix(p["tile"], p["tile2"], k),
                   outline=p["acc"] if k > 0.5 else "", width=1)
        right = 86 if self.switch else 190
        head, line = _font(a.f_bold).metrics("linespace"), _font(a.f_small).metrics("linespace")
        y = (h - head - line * len(self.lines)) / 2
        self.create_text(14, y, text=cut(self.title, a.f_bold, w - right - 24), anchor="nw", fill=p["fg"], font=a.f_bold)
        for i, text in enumerate(self.lines):
            self.create_text(14, y + head + i * line, text=text, anchor="nw", fill=p["mut"], font=a.f_small)
        if self.switch:
            on = bool(self.value)
            x, t = w - 78, h / 2 - 18
            round_rect(self, x, t, x + 64, t + 36, 18, fill=p["acc"] if on else switch_off(p), outline="")
            self.create_oval(x + (32 if on else 4), t + 4, x + (60 if on else 32), t + 32, fill="#ffffff", outline="")
            return
        text = self.value or ("needed" if self.needed else "")
        self.create_text(w - 34, h / 2, text=cut(text, a.f_small, right - 40), anchor="e", font=a.f_small,
                         fill=WARN if self.needed and not self.value else p["ink"])
        draw_icon(self, "chev", w - 29, (h - 18) / 2, 18, p["mut"])


def pick(app, title, items, sub=""):
    """A list to choose from over the page: items = [(label, text below, fn)]."""
    p, ov = app.pal, app._open_overlay()
    top = tk.Frame(ov, bg=p["bar"])
    top.pack(fill="x", padx=12, pady=(10, 4))
    Button(top, p, "Cancel", command=app.close_overlay, font=app.f_bold, height=48, width=110, bg=p["bar"]).pack(side="right")
    tk.Label(top, text=cut(title, app.f_title, app.wrap(470)), bg=p["bar"], fg=p["fg"], font=app.f_title, anchor="w").pack(side="left")
    area = ScrollArea(ov, bg=p["bar"])
    area.pack(fill="both", expand=True, padx=10, pady=(0, 8))
    if sub:                                         # (in the list: a long text must not push the choices away)
        tk.Label(area.inner, text=sub, bg=p["bar"], fg=p["mut"], font=app.f_small, anchor="w", justify="left",
                 wraplength=app.wrap(600)).pack(fill="x", padx=4, pady=(0, 4))
    for label, below, fn in items:
        Row(area.inner, p, cut(label, app.f_bold, app.wrap(540)), cut(below, app.f_small, app.wrap(540)) if below else "", icon=None,
            font=app.f_bold, small=app.f_small, height=62 if below else 54, width=600, chevron=False, bg=p["bar"],
            command=lambda fn=fn: (app.close_overlay(), fn())).pack(fill="x")
    arm(ov)


def naming(o):
    """(title, text below) for an option."""
    name = cliform.label(o)
    names = "  ".join(o["names"]) + (f"  {o['meta']}" if o["meta"] and len(o["meta"]) < 24 else "")
    if o["help"] and name in o["names"]:            # only a letter ("-A"): what it does is the better title
        return o["help"][:1].upper() + o["help"][1:], names
    if o["help"] and name.lower() != o["names"][0]:
        return name, f"{o['names'][0]} · {o['help']}"
    return name, o["help"] or names


def describe(a):
    """What an argument is, for the line below its name."""
    if a["help"]:
        return a["help"]
    if a["repeat"]:
        return {"file": "one or more files or folders", "folder": "one or more folders"}.get(a["kind"], "one or more")
    return {"file": "a file or folder", "folder": "a folder", "number": "a number", "iface": "a network interface",
            "words": "typed as in a terminal"}.get(a["kind"], "")


class FormPage:
    """The form of one program (or of one of its subcommands). What is typed in lives in
    app.form_state, because choosing a file leaves this page for a moment."""
    area = None

    def __init__(self, app, tool, sub=(), saved=None, plain=False):
        self.app, self.tool, self.sub, self.saved = app, tool, list(sub), saved
        self.plain = plain or bool(saved)       # what was saved is a form, never the list of subcommands
        self.key = (tool, tuple(sub), saved, plain)
        self.st = app.form_state.setdefault(self.key, {"info": None, "values": None, "root": False, "cwd": "",
                                                       "open": False, "scroll": 0.0})
        self.fields, self.segs, self.filter = {}, {}, ""
        self.body = app.body
        self.head()
        if self.st["info"]:
            self.render()
        else:
            self.wait()

    # ---------------- frame
    def name(self):
        return " ".join([os.path.basename(self.tool)] + self.sub)

    def is_script(self):
        return self.app.is_script(self.tool)

    def last_key(self):
        """Its last values are kept under this name. (A script with its folder: it could be called like a program.)"""
        return self.tool if self.is_script() else self.name()

    def title(self):
        info = self.st["info"]
        name = info["spec"]["name"] if self.is_script() and info and info["spec"] else self.name()
        return f"{self.saved} · {name}" if self.saved else name

    def load(self):
        return scripts.info(self.tool) if self.is_script() else self.app.cli.load(self.tool, self.sub)

    def head(self):
        app, p = self.app, self.app.pal
        top = tk.Frame(self.body, bg=p["bg"])
        top.pack(fill="x", padx=12, pady=(8, 4))
        self.tools = tk.Frame(top, bg=p["bg"])
        self.tools.pack(side="right")
        self.title_lbl = tk.Label(top, bg=p["bg"], fg=p["fg"], font=app.f_title, anchor="w")
        self.title_lbl.pack(side="left", padx=(4, 0))
        self.show_title()

    def show_title(self, room=310):
        self.title_lbl.configure(text=cut(self.title(), self.app.f_title, self.app.wrap(room)))

    def wait(self):
        app, p = self.app, self.app.pal
        box = tk.Frame(self.body, bg=p["bg"])
        box.pack(expand=True)
        spin = Spinner(box, p)
        spin.pack(pady=(0, 10))
        tk.Label(box, text=f"Reading what {self.name()} says about itself…", bg=p["bg"], fg=p["mut"],
                 font=app.f_body).pack()

        def done(info):
            if not box.winfo_exists():
                return
            if not isinstance(info, dict):          # the worker failed: its message becomes the reason
                info = cliform.make(self.tool, self.sub, {"text": "", "short": "", "why": "Its help could not be read: "
                                                          + str(info[1] if isinstance(info, tuple) else info)[:120]})
            self.st["info"] = info
            spin.stop()
            box.destroy()
            self.render()
        from .app import SLIDE_MS
        delay = SLIDE_MS + 30 if app.sliding_in else 0      # building the form would make the slide stutter
        app.bg(self.load,
               lambda info: app.root.after(delay, done, info))

    def values(self):
        return self.st["values"]

    def start_values(self):
        """The saved form, or what was used last time."""
        s = self.app.s
        if self.saved:
            f = next((x for x in s["forms"] if x.get("name") == self.saved), {})
            self.st.update(root=bool(f.get("root")), cwd=str(f.get("cwd") or ""))
        else:
            f = s["form_last"].get(self.last_key(), {})
            self.st["cwd"] = str(f.get("cwd") or "")
        vals = f.get("values")
        return dict(vals) if isinstance(vals, dict) else {}

    def yes_ids(self):
        """A script's yes/no questions that start with yes. For these a No is stored as "no": a missing answer
        means that it was never given."""
        spec = self.st["info"]["spec"] if self.is_script() else None
        return [a["id"] for a in spec["usages"][0]["args"] if a.get("on")] if spec else []

    def ready_values(self):
        """The values to start with, when there are none yet; and what a script answers with yes by itself."""
        if self.st["values"] is None:
            self.st["values"] = self.start_values()
        for key in self.yes_ids():
            self.st["values"].setdefault(key, True)

    def render(self):
        app, p, info = self.app, self.app.pal, self.st["info"]
        for w in self.body.winfo_children()[1:]:
            w.destroy()
        for w in self.tools.winfo_children():
            w.destroy()
        self.fields, self.segs = {}, {}
        self.ready_values()
        self.spec = spec = info["spec"]
        listing = bool(spec and spec["subs"] and not self.plain)
        icons = [("dots", self.menu)]
        if spec and not listing:
            Button(self.tools, p, "Guided", command=lambda: self.switch_mode("guided"), font=app.f_small, height=48,
                   width=80).pack(side="left")
        if not listing:
            icons.insert(0, ("star", self.save))
        if listing or (spec and len(spec["opts"]) > 8):
            icons.insert(0, ("search", self.ask_filter))
        for icon, fn in icons:
            b = Button(self.tools, p, "", command=fn, font=app.f_bold, height=48, width=56)
            b.draw = lambda pressed, b=b, icon=icon: self._icon(b, icon, pressed)
            b.name = icon
            b.pack(side="left", padx=(6, 0))
        if not listing:
            self.footer()
        self.filter_lbl = tk.Label(self.body, text="", bg=p["bg"], fg=p["ink"], font=app.f_bold, anchor="w")
        self.area = app.scroll()
        if listing:
            self.fill_subs()
        elif spec:
            self.fill()
        else:
            self.fill_simple()
        if self.st["scroll"]:
            def back_to(y=self.st["scroll"]):
                if self.area.winfo_exists():
                    self.area.update_idletasks()
                    self.area.canvas.yview_moveto(y)
            app.root.after_idle(back_to)
            self.st["scroll"] = 0.0
        self.update()
        self.run_if_asked()

    def run_if_asked(self):
        """"Run again" in the results: the form opens with the old values and starts by itself."""
        if self.st.pop("again", None):
            self.app.root.after(50, lambda: self.app.current_page is self and self.run())

    def _icon(self, b, icon, pressed):
        p, w, h = self.app.pal, b.winfo_width(), b.winfo_height()
        round_rect(b, 0, 0, w, h, 14, fill=p["acc"] if pressed else p["tile2"], outline="")
        draw_icon(b, icon, (w - 24) / 2, (h - 24) / 2, 24, p["on_acc"] if pressed else p["fg"])

    def footer(self):
        app, p = self.app, self.app.pal
        bar = tk.Frame(self.body, bg=p["bg"])
        bar.pack(side="bottom", fill="x", padx=12, pady=(4, 8))
        self.run_btn = Button(bar, p, "Run", icon="term", kind="primary", command=self.run, font=app.f_bold,
                              height=56, width=120)
        self.run_btn.pack(side="right", padx=(8, 0))
        self.mono = ("DejaVu Sans Mono", app.f_small[1])
        self.line = tk.Label(bar, bg=p["tile"], fg=p["fg"], font=self.mono, anchor="w", justify="left", padx=10, height=2)
        self.line.pack(side="left", fill="both", expand=True)
        self.line.bind("<ButtonRelease-1>", lambda e: self.show_command())

    # ---------------- the command
    def command(self, hide=True):
        """The line that runs. Raises ValueError when a quote is not closed."""
        return runs.command_line(self.tool, self.spec, self.values(), self.st["root"], self.st["cwd"], hide, self.sub)

    def update(self):
        """Something changed: the command line, and which fields still need a value."""
        need = set(cliform.missing(self.spec, self.values(), ids=True)) if self.spec else ()
        vals = dict(self.fixed(), **self.values())
        for fid, (field, what, _) in self.fields.items():
            if field.winfo_exists():
                field.show(self.shown(what, vals.get(fid)), fid in need)
        for oid, (seg, words) in self.segs.items():
            if seg.winfo_exists():
                seg.set_value(vals.get(oid) if vals.get(oid) in words else "")
        if getattr(self, "line", None) is not None and self.line.winfo_exists():
            try:
                text, col = self.command(), self.app.pal["fg"]
            except ValueError as exc:
                text, col = str(exc), WARN
            self.line.configure(fg=col, text="\n".join(self._two_lines(text)))

    def fixed(self):
        """Options that belong to the chosen way to use it: {id: value, or None = must be filled in}."""
        if not self.spec:
            return {}
        us = self.spec["usages"]
        return us[min(int(self.values().get(cliform.USAGE) or 0), len(us) - 1)]["set"]

    def _two_lines(self, text, width=460):
        width, f = self.app.wrap(width), _font(self.mono)
        per = max(10, width // max(1, f.measure("m")))
        if len(text) > 2 * per:                     # the program and what was set last stay visible
            text = text[:per] + "…" + text[-(per - 1):]
        return [text[i:i + per] for i in range(0, len(text), per)][:2]

    def show_command(self):
        try:
            text = self.command()
        except ValueError as exc:
            self.app.toast(str(exc))
            return
        self.app.sheet("Command", text, [("Copy", "normal", self.copy), ("Run", "primary", self.run)], close_label="Close")

    def copy(self):
        app = self.app
        try:
            app.root.clipboard_clear()
            app.root.clipboard_append(self.command(hide=False))
            app.toast("Command copied")
        except (ValueError, tk.TclError) as exc:
            app.toast(str(exc))

    def run(self, sure=False):
        app = self.app
        miss = cliform.missing(self.spec, self.values()) if self.spec else []
        if miss and not sure:
            app.confirm("Something is still empty", f"{self.name()} needs: {', '.join(miss)}.", "Run anyway",
                        lambda: self.run(True))
            return
        try:
            self.command(hide=False)
        except ValueError as exc:
            app.toast(str(exc))
            return
        if self.is_script() and self.spec and not app.script_ready(self.spec, self.run_now):
            return
        self.run_now()

    def run_now(self):
        self.remember()
        self.st["step"] = "card"
        self.app.form_start({"title": self.saved or (self.title() if self.is_script() else self.name()), "tool": self.tool,
                             "sub": self.sub, "saved": self.saved, "plain": self.plain, "spec": self.spec,
                             "values": dict(self.values()), "root": self.st["root"], "cwd": self.st["cwd"]})

    def on_back(self):
        """After "More options" on the card: Back leads to the card again, with everything filled in."""
        if not self.st.pop("from_card", None):
            return False
        self.st.update(mode="guided", step="card", edit=None, scroll=0.0)
        self.app.refresh()
        return True

    def switch_mode(self, mode):
        """Step by step or all options at once; remembered for this program."""
        self.st.update(mode=mode, scroll=0.0, from_card=False)
        self.app.s.set("form_mode", dict({k: v for k, v in self.app.s["form_mode"].items() if k != self.tool},
                                         **({self.tool: mode} if mode == "all" else {})))
        self.app.refresh()

    def remember(self):
        last = {k: v for k, v in self.app.s["form_last"].items() if k != self.last_key()}
        last[self.last_key()] = {"values": cliform.without_secrets(self.spec, self.values()), "cwd": self.st["cwd"],
                                 "tool": self.tool, "sub": self.sub, "plain": self.plain,
                                 **({"title": self.title()} if self.is_script() else {})}
        self.app.s.set("form_last", dict(list(last.items())[-KEEP_LAST:]))

    # ---------------- what is on the page
    def text(self, parent, text, col="mut", font=None, **pack):
        app, p = self.app, self.app.pal
        lab = tk.Label(parent, text=text, bg=p["bg"], fg=p.get(col, col), font=font or app.f_small, anchor="w",
                       justify="left", wraplength=app.wrap(590))
        lab.pack(fill="x", padx=4, pady=pack.get("pady", (2, 4)))
        return lab

    def fill_subs(self):
        """git, ip, apt …: first what to do, then that one's own form."""
        app, p, f, spec = self.app, self.app.pal, self.area.inner, self.spec
        for w in f.winfo_children():
            w.destroy()
        t = self.filter.lower()
        subs = [s for s in spec["subs"] if not t or t in s[0].lower() or t in s[1].lower()]
        if not t:
            self.text(f, (spec["about"] + ".\n" if spec["about"] else "") + "What should it do?")
        for name, text in subs:
            Row(f, p, name, cut(text, app.f_small, app.wrap(510)), icon="term", font=app.f_bold, small=app.f_small,
                height=60 if text else 52,
                width=600, command=lambda n=name: app.open_form(self.tool, self.sub + [n])).pack(fill="x")
        if not subs:
            self.text(f, "Nothing here matches.", font=app.f_body)
        if not t:
            Row(f, p, "Something else", f"options of {self.name()} itself, or a command that is not listed", icon="form",
                font=app.f_bold, small=app.f_small, height=60, width=600,
                command=lambda: app.open_form(self.tool, self.sub, plain=True)).pack(fill="x", pady=(8, 4))

    def fill(self):
        app, p, f, spec = self.app, self.app.pal, self.area.inner, self.spec
        for w in f.winfo_children():
            w.destroy()
        self.fields, self.segs = {}, {}
        vals = self.values()
        usage = min(int(vals.get(cliform.USAGE) or 0), len(spec["usages"]) - 1)
        args, main, rest = cliform.arrange(spec, usage, vals, self.st["info"]["short"])
        if self.filter:
            t = self.filter.lower()
            hits = [o for o in main + rest if t in " ".join(o["names"] + [o["help"], o["meta"]]).lower()]
            hits.sort(key=lambda o: not any(t in n.lower() for n in o["names"]))
            for o in hits[:60]:
                self.option(f, o)
            if len(hits) != 1:
                self.text(f, f"{len(hits)} options match." if hits else "No option matches.")
            self.update()
            return
        if spec["about"]:
            self.text(f, spec["about"] + ".")
        if len(spec["usages"]) > 1:
            Field(f, app, "Way to use it", spec["usages"][usage]["line"], f"{usage + 1} of {len(spec['usages'])}",
                  self.pick_usage).pack(fill="x")
        for a in args:
            self.argument(f, a)
        self.free = not args and not spec["usages"][usage]["line"]
        if self.free:                       # no usage line: it can't be known what belongs behind the options
            self.extra(f)
        for o in main:
            self.option(f, o, inline=True)
        SwitchRow(f, p, "Run as root", "sudo asks for your password in the terminal", self.st["root"], self.set_root,
                  font=app.f_bold, small=app.f_small).pack(fill="x", pady=(6, 2))
        self.drawer = Expander(f, p, "Advanced", lambda body: self.advanced(body, rest), font=app.f_bold, small=app.f_small,
                               sub=f"{len(rest)} more options" if rest else "folder, more arguments",
                               open_=self.st["open"] or (len(args) + len(main) < 3 and bool(rest)))
        self.drawer.pack(fill="x", pady=(4, 10))
        self.update()                       # the fields are made empty: this writes their values

    def fill_simple(self):
        """The help can't be understood: say so, and offer a line to type in."""
        app, p, f, info = self.app, self.app.pal, self.area.inner, self.st["info"]
        self.text(f, f"No form for {self.name()}: {info['why']}", col="fg", font=app.f_body, pady=(4, 2))
        self.text(f, "You can still type what should follow the program's name.")
        self.extra(f)
        SwitchRow(f, p, "Run as root", "sudo asks for your password in the terminal", self.st["root"], self.set_root,
                  font=app.f_bold, small=app.f_small).pack(fill="x", pady=(6, 6))
        if info["text"].strip():
            self.text(f, "What it printed:")
            self.help_text(f)

    def help_text(self, parent, lines=300):
        p, text = self.app.pal, self.st["info"]["text"].strip("\n").split("\n")
        shown = "\n".join(text[:lines]) + (f"\n… {len(text) - lines} more lines" if len(text) > lines else "")
        tk.Label(parent, text=shown, bg=p["tile"], fg=p["fg"], font=("DejaVu Sans Mono", self.app.f_small[1]), anchor="w",
                 justify="left", wraplength=self.app.wrap(580), padx=10, pady=8).pack(fill="x", pady=(0, 10))

    def advanced(self, body, rest):
        app, p = self.app, self.app.pal
        tail = tk.Frame(body, bg=p["bg"])
        tail.pack(side="bottom", fill="x", pady=(8, 0))
        cwd = Field(tail, app, "Working folder", "where the program runs; empty = your home folder",
                    os.path.basename(self.st["cwd"].rstrip("/\\")) or self.st["cwd"], self.ask_cwd)
        cwd.pack(fill="x")
        if not self.free:
            self.extra(tail)
        state = {"i": 0, "group": None}

        def more(n):
            if state.get("btn"):
                state["btn"].destroy()
            for o in rest[state["i"]:state["i"] + n]:
                if o["group"] != state["group"]:
                    state["group"] = o["group"]
                    if o["group"]:
                        app._section(body, cut(o["group"], app.f_small, app.wrap(580)))
                self.option(body, o)
            state["i"] += n
            left = len(rest) - state["i"]
            if left > 0:
                state["btn"] = Button(body, p, f"Show more ({left})", command=lambda: (more(BATCH * 2), self.update()),
                                      font=app.f_small, height=50, width=300)
                state["btn"].pack(fill="x", pady=4)
        more(BATCH)
        self.update()

    def extra(self, parent):
        what = {"kind": "words", "meta": "", "repeat": False, "help": "typed as in a terminal, added at the end"}
        f = Field(parent, self.app, "More arguments", what["help"], "", lambda: self.ask_value(cliform.EXTRA, what, "More arguments"))
        f.pack(fill="x")
        self.fields[cliform.EXTRA] = (f, what, "More arguments")

    def argument(self, parent, a):
        help_ = describe(a)
        if a.get("question"):                       # a script: its own words
            self._field(parent, a, a["question"], a["name"])
            return
        self._field(parent, a, a["name"], help_ + ("" if a["required"] else " (optional)" if help_ else "optional"))

    def option(self, parent, o, inline=False):
        name, sub = naming(o)
        few = [c for c in o["choices"]] if inline and o["kind"] == "choice" and not o["maybe"] and not o["repeat"] else []
        self._field(parent, o, name, sub)
        if few and len(few) < 5 and sum(map(len, few)) < 34:
            seg = Segmented(parent, self.app.pal, [("", "off")] + [(c, c) for c in few], "",
                            lambda v: self.set(o["id"], v), font=self.app.f_small, height=46)
            seg.pack(fill="x", pady=(0, 6))
            self.segs[o["id"]] = (seg, few)

    def _field(self, parent, what, name, sub):
        switch = what["kind"] == "switch" and not what["repeat"]
        f = Field(parent, self.app, name, sub, "", lambda: self.tap(what, name), on_long=lambda: self.explain(what, name),
                  switch=switch)
        f.pack(fill="x")
        self.fields[what["id"]] = (f, what, name)

    @staticmethod
    def shown(what, v):
        """A value as it appears on the right of its field."""
        if what["kind"] == "switch":
            v = None if v == "no" else v
            return (f"{int(v)} ×" if v else "off") if what["repeat"] else bool(v)
        if v in (None, "", [], False):
            return f"({what['default']})" if what.get("default") and len(what["default"]) < 20 else ""
        if v is True:
            return "on"
        if what.get("secret"):
            return "•••"
        items = v if isinstance(v, list) else [v]
        if len(items) > 1:
            return f"{len(items)} values" if what["kind"] not in ("file", "folder") else f"{len(items)} files"
        text = str(items[0])
        if not text.strip():
            return f"'{text}'"                      # a space: the field must not look empty
        return os.path.basename(text.rstrip("/\\")) or text if what["kind"] in ("file", "folder") else text

    # ---------------- changing values
    def set(self, key, value):
        if key in self.yes_ids() and (value is None or value is False):
            value = "no" if value is False else True        # (None: cleared, so as the script has it)
        if value in (None, "", [], False):
            self.values().pop(key, None)
        else:
            self.values()[key] = value
        self.update()

    def set_root(self, on):
        self.st["root"] = on
        self.update()

    def tap(self, what, name):
        key, kind, cur = what["id"], what["kind"], self.values().get(what["id"])
        if kind == "switch":
            if self.fixed().get(key):
                self.app.toast("Belongs to the chosen way to use it")
            elif what["repeat"]:
                self.set(key, (int(0 if cur in (None, "no") else cur) + 1) % 4)
            else:
                self.set(key, not (cur and cur != "no"))
        elif kind in ("choice", "iface"):
            self.choose(what, name)
        elif kind in ("file", "folder"):
            self.ask_file(what, name)
        elif what.get("maybe"):
            pick(self.app, name, [("Off", "", lambda: self.set(key, None)),
                                  ("On", "without a value", lambda: self.set(key, True)),
                                  ("With a value…", what["meta"], lambda: self.ask_value(key, what, name))], what["help"][:200])
        else:
            self.ask_value(key, what, name)

    def choose(self, what, name):
        key = what["id"]
        words = what["choices"] if what["kind"] == "choice" else self.app.cli.interfaces()
        note = self.app.cli.interface_note if what["kind"] == "iface" else lambda w: ""
        items = [("Not set", f"default: {what['default']}" if what["default"] else "", lambda: self.set(key, None))]
        if what.get("maybe"):
            items.append(("On", "without a value", lambda: self.set(key, True)))
        items += [(w, note(w), lambda w=w: self.set(key, [w] if what["repeat"] else w)) for w in words]
        items.append(("Type something else…", "", lambda: self.ask_value(key, what, name)))
        pick(self.app, name, items, what["help"][:200])

    def ask_value(self, key, what, name, typed=None, keyboard=False):
        """Tapdeck's keyboard for a text; several values are typed one after another, as in a terminal.
        typed: what was typed already on the real keyboard. keyboard: letters, also for a number."""
        app, cur, words = self.app, self.values().get(key), what["kind"] == "words"
        many = not words and (what["repeat"] or bool(what.get("many")))      # (words stay as typed: build() splits them)
        secret = bool(what.get("secret"))
        start = (shlex.join(map(str, cur)) if isinstance(cur, list) else str(cur)) if cur not in (None, True) and not secret else ""
        start = start if typed is None else typed
        hint = what["help"] or what.get("meta", "")
        if what["kind"] == "number" and not many and not keyboard:
            NumberPad(app, cut(name, app.f_bold, app.wrap(460)), "\n".join(wrap(hint, app.f_small, app.wrap(600))),
                      lambda text, dlg: (dlg.close(), self.set(key, text)), initial=start, start=what["default"],
                      as_text=lambda text: self.ask_value(key, what, name, typed=text, keyboard=True))
            return
        if many or words:
            hint = "Several: put spaces between them, \"quotes\" around one with spaces. " + hint

        def check(text):
            if not many and not words:
                return None
            try:
                shlex.split(text)
            except ValueError:
                return "A quote is not closed"
            return None

        def done(text, dlg):
            dlg.close()
            as_is = secret or what["kind"] == "text" and not text.strip()      # a space alone is a value (cut -d ' ')
            self.set(key, shlex.split(text) if many else text if as_is else text.strip())
        app.ask_text(cut(name, app.f_bold, app.wrap(380)), cut(hint, app.f_small, app.wrap(600)), done, secret=secret,
                     initial=start, validate=check)
        if app.overlay is not None:
            arm(app.overlay)                        # the keys lie where the button was

    def ask_file(self, what, name):
        key, cur = what["id"], self.values().get(what["id"])
        many = what["repeat"] or bool(what.get("many"))
        if not cur:
            if what.get("maybe"):
                pick(self.app, name, [("On", "without a value", lambda: self.set(key, True)),
                                      ("Choose…", what["meta"], lambda: self.browse(key, what, name))], what["help"][:200])
            else:
                self.browse(key, what, name)
            return
        have = [] if cur is True else cur if isinstance(cur, list) else [cur]
        acts = [("Add another…" if many else "Choose another…", "", lambda: self.browse(key, what, name)),
                ("Type or edit…", "", lambda: self.ask_value(key, what, name))]
        for i, path in enumerate(have):
            acts.append((f"Remove {os.path.basename(str(path)) or path}", str(path),
                         lambda i=i: self.set(key, have[:i] + have[i + 1:])))
        if len(have) != 1:
            acts.append(("Remove all", "", lambda: self.set(key, None)))
        pick(self.app, name, acts)

    def browse(self, key, what, name):
        many = what["repeat"] or bool(what.get("many"))

        def done(path):
            cur = self.values().get(key)
            if many:
                have = cur if isinstance(cur, list) else [cur] if cur and cur is not True else []
                self.set_quiet(key, have + [path])
            else:
                self.set_quiet(key, path)
        # (typing: on the page that is there by then, this one is gone)
        self.go_files(name, what["kind"], done, lambda: self.app.current_page.ask_value(key, what, name))

    def set_quiet(self, key, value):
        self.st["values"][key] = value

    def go_files(self, name, kind, done, typed=None):
        """The Files page as a picker; afterwards this page comes back as it was."""
        app = self.app
        self.st["open"] = bool(getattr(self, "drawer", None) and self.drawer.winfo_exists() and self.drawer.is_open)
        self.st["scroll"] = self.area.canvas.yview()[0] if self.area is not None and self.area.winfo_exists() else 0.0
        depth = len(app.stack)

        def back(path, type_it=False):
            if path is not None:
                self.st["dir"] = path if os.path.isdir(path) else os.path.dirname(path)
                done(path)
            del app.stack[depth:]
            page, kw = app.stack[-1]
            app.go(page, push=False, direction=-1, **kw)
            if type_it and hasattr(app.current_page, "ask_value"):
                typed()
        app.go("files", path=self.st.get("dir") or None,
               pick={"title": name, "want": kind, "done": back, "type": typed is not None})

    def ask_cwd(self):
        if self.st["cwd"]:
            pick(self.app, "Working folder", [
                ("Choose another…", "", self.browse_cwd),
                ("Your home folder", "the usual place", lambda: (self.st.update(cwd="", open=True), self.app.refresh()))], self.st["cwd"])
        else:
            self.browse_cwd()

    def browse_cwd(self):
        self.go_files("Working folder", "folder", lambda path: self.st.update(cwd=path))

    def pick_usage(self):
        def use(i):
            self.set(cliform.USAGE, i)
            self.fill()
        pick(self.app, "Way to use it", [(u["line"], "", lambda i=i: use(i)) for i, u in enumerate(self.spec["usages"])],
             "The program can be called in these ways. The form follows the one you choose.")

    def explain(self, what, name):
        """Hold a field: its whole description, and what else can be done with it."""
        acts = []
        if what.get("neg") and what["kind"] == "switch" and not what["repeat"]:     # (with a value: empty is "not used")
            acts.append((f"Use {what['neg']}", "normal", lambda: self.set(what["id"], "no")))
        if self.values().get(what["id"]):
            acts.append(("Clear", "normal", lambda: self.set(what["id"], None)))
        # as many lines as fit above the buttons: the sheet grows upwards and can't be scrolled
        app = self.app
        room = app.root.winfo_height() - 104 - _font(app.f_title).metrics("linespace") - 66 * len(acts)
        most = max(3, min(40 if app.tall() else 14, room // _font(app.f_body).metrics("linespace")))
        first = wrap("  ".join(what.get("names", [])) + ("  " + what["meta"] if what.get("meta") else ""), app.f_body, app.wrap(580))
        last = wrap(f"Default: {what['default']}", app.f_body, app.wrap(580), 1) if what["default"] else []
        lines = first + wrap(what["help"], app.f_body, app.wrap(580), max(1, most - len(first) - len(last))) + last
        app.sheet(cut(name, app.f_title, app.wrap(560)), "\n".join(lines), acts, close_label="Close")

    # ---------------- searching
    def handle_key(self, e):
        """Typing looks for an option; Backspace deletes, Esc clears. False = not handled."""
        if not self.st["info"] or not self.spec:
            return False
        if e.keysym == "BackSpace" and held_backspace(self, e, bool(self.filter)) and not self.filter:
            return True                          # held to clear the search: not Back, that would lose the form
        if e.keysym == "BackSpace" and self.filter:
            self.set_filter(self.filter[:-1])
        elif e.keysym == "Escape" and self.filter:
            self.set_filter("")
        elif e.char and len(e.char) == 1 and e.char.isprintable() and not (e.state & 0x4) and (self.filter or e.char != " "):
            self.set_filter(self.filter + e.char)
        else:
            return False
        return True

    def ask_filter(self):
        if self.filter:
            self.set_filter("")
            return
        self.app.ask_text("Search", "A word from the option's name or description", lambda t, d: (d.close(), self.set_filter(t.strip())),
                          ok_label="Search")

    def set_filter(self, text):
        self.filter = text
        if text:
            self.filter_lbl.configure(text=f"Search: {text}   (tap here to end)")
            self.filter_lbl.bind("<ButtonRelease-1>", lambda e: self.set_filter(""))
            if not self.filter_lbl.winfo_ismapped():
                self.filter_lbl.pack(fill="x", padx=14, pady=(0, 4), before=self.area)
        else:
            self.filter_lbl.pack_forget()
        self.fill_subs() if self.spec["subs"] and not self.plain else self.fill()
        self.area.scroll_top()

    # ---------------- menu, saving
    def menu(self):
        acts = [("Read the help text", "normal", self.read_help)]
        if self.values() or self.st["root"] or self.st["cwd"]:
            acts.append(("Empty the form", "normal", self.clear))
        if self.saved:
            acts.append(("Delete this saved form", "danger", self.delete))
        acts.append(("All command forms", "normal", lambda: self.app.go("forms")))
        self.app.sheet(self.name(), self.st["info"]["why"] or "", acts, close_label="Close")

    def delete(self):
        self.app.forget_form(self.saved)
        self.st.update(step=0, edit=None, from_card=False)      # Back has to leave the page, not go a question back
        self.app.back()

    def clear(self):
        self.st.update(values={}, root=False, cwd="", saved_as=None)       # (a new one: not the form saved before)
        self.filter = ""                        # its label is made anew too
        self.render()

    def read_help(self):
        app, p = self.app, self.app.pal
        if not self.st["info"]["text"].strip():
            app.toast("It printed nothing")
            return
        ov = app._open_overlay()
        top = tk.Frame(ov, bg=p["bar"])
        top.pack(fill="x", padx=12, pady=(10, 4))
        Button(top, p, "Close", command=app.close_overlay, font=app.f_bold, height=48, width=110, bg=p["bar"]).pack(side="right")
        tk.Label(top, text=self.name(), bg=p["bar"], fg=p["fg"], font=app.f_title).pack(side="left")
        area = ScrollArea(ov, bg=p["bar"])
        area.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.help_text(area.inner, lines=700)

    def save(self):
        app = self.app
        taken = {f.get("name") for f in app.s["forms"]}
        own = [n for n in (self.st.get("saved_as"), self.saved) if n]       # this form's names: saving again is fine
        name, n = self.name(), 1
        while name in taken:
            n += 1
            name = f"{self.name()} {n}"

        def check(text):
            if not text.strip():
                return "Give it a name"
            return "There is already a form with that name" if text.strip() in taken and text.strip() not in own else None

        def done(name, dlg):
            name = name.strip()
            self.st["saved_as"] = name
            form = {"name": name, "tool": self.tool, "sub": self.sub, "cwd": self.st["cwd"], "root": self.st["root"],
                    "values": cliform.without_secrets(self.spec, self.values())}
            app.s.set("forms", [f for f in app.s["forms"] if f.get("name") != name] + [form])
            dlg.close()
            hidden = len(form["values"]) < len(self.values())
            app.toast(f"Saved in Favourites: {name}" + (" (without the password)" if hidden else ""))
        app.ask_text("Save this form", "A name for it. You find it under Command forms → Favourites.", done, ok_label="Save",
                     initial=own[0] if own else name, validate=check)


class FormsPage:
    """Command forms: a search over every program on the device, and four big ways in: favourites, used
    lately, your own scripts, results (those are pages of their own, see pages_formlists.py)."""

    def __init__(self, app):
        self.app, self.names = app, None
        p = app.pal
        self.head = app.header("Command forms")       # (makes room while the on-screen keyboard is open)
        top = self.top = tk.Frame(app.body, bg=p["bg"])
        top.pack(fill="x", padx=12, pady=(4, 4))
        self.var = tk.StringVar()
        self.entry = tk.Entry(top, textvariable=self.var, font=app.f_title, bg=p["tile"], fg=p["fg"], insertbackground=p["acc"],
                              relief="flat", bd=8, highlightthickness=2, highlightcolor=p["acc"], highlightbackground=p["line"])
        self.entry.pack(side="left", fill="x", expand=True)
        self.hint = tk.Label(self.entry, text="Type a program: tar, curl, ping …", bg=p["tile"], fg=p["mut"], font=app.f_body)
        self.hint.bind("<ButtonRelease-1>", lambda e: (self.entry.focus_set(), None if self.kb.winfo_ismapped() else self.toggle_kb()))
        self.kb_btn = Button(top, p, "", icon="kbd", command=self.toggle_kb, font=app.f_bold, height=52, width=64)
        self.kb_btn.pack(side="left", fill="y", padx=(8, 0))
        self.kb = Keyboard(app.body, p, self.key, font=app.f_bold, small=app.f_small, key_h=app.key_h(36), enter_label="Open")
        self.area = app.scroll()
        self.job = None
        self.scripts = app.own_scripts()
        self.var.trace_add("write", self.soon)
        for seq in ("<Return>", "<KP_Enter>"):
            self.entry.bind(seq, lambda e: (self.enter(), "break")[1])
        for seq, step in (("<Down>", 1), ("<Tab>", 1), ("<Up>", -1), ("<Shift-Tab>", -1), ("<ISO_Left_Tab>", -1)):
            try:
                self.entry.bind(seq, lambda e, step=step: self.mark(step))
            except tk.TclError:
                pass                             # ISO_Left_Tab is only known on X11
        self.entry.bind("<ButtonRelease-1>", lambda e: None if self.kb.winfo_ismapped() else self.toggle_kb())
        self.entry.focus_set()

        def listed(names):
            self.names = names if isinstance(names, list) else []
            if self.area.winfo_exists() and self.var.get().strip():
                self.render()
        app.bg(app.cli.programs, listed)
        self.render()

    def toggle_kb(self):
        on = not self.kb.winfo_ismapped()
        self.kb.pack(side="bottom", fill="x", before=self.area) if on else self.kb.pack_forget()
        self.head.pack_forget() if on else self.head.pack(fill="x", padx=14, pady=(10, 4), before=self.top)
        self.kb_btn.kind = "primary" if on else "normal"
        self.kb_btn.redraw()

    def key(self, k):
        if k == "\n":
            self.enter()
        else:
            type_into(self.entry, k)

    def marked(self):
        """The row that the arrow keys marked, or None."""
        nav = self.app.keynav
        return nav.focus if nav.focus in self.rows() and nav._valid() else None

    def rows(self):
        out = []
        for w in self.area.inner.winfo_children():
            out += [w] if isinstance(w, Row) else [c for c in w.winfo_children() if isinstance(c, BigEntry)]
        return out

    def mark(self, step):
        """Arrow keys and Tab walk through the rows; up from the first one goes back to the text."""
        if self.kb.winfo_ismapped():
            self.toggle_kb()                     # the real keyboard is in use: give the rows the room
            self.app.root.update_idletasks()
        rows, cur = self.rows(), self.marked()
        i = (rows.index(cur) if cur else -1) + step
        if rows and i < len(rows):
            self.app.keynav._set(rows[i] if i >= 0 else None)
        return "break"

    def enter(self):
        """Open the marked row, else the first match."""
        if self.marked() and not self.job:       # (typed on since: the rows are old)
            self.app.keynav.press()
        else:
            self.open_first()

    def show_hint(self):
        self.hint.place_forget() if self.var.get() else self.hint.place(x=14, rely=0.5, anchor="w")

    def soon(self, *_):
        self.show_hint()
        if self.job:
            self.app.root.after_cancel(self.job)
        self.job = self.app.root.after(140, self.render)        # wait for a pause in typing

    def open_first(self):
        text = self.var.get().strip()
        if not text:
            return
        mine, own = self.found(text)
        same = [x for x in mine if x["name"].lower() == text.lower()]
        hits = cliform.find_programs(self.names or [], text, 1)
        if same or (mine and not hits and self.names is not None):
            x = (same or mine)[0]
            self.app.open_form(x["tool"], x.get("sub") or [], saved=x["name"])
        elif own and (not hits or own[0]["title"].lower() == text.lower()):
            self.app.open_form(own[0]["path"])
        elif hits or self.names is None:
            self.app.open_form(hits[0] if hits else text)

    def found(self, text):
        """(saved forms, own scripts) that match: by their name, their program or their file."""
        t = text.lower()
        return ([x for x in self.mine() if t in x["name"].lower() or t in x["tool"].lower()],
                [x for x in self.scripts if t in x["title"].lower() or t in os.path.basename(x["path"]).lower()])

    def mine(self):
        return [x for x in self.app.s["forms"] if isinstance(x, dict) and x.get("name") and x.get("tool")]

    def render(self):
        self.job = None
        self.show_hint()
        app, p, f = self.app, self.app.pal, self.area.inner
        if not f.winfo_exists():
            return
        for w in f.winfo_children():
            w.destroy()
        t = self.var.get().strip().lower()
        row = lambda title, sub, icon, fn, hold=None: Row(
            f, p, cut(title, app.f_bold, app.wrap(500)), cut(sub, app.f_small, app.wrap(510)), icon=icon, font=app.f_bold, small=app.f_small, command=fn,
            on_long=hold, height=row_height(app, sub), width=600).pack(fill="x")
        if not t:
            self.start(f, row)
        else:
            mine, own = self.found(t)
            if mine or own:
                app._section(f, "Yours")
            for x in mine:
                row(x["name"], app.form_line(x), "star",
                    lambda x=x: app.open_form(x["tool"], x.get("sub") or [], saved=x["name"]), lambda x=x: self.menu(x))
            for x in own:
                row(x["title"], x["description"], "code", lambda x=x: app.open_form(x["path"]))
            hits = cliform.find_programs(self.names or [], t)
            if hits:
                app._section(f, "Programs")
            for name in hits:
                row(name, "", "term", lambda n=name: app.open_form(n))
            if not hits:
                tk.Label(f, text="Looking…" if self.names is None else "No program with that name on this device.", bg=p["bg"],
                         fg=p["mut"], font=app.f_body).pack(pady=12)
        self.area.scroll_top()

    def start(self, f, row):
        """Nothing typed yet: what runs now, the four entries, and what was used last."""
        app, p = self.app, self.app.pal
        for run in app.runs_going():
            row(run.title, run.headline(), "bolt", lambda n=run.id: app.go("run", n=n))
        last = [(k, v) for k, v in reversed(list(app.s["form_last"].items())) if isinstance(v, dict) and v.get("tool")]
        kept = app.results().items()
        favs = len(self.mine()) + len(app.favourite_scripts())
        grid = tk.Frame(f, bg=p["bg"])
        grid.pack(fill="x", pady=(2, 0))
        some = lambda n, one: f"{n} {one}" + ("" if n == 1 else "s")  # noqa: E731
        for i, (icon, label, sub, view) in enumerate((
                ("star", "Favourites", some(favs, "saved form") if favs else "forms you saved", "favs"),
                ("refresh", "Used lately", (last[0][1].get("title") or last[0][0]) if last else "nothing yet", "last"),
                ("code", "My scripts", some(len(self.scripts), "script") if self.scripts else "your own, by touch", "scripts"),
                ("doc", "Results", f"{kept[0]['title']} · {STATE_WORD.get(kept[0]['state'], '')}" if kept else "what your runs said", "results"))):
            BigEntry(grid, app, icon, label, sub, lambda v=view: app.go("formlist", view=v)).grid(
                row=i // 2, column=i % 2, sticky="ew", padx=4, pady=4)
        for c in (0, 1):
            grid.columnconfigure(c, weight=1, uniform="e")
        if last:                                 # (repeating the same thing is the most common: no extra tap)
            app._section(f, "Used last")
            for name, v in last[:3]:
                row(v.get("title") or name, "", "code" if app.is_script(v["tool"]) else "term", lambda v=v: app.open_last(v))
        tk.Label(f, text="Tapdeck reads the help of a program, asks you what it needs, one question at a time, and runs it.", bg=p["bg"], fg=p["mut"], font=app.f_body,
                 wraplength=app.wrap(590), justify="left", anchor="w").pack(fill="x", padx=6, pady=12)

    def menu(self, x):
        self.app.form_menu(x, self.render)


STATE_WORD = {"done": "done", "failed": "failed", "stopped": "stopped"}


class BigEntry(Pressable):
    """One of the four entries: icon, name, and a line that says what is in it."""

    def __init__(self, master, app, icon, label, sub, command):
        self.app, self.pal, self.icon, self.label, self.sub = app, app.pal, icon, label, sub
        super().__init__(master, command=command, width=290, height=84)

    def draw(self, pressed):
        p, a, w, h, k = self.pal, self.app, self.winfo_width(), self.winfo_height(), self.press_t
        round_rect(self, 0, 0, w, h, 16, fill=anim.mix(p["tile"], p["tile2"], k), outline=p["acc"] if k > 0.5 else "", width=2)
        draw_icon(self, self.icon, 18, (h - 36) / 2, 36, p["ink"])
        self.create_text(70, h * 0.36, text=self.label, anchor="w", fill=p["fg"], font=a.f_tile)
        self.create_text(70, h * 0.68, text=cut(self.sub, a.f_small, w - 84), anchor="w", fill=p["mut"], font=a.f_small)


class FormMixin(RunMixin):
    """What the rest of Tapdeck uses: pages "form" and "forms", and open_form()."""

    def page_form(self, tool, sub=(), saved=None, plain=False):
        st = self.form_state.get((tool, tuple(sub), saved, plain)) or {}
        if (st.get("mode") or self.form_mode(tool)) == "all":
            self.current_page = FormPage(self, tool, sub, saved, plain)
        else:
            from .pages_guide import GuidePage
            self.current_page = GuidePage(self, tool, sub, saved, plain)

    def page_forms(self):
        self.current_page = FormsPage(self)

    def page_formlist(self, view):
        from .pages_formlists import FormListPage
        self.current_page = FormListPage(self, view)

    def form_mode(self, tool):
        """How the form of this program opens: "guided", or "all" when you switched to all options."""
        return self.s["form_mode"].get(tool, "guided")

    def open_form(self, tool, sub=(), saved=None, plain=False, given=None):
        """Opens a form afresh: with the saved values, or those used last time. given: {"values", "root",
        "cwd"} from an earlier run instead."""
        key = (tool, tuple(sub), saved, plain)
        self.form_state.pop(key, None)
        if given is not None:
            self.form_state[key] = {"info": None, "values": dict(given.get("values") or {}), "root": bool(given.get("root")),
                                    "cwd": given.get("cwd") or "", "open": False, "scroll": 0.0, "again": given.get("again")}
        self.go("form", tool=tool, sub=tuple(sub), saved=saved, plain=plain)

    def open_last(self, v):
        self.open_form(v["tool"], v.get("sub") or [], plain=bool(v.get("plain")))

    def form_line(self, x):
        """What a saved form is made for, in one line."""
        if self.is_script(x["tool"]):
            return os.path.basename(x["tool"])
        return " ".join([x["tool"]] + list(x.get("sub") or []))

    def form_menu(self, x, then):
        self.sheet(x["name"], x["tool"], [
            ("Open", "primary", lambda: self.open_form(x["tool"], x.get("sub") or [], saved=x["name"])),
            ("Delete", "danger", lambda: (self.forget_form(x["name"]), then()))])

    def forget_form(self, name):
        self.s.set("forms", [f for f in self.s["forms"] if f.get("name") != name])
        self.toast(f"{name} deleted")
