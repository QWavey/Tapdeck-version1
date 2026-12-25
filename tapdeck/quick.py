"""Quick settings: pull down from the status bar (or tap it, or press Up on the top row).

The panel is built once, shortly after start, and then waits just above the screen: pulling it only
moves one window, over the page that stays visible below. Everything is shown from the last known
state right away and refreshed when the panel has stopped moving. Hold Wi-Fi or Bluetooth (or tap the
arrow on it) for a floating window to switch networks and devices (popup.py)."""
import math
import subprocess
import time
import tkinter as tk

from .bt import picture
from . import anim, perf, sense, smooth, sound, ui
from .smooth import DARK
from .ui import Pressable, Segmented, Slider, draw_icon, resting, round_rect

ARROW = 54        # px on the right of a toggle that open its floating window


class QuickToggle(Pressable):
    """Big toggle: accent when on, grey when off, pulsing while busy. The arrow opens the details."""
    round = 16

    def __init__(self, master, pal, icon, label, on_tap, on_more, font=None, small=None, **kw):
        self.pal, self.icon, self.label, self.font, self.small = pal, icon, label, font, small
        self.on, self.sub, self.busy, self.known = False, "", False, True
        self._arrow = False

        def tapped():
            arrow, self._arrow = self._arrow, False
            (on_more if arrow else on_tap)()
        super().__init__(master, command=tapped, on_long=on_more, bg=kw.pop("bg", master["bg"]), **kw)

    def _down(self, e):
        self._x = e.x
        super()._down(e)

    def _up(self, e):
        """Only a finger's tap can hit the arrow, and it counts once: Enter on the marked tile always switches."""
        Pressable.last_tap = None
        super()._up(e)
        self._arrow = Pressable.last_tap is self and self._x > self.winfo_width() - ARROW

    def set(self, on, sub, known=True):
        changed, was = (on, sub, known, False) != (self.on, self.sub, self.known, self.busy), self.on_t
        self.on, self.sub, self.known, self.busy = on, sub, known, False
        if changed and was != float(on) and self.winfo_viewable():
            def step(t):                         # the colour goes over softly
                self.on_t = was + (on - was) * t
                self.redraw()
            if self._going:
                self._going.cancel()
            self._going = anim.Animation(self, 180, step)
        elif changed:
            if self._going:
                self._going.cancel()
            self.on_t = float(on)
            self.redraw()

    on_t, _going = 0.0, None

    def set_busy(self, sub=None):
        self.busy = True
        if sub:
            self.sub = sub
        self._pulse(0)

    def _pulse(self, i):
        if not self.busy or not self.winfo_exists():
            return
        self._phase = i
        self.redraw()
        self._root().after(1000 if resting() else 60, self._pulse, i + 1)

    def draw(self, pressed):
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        base, on = anim.mix(p["tile2"], p["acc"], self.on_t), self.on_t > .5
        if self.busy:
            base = anim.mix(base, p["bg"], 0.25 + 0.25 * math.sin(getattr(self, "_phase", 0) / 2.5))
        fill = anim.mix(base, anim.mix(p["held"], p["acc_dn"], self.on_t), self.press_t)
        fg = p["on_acc"] if on else p["fg"]
        mut = p["on_acc"] if on else p["mut"]
        round_rect(self, 0, 0, w, h, self.round, fill=fill, outline="")
        x = 58 if w >= 230 else 46                # (a narrow phone)
        draw_icon(self, self.icon, x - 44 if x == 58 else 8, (h - 32) / 2, 32, fg)
        chev = w - (ARROW + 20) / 2 if w >= 230 or ui.ROUND <= 1 else w - 32
        room = (w - ARROW if ui.ROUND <= 1 else chev - 4) - x
        for y, text, colour, font in ((h * .34, self.label, fg, self.font), (h * .68, self.sub, mut, self.small)):
            text, font = narrower(self, text, font, room)
            self.create_text(x, y, text=text, anchor="w", fill=colour, font=font)
        if ui.ROUND <= 1:                         # (the square look: a line says that the arrow is a place of its own)
            self.create_line(w - ARROW, h * .28, w - ARROW, h * .72, fill=anim.mix(fill, fg, .3), width=1)
        draw_icon(self, "chev", chev, (h - 20) / 2, 20, fg)


class QuickTile(Pressable):
    """Shortcut: icon above a short label."""
    round = 14

    def __init__(self, master, pal, icon, label, command, font=None, **kw):
        self.pal, self.icon, self.label, self.font = pal, icon, label, font
        super().__init__(master, command=command, bg=master["bg"], **kw)

    def draw(self, pressed):
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        fill = anim.mix(p["tile2"], p["acc"], self.press_t)
        fg = p["on_acc"] if self.press_t > 0.5 else p["fg"]
        round_rect(self, 0, 0, w, h, self.round, fill=fill, outline="")
        draw_icon(self, self.icon, (w - 26) / 2, h * 0.13, 26, fg)
        self.create_text(w / 2, h * 0.78, text=clip_text(self, self.label, self.font, w - 6), fill=fg, font=self.font)


