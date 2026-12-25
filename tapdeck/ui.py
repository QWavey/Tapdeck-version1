"""Touch widget kit for Tk: line icons, tiles, rows, segmented controls and
a drag-to-scroll area. A tap fires on release, and only if the finger did not drag."""
import math
import time
import tkinter as tk
import tkinter.font as tkfont

from . import anim

DRAG_SLOP = 12  # px a finger may move and still count as a tap
RISE = 60       # px up from the bottom bar: a swipe
RIM = 22        # px at the left and right edge where a swipe sideways means Back
BACK = 48       # px it has to go for that

def _bend(cx, cy, r, start, far):
    """The points of an arc, for a line that goes on as a curve (Tk's own arcs have cut ends)"""
    n = max(2, round(abs(far) / 10))
    return tuple(z for i in range(n + 1) for a in (math.radians(start + far * i / n),) for z in (cx + r * math.cos(a), cy - r * math.sin(a)))


# ---------------------------------------------------------------- icons
# Primitives in a 40 x 40 box: ("l", x1,y1,x2,y2,...) polyline, ("c", cx,cy,r) circle,
# ("a", cx,cy,r,start,extent) arc, ("r", x,y,w,h) rectangle, ("d", cx,cy,r) dot.
ICONS = {
    "wifi": [("a", 20, 34, 26, 45, 90), ("a", 20, 34, 17, 45, 90), ("a", 20, 34, 8, 45, 90), ("d", 20, 34, 2)],
    "net": [("r", 15, 4, 10, 9), ("r", 4, 27, 10, 9), ("r", 26, 27, 10, 9), ("l", 20, 13, 20, 20), ("l", 9, 27, 9, 20, 31, 20, 31, 27)],
    "sniff": [("c", 17, 17, 11), ("l", 25, 25, 36, 36), ("l", 10, 17, 13, 17, 15, 12, 19, 22, 21, 17, 24, 17)],
    "bt": [("l", 12, 12, 28, 28, 20, 35, 20, 5, 28, 12, 12, 28)],
    "update": [("a", 20, 20, 14, 100, 260), ("l", 20, 13, 20, 27), ("l", 14, 21, 20, 27, 26, 21)],
    "note": [("l", 15, 30, 15, 8, 31, 5, 31, 26), ("d", 11.5, 30, 4), ("d", 27.5, 26, 4)],
    "film": [("r", 5, 9, 30, 22), ("l", 12, 9, 12, 31), ("l", 28, 9, 28, 31), ("l", 5, 16, 12, 16), ("l", 5, 24, 12, 24),
             ("l", 28, 16, 35, 16), ("l", 28, 24, 35, 24)],
    "box": [("r", 6, 13, 28, 21), ("l", 6, 13, 10, 6, 30, 6, 34, 13), ("l", 20, 6, 20, 22)],
    "pdf": [("l", 9, 4, 25, 4, 32, 11, 32, 36, 9, 36, 9, 4), ("l", 14, 16, 27, 16), ("l", 14, 22, 27, 22), ("d", 16, 29, 2.4)],
    "code": [("l", 14, 11, 5, 20, 14, 29), ("l", 26, 11, 35, 20, 26, 29), ("l", 23, 8, 17, 32)],
    "disc": [("c", 20, 20, 15), ("c", 20, 20, 4)],
    "headset": [("a", 20, 21, 14, 0, 180), ("r", 4, 21, 6, 11), ("r", 30, 21, 6, 11)],
    "earbuds": [("c", 12, 13, 6), ("l", 15, 18, 15, 33), ("c", 28, 13, 6), ("l", 25, 18, 25, 33)],
    "phone": [("r", 11, 4, 18, 32), ("l", 17, 31, 23, 31)],
    "turn": [("r", 14.5, 11, 11, 18), ("a", 20, 20, 16, -4, 78), ("l", 29.5, 9, 23, 4, 29, -0.5), ("a", 20, 20, 16, 176, 78), ("l", 10.5, 31, 17, 36, 11, 40.5)],
    "laptop": [("r", 8, 8, 24, 17), ("l", 4, 31, 36, 31)],
    "mouse": [("a", 20, 16, 9, 0, 180), ("l", 11, 16, 11, 26), ("l", 29, 16, 29, 26), ("a", 20, 26, 9, 180, 180), ("l", 20, 12, 20, 18)],
    "gamepad": [("l", 12, 12, 28, 12, 34, 17, 36, 29, 31, 31, 26, 25, 14, 25, 9, 31, 4, 29, 6, 17, 12, 12),
                ("l", 11, 18.5, 17, 18.5), ("l", 14, 15.5, 14, 21.5), ("d", 26, 19, 2.4)],
    "watch": [("c", 20, 20, 9), ("l", 15, 12, 16, 4, 24, 4, 25, 12), ("l", 15, 28, 16, 36, 24, 36, 25, 28), ("l", 20, 16, 20, 20, 23, 22)],
    "tv": [("r", 5, 8, 30, 20), ("l", 14, 34, 26, 34), ("l", 20, 28, 20, 34)],
    "printer": [("r", 5, 15, 30, 14), ("l", 11, 15, 11, 6, 29, 6, 29, 15), ("r", 11, 25, 18, 9)],
    "speaker": [("l", 6, 15, 12, 15, 20, 8, 20, 32, 12, 25, 6, 25, 6, 15), ("a", 22, 20, 7, -50, 100), ("a", 22, 20, 13, -50, 100)],
    "mute": [("l", 6, 15, 12, 15, 20, 8, 20, 32, 12, 25, 6, 25, 6, 15), ("l", 26, 14, 36, 26), ("l", 36, 14, 26, 26)],
    "folder": [("l", 4, 10, 4, 33, 36, 33, 36, 13, 19, 13, 16, 8, 4, 8, 4, 10)],
    "lock": [("r", 8, 18, 24, 17), ("a", 20, 18, 7, 0, 180), ("l", 13, 18, 13, 14), ("l", 27, 18, 27, 14), ("d", 20, 26, 2)],
    "star": [("l", 20, 4, 24.7, 14.6, 36, 15.6, 27.5, 23.3, 30, 34.6, 20, 28.7, 10, 34.6, 12.5, 23.3, 4, 15.6, 15.3, 14.6, 20, 4)],
    "wifi_off": [("a", 20, 34, 26, 45, 90), ("a", 20, 34, 17, 45, 90), ("a", 20, 34, 8, 45, 90), ("d", 20, 34, 2),
                 ("X", 6, 6, 34, 36)],
    "gear": [("c", 20, 20, 9), ("c", 20, 20, 3)] + [("l", 20 + 9 * math.cos(a), 20 + 9 * math.sin(a), 20 + 14 * math.cos(a),
                                                       20 + 14 * math.sin(a)) for a in [i * math.pi / 4 for i in range(8)]],
    "sliders": [("l", 6, 11, 34, 11), ("d", 14, 11, 4), ("l", 6, 20, 34, 20), ("d", 27, 20, 4),
                ("l", 6, 29, 34, 29), ("d", 19, 29, 4)],
    "chip": [("r", 11, 11, 18, 18), ("r", 16, 16, 8, 8)] + [("l", c, 5, c, 10) for c in (15, 20, 25)] +
            [("l", c, 30, c, 35) for c in (15, 20, 25)] + [("l", 5, c, 10, c) for c in (15, 20, 25)] +
            [("l", 30, c, 35, c) for c in (15, 20, 25)],
    "toolbox": [("r", 6, 15, 28, 18), ("l", 15, 15, 15, 10, 25, 10, 25, 15), ("l", 6, 22, 34, 22), ("l", 20, 20, 20, 25)],
    "dots": [("d", 9, 20, 3.5), ("d", 20, 20, 3.5), ("d", 31, 20, 3.5)],
    "fan": [("c", 20, 20, 4), ("l", 20, 16, 17, 9, 20, 4, 25, 7, 23, 16), ("l", 24, 21, 31, 19, 36, 23, 33, 28, 24, 24),
            ("l", 17, 23, 13, 30, 7, 31, 6, 25, 16, 19)],
    "chart": [("l", 5, 5, 5, 35, 35, 35), ("l", 10, 27, 17, 18, 23, 23, 33, 10)],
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
    "camera": [("l", 6, 13, 13, 13, 16, 8, 24, 8, 27, 13, 34, 13, 34, 31, 6, 31, 6, 13), ("c", 20, 21, 6)],
    "image": [("r", 5, 8, 30, 24), ("l", 5, 28, 15, 18, 23, 26, 28, 21, 35, 28), ("d", 27, 15, 2.5)],
    "media": [("c", 20, 20, 15), ("l", 16, 13, 16, 27, 27, 20, 16, 13)],
    "game": [("r", 4, 12, 32, 17), ("l", 11, 17, 11, 24), ("l", 7.5, 20.5, 14.5, 20.5), ("d", 27, 18, 2), ("d", 31, 23, 2)],
    "book": [("l", 20, 9, 6, 6, 6, 31, 20, 34, 34, 31, 34, 6, 20, 9, 20, 34)],
    "az": [("l", 6, 32, 13, 9, 20, 32), ("l", 8.5, 25, 17.5, 25), ("l", 24, 10, 35, 10, 24, 32, 35, 32)],
    "back": [("l", 25, 8, 13, 20, 25, 32)],
    "home": [("l", 5, 20, 20, 6, 35, 20), ("l", 10, 16, 10, 34, 30, 34, 30, 16)],
    "term": [("r", 4, 7, 32, 26), ("l", 10, 15, 16, 20, 10, 25), ("l", 19, 26, 29, 26)],
    "moon": [("l", *_bend(25, 20, 14.7, 94, 219), *_bend(33.5, 16.5, 14.7, 274, -145))],
    "power": [("a", 20, 21, 13, 120, 300), ("l", 20, 5, 20, 20)],
    "palette": [("c", 20, 20, 15), ("d", 13, 15, 2.5), ("d", 20, 11, 2.5), ("d", 27, 15, 2.5), ("d", 15, 25, 2.5)],
    "setup": [("l", 6, 34, 22, 18), ("a", 27, 13, 8, 220, 280), ("l", 6, 34, 9, 36)],
    "bell": [("l", 8, 28, 32, 28), ("l", 12, 28, *_bend(20, 17, 8, 180, -180), 28, 28), ("d", 20, 33, 2)],
    "bell_off": [("l", 8, 28, 32, 28), ("l", 12, 28, *_bend(20, 17, 8, 180, -180), 28, 28), ("d", 20, 33, 2), ("X", 6, 5, 35, 35)],
    "vibrate": [("r", 14, 8, 12, 24), ("l", 8, 14, 8, 26), ("l", 32, 14, 32, 26), ("l", 3, 17, 3, 23), ("l", 37, 17, 37, 23)],
    "diag": [("l", 4, 21, 11, 21, 15, 10, 21, 31, 25, 17, 28, 21, 36, 21)],
    "info": [("c", 20, 20, 15), ("l", 20, 18, 20, 28), ("d", 20, 12, 2)],
    "kbd": [("r", 4, 11, 32, 19), ("l", 11, 25, 29, 25), ("d", 10, 17, 1.4), ("d", 16, 17, 1.4), ("d", 22, 17, 1.4), ("d", 28, 17, 1.4)],
    "form": [("r", 5, 5, 30, 30), ("r", 10, 11, 5, 5), ("l", 20, 13.5, 30, 13.5), ("r", 10, 23, 5, 5), ("l", 20, 25.5, 30, 25.5)],
    "chev": [("l", 15, 8, 27, 20, 15, 32)],
    "refresh": [("a", 20, 20, 13, 40, 290), ("l", 31, 5, 31, 12, 24, 12)],
    "x": [("l", 10, 10, 30, 30), ("l", 30, 10, 10, 30)],
    "windows": [("r", 5, 13, 22, 20), ("l", 13, 13, 13, 7, 35, 7, 35, 27, 27, 27), ("l", 5, 19, 27, 19)],
}

