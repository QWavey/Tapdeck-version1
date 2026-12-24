"""Guided forms: one question per screen with the answer already filled in, then a card with everything on
it and Run. It is the same form as in pages_form.py, only asked instead of listed.

Next (Enter) goes on, Change opens the control that fits, Back (Esc, Backspace, the Back button) goes one
question back. When everything is known already (used before, saved), the card comes first."""
import re
import time
import tkinter as tk

from . import anim, cliform, scripts
from .pages_form import WARN, FormPage, cut, describe, naming, wrap
from .ui import Button, Pressable, ScrollArea, arm, draw_icon, round_rect, switch_off

COMMON = 3                 # optional settings that are asked; more of the usual ones wait on the card
OFFERED = 8                # settings on the card that are not used yet
CARD = "card"
# words many programs use for what people want most often; only to choose what the card offers
USUAL = ("output", "recursive", "count", "interface", "port", "number", "verbose", "all", "human", "timeout", "force", "quiet",
         "limit", "format")
ICON = {"file": "doc", "folder": "folder", "iface": "net", "number": "az", "choice": "sliders", "switch": "power", "usage": "form"}


def first_sentence(text):
    """The start of a help text, as a sentence."""
    text = re.sub(r"<([\w -]+)>", r"\1", " ".join(text.split()))       # "stop after <count> replies"
    end = next((i for i in range(20, len(text) - 1) if text[i] in ".;" and text[i + 1] == " " and text[i - 3:i] not in ("e.g", "i.e")
                and text[i - 2:i] != ".g"), None)
    text = (text[:end] if end else text).rstrip(" .;:,")
    return text[:1].upper() + text[1:]


def wording(what):
    """(tag, question, help) for one question: small technical name, big plain words, one sentence."""
    if what["kind"] == "usage":
        return "", "What do you want to do?", "What it asks next depends on this."
    kind, many = what["kind"], what["repeat"] or bool(what.get("many"))
    if what.get("question"):                       # a script asks in its own words
        return "", what["question"], ""
    if "names" not in what:
        name, low = what["name"], what["name"].lower()
        plain = {"file": "Which files or folders?" if many else "Which file or folder?", "folder": "Which folder?",
                 "iface": "Which network interface?"}.get(kind)
        if plain and low.rstrip("s") in ("src", "source", "from"):
            plain = "From where?"
        elif plain and low in ("dest", "dst", "destination", "target", "to"):
            plain = "To where?"
        said = describe(what)
        return name, plain or named(what), first_sentence(said) if what["help"] or not plain else ""
    title = named(what) if cliform.label(what) == naming(what)[0] else naming(what)[0]
    tag = "  ".join(what["names"][:3]) + (f"  {what['meta']}" if what["meta"] and len(what["meta"]) < 24 else "")
    help_ = first_sentence(what["help"])
    if kind == "switch" and 0 < len(help_) <= 64:   # what it does is a better question than its name
        return tag, help_ + "?", ""
    if title in what["names"]:                      # nothing is known but a letter
        title = {"file": "Which file?", "folder": "Which folder?", "iface": "Which network interface?"}.get(kind, title)
    return tag, title, "" if help_.lower() == title.lower() else help_


def named(what):
    """cliform.label(), with the usual short forms in capitals."""
    name = cliform.label(what)
    return name.upper() if name.lower() in ("url", "uri", "ip", "id", "mac", "dns", "ssid", "pid", "uid") else name


def short(what):
    """The name on a chip."""
    if what["kind"] == "usage":
        return "Way"
    if what.get("question"):
        return what["name"].replace("_", " ").capitalize() if len(what["question"]) > 22 else what["question"].rstrip("?: ")
    name = named(what)
    return first_sentence(naming(what)[0]) if "names" in what and name in what["names"] else name


def worth_asking(o):
    """An option that can be asked in words: one letter without any help can't."""
    return bool(o["help"]) or any(n.startswith("--") for n in o["names"]) or o["kind"] in ("file", "folder", "iface")