def clip_text(widget, text, font, room):
    """The text, shortened with … when it is wider than `room` px (never cut in the middle of a letter)."""
    # (the window is named, or Tk takes a text like "-d" for its own option -displayof)
    wide = lambda t: widget.tk.call("font", "measure", font, "-displayof", widget._w, t)  # noqa: E731
    if not font or wide(text) <= room:
        return text
    while text and wide(text + "…") > room:
        text = text[:-1]
    return text + "…"


def narrower(widget, text, font, room):
    """(text, font) that fit into `room` px: letters up to a fifth smaller, and only then a shorter text"""
    if not font or not isinstance(font, (tuple, list)):
        return clip_text(widget, text, font, room), font
    wide = lambda f: widget.tk.call("font", "measure", f, "-displayof", widget._w, text)  # noqa: E731
    size, least = abs(font[1]), max(9, round(abs(font[1]) * .8))
    while size > least and wide((font[0], -size, *font[2:])) > room:
        size -= 1
    font = (font[0], -size, *font[2:])
    return clip_text(widget, text, font, room), font


def two_lines_fit(widget, text, font, room):
    """The text on one line, or on two when it has a space; what is still too long is shortened."""
    if widget.tk.call("font", "measure", font, "-displayof", widget._w, text) <= room or " " not in text:
        return clip_text(widget, text, font, room)
    words = text.split()
    i = min(range(1, len(words)), key=lambda n: abs(len(" ".join(words[:n])) - len(" ".join(words[n:]))))
    return "\n".join(clip_text(widget, " ".join(part), font, room) for part in (words[:i], words[i:]))