# Wi-Fi by strength, with a small lock when it needs a password: wifi1 … wifi3, wifi1_lock … wifi3_lock
for _n in (1, 2, 3):
    # ("A" = an arc that is not reached: drawn faintly, so that a weak network still looks like Wi-Fi)
    _arcs = [("a" if i < _n else "A", 18, 33, r, 48, 84) for i, r in enumerate((8, 17, 26))] + [("d", 18, 33, 2.4)]
    ICONS[f"wifi{_n}"] = _arcs
    ICONS[f"wifi{_n}_lock"] = _arcs + [("r", 28, 27, 10, 8), ("a", 33, 27, 3.4, 0, 180)]


def draw_icon(cv, key, x, y, size, color, width=None, dim=None):
    """dim: colour of the parts that are only hinted at (missing Wi-Fi bars); None leaves them out."""
    full, s = color, size / 40.0
    w = width or max(2, round(3 * s))
    for p in ICONS.get(key, ICONS["tool"]):
        kind, v = p[0], p[1:]
        if kind == "A" and dim is None:
            continue
        kind, color = ("a", dim) if kind == "A" else (kind, full)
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
        elif kind == "X":                     # red strike-through line ("not working")
            pts = [x + v[i] * s if i % 2 == 0 else y + v[i] * s for i in range(len(v))]
            cv.create_line(*pts, fill="#f0524f", width=w + 1, capstyle="round")
        elif kind == "r":
            rx, ry, rw, rh = v
            cv.create_rectangle(x + rx * s, y + ry * s, x + (rx + rw) * s, y + (ry + rh) * s, outline=color, width=w)


ROUND = 1.0      # how round everything is: more on phones and with a launcher theme (set by the app)


