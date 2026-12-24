"""Panels and sheets that move as one finished picture. Without a compositor the X server forgets what a window showed as soon as another one lies over it: while
a panel slides, every widget on it and below it is drawn anew in every step, and on a big screen one sees that. With the X extension Composite each big part of the
window (header, page, bar, panel) keeps its picture, moving it is only a copy then. A full-size part costs its area times 4 bytes."""
import ctypes
import ctypes.util
import os
import threading
import time

AUTOMATIC = 0


def switch_on(root):
    """True when it works. Every direct child of the window, also those that come later"""
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" or not os.environ.get("DISPLAY"):
        return False
    try:
        x, comp = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXcomposite.so.1")
        x.XOpenDisplay.restype = ctypes.c_void_p
        d = ctypes.c_void_p(x.XOpenDisplay(None))
        event, error, major, minor = (ctypes.c_int() for _ in range(4))
        if not d or not comp.XCompositeQueryExtension(d, ctypes.byref(event), ctypes.byref(error)):
            return False
        comp.XCompositeQueryVersion(d, ctypes.byref(major), ctypes.byref(minor))
        if (major.value, minor.value) < (0, 2):
            return False
        root.update_idletasks()
        comp.XCompositeRedirectSubwindows(d, ctypes.c_ulong(root.winfo_id()), AUTOMATIC)
        x.XSync(d, 0)
    except (OSError, AttributeError):
        return False
    root._smooth = x, comp, d                    # the connection has to stay open: it ends with it
    # a complaint of the server about this connection (a window that has just gone) must not end the program: that is what Xlib does by
    # itself. Everything else goes to Tk's own handler, as before
    kind = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
    x.XSetErrorHandler.restype, before = ctypes.c_void_p, []
    own = root._smooth_own = {d.value}            # our connections
    ours = kind(lambda at, event: 0 if at in own or not before else before[0](at, event))
    old = x.XSetErrorHandler(ours)
    if old:
        before.append(kind(old))
    root._smooth_quiet = ours, before
    return True


def part(widget, how="XCompositeRedirectSubwindows"):
    """The parts of this one keep their pictures too (the frame the pages lie in, what is scrolled)"""
    x, comp, d = widget._root()._smooth
    window = widget.winfo_id()
    if not widget.winfo_ismapped():
        known(widget._root())                    # (no "update idletasks": this also runs while Tk is laying out, see launchers._fit)
    x.XSync(ctypes.c_void_p(d.value), 0)
    getattr(comp, how)(d, ctypes.c_ulong(window), AUTOMATIC)
    x.XFlush(d)


def no_part(widget):
    part(widget, "XCompositeUnredirectSubwindows")


# ---------------------------------------------------------------- moving
def soft(t):
    """Fast at first, then slower and slower"""
    return 1 - (1 - t) ** 3


def away(t):
    """What leaves: slower at first"""
    return t * t


def known(root):
    """What Tk has asked for so far has been done by the server: only then another connection knows a new window. (Tk collects its requests;
    asking where the pointer is makes it wait for an answer)"""
    root.winfo_pointerxy()


def painted(root, top):
    """All of `top` has its picture now, also where it lies outside of the screen or below something (part() keeps it). Otherwise Tk draws each
    button only when the server asks for it, and an empty page comes in that gets its buttons when it is there"""
    root.update_idletasks()
    todo = [top]
    for w in todo:
        if w.winfo_exists() and w.winfo_ismapped():              # (waiting work may have closed some of it a moment ago)
            todo += w.winfo_children()
            w.event_generate("<Expose>", x=0, y=0, width=w.winfo_width(), height=w.winfo_height())
    root.update_idletasks()
    known(root)


class _Mover:
    """Moves windows in a thread of its own, over a connection of its own: so a page is on its way while Tk still builds it, and no
    button that has to be drawn makes it stutter. Tk's calls and Pillow let other threads run meanwhile."""

    def __init__(self, own):
        self.jobs, self.change, self.own = [], threading.Condition(), own
        threading.Thread(target=self._run, daemon=True, name="mover").start()

    def _run(self):
        x = d = None
        try:
            x = ctypes.CDLL("libX11.so.6")
            x.XOpenDisplay.restype = ctypes.c_void_p
            d = x.XOpenDisplay(None)
        except (OSError, AttributeError):
            pass                                 # (then everything is at its place at once: a page that waits for its move must get there)
        if d:
            self.own.add(d)
        d = ctypes.c_void_p(d)
        while True:
            with self.change:
                while not self.jobs:
                    self.change.wait()
                jobs = list(self.jobs)
            now = time.monotonic()
            for job in jobs:
                t = 1.0 if not d or job.stop else min(1.0, (now - job.begin) * 1000 / job.ms)
                if not job.stop:
                    e = job.ease(t)
                    job.at = [(round(a + (c - a) * e), round(b + (f - b) * e)) for _, a, b, c, f in job.moves]
                    for (w, *_), (px, py) in zip(job.moves, job.at):
                        if d:
                            x.XMoveWindow(d, ctypes.c_ulong(w), px, py)
                    job.steps += 1
                if t >= 1.0:
                    with self.change:
                        self.jobs.remove(job)
                    if d:
                        x.XSync(d, 0)
                    job.over.set()
            if d:
                x.XSync(d, 0)                    # never faster than the server
            time.sleep(max(0.001, 0.0065 - (time.monotonic() - now)))          # about 150 a second: enough for every screen


