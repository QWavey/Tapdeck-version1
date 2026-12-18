"""Touch widget kit for Tk: line icons, tiles, rows, segmented controls and
a drag-to-scroll area. A tap fires on release, and only if the finger did not drag."""
import math
import tkinter as tk

DRAG_SLOP = 12  # px a finger may move and still count as a tap

# ---------------------------------------------------------------- icons
# Primitives in a 40 x 40 box: ("l", x1,y1,x2,y2,...) polyline, ("c", cx,cy,r) circle,
# ("a", cx,cy,r,start,extent) arc, ("r", x,y,w,h) rectangle, ("d", cx,cy,r) dot.
ICONS = {
    "wifi": [("a", 20, 34, 26, 45, 90), ("a", 20, 34, 17, 45, 90), ("a", 20, 34, 8, 45, 90), ("d", 20, 34, 2)],
    "net": [("r", 15, 4, 10, 9), ("r", 4, 27, 10, 9), ("r", 26, 27, 10, 9), ("l", 20, 13, 20, 20), ("l", 9, 27, 9, 20, 31, 20, 31, 27)],
    "sniff": [("c", 17, 17, 11), ("l", 25, 25, 36, 36), ("l", 10, 17, 13, 17, 15, 12, 19, 22, 21, 17, 24, 17)],
    "web": [("c", 20, 20, 15), ("l", 5, 20, 35, 20), ("a", 20, 20, 15, 60, 60), ("l", 20, 5, 20, 35)],
    "key": [("c", 13, 20, 7), ("l", 20, 20, 36, 20, 36, 26), ("l", 30, 20, 30, 25)],
    "shield": [("l", 20, 4, 34, 9, 34, 20, 20, 36, 6, 20, 6, 9, 20, 4), ("l", 14, 20, 19, 25, 27, 15)],
    "db": [("c", 20, 9, 0.1), ("a", 20, 10, 13, 0, 180), ("a", 20, 10, 13, 180, 180), ("l", 7, 10, 7, 30), ("l", 33, 10, 33, 30), ("a", 20, 30, 13, 180, 180)],
    "code": [("l", 14, 10, 5, 20, 14, 30), ("l", 26, 10, 35, 20, 26, 30), ("l", 23, 7, 17, 33)],
    "bolt": [("l", 23, 4, 9, 22, 20, 22, 17, 36, 31, 18, 20, 18, 23, 4)],
    "door": [("l", 24, 6, 8, 6, 8, 34, 24, 34), ("l", 16, 20, 35, 20), ("l", 29, 14, 35, 20, 29, 26)],
    "search": [("c", 17, 17, 10), ("l", 25, 25, 35, 35)],
    "doc": [("l", 9, 4, 25, 4, 32, 11, 32, 36, 9, 36, 9, 4), ("l", 14, 18, 27, 18), ("l", 14, 24, 27, 24), ("l", 14, 30, 22, 30)],
    "person": [("c", 20, 13, 7), ("a", 20, 36, 13, 0, 180)],
    "sys": [("c", 20, 20, 6)] + [("l", 20 + 9 * math.cos(a), 20 + 9 * math.sin(a), 20 + 15 * math.cos(a), 20 + 15 * math.sin(a))
                                  for a in [i * math.pi / 4 for i in range(8)]],
    "tool": [("l", 8, 32, 24, 16), ("c", 28, 12, 7), ("l", 8, 32, 11, 35)],
    "image": [("r", 5, 8, 30, 24), ("l", 5, 28, 15, 18, 23, 26, 28, 21, 35, 28), ("d", 27, 15, 2.5)],
    "media": [("c", 20, 20, 15), ("l", 16, 13, 16, 27, 27, 20, 16, 13)],
    "game": [("r", 4, 12, 32, 17), ("l", 11, 17, 11, 24), ("l", 7.5, 20.5, 14.5, 20.5), ("d", 27, 18, 2), ("d", 31, 23, 2)],
    "book": [("l", 20, 9, 6, 6, 6, 31, 20, 34, 34, 31, 34, 6, 20, 9, 20, 34)],
    "az": [("l", 6, 32, 13, 9, 20, 32), ("l", 8.5, 25, 17.5, 25), ("l", 24, 10, 35, 10, 24, 32, 35, 32)],
    "back": [("l", 25, 8, 13, 20, 25, 32)],
    "home": [("l", 5, 20, 20, 6, 35, 20), ("l", 10, 16, 10, 34, 30, 34, 30, 16)],
    "term": [("r", 4, 7, 32, 26), ("l", 10, 15, 16, 20, 10, 25), ("l", 19, 26, 29, 26)],
    "power": [("a", 20, 21, 13, 120, 300), ("l", 20, 5, 20, 20)],
    "palette": [("c", 20, 20, 15), ("d", 13, 15, 2.5), ("d", 20, 11, 2.5), ("d", 27, 15, 2.5), ("d", 15, 25, 2.5)],
    "setup": [("l", 6, 34, 22, 18), ("a", 27, 13, 8, 220, 280), ("l", 6, 34, 9, 36)],
    "info": [("c", 20, 20, 15), ("l", 20, 18, 20, 28), ("d", 20, 12, 2)],
    "kbd": [("r", 4, 11, 32, 19), ("l", 11, 25, 29, 25), ("d", 10, 17, 1.4), ("d", 16, 17, 1.4), ("d", 22, 17, 1.4), ("d", 28, 17, 1.4)],
    "chev": [("l", 15, 8, 27, 20, 15, 32)],
    "refresh": [("a", 20, 20, 13, 40, 290), ("l", 31, 5, 31, 12, 24, 12)],
    "x": [("l", 10, 10, 30, 30), ("l", 30, 10, 10, 30)],
}