def round_rect(cv, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r * ROUND, (x2 - x1) / 2, (y2 - y1) / 2))
    if ROUND > 1 and r > 3:              # real quarter circles: a line and a curve in turn (each one is where it bends to, twice, and where it ends)
        a, b, c, d, q = x1 + r, x2 - r, y1 + r, y2 - r, r * .4477
        return cv.create_polygon(a, y1, a, y1, b, y1, b, y1, x2 - q, y1, x2, y1 + q, x2, c, x2, c, x2, d, x2, d, x2, y2 - q, x2 - q, y2,
                                 b, y2, b, y2, a, y2, a, y2, x1 + q, y2, x1, y2 - q, x1, d, x1, d, x1, c, x1, c, x1, y1 + q, x1 + q, y1,
                                 smooth="raw", splinesteps=max(8, min(40, round(r * getattr(tk, "PTOS_SCALE", 1) / 2.5))), **kw)
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def card(frame, r=16):
    """A frame gets round corners in the round look: what is behind it shows there."""
    if ROUND <= 1:
        return frame
    cv = tk.Canvas(frame, bg=frame.master["bg"] or frame["bg"], highlightthickness=0, bd=0)
    cv.place(x=0, y=0, relwidth=1, relheight=1, bordermode="outside")
    tk.Misc.lower(cv)
    cv.bindtags((str(frame), *cv.bindtags()))         # a tap on it is one on the frame
    cv.bind("<Configure>", lambda e: (cv.delete("all"), round_rect(cv, 0, 0, e.width, e.height, r, fill=frame["bg"], outline="")))
    return frame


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
        self.sheet = None            # the open quick panel: a finger moving up pushes it away
        self.sheeting = False
        self.rise = None             # (is this widget in the bottom bar?, what a swipe up from there does)
        self.rising = False
        self.flick = None            # flick(event): what a swipe up does there, or None
        self.pull = None             # (drag, release): what follows a finger that moves down there
        self.flicks = None
        self.pulling = False
        self.lead = lambda what, x, y: False       # who follows a finger that comes up from the bottom bar: lead("finger" | "move" | "up", x, y), True: it does
        self.leading = False
        self.middle = lambda: True   # swipes sideways also in the middle of the page?
        self.edges = lambda: True    # does a swipe from the left or right edge mean something? (Not beside the three buttons. It is no tap then either)
        self.turn = None             # turn(way, rim): a swipe sideways, way 1 = to the right; rim: it came from the edge
        self.sideways, self.rim, self.t_down = False, 0, 0
        root.bind_all("<ButtonPress-1>", self._press, add="+")
        root.bind_all("<B1-Motion>", self._motion, add="+")
        root.bind_all("<ButtonRelease-1>", self._release, add="+")
        # one wheel handler for the whole app: scroll whatever area is under the pointer
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            root.bind_all(seq, self._wheel, add="+")

    def _wheel(self, e):
        try:
            w = self.root.winfo_containing(e.x_root, e.y_root)
        except (KeyError, tk.TclError):
            return
        area = self._find_area(w)
        if area is None:
            return
        if getattr(e, "num", None) == 4:
            d = -60
        elif getattr(e, "num", None) == 5:
            d = 60
        else:
            d = -int(e.delta / 120 * 60) if e.delta else 0
        area.stop_fling()
        area.scroll_by(d)

    def _find_area(self, w):
        while w is not None:
            if isinstance(w, ScrollArea):
                return w
            w = getattr(w, "master", None)
        return None

    def _press(self, e):
        self.start = (e.x_root, e.y_root)
        self.last = e.y_root
        self.dragging = self.sheeting = False
        self.captured = getattr(e.widget, "captures_drag", False)
        self.rising = bool(self.rise and self.rise[0](e.widget))
        self.flicks = self.flick(e) if self.flick else None
        self.pulling = self.leading = False
        self.vel = 0.0
        self.t_last = self.t_down = e.time
        self.sideways = False
        try:
            x, wide, mine = e.x_root - self.root.winfo_rootx(), self.root.winfo_width(), e.widget.winfo_toplevel() is self.root
        except (AttributeError, tk.TclError):
            x, wide, mine = 0, 0, False
        self.rim = 0 if not mine else 1 if x <= RIM else -1 if x >= wide - RIM else 0
        # what is dragged itself (a slider), or where one marks text, only turns the page from the edge
        self.turns = bool(self.turn) and mine and (self.rim != 0 or self.middle() and not (
            self.captured or getattr(e.widget, "captures_side", False) or isinstance(e.widget, (tk.Entry, tk.Text))))
        self.area = None if getattr(e.widget, "captures_drag", False) else self._find_area(e.widget)
        if self.area:
            self.area.stop_fling()

    def _motion(self, e):
        if self.start is None:
            return
        dy_total, dx = e.y_root - self.start[1], e.x_root - self.start[0]
        if self.rising and not self.sideways and dy_total < -DRAG_SLOP and -dy_total > abs(dx) and self.lead("finger", *self.start):
            self.leading, self.rising, self.dragging, self.flicks = True, False, True, None
            Pressable.cancel_all()
        if self.leading:
            self.lead("move", e.x_root, e.y_root)
            return
        if not self.dragging and self.turns and not self.sideways and (self.rim or e.time - self.t_down < 420) and abs(dx) > 2 * DRAG_SLOP and abs(dx) > 1.7 * abs(dy_total):
            self.sideways = True         # (later than that somebody holds a word to mark it.) No tap on what lies under the finger any more, and no scrolling
            Pressable.cancel_all()
        if self.sideways:
            self.t_last = e.time
            return
        if self.pulling:
            self.pull[0](e)
            return
        if self.flicks and dy_total > DRAG_SLOP and dy_total > 1.5 * abs(dx) and not self.dragging and self.pull:
            self.dragging = self.pulling = True
            Pressable.cancel_all()
            self.pull[0](e, self.start[1] + DRAG_SLOP - 9, self.t_down)
            return
        if self.flicks and dy_total < -RISE / 2 and -dy_total > 1.5 * abs(dx):
            self.dragging = True
            Pressable.cancel_all()
            if dy_total <= -RISE:
                act, self.flicks = self.flicks, None
                self.root.after_idle(act)
        if self.rising and dy_total < -RISE / 2:
            self.dragging = True         # no tap on the button any more, also when it goes no further
            Pressable.cancel_all()
            if dy_total <= -RISE:
                self.rising = False      # once per swipe
                self.rise[1]()
        if not self.dragging and abs(dy_total) > DRAG_SLOP and self.area and self.area.scrollable():
            self.dragging = True
            Pressable.cancel_all()
        if not self.dragging and self.sheet is not None and not self.area and not self.captured and dy_total < -DRAG_SLOP:
            self.dragging = self.sheeting = True
            Pressable.cancel_all()
        if self.dragging:
            dy = e.y_root - self.last
            dt = max(1, e.time - self.t_last)
            self.vel = 0.7 * self.vel + 0.3 * (dy / dt)
            if self.sheeting:
                if self.sheet is not None and self.sheet.winfo_exists():           # (another page may have closed it under the finger)
                    self.sheet.sheet_drag(dy_total + DRAG_SLOP)
            elif self.area:
                self.area.scroll_by(-dy)
        self.last = e.y_root
        self.t_last = e.time

    def _release(self, e):
        if self.leading:
            self.leading, self.start = False, None
            self.lead("up", e.x_root, e.y_root)
            return
        if self.sideways and self.start is not None:
            dx, dy = e.x_root - self.start[0], e.y_root - self.start[1]
            way, rim = (1 if dx > 0 else -1), self.rim
            self.start = None
            if rim:                      # like pulling something out of the edge: as slowly as one likes, and back again if one changes one's mind
                if way == rim and abs(dx) >= BACK and self.edges():
                    self.root.after_idle(self.turn, way, True)
            elif abs(dx) > max(60, self.root.winfo_width() // 5) and abs(dx) > 1.5 * abs(dy) and e.time - self.t_down < 900:
                self.root.after_idle(self.turn, way, False)
            return
        if self.pulling:
            self.pulling, self.start = False, None
            self.pull[1](e)
            return
        if e.time - self.t_last > 80:
            self.vel = 0.0           # the finger rested before it lifted: no throw
        if self.sheeting:
            if self.sheet is not None and self.start is not None:
                self.sheet.sheet_drop(e.y_root - self.start[1] + DRAG_SLOP, self.vel)
        elif self.dragging and self.area and abs(self.vel) > 0.25:
            self.area.fling(-self.vel * 16)
        self.start = None

    def was_drag(self):
        return self.dragging or self.sideways


# ---------------------------------------------------------------- pressables
class Pressable(tk.Canvas):
    """Canvas-drawn control. Subclasses implement draw(pressed)."""
    _live = set()
    gestures = None

    LONG_MS = 550

    def __init__(self, master, command=None, width=100, height=60, bg=None, on_long=None, **kw):
        super().__init__(master, width=width, height=height, highlightthickness=0, bd=0,
                         bg=bg or master["bg"], **kw)
        self.command = command
        self.on_long = on_long
        self.pressed = False
        self.press_t = 0.0
        self._long_job = None
        self._long_fired = False
        self.kb_focus = False
        self.bind("<ButtonPress-1>", self._down)
        self.bind("<ButtonRelease-1>", self._up)
        self._listen()
        Pressable._live.add(self)

    def _listen(self):
        """Their size and their end, and a finger that moves on them, heard once for all of them: Tk only says the name (and where). (An own binding for each makes an
        object with nineteen values out of every event, a page has hundreds of them)"""
        root = self._root()
        if getattr(root, "_taps", None) is None:
            taps = root._taps = {}

            def gone(name):
                Pressable._live.discard(taps.pop(name, None))
            z = getattr(tk, "PTOS_SCALE", 1)
            for what, do, says in (("<Configure>", lambda name: name in taps and taps[name]._sized(), "%W"), ("<Destroy>", gone, "%W"),
                                   ("<B1-Motion>", lambda name, x, y: name in taps and taps[name]._moved(int(x) / z, int(y) / z), "%W %x %y")):
                root.tk.call("bind", "Pressable", what, f"{root.register(do)} {says}")
        root._taps[str(self)] = self
        tags = self.bindtags()
        self.bindtags((tags[0], "Pressable", *tags[1:]))

    @classmethod
    def cancel_all(cls):
        for p in list(cls._live):
            if p.pressed:
                p.pressed = False
                p._cancel_long()
                p._animate_press(0.0, 120)

    sound = "tap"      # which sound a tap makes (sound.py)
    tap_hook = None    # set by the app: plays the tap sound
    last_tap = None    # the control tapped last (for "you came from here" on Back)
    leaving = None     # path of the page that is sliding away (set by the app)

    def _alive(self):
        """False once this control is gone, or its page is sliding away: it must not act any more."""
        try:
            if not self.winfo_exists():
                return False
        except tk.TclError:
            return False
        return not (Pressable.leaving and str(self).startswith(Pressable.leaving + "."))

    def hold_pressed(self):
        """Stay lit (pressed look) instead of fading: used while its page slides away."""
        if getattr(self, "_pa", None):
            self._pa.cancel()
        self.press_t = 1.0
        try:
            self.redraw()
        except tk.TclError:
            pass

    def _down(self, e):
        if time.monotonic() < getattr(self, "armed_at", 0):
            return                       # a question just opened under the finger: the second half of a double tap
        self.pressed = True
        self._long_fired = False
        if Pressable.tap_hook and self.command:
            Pressable.tap_hook(self.sound)
        self._animate_press(1.0, 70)
        if self.on_long:
            self._long_job = self._root().after(self.LONG_MS, self._fire_long)

    def _moved(self, x, y):
        """The finger has left it: no tap any more, and it is not lit any longer. (Not first when it is lifted, somewhere else by then)"""
        if self.pressed and not (-DRAG_SLOP < x < self.winfo_width() + DRAG_SLOP and -DRAG_SLOP < y < self.winfo_height() + DRAG_SLOP):
            self.pressed = False
            self._cancel_long()
            self._animate_press(0.0, 140)

    def _cancel_long(self):
        if self._long_job:
            self._root().after_cancel(self._long_job)
            self._long_job = None

    def _fire_long(self):
        self._long_job = None
        if not self._alive():
            return                    # its page was replaced while the finger was down
        if self.pressed and not (Pressable.gestures and Pressable.gestures.was_drag()):
            self._long_fired = True
            self.pressed = False
            self._animate_press(0.0, 180)
            self.on_long()

    def _up(self, e):
        was, held = self.pressed, self._long_fired
        self.pressed = self._long_fired = False
        self._cancel_long()
        # only fire if the finger is still over the control
        fire = was and not held and not (Pressable.gestures and Pressable.gestures.was_drag()) and \
            0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height() and self.command
        if fire:
            self.press_t = 1.0                 # a short tap is seen as well
        self._animate_press(0.0, 180)
        if fire:
            # Schedule on the root window, not on this widget: the command often rebuilds the
            # screen and destroys this very widget, and Tk can't free a callback owned by a
            # widget that is destroyed while the callback runs ("can't delete Tcl command").
            Pressable.last_tap = self          # the app keeps it lit while the next page slides in
            # (Those 10 ms: long enough to paint it pressed before the command takes the time.)
            self._root().after(10, self._fire)

    def _fire(self):
        """Run the command, unless this control vanished meanwhile (its page was replaced
        within those 10 ms): a stale tap must not act on the new screen."""
        if self.command and self._alive():
            self.command()
        if Pressable.last_tap is self:
            Pressable.last_tap = None          # it did not open a page: don't light it up later

    def _animate_press(self, target, ms):
        """Fade press_t (0 = idle, 1 = pressed); subclasses blend colours with it."""
        if getattr(self, "_pa", None):
            self._pa.cancel()
        start = getattr(self, "press_t", 0.0)

        def step(t):
            self.press_t = start + (target - start) * t
            self.redraw()
        self._pa = anim.Animation(self, ms, step)

    def _sized(self):
        from . import smooth
        smooth.drawn_later(self) or self.redraw()

    def redraw(self):
        if not self.winfo_exists():
            return  # page was left while something was still running
        if self.winfo_width() <= 1:
            return  # not laid out yet: <Configure> draws it as soon as it has a size
        self.delete("all")
        self.draw(self.pressed)
        if self.kb_focus:   # keyboard highlight (arrow keys)
            pal = getattr(self, "pal", None) or {}
            w, h = self.winfo_width(), self.winfo_height()
            round_rect(self, 2, 2, w - 2, h - 2, 14, fill="", outline=pal.get("fg", "#ffffff"), width=3)

    def draw(self, pressed):
        pass


class Tile(Pressable):
    """Square home tile: icon, label, small count line."""

    _font_for = _fitted = None

    def __init__(self, master, pal, icon, label, sub="", command=None, hot=False, font=None, small=None, **kw):
        self.pal, self.icon, self.label, self.sub, self.hot = pal, icon, label, sub, hot
        self.font, self.small = font, small
        super().__init__(master, command=command, bg=kw.pop("bg", pal["bg"]), **kw)

    def draw(self, pressed):
        from .quick import clip_text
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        k = self.press_t
        fill = anim.mix(p["acc"], p["acc_dn"], k) if self.hot else anim.mix(p["tile"], p["tile2"], k)
        fg = p["on_acc"] if self.hot else p["fg"]
        inset = 4 * k
        round_rect(self, inset, inset, w - inset, h - inset, 18, fill=fill,
                   outline=anim.mix(p["tile"], p["acc"], k) if not self.hot and k > 0.05 else "", width=2)
        isz = min(w, h) * 0.34
        draw_icon(self, self.icon, (w - isz) / 2, h * 0.16, isz, fg)
        font = self._label_font(w - 12)
        tall = h > 1.2 * w and self.sub          # upright phone: there is room for a second line of the small text
        text = self.create_text(w / 2, h * (0.64 if tall else 0.73), text=self.label, fill=fg, font=font, width=w - 12, justify="center")
        box = self.bbox(text)
        two = box and box[3] - box[1] > 1.5 * self.tk.call("font", "metrics", font, "-linespace")
        if two and box[3] > h * 0.89 - 6:        # a long name takes the line of the small text too
            self.move(text, 0, min(0, h - 8 - box[3]))
        elif tall and box:
            line = self.tk.call("font", "metrics", self.small, "-linespace")
            small = self.create_text(w / 2, box[3] + 2, anchor="n", text=self.sub, width=w - 12, justify="center", font=self.small,
                                     fill=p["on_acc"] if self.hot else p["mut"])
            end = self.bbox(small)[3]
            if end > box[3] + 2 + 2.5 * line or end > h - 4:                 # three lines, or no room: one line, cut
                if two:
                    self.delete(small)                                       # (a name of two lines says enough)
                else:
                    self.itemconfigure(small, text=clip_text(self, self.sub, self.small, w - 12))
        elif self.sub:
            self.create_text(w / 2, h * 0.89, text=clip_text(self, self.sub, self.small, w - 12), fill=p["on_acc"] if self.hot else p["mut"], font=self.small)

    def _label_font(self, room):
        """The tile's font, smaller when one word of the name is wider than the tile (it would break inside the word)."""
        words = self.label.split()
        if not self.font or not words or self._font_for == (room, self.label):
            return self._fitted or self.font
        self._font_for, self._fitted = (room, self.label), None
        widest = max(self.tk.call("font", "measure", self.font, x) for x in words)
        if widest > room > 20:
            f = tkfont.Font(self, font=self.font)
            size = f.cget("size")
            f.configure(size=int(size * room / widest) or size)
            self._fitted = f
        return self._fitted or self.font


class Row(Pressable):
    """Full-width list row: optional letter gutter, icon or picture, title, subtitle, chevron."""

    PICTURE = 36          # px; a bit larger than the line icons, which fill their box

    def __init__(self, master, pal, title, sub="", icon="term", command=None, font=None, small=None,
                 hot=False, chevron=True, right_text="", **kw):
        self.pal, self.title, self.sub, self.icon = pal, title, sub, icon
        self.font, self.small, self.hot, self.chevron, self.right_text = font, small, hot, chevron, right_text
        self.picture = None
        super().__init__(master, command=command, bg=kw.pop("bg", pal["bg"]), **kw)

    def set_picture(self, img):
        """Show this Tk image instead of the line icon (an app's own icon, see appicons.py)."""
        self.picture = img
        self.redraw()

    def draw(self, pressed):
        from .quick import clip_text
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        k = 1.0 if self.hot else self.press_t
        pressed = k > 0.5
        fill = anim.mix(p["acc"], p["acc_dn"], self.press_t) if self.hot else anim.mix(p["tile"], p["acc"], k)
        fg = p["on_acc"] if pressed else p["fg"]
        mut = p["on_acc"] if pressed else p["mut"]
        round_rect(self, 0, 3, w, h - 3, 12, fill=fill, outline="")
        isz = min(30, h * 0.5)
        x = 14
        if self.picture:
            self.create_image(x + isz / 2, h / 2, image=self.picture)
            x += isz + 14
        elif self.icon:
            col = p["on_acc"] if (self.hot or pressed) else p["ink"]
            draw_icon(self, self.icon, x, (h - isz) / 2, isz, col, dim=anim.mix(fill, col, 0.3))
            x += isz + 14
        room = w - x - (40 if self.chevron else 14)
        if self.right_text and self.small:
            room -= self.tk.call("font", "measure", self.small, self.right_text) + 10
        title = clip_text(self, self.title, self.font, room)
        if self.sub:
            # both lines as one block in the middle (at fixed places large text ran into each other)
            t = self.create_text(x, 0, text=title, anchor="nw", fill=fg, font=self.font)
            s = self.create_text(x, 0, text=self.sub, anchor="nw", fill=mut, font=self.small,
                                 width=max(10, w - x - (56 if self.right_text else 40)))
            (_, t0, _, t1), (_, s0, _, s1) = self.bbox(t), self.bbox(s)
            need = (t1 - t0) + (s1 - s0) + 12
            if w > 50 and need > int(self["height"]):       # (laid out:) a text of two lines, or large letters: the row grows (drawn again then)
                self.configure(height=need)
            top = (h - (t1 - t0) - (s1 - s0)) / 2
            self.move(t, 0, top - t0)
            self.move(s, 0, top + t1 - t0 - s0)
        else:
            self.create_text(x, h / 2, text=title, anchor="w", fill=fg, font=self.font)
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
        k = self.press_t                                  # (it goes over softly, there and back. What is written on it changes in the middle)
        if self.kind == "primary":
            fill, fg = anim.mix(p["acc"], p["acc_dn"], k), p["on_acc"]
        elif self.kind == "danger":
            fill, fg = anim.mix("#d0433f", "#a83532", k), "#ffffff"
        else:
            fill, fg = anim.mix(p["tile2"], p["acc"], k), p["on_acc"] if k > .5 else p["fg"]
        round_rect(self, 0, 0, w, h, 14, fill=fill, outline="")
        if self.icon and not self.text:
            isz = min(h * 0.55, w * 0.6)
            draw_icon(self, self.icon, (w - isz) / 2, (h - isz) / 2, isz, fg)
        elif self.icon:
            isz = h * 0.42
            self.create_text(w / 2 + isz * 0.4, h / 2, text=self.text, fill=fg, font=self.font)
            tw = self.tk.call("font", "measure", self.font, self.text) if self.font else len(self.text) * 9
            draw_icon(self, self.icon, w / 2 - tw / 2 - isz * 0.8, (h - isz) / 2, isz, fg)
        else:
            self.create_text(w / 2, h / 2, text=self.text, fill=fg, font=self.font)


class NavButton(Pressable):
    def __init__(self, master, pal, icon, label, command=None, font=None, active=False, draw_as=None, **kw):
        self.pal, self.icon, self.label, self.font, self.active = pal, icon, label, font, active
        self.draw_as = draw_as or icon
        super().__init__(master, command=command, bg=kw.pop("bg", pal["bar"]), **kw)

    def set_active(self, on):
        if on != self.active:
            self.active = on
            self.redraw()

    def draw(self, pressed):
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        k = self.press_t
        if k > .02 and ROUND <= 1:
            round_rect(self, 6, 6, w - 6, h - 6, 14, fill=anim.mix(self["bg"], p["tile2"], k), outline="")
        col = p["ink"] if self.active or k > .5 else p["mut"]
        isz = min(44, h * 0.44)
        if ROUND > 1:                    # the round look: the chosen one lies on a pill
            isz = min(32, h * 0.36)
            if self.active or k > .02:
                wide = min(w - 8, 66)
                self.create_line((w - wide + isz + 8) / 2, h * .14 + isz / 2, (w + wide - isz - 8) / 2, h * .14 + isz / 2, width=isz + 8, capstyle="round",
                                 fill=anim.mix(p["acc"], p["acc_dn"], k) if self.active else anim.mix(self["bg"], p["held"], k))
            if self.active:
                draw_icon(self, self.draw_as, (w - isz) / 2, h * 0.14, isz, p["on_acc"])
                self.create_text(w / 2, h * 0.80, text=self.label, fill=p["fg"], font=self.font)
                return
        draw_icon(self, self.draw_as, (w - isz) / 2, h * 0.14, isz, col)
        self.create_text(w / 2, h * 0.80, text=self.label, fill=col, font=self.font)


class Segmented(tk.Frame):
    """Row of options; the selected one is filled with the accent colour."""

    def __init__(self, master, pal, options, value, on_change, font=None, height=48):
        super().__init__(master, bg=master["bg"])      # the gaps show what is behind: page, panel or sheet
        self.pal, self.on_change, self.value = pal, on_change, value
        self.btns = []
        for i, (val, label) in enumerate(options):
            b = Button(self, pal, label, command=lambda v=val: self._pick(v),
                       kind="primary" if val == value else "normal", font=font, height=height, width=60, bg=self["bg"])
            b.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 4, 0))
            self.columnconfigure(i, weight=1, uniform="seg")
            self.btns.append((val, b))

    pill, kept = None, False                     # kept: the buttons keep their pictures, so that the accent can slide over them (smooth.py)

    def _slide(self, old, new):
        """The accent slides from the old choice to the new one"""
        from . import smooth
        if not self.kept:
            self.kept = True
            smooth.part(self)
        if self.pill is not None and self.pill.winfo_exists():
            self.pill.destroy()
        a, b = old.winfo_x(), new.winfo_x()
        w, h, high = new.winfo_width(), new.winfo_height(), int(new["height"])
        pill = self.pill = Button(self, self.pal, "", kind="primary", font=new.font, height=high, width=60, bg=self["bg"])
        pill.place(x=a, y=new.winfo_y(), width=w, height=h)
        smooth.painted(self._root(), pill)

        def there():
            if Segmented.sliding is self:
                Segmented.sliding = None
            if pill.winfo_exists():
                pill.destroy()
        self.glide = smooth.Glide(self._root(), [(pill, a, new.winfo_y(), b, new.winfo_y())], 160, there)
        Segmented.sliding = self

    sliding = None                               # the one whose accent is on its way now

    @classmethod
    def lift(cls):
        """The window is going to be made anew: its accent goes on as a picture of its own. What comes back lets it begin"""
        from . import smooth
        s, cls.sliding = cls.sliding, None
        if s is None or not s.winfo_exists() or not s.winfo_viewable() or not s.pill.winfo_exists():
            return lambda: None
        root, far = s._root(), s.glide.moves[0][3] / s.glide.z
        at = s.glide.cancel()[0][0]
        smooth.known(root)
        pic, x, y = smooth.Floating(root, s.pill), s.winfo_rootx(), s.pill.winfo_rooty()
        s.pill.destroy()
        root.update_idletasks()
        smooth.known(root)

        def go():
            pic.show()
            smooth.Glide(root, [(pic, x + at, y, x + far, y)], 160, pic.end, gone=[pic])
        return go

    def set_value(self, v):
        """Show another choice (nothing is called)."""
        before, self.value = self.value, v
        was, now = (next((b for val, b in self.btns if val == x), None) for x in (before, v))
        if was is not None and now is not None and was is not now and getattr(self._root(), "_smooth", None) and anim.ENABLED and self.winfo_viewable():
            self._slide(was, now)
        for val, b in self.btns:
            kind = "primary" if val == v else "normal"
            if b.kind != kind:
                b.kind = kind
                b.redraw()

    def _pick(self, v):
        self.set_value(v)
        self.on_change(v)