def questions(spec, values, brief=()):
    """What is asked, in this order: the way to use it, what is needed, then a few common settings.
    Returns (asked, offered): offered are more of the common settings, for the card."""
    ways = spec["usages"]
    usage = min(int(values.get(cliform.USAGE) or 0), len(ways) - 1)
    args, main, rest = cliform.arrange(spec, usage, None, brief)       # (never by what is set: a question would vanish when it is switched off)
    must = ways[usage]["set"]
    asked = [{"id": cliform.USAGE, "kind": "usage", "repeat": False, "name": "Way to use it"}] if len(ways) > 1 else []
    asked += [o for o in main if o["id"] in must and must[o["id"]] is None]
    asked += args
    more = [o for o in main if o["id"] not in must and worth_asking(o)]
    return asked + more[:COMMON], more[COMMON:] + usual(rest)


def usual(opts):
    """Those with a word everybody knows in their name or value, in the order of USUAL."""
    def rank(o):
        words = re.findall(r"[a-z]+", " ".join(o["names"] + [o["meta"]]).lower())
        return min((USUAL.index(w) for w in words if w in USUAL), default=99)
    return sorted((o for o in opts if o["help"] and rank(o) < 99), key=rank)[:5]


class ValueBox(Pressable):
    """The answer as it is now, large; tapping it is the same as Change."""

    def __init__(self, master, app, command):
        self.app, self.pal = app, app.pal
        self.icon, self.text, self.note, self.state, self.switch = "doc", "", "", "set", None
        super().__init__(master, command=command, width=600, height=104)

    def show(self, icon, text, note, state, switch=None):
        self.icon, self.text, self.note, self.state, self.switch = icon, text, note, state, switch
        self.redraw()

    def draw(self, pressed):
        p, a, w, h, k = self.pal, self.app, self.winfo_width(), self.winfo_height(), self.press_t
        edge = {"needed": WARN, "set": p["acc"]}.get(self.state, p["line"])
        round_rect(self, 2, 2, w - 2, h - 2, 16, fill=anim.mix(p["tile"], p["tile2"], k), outline=edge, width=2)
        strong = self.state == "set"
        draw_icon(self, self.icon, 20, (h - 38) / 2, 38, p["ink"] if strong else p["mut"])
        room = w - 96 - (96 if self.switch is not None else 0)
        font, small = a.f_title, a.f_small
        lines = wrap(self.text, font, room, 2)
        if len(lines) > 1:
            font = a.f_bold
            lines = wrap(self.text, font, room, 2)
        line = 26 * -font[1] / 20
        y = h / 2 - (len(lines) * line + (20 if self.note else 0)) / 2 + line / 2
        for i, text in enumerate(lines):
            self.create_text(78, y + i * line, text=text, anchor="w", font=font, fill=p["fg"] if strong else p["mut"])
        if self.note:
            self.create_text(78, y + len(lines) * line - 2, text=cut(self.note, small, room), anchor="w", font=small,
                             fill=WARN if self.state == "needed" else p["mut"])
        if self.switch is not None:
            x, t = w - 104, h / 2 - 22
            round_rect(self, x, t, x + 80, t + 44, 22, fill=p["acc"] if self.switch else switch_off(p), outline="")
            self.create_oval(x + (40 if self.switch else 4), t + 4, x + (76 if self.switch else 40), t + 40, fill="#ffffff", outline="")


