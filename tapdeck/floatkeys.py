"""Tapdeck's on-screen keyboard over other programs (X11), for a device without a real one.

While another program is in front, a small button waits at the right edge; it opens the keyboard, and the house
on it leads back to Tapdeck. On PocketTerm OS that is the only way back by touch: with the keyboard switched off
(or impossible) the button itself is the house. So it is on KDE and XFCE with "Stay on top", where the panels are
hidden (GNOME: the pill of Tapdeck's extension). Both are
windows the window manager leaves alone (override-redirect), so a tap on them never takes the focus from the
program below. The keys go there through XTEST, a part of X11 for exactly this (library: libxtst6)."""
import ctypes
import os
import tkinter as tk

from . import device, smooth, ui
from .ui import DRAG_SLOP, Key, Keyboard, Pressable, draw_icon, round_rect

SYMS = {"\b": 0xff08, "\t": 0xff09, "\n": 0xff0d, "Escape": 0xff1b, "Left": 0xff51, "Up": 0xff52, "Right": 0xff53,
        "Down": 0xff54, "shift": 0xffe1, "ctrl": 0xffe3}
SPARES = 6                # unused keys that may stand in for characters the keyboard layout does not have
BUTTON = 60               # px


def usable():
    """On Wayland a program can't type into others."""
    return os.name == "posix" and bool(os.environ.get("DISPLAY")) and os.environ.get("XDG_SESSION_TYPE") != "wayland"


class XKeys:
    """Types into whatever window has the focus. OSError when that is not possible here."""

    def __init__(self):
        x, t = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
        p, i, u, ul = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong
        for lib, name, res, args in (
                (x, "XOpenDisplay", p, [ctypes.c_char_p]), (x, "XCloseDisplay", i, [p]), (x, "XFlush", i, [p]),
                (x, "XSync", i, [p, i]), (x, "XPending", i, [p]), (x, "XNextEvent", i, [p, p]), (x, "XFree", i, [p]),
                (x, "XRefreshKeyboardMapping", i, [p]), (x, "XKeysymToKeycode", ctypes.c_ubyte, [p, ul]),
                (x, "XkbKeycodeToKeysym", ul, [p, ctypes.c_ubyte, i, i]), (x, "XkbGetState", i, [p, u, p]),
                (x, "XDisplayKeycodes", i, [p, p, p]),
                (x, "XGetKeyboardMapping", ctypes.POINTER(ul), [p, ctypes.c_ubyte, i, p]),
                (x, "XChangeKeyboardMapping", i, [p, i, i, p, i]),
                (t, "XTestQueryExtension", i, [p, p, p, p, p]), (t, "XTestFakeKeyEvent", i, [p, u, i, ul])):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = res, args
        self.x, self.t = x, t
        self.dpy = x.XOpenDisplay(None)
        if not self.dpy:
            raise OSError("no X11 display")
        n = [ctypes.byref(i()) for _ in range(4)]
        if not t.XTestQueryExtension(self.dpy, *n):
            x.XCloseDisplay(self.dpy)
            raise OSError("this display has no XTEST")
        self.spare, self.free = {}, None

    def close(self):
        """The spare keys are empty again."""
        for sym, code in self.spare.items():
            if self.x.XkbKeycodeToKeysym(self.dpy, code, 0, 0) == sym:      # (a new layout may use this key itself)
                self._set(code, 0)
        self.x.XSync(self.dpy, 0)
        self.x.XCloseDisplay(self.dpy)

    def type(self, key, ctrl=False):
        """key: one character, or a name from SYMS."""
        self._news()
        sym = SYMS.get(key) or (ord(key) if ord(key) < 0x100 else 0x1000000 | ord(key))
        code, shift = self._find(sym)
        if not code:
            return False
        keys = [self.x.XKeysymToKeycode(self.dpy, SYMS[m]) for m, on in (("ctrl", ctrl), ("shift", shift)) if on] + [code]
        for c in keys:
            self.t.XTestFakeKeyEvent(self.dpy, c, 1, 0)
        for c in reversed(keys):
            self.t.XTestFakeKeyEvent(self.dpy, c, 0, 0)
        self.x.XFlush(self.dpy)
        return True

    def _news(self):
        """The keyboard layout may have changed (setxkbmap): X tells it with an event."""
        event = ctypes.create_string_buffer(256)           # (an XEvent has 192 bytes)
        while self.x.XPending(self.dpy):
            self.x.XNextEvent(self.dpy, event)
            if ctypes.cast(event, ctypes.POINTER(ctypes.c_int))[0] == 34:            # MappingNotify
                self.x.XRefreshKeyboardMapping(event)

    def _group(self):
        state = (ctypes.c_ubyte * 32)()                    # XkbStateRec: its first byte is the layout in use
        self.x.XkbGetState(self.dpy, 0x100, state)         # XkbUseCoreKbd
        return state[0]

    def _find(self, sym):
        """(key code, with Shift?)"""
        code = self.x.XKeysymToKeycode(self.dpy, sym)
        if code and code not in self.spare.values():
            group = self._group()
            if not self.x.XkbKeycodeToKeysym(self.dpy, code, group, 0):
                group = 0                                  # this key is the same in every layout
            for level in (0, 1):
                if self.x.XkbKeycodeToKeysym(self.dpy, code, group, level) == sym:
                    return code, level == 1
        if sym in self.spare and code != self.spare[sym]:
            self.spare, self.free = {}, None               # another layout was loaded: the spare keys are empty again
        # not in this layout, or only with AltGr: a key that means nothing gets this character
        if sym not in self.spare:
            if self.free is None:
                self.free = self._unused()[:SPARES]
            if self.free:
                code = self.free.pop()
            elif self.spare:
                code = self.spare.pop(next(iter(self.spare)))                       # the one from longest ago
            else:
                return 0, False
            self._set(code, sym)
            self.spare[sym] = code
            self.x.XSync(self.dpy, 0)
        return self.spare[sym], False

    def _unused(self):
        low, high, per = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
        self.x.XDisplayKeycodes(self.dpy, ctypes.byref(low), ctypes.byref(high))
        count = high.value - low.value + 1
        table = self.x.XGetKeyboardMapping(self.dpy, low.value, count, ctypes.byref(per))
        if not table:
            return []
        n = per.value
        out = [low.value + k for k in range(count) if not any(table[k * n + j] for j in range(n))]
        self.x.XFree(table)
        return out

    def _set(self, code, sym):
        self.x.XChangeKeyboardMapping(self.dpy, code, 2, (ctypes.c_ulong * 2)(sym, sym), 1)