class Swatches(tk.Frame):
    def __init__(self, master, pal, colors, value, on_change, size=48, bg=None):
        super().__init__(master, bg=bg or pal["bg"])
        self.pal, self.value, self.on_change = pal, value, on_change
        self.cells = []
        wide = self._root().winfo_width()          # (a narrow phone: smaller ones, all in one row)
        if 300 < wide < 480:
            size = min(size, (wide - 64) // len(colors) - 6)
        for i, (name, col) in enumerate(colors.items()):
            c = _Swatch(self, pal, col, name == value, command=lambda n=name: self._pick(n), width=size, height=size,
                        bg=self["bg"])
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
        ring, off = self.pal["fg"] if self.selected else "", 3 + 3 * self.press_t               # (smaller under the finger)
        self.create_oval(off, off, w - off, h - off, fill=self.color, outline=ring, width=3 if self.selected else 0)
        if self.selected:
            from .settings import text_on
            k = (w - 2 * off) / (w - 6)                          # (the tick with it)
            self.create_line(*(v for x, y in ((.3, .52), (.45, .66), (.72, .36)) for v in (w * (.5 + (x - .5) * k), h * (.5 + (y - .5) * k))), fill=text_on(self.color),
                             width=4, capstyle="round", joinstyle="round")


# ---------------------------------------------------------------- scroll area
class ScrollArea(tk.Frame):
    """Vertically scrolling container. Put children into .inner. Drag, fling and wheel scroll it."""

    def __init__(self, master, bg, **kw):
        super().__init__(master, bg=bg, **kw)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0, yscrollincrement=1)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.ground = True                    # (nothing is drawn on it: smooth.draw)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._sync)
        self.canvas.bind("<Configure>", lambda e: (self.canvas.itemconfigure(self._win, width=e.width), self._sync()))
        self._fling_job = None
        self._kept = False

    KEEP = 2600                                      # (a longer one would take too much of the graphics memory)

    def _sync(self, e=None):
        self.canvas.configure(scrollregion=(0, 0, self.inner.winfo_reqwidth(), self.inner.winfo_reqheight()))
        want = self.inner.winfo_reqheight() <= self.KEEP
        if want != self._kept and getattr(self._root(), "_smooth", None):      # on a phone: scrolling moves a finished picture (smooth.py)
            from . import smooth
            self._kept = want
            if not want or not smooth.later(self.canvas):
                (smooth.part if want else smooth.no_part)(self.canvas)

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
            self._root().after_cancel(self._fling_job)
            self._fling_job = None

    def fling(self, v):
        self.stop_fling()

        def step(v=v):
            if abs(v) < 0.8 or not self.winfo_exists():          # (the page is gone: a new one was opened while it still rolled)
                self._fling_job = None
                return
            self.scroll_by(v)
            self._fling_job = self._root().after(16, step, v * 0.92)
        step()


