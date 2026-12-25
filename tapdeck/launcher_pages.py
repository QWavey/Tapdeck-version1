"""What the launcher themes (launchers.py) show besides their home page, on an upright phone: System and Search in their own look, on the
same wallpaper, and what is at the lower edge: a line, or three buttons.

Pages that scroll through a lot (all apps, settings, files, the terminal) stay the pages they are; they have the theme's colours
(settings.LOOKS), and the wallpaper fades out above them."""
import tkinter as tk

from . import anim, catalog
from . import files as files_mod
from .launchers import Entry, Glass, Image, Launcher, draw_icon, photo, paint_wall, scale
from .keynav import type_into
from .ui import Pressable, Row


# ---------------------------------------------------------------- the lower edge
KEYS = (("windows", "Open apps"), ("home", "Home"), ("back", "Back"))          # as in PocketTerm OS' desktop


def key_command(app, icon):
    return {"windows": app.open_windows, "home": lambda: app.home() if not app.stack or app.stack[-1][0] != "home" or app.overlay else None, "back": app.back}[icon]


def draw_key(c, icon, w, h, colour, lit=None):
    """One of the three buttons: Tapdeck's lines, and a pill under the finger."""
    if lit:
        c.create_line(w / 2 - 14, h / 2, w / 2 + 14, h / 2, fill=lit, width=36, capstyle="round")
    k = 23
    draw_icon(c, icon, (w - k) / 2, (h - k) / 2, k, colour, width=2.4)


class NavKey(Pressable):
    sound = "nav"

    def __init__(self, master, app, icon, title):
        self.pal, self.icon, self.title = app.pal, icon, title
        super().__init__(master, command=key_command(app, icon), width=80, height=40, bg=app.pal["bg"])

    def draw(self, pressed):
        p = self.pal
        draw_key(self, self.icon, self.winfo_width(), self.winfo_height(), p["fg"], anim.mix(p["bg"], p["tile2"], self.press_t) if self.press_t > .02 else None)


class NavLine(Pressable):
    """The line at the lower edge: a tap or a swipe up leads home."""
    title = "Home"

    def __init__(self, master, app):
        self.pal = app.pal
        super().__init__(master, command=app.home, width=200, height=20, bg=app.pal["bg"])

    def draw(self, pressed):
        w, h, p = self.winfo_width(), self.winfo_height(), self.pal
        self.create_line(w / 2 - 66, h / 2, w / 2 + 66, h / 2, fill=anim.mix(p["mut"], p["acc"], self.press_t), width=5, capstyle="round")


class Way:
    """Search, Terminal and System have no button there, but a swipe sideways still leads to them (app.turn_page)"""

    def __init__(self, nav, command):
        self.nav, self.command = nav, command

    def winfo_exists(self):
        return self.nav.winfo_exists()

    def set_active(self, on):
        pass


def build_edge(app, strip, style):
    """The line or the three buttons below a page that is no launcher page"""
    p = app.pal
    if style == "line":
        NavLine(strip, app).pack(fill="both", expand=True)
        return
    row = tk.Frame(strip, bg=p["bg"])
    row.place(x=0, y=0, relwidth=1, height=KEYS_H)
    for icon, title in KEYS:
        NavKey(row, app, icon, title).pack(side="left", fill="both", expand=True)


def build_nav(app, commands):
    """{key: what it does} for the swipes"""
    return {k: Way(app.nav, c) for k, c in commands.items()}


KEYS_H, LINE_H = 56, 30