class _Tab(Pressable):
    """The small button. It can be pushed up and down when it lies over something."""

    def __init__(self, master, owner, icon, command):
        self.pal, self.owner, self.icon, self.from_y = owner.app.pal, owner, icon, None
        super().__init__(master, command=command, width=BUTTON, height=BUTTON, bg=owner.app.pal["bar"])
        self.bind("<B1-Motion>", self._drag, add="+")

    def draw(self, pressed):
        p, w, h = self.pal, self.winfo_width(), self.winfo_height()
        round_rect(self, 1, 1, w - 2, h - 2, 14, fill=p["acc"] if pressed else p["tile2"], outline=p["acc"], width=2)
        draw_icon(self, self.icon, w * 0.2, h * 0.2, w * 0.6, p["on_acc"] if pressed else p["fg"])

    def _down(self, e):
        self.from_y = (e.y_root, self.owner.y)
        super()._down(e)

    def _drag(self, e):
        if self.from_y is None or (self.pressed and abs(e.y_root - self.from_y[0]) <= DRAG_SLOP):
            return
        Pressable.cancel_all()                             # moved: no tap any more
        self.owner.move(self.from_y[1] + e.y_root - self.from_y[0])


class FloatKeys:
    def __init__(self, app, keys=XKeys):
        self.app, self.make = app, keys
        self.keys = None                 # the way to the other programs, made when it is needed first
        self.win, self.kind = None, None                   # None | "button" | "home" | "keys"
        self.y = None                    # where the button was pushed to
        self.top = False                 # the keyboard lies at the upper edge (you type at the lower one)
        self.ctrl = False

    def wanted(self):
        s = self.app.s["float_keys"]
        return s == "on" or (s == "auto" and self.app.ptos)

    def available(self):
        if self.keys is None:
            try:
                self.keys = self.make() if self.make is not XKeys or usable() else False
            except (OSError, AttributeError):
                self.keys = False                          # no libXtst
        return bool(self.keys)

    def house(self):
        """Is the button the way back when it does not open the keyboard? (Seen over programs on Wayland too: a
        window without a frame stays above there.)"""
        return self.app.ptos or bool(self.app.s["on_top"] and os.environ.get("DISPLAY") and
                                     "GNOME" not in os.environ.get("XDG_CURRENT_DESKTOP", "").upper())

    def update(self):
        """The button is there only while another program is in front."""
        app = self.app
        aside = getattr(app, "_aside", False)
        away = aside or not getattr(app, "_focused", True)
        kind = None
        if away and not app.cover.open() and not getattr(app, "_closing", False) and not (app.recents and app.recents.on):
            # (on top, Tapdeck takes a lost focus back by itself: no house for that moment)
            kind = "button" if self.wanted() and self.available() else "home" if (app.ptos or aside and self.house()) and not self._low() else None
            if app.ptos:
                self._again()                              # (the window in front changes without a word to us)
                if device.in_front().startswith("ptos"):
                    kind = None                            # the system's own pages: they have keys and a way back themselves
        if kind is None:
            self._drop()
        elif self.win is None or not self.win.winfo_exists():
            self._button(kind)

    def _low(self):
        """So high are the three buttons (open apps, home, back) that PocketTerm OS shows below other programs"""
        from .launcher_pages import KEYS_H
        return KEYS_H + self.app.edge() // 4 if self.app.recents and self.app.recents.shows_keys() else 0

    _look = None

    def _again(self):
        """Only one of these waits at a time."""
        if self._look:
            self.app.root.after_cancel(self._look)
        self._look = self.app.root.after(700, lambda: (setattr(self, "_look", None), self.update()))

    def owns(self, widget):
        return self.win is not None and (str(widget) + ".").startswith(str(self.win) + ".")

    def stop(self):
        self._drop()
        if self.keys:
            self.keys.close()
        self.keys = False

    # ------------------------------------------------------------ the windows
    def _drop(self):
        win, self.win, self.kind = self.win, None, None
        if win is not None and win.winfo_exists():
            win.destroy()

    def _window(self, kind):
        self._drop()
        win = self.win = tk.Toplevel(self.app.root, bg=self.app.pal["bar"])
        self.kind = kind
        win.withdraw()
        win.overrideredirect(True)
        win.bind("<Visibility>", self._covered)
        return win

    def _covered(self, e):
        """A window that opened later may lie over ours."""
        win = self.win
        if e.widget is win and str(e.state) != "VisibilityUnobscured":
            win.after(400, lambda: win.winfo_exists() and win.lift())

    def _place(self, w, h, x, y):
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self.win.deiconify()
        self.win.lift()

    def _screen(self):
        root = self.app.root
        if getattr(self.app, "_want_full", False) and root.winfo_width() > 100:
            return root.winfo_width(), root.winfo_height()       # (Tk does not learn that the screen was turned)
        return root.winfo_screenwidth(), root.winfo_screenheight()

    def _button(self, kind="button"):
        win = self._window(kind)
        (_Tab(win, self, "home", self._home) if kind == "home" else _Tab(win, self, "kbd", self.open)).pack()
        root = self.app.root
        if getattr(root, "_smooth", None):       # (on a phone) round like its picture, it lies over other people's programs
            win.geometry(f"{BUTTON}x{BUTTON}")
            win.update_idletasks()
            smooth.rounded(root, win, 14 * ui.ROUND, windows=smooth.outer(root, win), size=(BUTTON, BUTTON))
        self.move(self.y if self.y is not None else self._screen()[1] * 0.6)
        smooth.painted(root, win) if getattr(root, "_smooth", None) else None          # (at once, not when the X server asks: it was a black box for a moment)

    def move(self, y):
        w, h = self._screen()
        self.y = max(self.app.free_top(), min(h - BUTTON - self._low(), int(y)))
        self._place(BUTTON, BUTTON, w - BUTTON, self.y)

    def open(self):
        app, p = self.app, self.app.pal
        win = self._window("keys")
        self.ctrl = False
        tk.Frame(win, bg=p["acc"], height=2).pack(fill="x")
        row = tk.Frame(win, bg=p["bar"])
        row.pack(fill="x", padx=3, pady=(3, 0))
        n = Keyboard.share(win)

        def key(text, fn, now=True, repeat=False, icon=None):
            k = Key(row, p, text, fn, sound="mod" if not now else "key", now=now, repeat=repeat, font=app.f_small, icon=icon,
                    height=app.key_h(38), width=int(40 * n))
            k.pack(side="left", expand=True, fill="x", padx=2)
            return k
        key("Hide", self.hide, now=False)
        key("Move", self.flip, now=False)
        key("Esc", lambda: self.type("Escape"))
        key("Tab", lambda: self.type("\t"))
        self.ctrl_key = key("Ctrl", self._ctrl)
        for text, name in (("←", "Left"), ("↑", "Up"), ("↓", "Down"), ("→", "Right")):
            key(text, lambda name=name: self.type(name), repeat=True)
        key("", self._home, now=False, icon="home")
        Keyboard(win, p, self.type, font=app.f_bold, small=app.f_small, key_h=app.key_h(42)).pack(fill="x")
        if app.edge() and not self._low():
            tk.Frame(win, bg=p["bar"], height=app.edge()).pack()
        self._put()

    def _put(self):
        self.win.update_idletasks()
        w, h = self._screen()
        high = self.win.winfo_reqheight()
        self._place(w, high, 0, self.app.free_top() if self.top else h - high - self._low())

    def flip(self):
        """To the other edge: it covers where you type."""
        self.top = not self.top
        self._put()

    def hide(self):
        self._button()

    def _home(self):
        """Back to Tapdeck."""
        self.app.come_front()
        self.app.root.focus_force()

    # ------------------------------------------------------------ typing
    def _ctrl(self):
        """Counts for the next key."""
        self.ctrl = not self.ctrl
        self._show_ctrl()

    def _show_ctrl(self):
        self.ctrl_key.kind = "primary" if self.ctrl else "normal"
        self.ctrl_key.redraw()

    def type(self, key):
        self.keys.type(key, self.ctrl)
        if self.ctrl:
            self._ctrl()