class Chip(Pressable):
    """One setting on the card: "Folder  Documents"; not used yet: "+ Verbose"."""
    PAD = 14

    def __init__(self, master, app, name, value, state, command, on_long=None):
        self.app, self.pal, self.state = app, app.pal, state
        self.name = cut(name if state != "off" else "+ " + name, app.f_small, 220)
        self.title = self.name
        self.value = cut(value, app.f_bold, app.wrap(300)) if value else ""
        m = lambda f, t: int(app.root.tk.call("font", "measure", f, "-displayof", app.root._w, t))  # noqa: E731  (see _measure)
        self.split = m(app.f_small, self.name)
        self.wide = 2 * self.PAD + self.split + (8 + m(app.f_bold, self.value) if self.value else 0)
        super().__init__(master, command=command, on_long=on_long, width=self.wide, height=46)

    def draw(self, pressed):
        p, a, w, h, k = self.pal, self.app, self.winfo_width(), self.winfo_height(), self.press_t
        fill = p["bg"] if self.state == "off" else p["tile2"]
        round_rect(self, 1, 3, w - 1, h - 3, 20, fill=anim.mix(fill, p["acc"], k * 0.5), width=2 if self.state == "needed" else 1,
                   outline=WARN if self.state == "needed" else p["line"] if self.state == "off" else fill)
        self.create_text(self.PAD, h / 2, text=self.name, anchor="w", font=a.f_small, fill=p["mut"] if self.value or self.state == "off" else p["fg"])
        if self.value:
            self.create_text(self.PAD + self.split + 8, h / 2, text=self.value, anchor="w", font=a.f_bold,
                             fill=WARN if self.state == "needed" else p["ink"])