# ---------------------------------------------------------------- System
class System(Launcher):
    """Everything about the device, in the manner of the home page."""

    @classmethod
    def ready(cls, app, kind, frame):
        cls(app, kind, frame, page="system")

    def _build(self, w, h):
        self.groups = self.app.system_groups()
        super()._build(w, h)

    def kind_of_page(self):
        return self.page, tuple(title for title, _ in self.groups)

    def _page(self):
        getattr(self, "_" + self.kind + "_system")()

    def _title(self, text, y=16):
        self.text(24, y, text, 31, "bold")
        return y + 56

    def _boxes(self, fill, r_icon, r_box=28, **kw):
        a = self.app
        line = a.root.tk.call("font", "metrics", a.f_small, "-linespace")
        y, gap = self._title("System"), 12
        size = 54
        cell = size + 6 + 2 * line
        room = (self.h - y - 24 - len(self.groups) * gap) / len(self.groups)
        high = min(176, room)
        head = 38 if high >= cell + 46 else 0
        for title, items in self.groups:
            self.pane(16, y, self.w - 32, high, r_box, fill)
            if head:
                self.text(34, y + 13, title, 15, fill=self.soft)
            self.icons([Entry(a, label, icon, cmd) for icon, label, cmd in items], 22, y + head + (high - head - cell) / 2 + 3, self.w - 44, 4, size, cell, r=r_icon, **kw)
            y += high + gap

    def _cards_system(self):
        self._boxes(("#1b1c1f", .88), 18)

    def _glass_system(self):
        self._boxes(("#ffffff", .16), None, 32)

    def _thumb_system(self):
        """Large names, as on the home page. The most used ones are nearest to the thumb, so it is filled from below"""
        items = [Entry(self.app, label, icon, cmd) for _, group in self.groups for icon, label, cmd in group]
        y = self._title("System", 22)
        step = min(58, (self.h - y - 26) / len(items))
        y = self.h - 22 - step * len(items)
        for i, e in enumerate(items):
            self._name(e, 22, y + i * step, self.w - 40, step - 6)

    def _dots_system(self):
        a, grey = self.app, "#1c1d20"
        line = a.root.tk.call("font", "metrics", a.f_small, "-linespace")
        y = self._title("System") + 2
        cell = 60 + 6 + 2 * line
        step = min(196, (self.h - y - 20) / len(self.groups))
        for title, items in self.groups:
            self.bg.create_oval(24, y + 5, 32, y + 13, fill=a.pal["acc"], outline="")
            self.text(42, y, title.upper(), 13, fill="#a6a9ae")
            self.icons([Entry(a, label, icon, cmd) for icon, label, cmd in items], 12, y + 30, self.w - 24, 4, min(60, step - 36 - 6 - 2 * line), cell, fill=grey, ink=self.white, grey=True)
            y += step