def draw_icon(cv, key, x, y, size, color, width=None):
    s = size / 40.0
    w = width or max(2, round(3 * s))
    for p in ICONS.get(key, ICONS["tool"]):
        kind, v = p[0], p[1:]
        if kind == "l":
            pts = [x + v[i] * s if i % 2 == 0 else y + v[i] * s for i in range(len(v))]
            cv.create_line(*pts, fill=color, width=w, capstyle="round", joinstyle="round")
        elif kind == "c":
            cx, cy, r = v
            cv.create_oval(x + (cx - r) * s, y + (cy - r) * s, x + (cx + r) * s, y + (cy + r) * s, outline=color, width=w)
        elif kind == "d":
            cx, cy, r = v
            cv.create_oval(x + (cx - r) * s, y + (cy - r) * s, x + (cx + r) * s, y + (cy + r) * s, fill=color, outline="")
        elif kind == "a":
            cx, cy, r, st, ext = v
            cv.create_arc(x + (cx - r) * s, y + (cy - r) * s, x + (cx + r) * s, y + (cy + r) * s,
                          start=st, extent=ext, style="arc", outline=color, width=w)
        elif kind == "r":
            rx, ry, rw, rh = v
            cv.create_rectangle(x + rx * s, y + ry * s, x + (rx + rw) * s, y + (ry + rh) * s, outline=color, width=w)