# ---------------------------------------------------------------- switches, spinner, progress
class Switch(Pressable):
    """On/off switch with a sliding knob. on_change(new_value) is called after the tap.
    While `busy` is set the knob pulses and taps are ignored."""

    def __init__(self, master, pal, value, on_change=None, **kw):
        self.pal, self.value, self.on_change = pal, bool(value), on_change
        self.pos = 1.0 if self.value else 0.0
        self.busy = False
        self.disabled = False
        self._a = None
        kw.setdefault("width", 68)
        kw.setdefault("height", 40)
        super().__init__(master, command=self._toggle, bg=kw.pop("bg", pal["bg"]), **kw)

    def _toggle(self):
        if self.busy or self.disabled:
            return
        self.set(not self.value)
        if self.on_change:
            self.on_change(self.value)

    def set(self, value, animate=True):
        self.value = bool(value)
        if self._a:
            self._a.cancel()
        start, end = self.pos, (1.0 if self.value else 0.0)

        def step(t):
            self.pos = start + (end - start) * t
            self.redraw()
        self._a = anim.Animation(self, 200 if animate else 0, step)

    def set_busy(self, busy):
        self.busy = busy
        if busy:
            self._pulse(0)
        else:
            self.redraw()

    def _pulse(self, i):
        if not self.busy or not self.winfo_exists():
            return
        self._phase = i
        self.redraw()
        self._root().after(1000 if resting() else 60, self._pulse, i + 1)

    def draw(self, pressed):
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        track = anim.mix(switch_off(p), p["acc"], self.pos)
        if self.disabled:
            track = anim.mix(self["bg"], track, 0.6)
        pad = 4
        round_rect(self, 0, 0, w, h, h / 2, fill=track, outline="")
        d = h - 2 * pad
        x = pad + (w - 2 * pad - d) * self.pos
        knob = anim.mix(p["mut"], self["bg"], 0.35) if self.disabled else "#ffffff"
        if self.busy:
            k = (math.sin(getattr(self, "_phase", 0) / 2.5) + 1) / 2
            knob = anim.mix("#ffffff", "#9a9ea5", k)
        grow = 2 * self.press_t
        self.create_oval(x - grow, pad - grow / 2, x + d + grow, pad + d + grow / 2, fill=knob, outline="")