# ---------------------------------------------------------------- Search
class Search(Launcher):
    """A field, and right below it (in "thumb" right above it, near the keyboard) what fits, straight on the wallpaper"""
    HIGH, STEP = 58, 60

    def __init__(self, app, kind, frame, initial=""):
        self.trial = initial is None             # make_ready: nobody sees this one
        self.words, self.board_up, self.index, self.job, self.entry, self.kb, self.rows, self.hits = initial or "", not initial, None, None, None, None, [], []
        super().__init__(app, kind, frame, page="search")
        if self.trial:
            return
        app.no_wait()
        app.bg(lambda: files_mod.index_names(app.files_backend.home()), self._indexed)

    @classmethod
    def ready(cls, app, kind, frame):
        cls(app, kind, frame, None)

    def _indexed(self, idx):
        if isinstance(idx, list) and self.frame.winfo_exists():
            self.index = idx
            if self.words.strip():
                self.fill()

    def _page(self):
        a, p = self.app, self.app.pal
        solid = p["tile2"]
        self.fixed = None
        if self.entry is not None:
            self.words = self.var.get()
        self.kb = a.keyboard(self.frame, self.key, "Open")
        if self.board_up and not self.trial:
            self.kb.pack(side="bottom", fill="x", pady=(0, self.low))        # (above the three buttons)
            self.frame.update_idletasks()
        low = self.kb.winfo_reqheight() if self.board_up else 18
        self.free_h = self.h - low
        self.below = self.kind == "thumb"               # the field is near the thumb there
        y = self.free_h - self.HIGH - 12 if self.below else 12
        self.pane(16, y, self.w - 32, self.HIGH, self.HIGH / 2, (solid, 1))
        draw_icon(self.bg, "search", 34, y + 18, 22, p["mut"], width=2.6)
        self.var = tk.StringVar(value=self.words)
        self.entry = tk.Entry(self.frame, textvariable=self.var, font=self.font(20), bg=solid, fg=p["fg"], insertbackground=p["acc"], insertwidth=2, relief="flat", bd=0,
                              highlightthickness=0, selectbackground=p["acc"], selectforeground=p["on_acc"])
        self.entry.place(x=70, y=y + 9, width=self.w - 32 - 70 - 40, height=self.HIGH - 18)
        self.entry.captures_side = True

        def toggle(c, w, h, lit):
            draw_icon(c, "kbd", (w - 26) / 2, (h - 26) / 2, 26, p["acc"] if self.board_up else p["mut"])
        Glass(self, self.w - 32 - 40, y + 5, 48, 48, toggle, self.toggle, r=24, fill=(solid, 1), title="Keyboard")
        for seq in ("<Return>", "<KP_Enter>"):
            self.entry.bind(seq, lambda e: self.key("\n"))
        self.entry.bind("<ButtonRelease-1>", lambda e: None if self.board_up else self.toggle())
        self.var.trace_add("write", lambda *_: self.soon())
        self.box = (22, 14, self.w - 44, y - 22) if self.below else (22, y + self.HIGH + 14, self.w - 44, self.free_h - y - self.HIGH - 20)
        self.fixed = len(self.stores)
        self.fill()
        if not self.trial:
            self.entry.focus_set()
            self.entry.icursor("end")

    def kind_of_page(self):
        return self.page, self.board_up

    def toggle(self):
        self.board_up = not self.board_up
        self.size = None
        self._build(self.w, self.h + self.low)

    def key(self, k):
        if k != "\n":
            type_into(self.entry, k)
            return
        if self.job:                             # the rows are a moment behind the text
            self.app.root.after_cancel(self.job)
            self.fill()
        if self.hits and self.words.strip():
            self.hits[0].command()

    def soon(self):
        if self.job:
            self.app.root.after_cancel(self.job)
        self.job = self.app.root.after(70, self.fill)

    def found(self, n):
        """[(entry, what is said about it)], at most n"""
        a, t = self.app, self.words
        out = [(Entry(a, x[1], x[3], lambda x=x: a.run_action(x)), x[2]) for x in a.search_actions(t)]
        out += [(Entry(a, x.name, x.icon, lambda x=x: a.open_app(x), x), getattr(x, "comment", "") or "") for x in catalog.search(a.apps, t)]
        home = a.files_backend.home()
        out += [(Entry(a, name, "doc", lambda f=path: a._open_found(f)), path.replace(home, "~", 1).rsplit("/", 1)[0]) for name, path in files_mod.find_names(self.index or [], t)]
        return out[:n], len(out)

    def fill(self):
        self.job = None
        if self.fixed is None or not self.frame.winfo_exists():
            return
        for r in self.rows:
            r.destroy()
        for d in self.stores[self.fixed:]:       # their pictures
            d.clear()
        del self.stores[self.fixed:]
        self.bg.delete("say")
        self.words = self.var.get()
        if not self.trial and self.app.stack and self.app.stack[-1][0] == "search" and self.app.current_page is self:
            self.app.stack[-1] = ("search", {"initial": self.words} if self.words else {})      # (Back finds the whole word again)
        x, y, w, h = self.box
        self.rows, self.hits = [], []
        if not self.words.strip():
            self._before(x, y, w, h)
            return
        n = max(1, int(h // self.STEP))
        hits, all_ = self.found(n)
        self.hits = [e for e, _ in hits]
        if not hits:
            self.bg.create_text(self.w / 2, y + (h - 40 if self.below else 40), text="No match.", fill=self.soft, font=self.font(18), tags="say")
        for i, (e, sub) in enumerate(hits):
            at = y + h - (i + 1) * self.STEP if self.below else y + i * self.STEP         # the best one is next to the field
            self.rows.append(self._name(e, x, at, w, self.STEP - 6, sub=sub))

    def _before(self, x, y, w, h):
        """Nothing typed yet: what you used last"""
        a = self.app
        line = a.root.tk.call("font", "metrics", a.f_small, "-linespace")
        step = 58 + 6 + 2 * line + 8
        rows = max(0, min(2, int((h - 34) // step)))
        by = {i.id: i for i in a.apps}
        ids = list(dict.fromkeys([*a.s["recent"], *a.s["favourites"], *(i.id for i in a.apps)]))
        items = [Entry(a, by[i].name, by[i].icon, lambda i=i: a.open_app(by[i]), by[i]) for i in ids if i in by][:4 * rows]
        top = y + h - rows * step - 30 if self.below else y
        if items:
            self.bg.create_text(x + 6, top + 4, text="Used last" if a.s["recent"] else "Apps", anchor="nw", fill=self.soft, font=self.font(15), tags="say")
        grey = {"fill": "#1c1d20", "ink": self.white, "grey": True} if self.kind == "dots" else {}
        cell = w / 4
        for i, e in enumerate(items):
            self.rows.append(self.icon(e, x + i % 4 * cell, top + 32 + i // 4 * step, cell, 58, r={"cards": 20, "glass": 18}.get(self.kind), **grey))


def page_there(app):
    """Is there the room for them? Else Tapdeck's usual pages"""
    return app.launcher() is not None and Image is not None and app.tall() and app.root.winfo_height() >= 640


def make_ready(app, which=(("system", System), ("search", Search))):
    """While nothing happens: the pictures of these pages, so that the first time is as quick as every other one"""
    if not which:
        app.make_page_ready()
        return
    if not app.smooth or not app.stack:
        return
    if not page_there(app):                      # (a phone that lies on its side: its pictures all the same)
        pictures_ready(app)
        app.root.after(600, app.make_page_ready)
        return
    if app.stack[-1][0] != "home" or app.overlay is not None or app.cover.open() or getattr(app, "_slide", None) or not app.s["welcomed"]:
        app.root.after(4000, make_ready, app, which)
        return
    name, page = which[0]
    w, h = app.stage.winfo_width(), app.stage.winfo_height()
    beside = tk.Frame(app.stage, bg=app.pal["bg"])
    beside.place(x=w + 50, y=0, width=w, height=h)
    try:
        page.ready(app, app.launcher(), beside)
    finally:
        beside.destroy()
    if name == "search":
        pictures_ready(app)
    app.root.after(600, make_ready, app, which[1:])


def pictures_ready(app):
    """The apps' pictures in the places where they are seen first: what was used last, the list of all apps, a page that opens"""
    by = {a.id: a.icon for a in app.apps}
    first = [by[i] for i in dict.fromkeys([*app.s["recent"], *app.s["favourites"], *by]) if i in by]
    app.icons.ahead([("grey:" if app.launcher() == "dots" else "") + i for i in first[:8] if i], round(58 * .62))
    app.icons.ahead([a.icon for a in app.apps][:24], Row.PICTURE)
    app.icons.ahead(first[:12], 74)


def fade(app):
    """The status bar above a page without wallpaper: the wallpaper's upper edge, going over into the page's colour"""
    kind, w, h = app.launcher(), app.root.winfo_width(), app.bar_h()
    if kind is None or Image is None or w < 100 or app.pal["bg"] != app.s.look_bg():
        return None
    key = (kind, w, h, app.wallpaper(), app.pal["bg"])
    if getattr(app, "_fade", (None,))[0] != key:
        z = scale()
        whole = paint_wall(kind, round(w * z), round(app.root.winfo_height() * z), app.wallpaper()).crop((0, 0, round(w * z), round(h * z)))
        ground = Image.new("RGB", whole.size, app.pal["bg"])
        ground.paste(whole, (0, 0), Image.linear_gradient("L").resize(whole.size).point(lambda v: 255 - v))
        app._fade = key, photo(app, ground)
    return app._fade[1]