class QuickPanel(tk.Frame):
    """Direct child of the window; app.overlay points to it while it is open."""
    jobs, bars = (), ()                          # what works in the background (only drawn on an upright phone)

    def __init__(self, app):
        p = app.pal
        super().__init__(app.root, bg=p["tile"])
        # a curtain: the content stands still, only the panel's lower edge (with the grip) moves
        self.box = tk.Frame(self, bg=p["tile"], padx=12)
        self.shade = None               # covers the page under the open panel
        self.app, self.pal = app, p
        self.shape = app.launcher(), app.tall()
        self.state = "hidden"           # hidden | moving | open
        self.y = 0
        self.known = getattr(app, "quick_state", None) or {}
        app.quick_state = self.known
        self._after_move = []
        self._an = None
        self._t = {"bright": 0.0, "vol": 0.0}
        self._running, self._waiting = set(), {}
        self._build()
        self._acts = dict.fromkeys(self.READERS, 0)       # what you changed since: an older reading is not shown
        self.bind("<ButtonPress-1>", self._outside)
        self.bind("<ButtonRelease-1>", lambda e: app.banner_tap(e) if e.widget is self else None)
        self.place(x=0, relwidth=1)
        self._park()
        self._show_known()

    # ------------------------------------------------------------ building
    def _build(self):
        app, p = self.app, self.pal
        bg = p["tile"]
        head = tk.Frame(self.box, bg=bg, height=40)
        head.pack(fill="x", pady=(6 + app.free_top(), 6))
        head.pack_propagate(False)
        self.clock = tk.Label(head, bg=bg, fg=p["fg"], font=app.f_title)
        self.clock.pack(side="left", padx=(2, 10))
        self.date = tk.Label(head, bg=bg, fg=p["mut"], font=app.f_small)
        self.date.pack(side="left")
        gear = Pressable(head, command=lambda: self._leave(lambda: app.go("system")), width=44, height=40, bg=bg)
        gear.pal = p
        gear.draw = lambda pr: draw_icon(gear, "gear", 9, 7, 26, anim.mix(p["mut"], p["ink"], gear.press_t))
        gear.pack(side="right")
        self.info = tk.Label(head, bg=bg, fg=p["mut"], font=app.f_small)
        self.info.pack(side="right", padx=(0, 6))

        more = 14 if app.tall() else 0           # px: an upright phone has room for higher buttons
        row = tk.Frame(self.box, bg=bg)
        row.pack(fill="x")
        self.wifi = QuickToggle(row, p, "wifi", "Wi-Fi", self._tap_wifi, lambda: self.more("wifi"),
                                font=app.f_bold, small=app.f_small, width=280, height=74 + more)
        self.bt = QuickToggle(row, p, "bt", "Bluetooth", self._tap_bt, lambda: self.more("bluetooth"),
                              font=app.f_bold, small=app.f_small, width=280, height=74 + more)
        for i, t in enumerate((self.wifi, self.bt)):
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            row.columnconfigure(i, weight=1, uniform="q")
        # only where the phone can say how it is held (PocketTerm OS). It has its place as soon as that is known: _show
        self.turn = QuickToggle(row, p, "turn", "Auto-rotate", lambda: self._sense("turn"), lambda: self._leave(lambda: app.go("display")), font=app.f_bold, small=app.f_small,
                                width=280, height=74 + more) if sense.there() else None

        self.bright = self._slider_row("sys", lambda v, f: self._bright(v, f), None)
        self.auto = self._auto_sign(self.bright) if sense.there() else None
        self.bright.why_not = lambda: self.app.toast((self.known.get("screen") or {}).get("detail") or "Still looking how this screen can be dimmed")
        self.vol = self._slider_row("speaker", lambda v, f: self._volume(v, f), self._mute)

        self.prow = tk.Frame(self.box, bg=bg)
        self.prow.pack(fill="x", pady=(8, 0))
        self.perf = Segmented(self.prow, p, perf.MODES, None, self._set_perf, font=app.f_small, height=42 + more)

        sc = tk.Frame(self.box, bg=bg)
        sc.pack(fill="x", pady=(10, 0))
        tiles = [("update", "Update", lambda: app.go("update")), ("term", "Terminal", app.open_terminal),
                 ("image", "Display", lambda: app.go("display")), ("camera", "Screenshot" if app.root.winfo_width() >= 480 else "Capture", None),
                 ("refresh", "Reload", self._ask_restart), ("power", "Power", lambda: app.go("sys_power"))]
        for i, (icon, label, fn) in enumerate(tiles):
            cmd = self._capture if fn is None else (lambda fn=fn: self._leave(fn))
            QuickTile(sc, p, icon, label, cmd, font=app.f_nav, width=60, height=64 + more).grid(
                row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0))
            sc.columnconfigure(i, weight=1, uniform="t")
        foot = self.foot = tk.Frame(self, bg=bg)
        foot.place(x=0, rely=1.0, relwidth=1, height=self.FOOT, anchor="sw")
        grip = tk.Canvas(foot, height=22, width=10, bg=bg, highlightthickness=0)
        grip.pack(fill="x")
        grip.bind("<Configure>", lambda e: (grip.delete("all"), round_rect(
            grip, e.width / 2 - 28, 9, e.width / 2 + 28, 14, 3, fill=p["mut"], outline="")))
        grip.bind("<ButtonRelease-1>", lambda e: None if self.app_drag() else self.close())
        tk.Frame(foot, bg=p["line"], height=2).pack(fill="x")
        self.box.place(x=0, y=0, relwidth=1)
        self.box.bind("<Configure>", lambda e: self._grown())
        tk.Misc.tkraise(foot)

        def all_in(w):
            for c in w.winfo_children():
                yield c
                yield from all_in(c)
        self.taps = [w for w in all_in(self.box) if isinstance(w, Pressable)]
        if self.soft:
            for w in self.taps:
                if isinstance(w, (QuickToggle, QuickTile)):
                    w.round = 30 if app.launcher() == "dots" or isinstance(w, QuickToggle) else 24          # (30: a whole pill, no straight piece at its ends)
        self.news = tk.Frame(self.box, bg=bg)
        self.news.pack(fill="x")

    def _show_news(self):
        """The last notices, on a screen with room for them."""
        app, p = self.app, self.pal
        if not app.tall():
            return
        from . import jobs
        self.jobs = jobs.running() if app.ptos else []
        now = [j["title"] for j in self.jobs], getattr(app, "notice_log", [])[:3]
        if now == self.news_of and not self.jobs:
            return                               # (they are there, and drawn)
        self.news_of = now
        for w in self.news.winfo_children():
            w.destroy()
        self.bars = [self._job(n) for n in range(min(3, len(self.jobs)))]
        for when, text in getattr(app, "notice_log", [])[:3]:
            c = Pressable(self.news, command=lambda: self._leave(app.show_notices), width=200, height=62, bg=p["tile"])
            c.pal = p

            def draw(pressed, c=c, when=when, text=text.replace("\n", " · ")):
                w, h = c.winfo_width(), c.winfo_height()
                round_rect(c, 0, 0, w, h, 22, fill=anim.mix(p["tile2"], p["acc"], .3 * c.press_t), outline="")
                c.create_text(16, h * .32, text=clip_text(c, text, app.f_small, w - 32), anchor="w", fill=p["fg"], font=app.f_small)
                c.create_text(16, h * .7, text=when, anchor="w", fill=p["mut"], font=app.f_nav)
            c.draw = draw
            c.pack(fill="x", pady=(8, 0))

    news_of = None

    def _job(self, n):
        """Something that works in the background, and how far it is"""
        app, p = self.app, self.pal

        def tap():
            name = self.jobs[n]["app"] if n < len(self.jobs) else ""
            if name:
                self._leave(lambda: subprocess.Popen([name], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        c = Pressable(self.news, command=tap, width=200, height=84, bg=p["tile"])
        c.pal = p

        def draw(pressed):
            if n >= len(self.jobs):
                return
            j, w, h = self.jobs[n], c.winfo_width(), c.winfo_height()
            round_rect(c, 0, 0, w, h, 22, fill=anim.mix(p["tile2"], p["acc"], .3 * c.press_t), outline="")
            right = w - 16
            if j["done"] is not None:
                right -= c.tk.call("font", "measure", app.f_bold, "-displayof", c._w, "100 %") + 8
                c.create_text(w - 16, h * .26, text=f"{j['done']:.0f} %", anchor="e", fill=p["ink"], font=app.f_bold)
            c.create_text(16, h * .26, text=clip_text(c, j["title"], app.f_bold, right - 16), anchor="w", fill=p["fg"], font=app.f_bold)
            c.create_text(16, h * .55, text=clip_text(c, j["say"], app.f_nav, w - 32), anchor="w", fill=p["mut"], font=app.f_nav)
            y = h * .8
            round_rect(c, 16, y - 3, w - 16, y + 3, 3, fill=anim.mix(p["tile2"], p["mut"], .35), outline="")
            if j["done"]:
                round_rect(c, 16, y - 3, max(22, 16 + (w - 32) * j["done"] / 100), y + 3, 3, fill=p["acc"], outline="")
        c.draw = draw
        c.pack(fill="x", pady=(8, 0))
        return c

    def _jobs_tick(self):
        """Once a second while the panel is open"""
        from . import jobs
        if not self.winfo_exists() or self.state == "hidden" or not self.app.ptos or not self.app.tall():
            return
        if self.state == "open":
            now = jobs.running()
            if len(now) != len(self.jobs):
                self._show_news()
            else:
                self.jobs = now
                for c in self.bars:
                    c.redraw()
        self.after(1000, self._jobs_tick)

    @property
    def soft(self):
        return self.app.tall() or bool(self.app.launcher())

    def _slider_row(self, icon, on_change, on_icon):
        p = self.pal
        r = tk.Frame(self.box, bg=p["tile"])
        gap = 8 if self.app.tall() else 0
        r.pack(fill="x", pady=(8 + gap if icon == "sys" else 2 + gap, 0))
        b = Pressable(r, command=on_icon, width=44, height=44, bg=p["tile"])
        b.pal, b.icon, b.hot = p, icon, False
        b.draw = lambda pr: draw_icon(b, b.icon, 6, 7, 30, anim.mix(p["ink"] if b.hot else p["mut"], p["fg"] if b.hot else p["ink"], b.press_t))
        b.pack(side="left")
        pct = tk.Label(r, text="", bg=p["tile"], fg=p["mut"], font=self.app.f_small, width=5, anchor="e")
        pct.pack(side="right")
        s = Slider(r, p, 0.0, on_change, height=54 if self.soft else 44, bg=p["tile"])
        s.fat = self.soft
        s.pack(side="left", fill="x", expand=True, padx=(4, 0))
        s.icon_btn, s.pct = b, pct
        s.enabled = False
        return s

    def _auto_sign(self, slider):
        """A small A beside the brightness: it follows the light"""
        p, app = self.pal, self.app
        b = Pressable(slider.master, command=lambda: self._sense("light"), width=50, height=48, bg=p["tile"])
        b.pal, b.on = p, False

        def draw(pressed):
            r, (x, y) = 14, (b.winfo_width() / 2, b.winfo_height() / 2)
            back = anim.mix(p["acc"] if b.on else p["tile"], p["held"], b.press_t)
            round_rect(b, x - r, y - r, x + r, y + r, r, fill=back, outline="")
            if not b.on:
                b.create_oval(x - r + 1, y - r + 1, x + r - 1, y + r - 1, outline=p["mut"], width=2)
            b.create_text(x, y, text="A", fill=p["on_acc"] if b.on else p["mut"], font=app.f_bold)
        b.draw = draw
        return b

    # ------------------------------------------------------------ moving
    def app_drag(self):
        return bool(Pressable.gestures and Pressable.gestures.was_drag())

    FOOT = 24

    def _height(self):
        return self.box.winfo_reqheight() + self.FOOT

    def _park(self):
        """Out of sight above the window. On a phone as high as it is, with its finished picture (smooth.py): else all of it had to be drawn anew at every pull, before
        anything moved"""
        if self.app.smooth:
            self.h = self._height()
            self.place_configure(y=-self.h - 10, height=self.h)
        else:
            self.place_configure(y=-6, height=2)

    def draw_ahead(self):
        """While nothing happens"""
        if self.winfo_exists() and self.app.smooth and self.state == "hidden" and not self._up:
            self.update_idletasks()
            self._park()
            smooth.painted(self.app.root, self)

    def _put(self, y):
        """y = how far the lower edge is above its place (0 = open, -h = closed)."""
        self.y = y
        if getattr(self.app, "smooth", False):   # it keeps its picture: the whole panel comes down, as on a phone, and nothing on it is drawn anew
            self.place_configure(y=y, height=self.h)
            self._shadow()
        else:
            self.place_configure(y=0, height=max(1, self.h + y))

    _shadow_at = 0.0

    def _shadow(self):
        """The page below gets as dark as the panel is open, also under a finger that pulls it back and forth"""
        veil = getattr(self.shade, "veil", None) if self.shade is not None else None
        now = time.monotonic()
        if veil is not None and (now - self._shadow_at > .022 or self.y in (0, -self.h)):         # (a whole screen: not in every step)
            self._shadow_at = now
            veil.set(DARK * max(0.0, 1 + self.y / max(1, self.h)))

    def _cover_rest(self):
        """The page under the open panel: covered, so no half rows look out. A tap there closes."""
        if self.shade is None or not self.shade.winfo_exists():
            p = self.pal
            self.shade = tk.Frame(self.app.root, bg=p["bg"])
            if not self.app.smooth:
                hint = tk.Label(self.shade, text="Tap here or swipe up to close", bg=p["bg"], fg=p["mut"], font=self.app.f_small)
                hint.place(relx=0.5, rely=0.5, anchor="center")
        if self.app.smooth:                      # from the first moment: it gets darker with the way of the panel
            if not self.shade.winfo_ismapped():
                self.app.ground(self.shade)
            self.shade.place(x=0, y=0, relwidth=1, relheight=1)
            self._shadow()
        else:
            self.shade.place(x=0, y=self.h, relwidth=1, relheight=1, height=-self.h)
        tk.Misc.tkraise(self.shade)
        tk.Misc.tkraise(self)

    def _grown(self):
        """The performance row arrived while the panel is open."""
        if self.state == "open" and self.app.overlay is self and self.h != self._height():
            self.h = self._height()
            self._put(0)
            self._cover_rest()

    def _uncover(self):
        if self.shade is not None and self.shade.winfo_exists():
            if self.app.smooth:                  # (with its picture of the whole screen)
                self.shade.destroy()
                self.shade = None
            else:
                self.shade.place_forget()

    def begin(self):
        """Take over the screen (before the first pixel shows)."""
        app = self.app
        if self._an:
            self._an.cancel()
        if self._up:                     # (pulled again before it was gone)
            self._up.cancel()
            self._gone_up()
        self._show_clock()
        self._show_news()
        self.after(1000, self._jobs_tick)
        self.update_idletasks()         # a panel built just now does not know its height yet
        self.h = self._height()
        self.state = "moving"
        app.keys_to_overlay()
        app.overlay = self
        app.overlay_cancel = None
        app.quick_ctl = {"follow": self.follow, "settle": self.settle, "close": self.close, "ov": self}
        self._put(-self.h)
        if app.smooth:
            self._cover_rest()
        tk.Misc.tkraise(self)

    def open(self):
        self.begin()
        for w in self.taps:             # the second tap of a double tap on the status bar is not for what comes there
            w.armed_at = time.monotonic() + 0.4
        self._glide(0, 240)

    def follow(self, dy):
        """While the finger drags down from the status bar, the panel moves with it."""
        if self.state == "moving":
            self._put(min(0, -self.h + max(0, dy)))

    def settle(self, dy, velocity=0.0):
        """Finger lifted: open if pulled far or fast enough, otherwise slide back up. The panel keeps
        the speed of the finger, so letting go feels like one movement."""
        if self.state != "moving":
            return
        opens = dy > self.h * 0.3 or velocity > 0.5
        target = 0 if opens and velocity > -0.3 else -self.h
        ms = max(90, min(240, abs(target - self.y) / max(abs(velocity), 1.3)))
        self._glide(target, ms)

    def _glide(self, target, ms):
        if self._an:
            self._an.cancel()
        self.state = "moving"
        y0 = self.y
        if target < 0:
            self._release_grab()
            if not self.app.smooth:
                self._uncover()
        self._an = anim.Animation(self, ms if y0 != target else 0, lambda t: self._put(round(y0 + (target - y0) * t)),
                                  done=self._opened if target == 0 else self._closed, ease=anim.ease_out)

    def _opened(self):
        self.state = "open"
        try:
            self.grab_set()              # taps next to the panel reach _outside instead of the page
        except tk.TclError:
            pass
        if Pressable.gestures:
            Pressable.gestures.sheet = self
        self._cover_rest()
        todo, self._after_move = self._after_move, []
        for fn in todo:
            fn()
        self.refresh()

    def resume(self):
        """The floating window above was closed: this panel handles taps again."""
        self.state = "open"
        try:
            self.grab_set()
        except tk.TclError:
            pass
        if Pressable.gestures:
            Pressable.gestures.sheet = self
        self._grown()                    # (something arrived while the window lay over it)

    def _closed(self):
        self.state = "hidden"
        if self.app.overlay is self:
            self.app.overlay = None
            self.app._keys_back()
        self._uncover()
        self._park()
        self.app.repaint()

    def _release_grab(self):
        if Pressable.gestures and Pressable.gestures.sheet is self:
            Pressable.gestures.sheet = None
        try:
            self.grab_release()
        except tk.TclError:
            pass

    def close(self):
        if self.state != "hidden":
            self._glide(-self.h, 190)

    def hide(self):
        """At once, without sliding (another page or dialog takes the screen)."""
        if self._an:
            self._an.cancel()
        self._release_grab()
        self.h = self._height()
        self._closed()

    # finger drags the open panel up (Gestures calls these)
    def sheet_drag(self, dy):
        if self.state != "moving" and not self.app.smooth:
            self._uncover()
        self.state = "moving"
        self._put(max(-self.h, min(0, dy)))

    def sheet_drop(self, dy, velocity):
        closes = dy < -self.h * 0.22 or velocity < -0.4
        target = -self.h if closes else 0
        self._glide(target, max(90, min(240, abs(target - self.y) / max(abs(velocity), 1.3))))

    def _outside(self, e):
        if e.widget is self and self.state == "open" and not (0 <= e.y < self.winfo_height()) and not self.app.on_banner(e):
            self.close()

    def _leave(self, fn):
        """To a page: the panel goes up at once, as a finished picture, and that page comes in as soon as it is ready. (Before, one saw nothing until it was)"""
        app, shade = self.app, self.shade
        veil = getattr(shade, "veil", None) if shade is not None and shade.winfo_exists() else None
        if not app.smooth or not anim.ENABLED or veil is None or self.state != "open" or app.overlay is not self:
            self.hide()
            fn()
            return
        self._release_grab()
        self.state, app.overlay, app.overlay_cancel = "hidden", None, None
        app._keys_back()
        self._up = smooth.Glide(app.root, [(self, 0, self.y, 0, -self.h)], 200, self._gone_up, gone=[self])
        app.bright = smooth.Glide(app.root, [], 90, ease=lambda t: t, veil=(veil, veil.part, 0.0), gone=[shade])        # (until then the page would come in behind its picture)
        fn()

    _up = None                                   # on its way up while another page comes in

    def _gone_up(self):
        """Tk hears of it"""
        self._up = None
        if self.state == "hidden" and self.winfo_exists():       # (another theme meanwhile: there is a new panel)
            self._uncover()
            self._park()
            smooth.shown(self.app.root, self)

    # ------------------------------------------------------------ state
    def when_still(self, fn):
        """Run fn now, or when the panel has stopped (nothing is redrawn while it moves)."""
        def run(*a):
            if not self.winfo_exists():
                return
            if self.state == "moving":
                self._after_move.append(lambda: fn(*a))
            else:
                fn(*a)
        return run

    def _show_clock(self):
        t = time.localtime()
        self.clock.configure(text=time.strftime("%H:%M", t))
        self.date.configure(text=time.strftime("%a %d %b", t))
        st, bits = self.app.status or {}, []
        if st.get("temp") is not None:
            bits.append(f"{st['temp']:.0f}°C")
        if st.get("battery") is not None:
            bits.append(("⚡ " if st.get("charging") else "") + f"{st['battery']}%")
        self.info.configure(text="   ".join(bits))

    READERS = {"wifi": lambda a: a.net.status(), "bt": lambda a: a.bt.status(), "audio": lambda a: a.audio.status(),
               "screen": lambda a: a.screen.status(a.s["bright_method"]), "sense": lambda a: sense.status() or {},
               "perf": lambda a: {"how": "ppd", "mode": "balanced"} if a.preview else perf.status()}

    def refresh(self, *keys):
        """Read the real state in the background, each part on its own: quick ones show up first."""
        for k in keys or self.READERS:
            self.app.bg(lambda k=k: self.READERS[k](self.app),
                        self.when_still(lambda res, k=k, act=self._acts[k]: self._got(k, res, act)))

    def _got(self, key, res, act=None):
        if act is not None and act != self._acts[key]:
            return                       # read before your last tap
        self.known[key] = res if isinstance(res, dict) else {}      # (a tuple is an error from app.bg)
        self._show(key)

    def _show_known(self):
        for k in self.READERS:
            self._show(k)

    def _show(self, key):
        d = self.known.get(key)
        if key == "wifi":
            if d is None:
                self.wifi.set(False, "…", True)
            else:
                on = bool(d.get("radio"))
                ssid = next((w["connection"] for w in d.get("wifi", []) if w["connection"]), None)
                self.wifi.set(on, (ssid or "not connected") if on else ("off" if d.get("nm") else "not available"),
                              bool(d.get("nm")))
        elif key == "bt":
            if d is None:
                self.bt.set(False, "…", True)
            else:
                on = bool(d.get("powered"))
                first = next(iter(d.get("connected", [])), None)
                name = first["name"] if first else None
                self.bt.icon = picture(first) if first else "bt"       # what is connected: headset, keyboard …
                self.bt.set(on, (name or ("on" if on else "off")) if d.get("controller") else
                            ("service is off" if d.get("service") is False else
                             "no adapter" if d.get("available") else "not available"), bool(d.get("controller")))
        elif key == "audio":
            d = d or {}
            self._set_slider(self.vol, bool(d.get("tool")), d.get("volume") or 0.0)
            self._show_mute(bool(d.get("muted")))
        elif key == "screen":
            d = d or {}
            self._set_slider(self.bright, bool(d.get("mode")), d.get("value") or 0.0)
        elif key == "sense" and self.turn is not None:
            d = d or {}
            self.turn.set(bool(d.get("turn")), "the picture turns with the phone" if d.get("turn") else "off, a small button offers it")
            if bool(d.get("can_turn")) != bool(self.turn.winfo_manager()):
                if not d.get("can_turn"):
                    self.turn.grid_forget()
                elif self.app.tall():
                    self.turn.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
                else:                                    # lying there is no room for one more row, but beside them
                    self.turn.grid(row=0, column=2, sticky="nsew", padx=(8, 0))
                self.turn.master.columnconfigure(2, weight=int(bool(d.get("can_turn")) and not self.app.tall()), uniform="q" if d.get("can_turn") and not self.app.tall() else "")
            self.auto.on = bool(d.get("light"))
            self.auto.redraw()
            if bool(d.get("can_light")) != bool(self.auto.winfo_manager()):
                self.auto.pack(side="right", before=self.bright.pct) if d.get("can_light") else self.auto.pack_forget()
                if d.get("can_light"):                   # right beside the slider, the number stays at the edge
                    self.bright.pct.pack_configure(before=self.auto)
        elif key == "perf":
            if d and d.get("how"):
                self.perf.set_value(d.get("mode"))
                if not self.perf.winfo_manager():
                    self.perf.pack(fill="x")
            elif self.perf.winfo_manager():
                self.perf.pack_forget()
                self.prow.configure(height=1)

    def _set_slider(self, s, enabled, value):
        s.enabled = enabled
        s.set(value)
        s.pct.configure(text=f"{round(value * 100)}%" if enabled else "–")

    def _show_mute(self, muted):
        b = self.vol.icon_btn
        b.icon, b.hot = ("mute" if muted else "speaker"), muted
        b.redraw()

    # ------------------------------------------------------------ actions
    def _throttled(self, key, final):
        now = time.monotonic()
        if not final and now - self._t[key] < 0.12:
            return True
        self._t[key] = now
        return False

    def _latest(self, key, work, done):
        """One call per slider at a time, and of those that wait only the newest: so a slow older call
        can't end last and win."""
        if key in self._running:
            self._waiting[key] = (work, done)
            return
        self._running.add(key)

        def finished(res):
            self._running.discard(key)
            if key in self._waiting:
                self._latest(key, *self._waiting.pop(key))
            done(res)
        self.app.bg(work, finished)

    def _failed(self, key, msg, fallback):
        """Say it, and show the real state again."""
        self._acts[key] += 1
        self.app.toast(((msg or "").strip() or fallback)[-90:])
        self.refresh(key)

    def _bright(self, v, final):
        d = self.known.get("screen") or {}
        self.bright.pct.configure(text=f"{round(v * 100)}%")
        if not d.get("mode") or self._throttled("bright", final):
            return
        d["value"] = v
        self._acts["screen"] += 1
        app = self.app

        def done(res):
            ok, msg, script = res
            if not ok and script and final:
                app.as_root("change the screen brightness", script, lambda rc, out: rc and
                            self._failed("screen", out, "Could not change the brightness"), on_cancel=lambda: self.refresh("screen"))
            elif not ok and final:
                self._failed("screen", msg, "Could not change the brightness")
            elif final and d["mode"] == "own":
                app.s.set("dim", round(v, 3))    # (the extension begins with it after the next login)
        self._latest("bright", lambda: app.screen.set_level(d["mode"], v), done)

    def _volume(self, v, final):
        d = self.known.get("audio") or {}
        self.vol.pct.configure(text=f"{round(v * 100)}%")
        if not d.get("tool") or self._throttled("vol", final):
            return
        d["volume"] = v
        self._acts["audio"] += 1
        app = self.app

        def done(r):          # a short chime at the new volume lets you hear how loud it is
            failed = r is False or (isinstance(r, tuple) and r and r[0] is False)
            if not failed and not d.get("muted") and app.s["tap_sound"] != "off":
                sound.play(app.s["tap_sound"], "level")
            elif failed and final:
                self._failed("audio", r[1] if r else "", "Could not change the volume")
        self._latest("vol", lambda: app.audio.set_volume(d["tool"], v), done)

    def _mute(self):
        d = self.known.get("audio") or {}
        if not d.get("tool"):
            return
        d["muted"] = not d.get("muted")
        self._acts["audio"] += 1
        self._show_mute(d["muted"])
        self.app.bg(lambda: self.app.audio.set_muted(d["tool"], d["muted"]),
                    lambda r: None if r[0] else self._failed("audio", r[1], "Could not switch the sound"))

    def _set_perf(self, mode):
        app, d = self.app, self.known.get("perf") or {}
        name = dict(perf.MODES)[mode]
        if app.preview:
            app.toast("Preview: mode " + name)
            return
        d["mode"] = mode
        self._acts["perf"] += 1

        def done(res):
            self._acts["perf"] += 1
            ok, msg, script = res
            if not ok and script:
                app.as_root("change the performance mode", script,
                            lambda rc, o: (app.toast("Mode: " + name if rc == 0 else o[-90:]), self.refresh("perf")),
                            on_cancel=lambda: self.refresh("perf"))
            else:
                app.toast("Mode: " + name if ok else msg[:90])
                if not ok:
                    self.refresh("perf")          # the highlight goes back to the real mode
        app.bg(lambda: perf.set_mode(d.get("how"), mode), done)

    def _switch(self, tile, page, key, fn, script, reason):
        app = self.app
        if tile.busy:
            return
        if not tile.known:
            self._leave(lambda: app.go(page))
            return
        target = not tile.on
        tile.set_busy("turning on…" if target else "turning off…")
        self._acts[key] += 1

        def done(res):
            self._acts[key] += 1
            ok, out, needs_root = res
            if not ok and needs_root:
                app.as_root(reason, script(target), lambda rc, o: self.refresh(key), on_cancel=lambda: self.refresh(key))
                return
            if not ok:
                app.toast((out or "That did not work").strip()[-90:])
            # Wi-Fi needs a moment to join its network again: look a second time
            self.refresh(key)
            app.root.after(2500, lambda: self.winfo_exists() and self.refresh(key))
        app.bg(lambda: fn(target), done)

    def _sense(self, what):
        """Auto-rotate, or the brightness that follows the light"""
        d = self.known.get("sense") or {}
        on = d[what] = not d.get(what)
        self._acts["sense"] += 1
        self._show("sense")

        def done(res):
            self._acts["sense"] += 1
            if not res[0]:
                self._failed("sense", res[1], "This did not work")
            elif what == "light" and on:                 # it gets as bright as it should be in a moment: the slider shows it
                for ms in (900, 2500):
                    self.app.root.after(ms, lambda: self.winfo_exists() and self.state == "open" and self.refresh("screen"))
        self.app.bg(lambda: sense.switch(what, on), done)

    def _tap_wifi(self):
        self._switch(self.wifi, "wifi", "wifi", self.app.net.set_radio,
                     lambda on: f"nmcli radio wifi {'on' if on else 'off'}", "switch Wi-Fi")

    def _tap_bt(self):
        self._switch(self.bt, "bluetooth", "bt", self.app.bt.set_power,
                     lambda on: ("rfkill unblock bluetooth; " if on else "") + f"bluetoothctl power {'on' if on else 'off'}",
                     "switch Bluetooth")

    def more(self, kind):
        """Hold (or the arrow): a floating window on top of the panel."""
        from . import popup
        popup.open_popup(self.app, kind)

    def _capture(self):
        """The screenshot should show the page, not this panel."""
        self.hide()
        self.app.root.after(350, self.app.take_screenshot)

    def _ask_restart(self):
        app = self.app
        app.confirm("Restart Tapdeck?", app.copy_note() + "Use this when Tapdeck is slow or stuck" +
                    (". " if app.phone else " (also: Ctrl+Alt+R). ") +
                    "Programs running in Tapdeck's terminal tabs will be closed.", "Restart", app._restart)


def panel(app):
    """The app's panel, built when needed (again after a theme or text size change)."""
    q = getattr(app, "_quick", None)
    try:
        if q is not None and q.winfo_exists() and q.pal is app.pal and q.shape == (app.launcher(), app.tall()):
            return q
        if q is not None and q.winfo_exists():
            q.destroy()                 # (or the arrow keys still find its buttons, out of sight above the window)
    except tk.TclError:
        pass
    app._quick = QuickPanel(app)
    return app._quick


def prepare(app):
    """Shortly after start: build the panel and read the state once, so the first pull is instant."""
    if app.overlay is None and not getattr(app, "_closing", False):
        panel(app).refresh()
        app.root.after(600, app._quick.draw_ahead)
    elif not getattr(app, "_closing", False):
        app.root.after(4000, lambda: prepare(app))


def open_quick(app, drag=False):
    app.close_overlay(animate=False)
    q = panel(app)
    if drag:
        q.begin()
    else:
        q.open()
    return app.quick_ctl