def switch_off(p):
    """The track of a switch that is off: to be seen on every theme, also in daylight."""
    return anim.mix(p["line"], p["mut"], 0.3) if p["line"] != p["fg"] else "#555555"


class SwitchRow(tk.Frame):
    """Full-width row: title + subtitle on the left, a Switch on the right. Tapping the row
    toggles too."""

    def __init__(self, master, pal, title, sub, value, on_change, font=None, small=None, height=66):
        super().__init__(master, bg=pal["tile"], height=height)
        self.pal = pal
        self.pack_propagate(False)
        self.switch = Switch(self, pal, value, on_change, bg=pal["tile"])
        self.switch.pack(side="right", padx=14)          # first: a long text must not squeeze it
        self.height = height
        text = tk.Frame(self, bg=pal["tile"])
        text.pack(side="left", fill="both", expand=True, padx=(14 if ROUND <= 1 else 20, 6), pady=0 if ROUND <= 1 else 3)
        card(self)
        self.title = tk.Label(text, text=title, bg=pal["tile"], fg=pal["fg"], font=font, anchor="w", justify="left")
        self.title.pack(fill="x", pady=(10 if sub else 20, 0))
        self.sub = tk.Label(text, text=sub, bg=pal["tile"], fg=pal["mut"], font=small, anchor="w", justify="left")
        if sub:
            self.sub.pack(fill="x")
        text.bind("<Configure>", self._fit)
        for w in (self, text, self.title, self.sub):
            w.bind("<ButtonRelease-1>", self._row_tap)

    def _row_tap(self, e):
        if Pressable.gestures and Pressable.gestures.was_drag():
            return
        # only if the finger is still over the row (e.x, e.y count from the label that was pressed)
        x, y = e.x_root - self.winfo_rootx(), e.y_root - self.winfo_rooty()
        if 0 <= x <= self.winfo_width() and 0 <= y <= self.winfo_height():
            self.switch._toggle()

    def _fit(self, e=None):
        """A long text goes on in a second line, and the row grows with it."""
        w = self.title.master.winfo_width()
        if w < 50:
            return
        self.title.configure(wraplength=w - 4)
        self.sub.configure(wraplength=w - 4)
        need = self.title.winfo_reqheight() + (self.sub.winfo_reqheight() + 20 if self.sub.cget("text") else 30)
        if max(self.height, need) != self.winfo_reqheight():
            self.configure(height=max(self.height, need))

    def set_sub(self, text):
        if not self.sub.winfo_exists():
            return
        self.sub.configure(text=text)
        self._fit()
        if text and not self.sub.winfo_ismapped():
            self.sub.pack(fill="x")


def resting():
    """Nobody can see Tapdeck right now: what moves waits."""
    return bool(ProgressBar.is_away and ProgressBar.is_away())