def round_rect(cv, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


# ---------------------------------------------------------------- gesture handling
class Gestures:
    """One instance per window. Tracks the finger from press to release so a drag
    scrolls the nearest ScrollArea and a short press counts as a tap."""

    def __init__(self, root):
        self.root = root
        self.start = None
        self.last = None
        self.dragging = False
        self.area = None
        self.vel = 0.0
        self.t_last = 0
        root.bind_all("<ButtonPress-1>", self._press, add="+")
        root.bind_all("<B1-Motion>", self._motion, add="+")
        root.bind_all("<ButtonRelease-1>", self._release, add="+")

    def _find_area(self, w):
        while w is not None:
            if isinstance(w, ScrollArea):
                return w
            w = getattr(w, "master", None)
        return None

    def _press(self, e):
        self.start = (e.x_root, e.y_root)
        self.last = e.y_root
        self.dragging = False
        self.vel = 0.0
        self.t_last = e.time
        self.area = self._find_area(e.widget)
        if self.area:
            self.area.stop_fling()

    def _motion(self, e):
        if self.start is None:
            return
        dy_total = e.y_root - self.start[1]
        if not self.dragging and abs(dy_total) > DRAG_SLOP and self.area and self.area.scrollable():
            self.dragging = True
            Pressable.cancel_all()
        if self.dragging and self.area:
            dy = e.y_root - self.last
            dt = max(1, e.time - self.t_last)
            self.vel = 0.7 * self.vel + 0.3 * (dy / dt)
            self.area.scroll_by(-dy)
        self.last = e.y_root
        self.t_last = e.time

    def _release(self, e):
        if self.dragging and self.area and abs(self.vel) > 0.25:
            self.area.fling(-self.vel * 16)
        self.start = None

    def was_drag(self):
        return self.dragging


# ---------------------------------------------------------------- pressables
class Pressable(tk.Canvas):
    """Canvas-drawn control. Subclasses implement draw(pressed)."""
    _live = set()
    gestures = None

    def __init__(self, master, command=None, width=100, height=60, bg=None, **kw):
        super().__init__(master, width=width, height=height, highlightthickness=0, bd=0,
                         bg=bg or master["bg"], **kw)
        self.command = command
        self.pressed = False
        self.bind("<ButtonPress-1>", self._down)
        self.bind("<ButtonRelease-1>", self._up)
        self.bind("<Configure>", lambda e: self.redraw())
        Pressable._live.add(self)
        self.bind("<Destroy>", lambda e: Pressable._live.discard(self), add="+")

    @classmethod
    def cancel_all(cls):
        for p in list(cls._live):
            if p.pressed:
                p.pressed = False
                p.redraw()

    def _down(self, e):
        self.pressed = True
        self.redraw()

    def _up(self, e):
        was = self.pressed
        self.pressed = False
        self.redraw()
        if not was or (Pressable.gestures and Pressable.gestures.was_drag()):
            return
        # only fire if the finger is still over the control
        if 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height() and self.command:
            self.after_idle(self.command)

    def redraw(self):
        self.delete("all")
        self.draw(self.pressed)

    def draw(self, pressed):
        pass


class Tile(Pressable):
    """Square home tile: icon, label, small count line."""

    def __init__(self, master, pal, icon, label, sub="", command=None, hot=False, font=None, small=None, **kw):
        self.pal, self.icon, self.label, self.sub, self.hot = pal, icon, label, sub, hot
        self.font, self.small = font, small
        super().__init__(master, command=command, bg=kw.pop("bg", pal["bg"]), **kw)

    def draw(self, pressed):
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        fill = p["acc"] if self.hot else p["tile"]
        if pressed:
            fill = p["acc_dn"] if self.hot else p["tile2"]
        fg = p["on_acc"] if self.hot else p["fg"]
        round_rect(self, 0, 0, w, h, 18, fill=fill, outline=p["acc"] if pressed and not self.hot else "")
        isz = min(w, h) * 0.34
        draw_icon(self, self.icon, (w - isz) / 2, h * 0.16, isz, fg)
        self.create_text(w / 2, h * 0.73, text=self.label, fill=fg, font=self.font, width=w - 12, justify="center")
        if self.sub:
            self.create_text(w / 2, h * 0.89, text=self.sub, fill=p["on_acc"] if self.hot else p["mut"], font=self.small)


class Row(Pressable):
    """Full-width list row: optional letter gutter, icon, title, subtitle, chevron."""

    def __init__(self, master, pal, title, sub="", icon="term", command=None, font=None, small=None,
                 hot=False, chevron=True, right_text="", **kw):
        self.pal, self.title, self.sub, self.icon = pal, title, sub, icon
        self.font, self.small, self.hot, self.chevron, self.right_text = font, small, hot, chevron, right_text
        super().__init__(master, command=command, bg=kw.pop("bg", pal["bg"]), **kw)

    def draw(self, pressed):
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        fill = p["acc"] if (self.hot or pressed) else p["tile"]
        fg = p["on_acc"] if (self.hot or pressed) else p["fg"]
        mut = p["on_acc"] if (self.hot or pressed) else p["mut"]
        round_rect(self, 0, 3, w, h - 3, 12, fill=fill, outline="")
        isz = min(30, h * 0.5)
        x = 14
        if self.icon:
            draw_icon(self, self.icon, x, (h - isz) / 2, isz, p["on_acc"] if (self.hot or pressed) else p["acc"])
            x += isz + 14
        if self.sub:
            self.create_text(x, h * 0.38, text=self.title, anchor="w", fill=fg, font=self.font)
            self.create_text(x, h * 0.70, text=self.sub, anchor="w", fill=mut, font=self.small, width=max(10, w - x - 40))
        else:
            self.create_text(x, h / 2, text=self.title, anchor="w", fill=fg, font=self.font)
        if self.right_text:
            self.create_text(w - (34 if self.chevron else 14), h / 2, text=self.right_text, anchor="e", fill=mut, font=self.small)
        if self.chevron:
            draw_icon(self, "chev", w - 30, (h - 18) / 2, 18, mut)


class Button(Pressable):
    def __init__(self, master, pal, text, command=None, kind="normal", font=None, icon=None, **kw):
        self.pal, self.text, self.kind, self.font, self.icon = pal, text, kind, font, icon
        super().__init__(master, command=command, bg=kw.pop("bg", pal["bg"]), **kw)

    def draw(self, pressed):
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        if self.kind == "primary":
            fill, fg = (p["acc_dn"] if pressed else p["acc"]), p["on_acc"]
        elif self.kind == "danger":
            fill, fg = ("#a83532" if pressed else "#d0433f"), "#ffffff"
        else:
            fill, fg = (p["acc"] if pressed else p["tile2"]), (p["on_acc"] if pressed else p["fg"])
        round_rect(self, 0, 0, w, h, 14, fill=fill, outline="")
        if self.icon:
            isz = h * 0.42
            self.create_text(w / 2 + isz * 0.4, h / 2, text=self.text, fill=fg, font=self.font)
            tw = self.tk.call("font", "measure", self.font, self.text) if self.font else len(self.text) * 9
            draw_icon(self, self.icon, w / 2 - tw / 2 - isz * 0.8, (h - isz) / 2, isz, fg)
        else:
            self.create_text(w / 2, h / 2, text=self.text, fill=fg, font=self.font)


class NavButton(Pressable):
    def __init__(self, master, pal, icon, label, command=None, font=None, active=False, **kw):
        self.pal, self.icon, self.label, self.font, self.active = pal, icon, label, font, active
        super().__init__(master, command=command, bg=kw.pop("bg", pal["bar"]), **kw)

    def draw(self, pressed):
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        if pressed:
            round_rect(self, 6, 6, w - 6, h - 6, 14, fill=p["tile2"], outline="")
        col = p["acc"] if (self.active or pressed) else p["mut"]
        isz = min(34, h * 0.44)
        draw_icon(self, self.icon, (w - isz) / 2, h * 0.14, isz, col)
        self.create_text(w / 2, h * 0.80, text=self.label, fill=col, font=self.font)


class Segmented(tk.Frame):
    """Row of options; the selected one is filled with the accent colour."""

    def __init__(self, master, pal, options, value, on_change, font=None, height=48):
        super().__init__(master, bg=pal["bg"])
        self.pal, self.on_change, self.value = pal, on_change, value
        self.btns = []
        for i, (val, label) in enumerate(options):
            b = Button(self, pal, label, command=lambda v=val: self._pick(v),
                       kind="primary" if val == value else "normal", font=font, height=height, width=60)
            b.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 4, 0))
            self.columnconfigure(i, weight=1, uniform="seg")
            self.btns.append((val, b))

    def _pick(self, v):
        self.value = v
        for val, b in self.btns:
            b.kind = "primary" if val == v else "normal"
            b.redraw()
        self.on_change(v)