class Glide:
    """moves: [(widget, x, y, x, y)] from where to where, in our pixels. done() when it is over, in Tk's thread. Tk does not hear of the
    moves: whoever begins one tells Tk the last place afterwards (place_configure)."""

    def __init__(self, root, moves, ms, done=None, ease=soft):
        import tkinter as tk
        z = getattr(tk, "PTOS_SCALE", 1)
        if getattr(root, "_smooth_mover", None) is None:
            root._smooth_mover = _Mover(getattr(root, "_smooth_own", set()))
        self.root, self.done, self.ms, self.ease, self.stop, self.steps = root, done, max(1, ms), ease, False, 0
        self.moves = [(w.winfo_id(), *(round(v * z) for v in at)) for w, *at in moves]
        known(root)
        self.at, self.z, self.over, self.begin = [m[1:3] for m in self.moves], z, threading.Event(), time.monotonic()
        with root._smooth_mover.change:
            root._smooth_mover.jobs.append(self)
            root._smooth_mover.change.notify()
        self.job = root.after(8, self._look)

    def _look(self):
        if not self.over.is_set():
            self.job = self.root.after(5, self._look)
            return
        self.job = None
        if self.done:
            self.done()

    def cancel(self):
        """Stops where it is. [(x, y)] in our pixels"""
        self.stop = True
        self.over.wait(0.1)
        if self.job:
            self.root.after_cancel(self.job)
            self.job = None
        return [(x / self.z, y / self.z) for x, y in self.at]


def dimmed(root, frame, dark=.55, y=0):
    """What is on `root` now, darkened, becomes what one sees of `frame` where nothing lies on it: the page below a dialog. The server
    does it all, that takes a moment. frame: not mapped yet, `y` below the window's upper edge. False: it does not work here"""
    if getattr(root, "_smooth", None) is None:
        return False

    class Colour(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ushort) for n in ("red", "green", "blue", "alpha")]
    import tkinter as tk
    x, _, d = root._smooth
    try:
        r = ctypes.CDLL("libXrender.so.1")
        r.XRenderFindVisualFormat.restype = r.XRenderCreatePicture.restype = x.XCreatePixmap.restype = x.XCreateGC.restype = x.XDefaultVisual.restype = ctypes.c_void_p
        z = getattr(tk, "PTOS_SCALE", 1)
        w, h, top = round(root.winfo_width() * z), round(root.winfo_height() * z), round(y * z)
        if w < 50 or h - top < 10 or root.winfo_depth() != 24:
            return False
        window = ctypes.c_ulong(root.winfo_id())
        frame.winfo_id()
        root.update_idletasks()
        known(root)
        x.XSync(ctypes.c_void_p(d.value), 0)
        if getattr(root, "_smooth_gc", None) is None:
            root._smooth_gc = ctypes.c_void_p(x.XCreateGC(d, window, 0, None))
            x.XSetSubwindowMode(d, root._smooth_gc, 1)               # with everything that lies on it
        pix = ctypes.c_ulong(x.XCreatePixmap(d, window, w, h - top, 24))
        x.XCopyArea(d, window, pix, root._smooth_gc, 0, top, w, h - top, 0, 0)
        kind = ctypes.c_void_p(r.XRenderFindVisualFormat(d, ctypes.c_void_p(x.XDefaultVisual(d, 0))))
        pic = ctypes.c_ulong(r.XRenderCreatePicture(d, pix, kind, 0, None))
        r.XRenderFillRectangle(d, 3, pic, ctypes.byref(Colour(0, 0, 0, round(65535 * dark))), 0, 0, w, h - top)
        frame.configure(bg="")                   # (Tk does not paint it then)
        frame.update_idletasks()
        x.XSetWindowBackgroundPixmap(d, ctypes.c_ulong(frame.winfo_id()), pix)
        x.XClearArea(d, ctypes.c_ulong(frame.winfo_id()), 0, 0, 0, 0, 1)
        r.XRenderFreePicture(d, pic)
        x.XFreePixmap(d, pix)                    # (the window keeps it)
        x.XSync(d, 0)
    except (OSError, AttributeError, tk.TclError):
        return False
    return True


def through(root, frame):
    """A frame that shows what its parent shows there"""
    x, _, d = root._smooth
    frame.configure(bg="")
    frame.update_idletasks()
    frame.winfo_id()
    known(root)
    x.XSetWindowBackgroundPixmap(d, ctypes.c_ulong(frame.winfo_id()), ctypes.c_ulong(1))
    x.XClearArea(d, ctypes.c_ulong(frame.winfo_id()), 0, 0, 0, 0, 1)
    x.XSync(d, 0)


def rounded(root, widget, r, low=True):
    """Round corners (low: also the lower ones) cut out of the window itself, so what lies below shows there, also while it moves"""
    if getattr(root, "_smooth", None) is None:
        return
    import tkinter as tk
    x, _, d = root._smooth
    try:
        ext = ctypes.CDLL("libXext.so.6")
    except OSError:
        return

    class Strip(ctypes.Structure):
        _fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short), ("w", ctypes.c_ushort), ("h", ctypes.c_ushort)]
    z = getattr(tk, "PTOS_SCALE", 1)
    w, h, k = round(widget.winfo_width() * z), round(widget.winfo_height() * z), round(r * z)
    if w < 2 * k or h < 2 * k:
        return
    rows = []
    for y in range(k):
        cut = k - round((k * k - (k - y - .5) ** 2) ** .5)
        rows += [(cut, y, w - 2 * cut, 1)] + ([(cut, h - 1 - y, w - 2 * cut, 1)] if low else [])
    rows.append((0, k, w, h - k * (2 if low else 1)))
    strips = (Strip * len(rows))(*(Strip(*q) for q in rows))
    x.XSync(ctypes.c_void_p(d.value), 0)
    ext.XShapeCombineRectangles(d, ctypes.c_ulong(widget.winfo_id()), 0, 0, 0, strips, len(rows), 0, 0)
    x.XFlush(d)