class Spinner(tk.Canvas):
    def __init__(self, master, pal, size=36, bg=None):
        super().__init__(master, width=size, height=size, highlightthickness=0, bd=0, bg=bg or pal["bg"])
        self.pal, self.size, self.angle, self.running = pal, size, 0, True
        s, w = size, max(3, size // 9)
        self.create_oval(w, w, s - w, s - w, outline=pal["tile2"], width=w)
        self._arc = self.create_arc(w, w, s - w, s - w, start=0, extent=100, style="arc", outline=pal["acc"], width=w)
        self._spin()

    def _spin(self):
        if not self.running or not self.winfo_exists():
            return
        self.itemconfigure(self._arc, start=self.angle)
        self.angle = (self.angle - 16) % 360
        self._root().after(1000 if resting() else 40, self._spin)

    def stop(self):
        self.running = False


class ProgressBar(tk.Canvas):
    """Determinate bar that eases toward its value, or an indeterminate sweep (value None).
    It draws only while something moves: an update takes many minutes and heats the Pi enough."""
    is_away = None      # set by the app: True while nobody can see the bar

    def __init__(self, master, pal, height=14, bg=None):
        super().__init__(master, height=height, highlightthickness=0, bd=0, bg=bg or pal["bg"])
        self.pal, self.value, self.shown, self.phase = pal, None, 0.0, 0.0
        self._job = None
        self.bind("<Configure>", lambda e: self._draw())
        self._loop()

    def set(self, value):
        self.value = None if value is None else max(0.0, min(1.0, value))
        if self._job is None:            # it stood still
            self._loop()

    def _loop(self):
        self._job = None
        if not self.winfo_exists():
            return
        if resting():
            self._job = self._root().after(1000, self._loop)
            return
        moving = self.value is None or abs(self.value - self.shown) > 0.002
        if self.value is None:
            self.phase = (self.phase + 0.012) % 1.4
        elif moving:
            self.shown += (self.value - self.shown) * 0.18
        else:
            self.shown = self.value
        self._draw()
        if moving:
            self._job = self._root().after(30, self._loop)

    def _draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        self.delete("all")
        round_rect(self, 0, 0, w, h, h / 2, fill=self.pal["tile2"], outline="")
        if self.value is None:
            x0 = (self.phase - 0.4) * w
            left, right = max(0, x0), min(w, x0 + 0.4 * w)
            if right - left > h:
                round_rect(self, left, 0, right, h, h / 2, fill=self.pal["acc"], outline="")
        else:
            fw = max(h, self.shown * w)
            round_rect(self, 0, 0, fw, h, h / 2, fill=self.pal["acc"], outline="")


# ---------------------------------------------------------------- on-screen keyboard
KEY_LAYOUTS = {
    "lower": ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"],
    "upper": ["1234567890", "QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"],
    "sym": ["1234567890", "!@#$%^&*()", "-_=+[]{};:", "'\",.<>/?\\|`~"],
    "more": ["äöüß€§°µ£¥", "áàâãåæçéèê", "ëíìîïñóòôõ", "øœúùûýÿ"],
    "MORE": ["ÄÖÜß€§°µ£¥", "ÁÀÂÃÅÆÇÉÈÊ", "ËÍÌÎÏÑÓÒÔÕ", "ØŒÚÙÛÝŸ"],
}
OTHER_CASE = {"lower": "upper", "upper": "lower", "more": "MORE", "MORE": "more"}


def arm(widget, secs=0.4):
    """What just opened under the finger takes no tap for a moment: the second half of a double tap, or a tap
    that was meant for what was there before."""
    if isinstance(widget, Pressable):
        widget.armed_at = time.monotonic() + secs
    for w in widget.winfo_children():
        arm(w, secs)


class Key(Button):
    """A key of the on-screen keyboard. Types when the finger lands (not when it lifts), so fast typing
    keeps up; backspace repeats while held."""

    def __init__(self, master, pal, text, command, sound="key", now=True, repeat=False, **kw):
        self.now, self.repeat = now, repeat
        self._rep = None
        super().__init__(master, pal, text, command=command, bg=pal["bar"], **kw)
        self.sound = sound

    def _down(self, e):
        super()._down(e)
        if self.now and self.command and self.pressed:      # (not pressed: it is not armed yet)
            if self.repeat:
                self._rep = self._root().after(420, self._again)
            self.command()

    def _again(self):
        self._rep = None
        if self.pressed and self.winfo_exists():
            if Pressable.tap_hook:
                Pressable.tap_hook(self.sound)
            self.command()
            self._rep = self._root().after(70, self._again)

    def _up(self, e):
        if not self.now:
            super()._up(e)
            return
        if self._rep:
            self._root().after_cancel(self._rep)
            self._rep = None
        self.pressed = False
        self._animate_press(0.0, 140)


class Keyboard(tk.Frame):
    """Full keyboard: letters, shift (twice = caps lock), symbols, backspace, space, enter.
    on_key(text) gets a character, or one of "\\b" (backspace) and "\\n" (enter)."""
    more = staticmethod(lambda: False)      # set by the app: a page with äöü too? (there is no real keyboard)

    def __init__(self, master, pal, on_key, font=None, small=None, key_h=44, enter_label="Enter"):
        super().__init__(master, bg=pal["bar"])
        self.pal, self.on_key, self.font, self.small, self.key_h = pal, on_key, font, small, key_h
        self.enter_label = enter_label
        self.layout, self.caps, self._shift_t = "lower", False, 0.0
        self.keys = self.enter = None

    @staticmethod
    def share(widget):
        """How wide a key is, as a part of its width on 480 pixels: on a narrower phone the keys share what is there"""
        wide = widget.winfo_toplevel().winfo_width()
        if wide <= 1:                    # a window that is only being made (floatkeys): it gets as wide as Tapdeck
            wide = widget._root().winfo_width()
        n = min(1.0, max(320, wide) / 480) if wide > 1 else 1.0
        return n * n                     # (the gaps stay as they are, so the keys give a little more)

    def pack(self, *args, **kw):
        if self.keys is None:            # 41 keys: made when they are first shown (many pages never show them)
            self.render()
        super().pack(*args, **kw)

    def render(self):
        for w in self.winfo_children():
            w.destroy()
        p, h = self.pal, self.key_h
        n = self.share(self)
        self.keys, self.shift = [], None
        sym = self.layout == "sym"
        for r, keys in enumerate(KEY_LAYOUTS[self.layout]):
            fr = tk.Frame(self, bg=p["bar"])
            fr.pack(fill="x", padx=3, pady=(3, 0))
            if r == 3 and not sym:
                self.shift = Key(fr, p, "⇧", self._shift, sound="mod", font=self.font, height=h, width=int(60 * n))
                self.shift.pack(side="left", padx=2)
            for c, k in enumerate(keys):
                b = Key(fr, p, k, None, font=self.font, height=h, width=int(40 * n))
                b.command = lambda b=b: self._press(b.text)
                b.pack(side="left", expand=True, fill="x", padx=2)
                self.keys.append((b, r, c))
            if r == 3:
                Key(fr, p, "⌫", lambda: self.on_key("\b"), sound="back", repeat=True, font=self.font, height=h,
                    width=int(60 * n)).pack(side="left", padx=2)
        fr = tk.Frame(self, bg=p["bar"])
        fr.pack(fill="x", padx=3, pady=3)
        Key(fr, p, "abc" if sym else "#+=", self._sym, sound="mod", now=False, font=self.small, height=h,
            width=int(80 * n)).pack(side="left", padx=2)
        if self.more():
            other = self.layout in ("more", "MORE")
            Key(fr, p, "abc" if other else "äöü", lambda: self._page("lower" if other else "more"), sound="mod", now=False,
                font=self.small, height=h, width=int(72 * n)).pack(side="left", padx=2)
        Key(fr, p, "space", lambda: self.on_key(" "), sound="space", font=self.small, height=h,
            width=int(200 * n)).pack(side="left", expand=True, fill="x", padx=2)
        # Enter often closes the dialog: only when the finger lifts, so the lift can't hit what is below
        self.enter = Key(fr, p, self.enter_label, lambda: self.on_key("\n"), sound="enter", now=False, kind="primary",
                         font=self.small, height=h, width=int(110 * n))
        self.enter.pack(side="left", padx=2)
        self._show_shift()

    def _show_shift(self):
        """Upper/lower case: only the letters change, nothing is rebuilt (no flicker)."""
        rows = KEY_LAYOUTS[self.layout]
        for b, r, c in self.keys:
            if b.text != rows[r][c]:
                b.text = rows[r][c]
                b.redraw()
        if self.shift is not None:
            self.shift.text = "⇪" if self.caps else "⇧"
            self.shift.kind = "primary" if self.layout in ("upper", "MORE") else "normal"
            self.shift.redraw()

    def _press(self, k):
        self.on_key(k)
        if self.layout in ("upper", "MORE") and not self.caps and self.winfo_exists():  # one-shot shift, like a phone
            self.layout = OTHER_CASE[self.layout]
            self._show_shift()

    def _shift(self):
        now = time.monotonic()
        if self.caps:
            self.caps, self.layout = False, OTHER_CASE[self.layout]
        elif self.layout in ("upper", "MORE") and now - self._shift_t < 0.45:
            self.caps = True                                  # tapped twice: caps lock
        else:
            self.layout = OTHER_CASE[self.layout]
        self._shift_t = now
        # the next tap on this key: the sound says what it will do
        self.shift.sound = "caps_off" if self.caps else "mod"
        self._show_shift()
        if self.caps and Pressable.tap_hook:
            Pressable.tap_hook("caps_on")

    def _sym(self):
        self._page("lower" if self.layout == "sym" else "sym")

    def _page(self, layout):
        self.caps, self.layout = False, layout
        self.render()

    def fresh(self, enter_label):
        """As new, for the next page: small letters, and its own word on Enter."""
        if self.layout == "upper":
            self.caps, self.layout = False, "lower"
            self._show_shift()
        elif self.layout != "lower":
            self._page("lower")
        if self.enter_label != enter_label:
            self.enter_label = self.enter.text = enter_label
            self.enter.redraw()


class Board:
    """One keyboard for all pages of a phone, made and drawn once. It lies below the lower edge, finished, and is only pushed up: with
    smooth.py that is a copy of its picture. (A page that made its own one showed it 0.35 s after the tap: 43 canvases, and only when
    the page stood still.)"""

    def __init__(self, stage, pal, font, small, key_h):
        self.pal, self.key_h, self.place, self._an, self.at = pal, key_h, None, None, 0.0
        self.kb = Keyboard(stage, pal, self._key, font=font, small=small, key_h=key_h)
        self.kb.render()
        self.kb.place(x=0, rely=1.0, y=0, relwidth=1)
        self.kb.update_idletasks()

    def high(self):
        return self.kb.winfo_reqheight()

    def alive(self, pal, key_h):
        try:
            return self.pal is pal and self.key_h == key_h and bool(self.kb.winfo_exists())
        except tk.TclError:
            return False

    def end(self):
        self.place = None
        if self._an:
            self._an.cancel()
        self.kb.destroy()

    def _key(self, k):
        if self.place is not None:
            self.place.on_key(k)

    held = None

    def hold(self):
        """The next page is being built: the keyboard waits for it, then both begin together. (While it moves, building takes three times as long)"""
        self.held = []

    def go_on(self):
        held, self.held = self.held, None
        if held and held[-1][0] != self.at:
            self._move(*held[-1])

    def along(self, a, b, dx=0):
        """(widget, x, y, x, y): it moves together with something else, in that one's Glide, from `a` below its place to `b`. Then rest()"""
        if getattr(self, "glide", None):
            self.glide.cancel()
            self.glide = None
        self.held, high = None, self.high() + self.low
        top, self.at = self.kb.master.winfo_height() - high, 0.0 if b or dx else 1.0
        return self.kb, 0, top + a, dx, top + b

    def rest(self):
        """Tk hears where it is now"""
        if self.kb.winfo_exists() and not getattr(self, "glide", None):
            for more in (1, 0):
                self.kb.place_configure(x=0, y=-round((self.high() + self.low) * self.at) - more)

    def _move(self, to, ms):
        if self.held is not None:
            self.held.append((to, ms))
            return
        if self.at == to and not self._an and not getattr(self, "glide", None):
            return
        if self._an:
            self._an.cancel()
        was, high = self.at, self.high()
        root = self.kb._root()
        if getattr(root, "_smooth", None) and anim.ENABLED:
            from . import smooth
            if getattr(self, "glide", None):
                was = -self.glide.cancel()[0][1] / max(1, high + self.low)
                was = max(0.0, min(1.0, was + self.kb.master.winfo_height() / max(1, high + self.low)))
            top, far = self.kb.master.winfo_height(), high + self.low

            def there():
                self.glide, self.at = None, to
                if self.kb.winfo_exists():
                    self.kb.place_configure(y=-round(far * to) - 1)
                    self.kb.place_configure(y=-round(far * to))
            self.at = to
            self.glide = smooth.Glide(root, [(self.kb, 0, top - far * was, 0, top - far * to)], ms, there)
            return

        def step(t):
            if self.kb.winfo_exists():
                self.at = was + (to - was) * t
                self.kb.place_configure(y=-round((high + self.low) * self.at))
        self._an = anim.Animation(self.kb, ms * abs(to - was), step)

    low = 0                              # px of the page below the keyboard that stay free (the three buttons)

    def up(self, place):
        self.place, self.low = place, place.low
        self.kb.fresh(place.enter_label)
        self.top()
        self._move(1.0, 190)

    def down(self, place=None):
        """place: only when it is still the one of this page."""
        if self.place is not None and place in (None, self.place):
            self.place = None
            if self.alive(self.pal, self.key_h):         # (the whole window is built anew: it went before the page did)
                self._move(0.0, 150)

    def top(self):
        if self.place is not None:
            tk.Misc.tkraise(self.kb)


class BoardPlace(tk.Frame):
    """What a page packs instead of a keyboard of its own: the room that the board covers."""

    def __init__(self, master, board, on_key, enter_label="Enter"):
        super().__init__(master, bg=board.pal["bar"], height=board.high())
        self.board, self.on_key, self.enter_label = board, on_key, enter_label
        self.bind("<Destroy>", lambda e: board.down(self))

    low = edge = 0

    def pack(self, *args, **kw):
        super().pack(*args, **kw)
        pady = kw.get("pady", 0)
        self.low = (pady[1] if isinstance(pady, tuple) else 0) + self.edge
        self.board.up(self)

    def pack_forget(self):
        super().pack_forget()
        self.board.down(self)


# ---------------------------------------------------------------- advanced drawer, slider
class Expander(tk.Frame):
    """Collapsed "Advanced" section. The body is built on first open by build(body_frame),
    so pages stay fast and simple until someone asks for the details."""

    def __init__(self, master, pal, title, build, font=None, small=None, sub="", open_=False):
        super().__init__(master, bg=pal["bg"])
        self.pal, self.build, self.font, self.small = pal, build, font, small
        self.is_open, self.built, self.angle = False, False, 0.0
        self.head = Pressable(self, command=self.toggle, height=52, width=400, bg=pal["bg"])
        self.head.pal = pal
        self.head.draw = self._draw_head
        self.head.pack(fill="x")
        self.title, self.sub = title, sub
        # The body keeps its full height inside `clip`, which only uncovers it. (When it was squeezed
        # instead, the closed drawer showed a 1 px slice through the middle of its first text line.)
        self.clip = tk.Frame(self, bg=pal["bg"], height=1)
        self.body = tk.Frame(self.clip, bg=pal["bg"])
        self.body.bind("<Configure>", self._body_grew)
        self._sliding = False
        if open_:
            self.toggle(animate=False)

    def _draw_head(self, pressed):
        p, c = self.pal, self.head
        w, h = c.winfo_width(), c.winfo_height()
        round_rect(c, 0, 4, w, h - 4, 12, fill=anim.mix(anim.mix(p["bg"], p["tile"], .6), p["held"], c.press_t),
                   outline=p["line"], width=1)
        c.create_text(16, h / 2, text=self.title, anchor="w", fill=p["fg"], font=self.font)
        if self.sub:
            tw = c.tk.call("font", "measure", self.font, self.title) if self.font else 80
            c.create_text(28 + tw, h / 2, text=self.sub, anchor="w", fill=p["mut"], font=self.small)
        # chevron rotates from > (closed) to v (open)
        cx, cy, r = w - 26, h / 2, 7
        a = math.radians(90 * self.angle)
        pts = []
        for dx, dy in ((-r * .5, -r), (r * .5, 0), (-r * .5, r)):
            pts += [cx + dx * math.cos(a) - dy * math.sin(a), cy + dx * math.sin(a) + dy * math.cos(a)]
        c.create_line(*pts, fill=p["ink"], width=3, capstyle="round", joinstyle="round")

    def _body_grew(self, e=None):
        """Content that arrives later (e.g. read in the background) makes the open drawer taller."""
        if self.is_open and not self._sliding and self.clip.winfo_exists():
            h = max(1, self.body.winfo_reqheight())
            if int(self.clip["height"]) != h:
                self.clip.configure(height=h)

    again = False                        # tapped once more while it was moving

    def toggle(self, animate=True):
        if self._sliding and getattr(self._root(), "_smooth", None):
            self.again = not self.again
            return
        opening = not self.is_open
        self.is_open = opening
        if getattr(self, "_an", None):
            self._an.cancel()
        if opening and not self.built:
            self.built = True
            self.build(self.body)
        if opening and not self.clip.winfo_manager():
            self.clip.configure(height=1)
            self.clip.pack(fill="x")
            self.body.place(x=0, y=0, relwidth=1)
        self.body.update_idletasks()
        a0, a1 = self.angle, (1.0 if opening else 0.0)
        if animate and getattr(self._root(), "_smooth", None) and not self._sliding:
            from . import smooth

            def there():
                self._sliding = False
                if not self.clip.winfo_exists():
                    return
                if self.is_open:
                    self._body_grew()
                else:
                    self.clip.pack_forget()
                if self.again:
                    self.again = False
                    self.toggle()
            self._sliding = True
            if smooth.unfold(self, opening, there):

                def turn(t):
                    if self.head.winfo_exists():
                        self.angle = a0 + (a1 - a0) * t
                        self.head.redraw()
                anim.Animation(self, 240, turn, ease=anim.ease_in_out)
                return
        start_h = int(self.clip["height"])
        self._sliding = True

        def step(t):
            if not self.clip.winfo_exists():
                return
            end_h = self.body.winfo_reqheight() if opening else 1
            self.clip.configure(height=max(1, round(start_h + (end_h - start_h) * t)))
            self.angle = a0 + (a1 - a0) * t
            self.head.redraw()

        def done():
            self._sliding = False
            if not self.clip.winfo_exists():
                return
            if self.is_open:
                self._body_grew()
            else:
                self.clip.pack_forget()          # nothing of the drawer stays on screen
        self._an = anim.Animation(self, 240 if animate else 0, step, done=done, ease=anim.ease_in_out)


class Slider(tk.Canvas):
    """Horizontal slider 0..1. on_change(value, final) while dragging and once on release."""
    fat = False
    kb_focus = False                     # marked with the arrow keys: Left and Right move it
    captures_drag = True

    def __init__(self, master, pal, value, on_change, height=48, bg=None, steps=None):
        super().__init__(master, height=height, highlightthickness=0, bd=0, bg=bg or pal["bg"])
        self.pal, self.value, self.on_change, self.steps = pal, float(value), on_change, steps
        self.enabled = True
        self.bind("<Configure>", lambda e: self.redraw())
        for seq in ("<ButtonPress-1>", "<B1-Motion>"):
            self.bind(seq, lambda e: self._at(e.x, False))
        self.bind("<ButtonRelease-1>", lambda e: self._at(e.x, True))

    why_not = None                       # called when a finger is on it although there is nothing to move

    def _at(self, x, final):
        if not self.enabled:
            if final and self.why_not:
                self.why_not()
            return
        w = self.winfo_width()
        pad = self.winfo_height() / 2
        v = max(0.0, min(1.0, (x - pad) / max(1, w - 2 * pad)))
        if self.steps:
            v = round(v * self.steps) / self.steps
        self.value = v
        self.redraw()
        self.on_change(v, final)

    def set(self, v):
        self.value = max(0.0, min(1.0, v))
        self.redraw()

    def redraw(self):
        if not self.winfo_exists():
            return
        self.delete("all")
        self._paint()
        if self.kb_focus:
            round_rect(self, 2, 2, self.winfo_width() - 2, self.winfo_height() - 2, 14, fill="", outline=self.pal["fg"], width=3)

    def _paint(self):
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        r = h / 2
        th = 10
        track = anim.mix(self["bg"], p["fg"], 0.18)   # visible on light, dark and contrast themes
        if self.fat:                    # one thick bar that fills up: easy to hit with a thumb
            round_rect(self, 0, 2, w, h - 2, h / 2, fill=track, outline="")
            if self.enabled:
                x = max(h - 4, self.value * w)
                round_rect(self, 0, 2, x, h - 2, h / 2, fill=p["acc"], outline="")
                self.create_line(x - h * .3, h * .34, x - h * .3, h * .66, fill=p["on_acc"], width=4, capstyle="round")
            return
        round_rect(self, r - th / 2, r - th / 2, w - r + th / 2, r + th / 2, th / 2, fill=track, outline="")
        if not self.enabled:
            return                      # nothing to control: only the empty track
        x = r + (w - 2 * r) * self.value
        round_rect(self, r - th / 2, r - th / 2, max(x, r + th / 2), r + th / 2, th / 2, fill=p["acc"], outline="")
        self.create_oval(x - r + 6, 6, x + r - 6, h - 6, fill="#ffffff", outline=p["acc"], width=3)


class Spark(tk.Canvas):
    """Sparkline of the last N values (0..1), filled under the line."""

    def __init__(self, master, pal, n=30, height=46, bg=None, color=None):
        super().__init__(master, height=height, highlightthickness=0, bd=0, bg=bg or pal["tile"])
        self.pal, self.n, self.vals, self.color = pal, n, [], color or pal["acc"]
        self.bind("<Configure>", lambda e: self.redraw())

    def push(self, v, color=None):
        self.vals.append(max(0.0, min(1.0, v)))
        del self.vals[:-self.n]
        if color:
            self.color = color
        self.redraw()

    def redraw(self):
        if not self.winfo_exists():
            return
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if len(self.vals) < 2:
            return
        step = w / (self.n - 1)
        x0 = 0  # fills from the left like a recorder; scrolls once n samples are in
        pts = []
        for i, v in enumerate(self.vals):
            pts += [x0 + i * step, h - 2 - v * (h - 4)]
        self.create_polygon(x0, h, *pts, pts[-2], h, fill=anim.mix(self["bg"], self.color, 0.28), outline="")
        self.create_line(*pts, fill=self.color, width=2, smooth=True)