class GuidePage(FormPage):
    """st["step"]: number of the question, or "card". st["edit"]: the id of a setting that is being changed
    from the card (then Next and Back both lead to the card again)."""
    simple = False                 # no questions here: a list of subcommands, or no readable help
    view = box = None

    def render(self):
        spec = self.st["info"]["spec"]
        if not spec or (spec["subs"] and not self.plain):
            self.simple = True
            self.show_title()
            FormPage.render(self)
            return
        self.spec = spec
        for w in self.body.winfo_children()[1:] + self.tools.winfo_children():
            w.destroy()
        self.view = self.box = None
        self.fields, self.segs = {}, {}
        given = self.st["values"] is not None
        if not given:
            self.st["values"] = self.start_values()
            self.st["kept"] = dict(self.values())       # for "as last time"
        self.ready_values()
        if self.st.get("step") is None:
            known = self.saved or given or self.last_key() in self.app.s["form_last"] or not self.asked()
            self.st["step"] = CARD if known and not cliform.missing(spec, self.values()) else 0
        self.show()
        self.run_if_asked()

    # ---------------- where we are
    def asked(self):
        return questions(self.spec, self.values(), self.st["info"]["short"])[0]

    def by_id(self, key):
        """The setting with this id, asked or not."""
        usage = self.spec["usages"][min(int(self.values().get(cliform.USAGE) or 0), len(self.spec["usages"]) - 1)]
        return next((q for q in self.asked() + usage["args"] + self.spec["opts"] if q["id"] == key), None)

    def current(self):
        """The question on the screen; None = the card."""
        if self.st.get("edit"):
            return self.by_id(self.st["edit"])
        asked = self.asked()
        return asked[self.st["step"]] if self.st["step"] != CARD and self.st["step"] < len(asked) else None

    def is_needed(self, what):
        return what["id"] in cliform.missing(self.spec, self.values(), ids=True)

    def move(self, step, edit=None):
        """Show another question (or the card)."""
        self.st.update(step=step, edit=edit)
        self.show()
        # the second half of a double tap must not answer the next question too, or start the program
        for b in (self.next_btn, self.change_btn):
            if b is not None and b.winfo_exists():
                b.armed_at = time.monotonic() + 0.35

    def next(self):
        what = self.current()
        if what is None:
            self.run()
        elif self.is_needed(what) and self.st.get("refused") != what["id"]:
            self.st["refused"] = what["id"]
            self.change()                        # it can't be left out: fill it in
        elif self.is_needed(what):               # pressed again, still empty. (A help text can be read wrongly: there has to be a way on)
            self.app.sheet(cut(wording(what)[1], self.app.f_title, self.app.wrap(440)), f"{self.name()} needs this, as far as its help says.",
                           [("Fill it in", "primary", self.change), ("Go on without it", "normal", self.step_on)])
        else:
            self.step_on()

    def step_on(self):
        if self.st["step"] == CARD and not self.st.get("edit"):
            return
        if self.st.get("edit"):
            self.move(CARD)
        else:
            n = self.st["step"] + 1
            self.move(n if n < len(self.asked()) else CARD)

    def on_back(self):
        """Back, Esc and Backspace: True when it stayed on this page."""
        if self.simple or self.view is None:
            return False
        if self.st.get("edit"):
            self.move(CARD)
        elif self.st["step"] == CARD and self.st.get("walked") and self.asked():
            self.move(len(self.asked()) - 1)
        elif self.st["step"] not in (CARD, 0):
            self.move(self.st["step"] - 1)
        else:
            return False
        return True

    # ---------------- drawing
    def update(self):
        """A value changed."""
        if self.simple:
            FormPage.update(self)
            return
        self.show()
        if self.view == "card":
            arm(self.area.inner)                     # the chips changed places

    def fill(self):
        """(pages_form.py asks for this after another way to use it was chosen)"""
        FormPage.fill(self) if self.simple else self.show()

    def show(self):
        what = self.current()
        if what is None:
            self.st.update(step=CARD, edit=None)
        view = "card" if what is None else "ask"
        if self.view != view or not self.box.winfo_exists():
            if self.box is not None and self.box.winfo_exists():
                self.box.destroy()
            self.view = view
            self.box = tk.Frame(self.body, bg=self.app.pal["bg"])
            self.box.pack(fill="both", expand=True)
            self.build_card() if view == "card" else self.build_question()
        self.show_card() if view == "card" else self.show_question(what)

    def tool_buttons(self, *buttons):
        for w in self.tools.winfo_children():
            w.destroy()
        app, p = self.app, self.app.pal
        for name, fn in buttons:
            if name in ("star", "dots"):
                b = Button(self.tools, p, "", command=fn, font=app.f_bold, height=48, width=56)
                b.draw = lambda pressed, b=b, name=name: self._icon(b, name, pressed)
                b.name = name
            else:
                b = Button(self.tools, p, name, command=fn, font=app.f_small, height=48, width=104)
            b.pack(side="left", padx=(6, 0))

    def build_question(self):
        app, p = self.app, self.app.pal
        self.area = None
        self.st["walked"] = self.st.get("walked") or not self.st.get("edit")
        self.tool_buttons(("All options", lambda: self.switch_mode("all")), ("dots", self.menu))
        self.show_title(360)
        row = tk.Frame(self.box, bg=p["bg"])
        row.pack(side="bottom", fill="x", padx=12, pady=(6, 10))
        kw = dict(font=app.f_key, height=70)
        Button(row, p, "Back", command=self.app.back, width=120, **kw).pack(side="left", padx=(0, 8))
        self.change_btn = Button(row, p, "Change", command=self.change, width=200, **kw)
        self.change_btn.pack(side="left", expand=True, fill="x", padx=(0, 8))
        self.next_btn = Button(row, p, "Next", command=self.next, kind="primary", width=200, **kw)
        self.next_btn.pack(side="left", expand=True, fill="x")
        self.value_box = ValueBox(self.box, app, self.change)
        self.value_box.pack(side="bottom", fill="x", padx=12, pady=(4, 4))
        self.words = tk.Canvas(self.box, bg=p["bg"], highlightthickness=0, height=60)
        self.words.pack(fill="both", expand=True, padx=16)
        self.words.bind("<Configure>", lambda e: self.draw_words())

    def draw_words(self):
        what, c, app, p = self.current(), self.words, self.app, self.app.pal
        c.delete("all")
        if what is None:
            return
        w, h = c.winfo_width(), c.winfo_height()
        tag, title, help_ = wording(what)
        asked = self.asked()
        if not self.st.get("edit"):                    # where you are: a dot for each question, the last one is the card
            x = w - 6 - 18 * len(asked)
            for i in range(len(asked) + 1):
                on, done = i == self.st["step"], i < self.st["step"]
                r = 5 if on else 4
                c.create_oval(x - r, 14 - r, x + r, 14 + r, outline="", fill=p["acc"] if on or done else p["line"])
                if on:
                    c.create_oval(x - 8, 6, x + 8, 22, outline=p["acc"], width=2)
                x += 18
        state = "needed" if what.get("required") or what["id"] in self.fixed() else "" if what["kind"] == "usage" else "optional"
        c.create_text(2, 14, text=cut("   ".join(x for x in (tag, state) if x), app.f_small, w - 190), anchor="w", font=app.f_small,
                      fill=p["mut"])
        big = (app.f_title[0], round(app.f_title[1] * 1.18), "bold")
        lines = wrap(title, big, w - 8, 2)
        if len(lines) > 1:                             # (smaller, so that the help still has room below it)
            big = app.f_title
            lines = wrap(title, big, w - 8, 2)
        line, small = -big[1] * 1.22, -app.f_body[1] * 1.35
        room = int((h - 28 - line * len(lines)) / small)
        below = wrap(help_, app.f_body, w - 8, room) if help_ and room > 0 else []
        free = h - 24 - line * len(lines) - small * len(below)
        y = max(26, 24 + free / 2) if free < 240 else 24 + free - 16      # on a tall screen right above the answer
        for text in lines:
            c.create_text(2, y, text=text, anchor="nw", font=big, fill=p["fg"])
            y += line
        for text in below:
            c.create_text(2, y + 2, text=text, anchor="nw", font=app.f_body, fill=p["mut"])
            y += small

    def show_question(self, what):
        self.draw_words()
        kind, needed = what["kind"], self.is_needed(what)
        v = self.values().get(what["id"])
        fixed = self.fixed().get(what["id"])
        kept = v not in (None, "", [], False) and self.st.get("kept", {}).get(what["id"]) == v
        icon = ICON.get(kind, "kbd")
        if kind == "usage":
            i = min(int(v or 0), len(self.spec["usages"]) - 1)
            self.value_box.show(icon, self.spec["usages"][i]["line"], f"way {i + 1} of {len(self.spec['usages'])}", "set")
            label = "Another way"
        elif kind == "switch" and not what["repeat"]:
            on = bool(v and v != "no") or bool(fixed)
            self.value_box.show(icon, "Yes" if on else "No", "belongs to what you chose before" if fixed else
                                "as last time" if kept else "", "set" if on else "empty", switch=on)
            label = "Switch off" if on else "Switch on"
        else:
            text = self.value_text(what, v if v not in (None, "", []) else fixed if isinstance(fixed, str) else None)
            default = what.get("default", "")
            if text:
                self.value_box.show(icon, text, self.value_note(what, v, kept), "set")
            elif needed:
                self.value_box.show(icon, "Not filled in yet", "it needs this to run", "needed")
            elif default:
                self.value_box.show(icon, self.value_text(what, default), "the usual value", "set")
            else:
                self.value_box.show(icon, "Not used", "you can leave it like this", "empty")
            verb = {"file": "Choose…", "folder": "Choose…", "iface": "Choose…", "choice": "Choose…", "number": "Set number…",
                    "switch": "More"}.get(kind, "Type…")
            label = "Change" if text or default else verb
        self.change_btn.text = label
        # what is needed and empty: filling it in is the way on, so that is the lit button
        self.change_btn.kind, self.next_btn.kind = ("primary", "normal") if needed else ("normal", "primary")
        self.next_btn.text = "Done" if self.st.get("edit") else "Next"
        self.change_btn.redraw()
        self.next_btn.redraw()
        self.preselect(self.change_btn if needed else self.next_btn)

    @staticmethod
    def value_note(what, v, kept):
        if what.get("secret"):
            return "as last time" if kept else ""
        if isinstance(v, list) and len(v) > 1:
            return ", ".join(map(str, v))
        if what["kind"] in ("file", "folder") and isinstance(v, (str, list)):
            return str(v[0] if isinstance(v, list) else v)
        return "as last time" if kept else "the usual value" if v and str(v) == what.get("default") else ""

    def value_text(self, what, v):
        if v in (None, "", []):
            return ""
        if what["kind"] in ("file", "folder") and v == "~":
            return "Home folder"
        return str(self.shown(what, v))

    def preselect(self, button):
        """Enter presses this one. (After what is open closed: the ring belongs on the page.)"""
        self.main_btn = button
        if self.app.overlay is None and getattr(self.app, "keynav", None):
            self.app.keynav._set(button, sound=False)

    def build_card(self):
        app, p = self.app, self.app.pal
        self.tool_buttons(("star", self.save), ("dots", self.menu))
        self.show_title(440)
        row = tk.Frame(self.box, bg=p["bg"])
        row.pack(side="bottom", fill="x", padx=12, pady=(6, 10))
        self.change_btn = Button(row, p, "More options", command=self.more, font=app.f_bold, height=70, width=180)
        self.change_btn.pack(side="left", padx=(0, 8))
        self.next_btn = Button(row, p, "Run", icon="media", command=self.next, kind="primary", font=app.f_title, height=70, width=300)
        self.next_btn.pack(side="left", expand=True, fill="x")
        self.line = tk.Label(self.box, bg=p["tile"], fg=p["fg"], font=("DejaVu Sans Mono", app.f_small[1]), anchor="w", justify="left",
                             padx=12, pady=8)
        self.line.pack(side="bottom", fill="x", padx=12, pady=(4, 2))
        self.line.bind("<ButtonRelease-1>", lambda e: self.show_command())
        self.mono = ("DejaVu Sans Mono", app.f_small[1])
        self.area = ScrollArea(self.box, bg=p["bg"])
        self.area.pack(fill="both", expand=True, padx=12)

    def more(self):
        """The full form, for now. (The button "All options" on a question is the one that is remembered.)"""
        self.st.update(mode="all", scroll=0.0, open=False, from_card=True)
        self.app.refresh()

    def show_card(self):
        app, p, f, spec = self.app, self.app.pal, self.area.inner, self.spec
        for w in f.winfo_children():
            w.destroy()
        if spec["about"]:
            tk.Label(f, text="\n".join(wrap(first_sentence(spec["about"]) + ".", app.f_body, app.wrap(590), 2)), bg=p["bg"], fg=p["mut"],
                     font=app.f_body, anchor="w", justify="left").pack(fill="x", padx=4, pady=(2, 6))
        gone = scripts.missing_programs(spec)
        if gone:
            tk.Label(f, text=f"Not on this device yet: {', '.join(gone)}", bg=p["bg"], fg=WARN, font=app.f_bold, anchor="w",
                     wraplength=app.wrap(590), justify="left").pack(fill="x", padx=4, pady=(0, 6))
        self.flow(f, [self.chip(*c) for c in self.chips()])
        try:
            text, col = self.command(), p["fg"]
        except ValueError as exc:
            text, col = str(exc), WARN
        self.line.configure(text="\n".join(self._two_lines(text, 590)), fg=col)
        f.update_idletasks()                     # (laid out at once: no empty moment after every tap)
        self.preselect(self.next_btn)

    def chips(self):
        """[(what, name, value, state)]: what is set first, then what is asked but empty, then more common ones."""
        asked, offered = questions(self.spec, self.values(), self.st["info"]["short"])
        vals, need = self.values(), set(cliform.missing(self.spec, self.values(), ids=True))
        ids = {q["id"] for q in asked + offered}
        opts = [o for o in self.spec["opts"] if o["id"] in vals and o["id"] not in ids]
        on, off = [], []
        for q in asked + offered + opts:
            v = vals.get(q["id"])
            if q["kind"] == "usage":
                on.append((q, short(q), self.spec["usages"][min(int(v or 0), len(self.spec["usages"]) - 1)]["line"], "set"))
            elif q["id"] in need:
                on.append((q, short(q), "needed", "needed"))
            elif q["kind"] == "switch" and not q["repeat"]:
                yes = bool(v and v != "no")
                (on if yes or v == "no" or q.get("question") else off).append(
                    (q, short(q), "yes" if yes else "no" if v == "no" or q.get("question") else "", "set" if yes or v == "no" or q.get("question") else "off"))
            elif v not in (None, "", []) or q.get("default") and q.get("question"):
                text = self.value_text(q, v) or self.value_text(q, q["default"])
                on.append((q, short(q), text, "set"))
            else:
                off.append((q, short(q), "", "off"))
        if vals.get(cliform.EXTRA):
            on.append((None, "More arguments", str(vals[cliform.EXTRA]), "set"))
        if self.st["cwd"]:
            on.append(("cwd", "In", self.shown({"kind": "folder"}, self.st["cwd"]), "set"))
        root = ("root", "As root", "yes" if self.st["root"] else "", "set" if self.st["root"] else "off")
        return on + ([root] if self.st["root"] else []) + off[:OFFERED] + ([] if self.st["root"] else [root])

    def chip(self, what, name, value, state):
        if what == "root":
            fn = lambda: self.set_root(not self.st["root"])  # noqa: E731
        elif what == "cwd":
            fn = self.ask_cwd
        elif what is None:
            words = {"kind": "words", "meta": "", "repeat": False, "help": "typed as in a terminal, added at the end"}
            fn = lambda: self.ask_value(cliform.EXTRA, words, "More arguments")  # noqa: E731
        elif what["kind"] == "switch" and not what["repeat"]:
            fn = lambda: self.tap(what, name)  # noqa: E731
        else:
            fn = lambda: self.move(CARD, edit=what["id"])  # noqa: E731
        return name, value, state, fn, (lambda: self.explain(what, name)) if isinstance(what, dict) and "names" in what else None

    def flow(self, parent, chips, width=606):
        """Chips side by side, in as many rows as they need."""
        width, row, used = self.app.wrap(width), None, 0
        for name, value, state, fn, hold in chips:
            chip = row and Chip(row, self.app, name, value, state, fn, hold)    # (its width is known once it is made)
            if chip is None or used + chip.wide > width:
                if chip is not None:
                    chip.destroy()
                row, used = tk.Frame(parent, bg=self.app.pal["bg"]), 0
                row.pack(fill="x", pady=1)
                chip = Chip(row, self.app, name, value, state, fn, hold)
            chip.pack(side="left", padx=(0, 6))
            used += chip.wide + 6

    # ---------------- answers
    def change(self):
        what = self.current()
        if what is None:
            return
        if what["kind"] == "usage":
            self.pick_usage()
        else:
            self.tap(what, cut(wording(what)[1], self.app.f_title, self.app.wrap(440)))

    def run(self, sure=False):
        need = cliform.missing(self.spec, self.values(), ids=True) if self.spec else []
        if self.simple or not need or sure or self.st.get("refused") in need:
            FormPage.run(self, sure)             # (still empty although it was asked for: it offers "Run anyway")
        else:
            self.move(CARD, edit=need[0])        # (the question says that it is needed)

    def clear(self):
        self.st.update(step=None if self.simple else 0, edit=None, walked=True)
        FormPage.clear(self)

    def handle_key(self, e):
        if self.simple:
            return FormPage.handle_key(self, e)
        if self.view is None:
            return False                         # still reading the help
        if e.keysym in ("Escape", "BackSpace"):
            return self.on_back()
        if e.keysym in ("Return", "KP_Enter", "space"):
            if not self.app.keynav._valid():
                self.preselect(self.main_btn)    # Enter always means: go on
            return False
        if not (e.char and len(e.char) == 1 and e.char.isprintable()) or e.state & 0x4:
            return False
        what = self.current()
        if what is not None and what["kind"] == "switch" and e.char.lower() in "yn" and not self.fixed().get(what["id"]):
            self.set(what["id"], e.char.lower() == "y")
        elif what is not None and (what["kind"] in ("text", "words") or what["kind"] == "number" and e.char in "0123456789.-"):
            self.ask_value(what["id"], what, cut(wording(what)[1], self.app.f_title, self.app.wrap(440)), typed=e.char)
        return True                              # letters never start the app search from here: the answers would be gone