class Swatches(tk.Frame):
    def __init__(self, master, pal, colors, value, on_change, size=48):
        super().__init__(master, bg=pal["bg"])
        self.pal, self.value, self.on_change = pal, value, on_change
        self.cells = []
        for i, (name, col) in enumerate(colors.items()):
            c = _Swatch(self, pal, col, name == value, command=lambda n=name: self._pick(n), width=size, height=size)
            c.grid(row=0, column=i, padx=(0 if i == 0 else 6, 0))
            self.cells.append((name, c))

    def _pick(self, n):
        for name, c in self.cells:
            c.selected = name == n
            c.redraw()
        self.on_change(n)


class _Swatch(Pressable):
    def __init__(self, master, pal, color, selected, **kw):
        self.pal, self.color, self.selected = pal, color, selected
        super().__init__(master, bg=kw.pop("bg", pal["bg"]), **kw)

    def draw(self, pressed):
        w, h = self.winfo_width(), self.winfo_height()
        ring = self.pal["fg"] if self.selected else ""
        self.create_oval(3, 3, w - 3, h - 3, fill=self.color, outline=ring, width=3 if self.selected else 0)
        if self.selected:
            from .settings import text_on
            self.create_line(w * .3, h * .52, w * .45, h * .66, w * .72, h * .36, fill=text_on(self.color),
                             width=4, capstyle="round", joinstyle="round")


# ---------------------------------------------------------------- scroll area
class ScrollArea(tk.Frame):
    """Vertically scrolling container. Put children into .inner. Drag, fling and wheel scroll it."""

    def __init__(self, master, bg, **kw):
        super().__init__(master, bg=bg, **kw)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0, yscrollincrement=1)
        self.canvas.pack(fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._sync)
        self.canvas.bind("<Configure>", lambda e: (self.canvas.itemconfigure(self._win, width=e.width), self._sync()))
        self._fling_job = None
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_all(seq, self._wheel, add="+")

    def _sync(self, e=None):
        self.canvas.configure(scrollregion=(0, 0, self.inner.winfo_reqwidth(), self.inner.winfo_reqheight()))

    def scrollable(self):
        return self.inner.winfo_reqheight() > self.canvas.winfo_height() + 1

    def scroll_by(self, px):
        top, _ = self.canvas.yview()
        total = max(1, self.inner.winfo_reqheight())
        self.canvas.yview_moveto(top + px / total)

    def scroll_top(self):
        self.canvas.yview_moveto(0)

    def stop_fling(self):
        if self._fling_job:
            self.after_cancel(self._fling_job)
            self._fling_job = None

    def fling(self, v):
        self.stop_fling()

        def step(v=v):
            if abs(v) < 0.8:
                self._fling_job = None
                return
            self.scroll_by(v)
            self._fling_job = self.after(16, step, v * 0.92)
        step()

    def _wheel(self, e):
        w = self.winfo_containing(e.x_root, e.y_root)
        while w is not None and w is not self:
            w = getattr(w, "master", None)
        if w is not self or not self.winfo_ismapped():
            return
        if getattr(e, "num", None) == 4:
            d = -60
        elif getattr(e, "num", None) == 5:
            d = 60
        else:
            d = -int(e.delta / 120 * 60) if e.delta else 0
        self.scroll_by(d)
