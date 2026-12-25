"""Panels and sheets that move as one finished picture. Without a compositor the X server forgets what a window showed as soon as another one lies over it: while
a panel slides, every widget on it and below it is drawn anew in every step, and on a big screen one sees that. With the X extension Composite each big part of the
window (header, page, bar, panel) keeps its picture, moving it is only a copy then. A full-size part costs its area times 4 bytes."""
import ctypes
import ctypes.util
import os
import threading
import time
import traceback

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


def idle(root):
    """Tk does what it has put off: places, drawing. "update idletasks" does that too, but then it waits until the X server has painted all of it"""
    while root.tk.dooneevent(34):                # TCL_IDLE_EVENTS, TCL_DONT_WAIT
        pass


def later(widget):
    """part() for something that gets its size only now: painted() does it when everything lies at its place. Else the server makes a new
    picture of all of it for every step of the layout, which took half of the time a long page needed. False: nobody is going to call painted()"""
    waiting = getattr(widget._root(), "_smooth_waiting", None)
    if waiting is None:
        return False
    waiting.append(widget)
    return True


def drawn_later(widget):
    """A button got its size while a page is being built (often two or three times until everything lies at its place): painted() draws it, once.
    False: nobody is going to call painted()"""
    root = widget._root()
    if getattr(root, "_smooth_waiting", None) is None:
        return False
    root._smooth_undrawn[widget] = True
    return True


def building(root):
    """From now on until painted() (or built()) later() and drawn_later() collect"""
    root._smooth_waiting, root._smooth_undrawn = [], {}


def built(root):
    """The end of it. What still has to be drawn: {widget: True}"""
    waiting, undrawn = getattr(root, "_smooth_waiting", None), getattr(root, "_smooth_undrawn", {})
    root._smooth_waiting, root._smooth_undrawn = None, {}
    parts = [w.winfo_id() for w in waiting or () if w.winfo_exists()]
    if parts:                                    # (all in one go: the server has to be asked twice, not twice for each)
        x, comp, d = root._smooth
        known(root)
        for window in parts:
            comp.XCompositeRedirectSubwindows(d, ctypes.c_ulong(window), AUTOMATIC)
        x.XSync(ctypes.c_void_p(d.value), 0)
    return undrawn


def draw(w):
    """All of this one gets drawn. (A frame, or the canvas a page scrolls in, is only ground: the server has painted that by itself, a whole screen each time)"""
    if w.winfo_class() != "Frame" and not getattr(w, "ground", False):
        w.event_generate("<Expose>", x=0, y=0, width=w.winfo_width(), height=w.winfo_height())


def painted(root, top, rest=False):
    """All of `top` has its picture now, also where it lies outside of the screen or below something (part() keeps it). Otherwise Tk draws each
    button only when the server asks for it, and an empty page comes in that gets its buttons when it is there.
    rest: what lies above and below the part that is seen first may come a moment later, while the page is on its way (it is what comes back: Rest).
    top: may also be all parts of the window, the page last"""
    idle(root)
    undrawn, late = built(root), []
    todo = list(top) if isinstance(top, list) else [top]
    top = todo[-1]
    y0, high = top.winfo_rooty(), top.winfo_height()
    for w in todo:
        if w.winfo_exists() and w.winfo_ismapped():              # (waiting work may have closed some of it a moment ago)
            if rest and w.master is not root and not -w.winfo_height() < w.winfo_rooty() - y0 < high:
                late.append(w)
                continue
            if undrawn.pop(w, None):
                w.redraw()
            todo += w.winfo_children()
            draw(w)
    if not rest:
        for w in undrawn:
            w.redraw()
        undrawn = {}
    idle(root)
    known(root)
    return Rest(root, late, undrawn) if late or undrawn else None


class Rest:
    """What of a page is not seen yet gets its picture a little at a time: another thread moves the page meanwhile"""

    def __init__(self, root, todo, undrawn):
        self.root, self.todo, self.undrawn = root, todo, undrawn
        self.job = root.after(1, self.go)

    def go(self, most=.005):
        """most: so many seconds, None: all of it now"""
        self.job, end = None, time.monotonic() + (most or 0)
        while self.todo or self.undrawn:
            if self.todo:
                w = self.todo.pop(0)
                if not w.winfo_exists() or not w.winfo_ismapped():
                    continue
                self.todo[:0] = w.winfo_children()
                if self.undrawn.pop(w, None):
                    w.redraw()
                draw(w)
            else:
                self.undrawn.popitem()[0].redraw()               # (not seen at all now: in a drawer that is closed)
            if most and time.monotonic() > end:
                break
        idle(self.root)
        if (self.todo or self.undrawn) and self.job is None:
            self.job = self.root.after(2, self.go)

    def finish(self):
        if self.job:
            self.root.after_cancel(self.job)
            self.go(None)


def put(root, widget, x, y):
    """A child of the window is there now, whatever Tk believes (it does not hear of a Glide)"""
    if getattr(root, "_smooth", None) is None:
        return
    import tkinter as tk
    lib, _, d = root._smooth
    z = getattr(tk, "PTOS_SCALE", 1)
    known(root)
    lib.XMoveWindow(d, ctypes.c_ulong(widget.winfo_id()), round(x * z), round(y * z))
    lib.XSync(d, 0)


def shown(root, widget):
    """Seen again after a Glide after which it was gone. (Tk does not know that it was)"""
    lib, _, d = root._smooth
    known(root)
    lib.XMapWindow(d, ctypes.c_ulong(widget.winfo_id()))
    lib.XSync(d, 0)


class _Mover:
    """Moves windows in a thread of its own, over a connection of its own: so a page is on its way while Tk still builds it, and no
    button that has to be drawn makes it stutter. Tk's calls and Pillow let other threads run meanwhile."""

    def __init__(self, own):
        self.jobs, self.change, self.own, self.render = [], threading.Condition(), own, None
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
                    if job.veil and d and (t >= 1.0 or now - job.mixed > (0.03 if job.moves else 0.015)):      # (a whole screen: not in every step of a move)
                        job.mixed = now
                        self._mix(x, d, job.veil, e)
                    job.at = [(round(a + (c - a) * e), round(b + (f - b) * e)) for _, a, b, c, f in job.moves]
                    for (w, *_), (px, py) in zip(job.moves, job.at):
                        if d:
                            x.XMoveWindow(d, ctypes.c_ulong(w), px, py)
                    job.steps += 1
                if t >= 1.0:
                    with self.change:
                        self.jobs.remove(job)
                    if d:
                        for w in job.gone if not job.stop else ():
                            x.XUnmapWindow(d, ctypes.c_ulong(w))
                        x.XSync(d, 0)
                    job.over.set()
            if d:
                x.XSync(d, 0)                    # never faster than the server
            time.sleep(max(0.001, 0.0065 - (time.monotonic() - now)))          # about 150 a second: enough for every screen


    def _mix(self, x, d, veil, e):
        picture, a, b = veil
        try:
            if self.render is None:
                self.render = _render(x, d)
            picture.mix(x, d, self.render, a + (b - a) * e, True)
        except (OSError, AttributeError):
            pass                                 # (without XRender nobody makes such a picture)
        except Exception:                        # whatever it is: this thread must go on. Without it no page would ever get to its place again
            traceback.print_exc()


class Glide:
    """moves: [(widget, x, y, x, y)] from where to where, in our pixels. done() when it is over, in Tk's thread. Tk does not hear of the
    moves: whoever begins one tells Tk the last place afterwards (place_configure). veil: (Picture, from, to), what lies below it gets
    darker or brighter meanwhile. gone: what one does not see any more when it is over, also when Tk has no time then"""
    mixed = 0.0

    def __init__(self, root, moves, ms, done=None, ease=soft, veil=None, gone=()):
        import tkinter as tk
        z = getattr(tk, "PTOS_SCALE", 1)
        if getattr(root, "_smooth_mover", None) is None:
            root._smooth_mover = _Mover(getattr(root, "_smooth_own", set()))
        self.root, self.done, self.ms, self.ease, self.stop, self.steps = root, done, max(1, ms), ease, False, 0
        self.moves, self.veil, self.gone = [(w.winfo_id(), *(round(v * z) for v in at)) for w, *at in moves], veil, [w.winfo_id() for w in gone]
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


def unfold(drawer, opening, done, ms=260):
    """A drawer (ui.Expander) comes out from under its title or goes back, and all that lies below it moves with it, as finished pictures. Tk is not asked
    for a new layout meanwhile (that takes longer than one picture is seen), only once, in done(): then everything lies where it has moved to.
    When a drawer opens below the lower edge, the page moves up as far as it is needed. False: not possible here"""
    root = drawer._root()
    if getattr(root, "_smooth", None) is None or not drawer.winfo_ismapped():
        return False
    import tkinter as tk
    moves, grow, w = [], [drawer.clip, drawer], drawer
    while True:                                      # up to the page that scrolls: what comes after us, in every frame around us
        parent = w.master
        if w.winfo_manager() == "canvas":
            break
        if w.winfo_manager() != "pack" or parent is None or any(s.pack_info()["side"] != "top" for s in parent.pack_slaves()):
            return False
        row = parent.pack_slaves()
        moves += [(s, s.winfo_x(), s.winfo_y()) for s in row[row.index(w) + 1:] if s.winfo_ismapped()]
        grow.append(parent)
        w = parent
    inner, canvas, clip, body = w, w.master, drawer.clip, drawer.body
    if not clip.winfo_manager():
        clip.configure(height=1)
        clip.pack(fill="x")
        body.place(x=0, y=0, relwidth=1)
    root.update_idletasks()
    by = body.winfo_reqheight()
    if by < 2 or not clip.winfo_ismapped():
        return False
    part(clip)                                       # the drawer keeps its picture, also the half that is not seen yet
    painted(root, body)
    seen, at = canvas.winfo_height(), drawer.winfo_rooty() - canvas.winfo_rooty()
    if opening:
        up = max(0, min(at + drawer.winfo_height() + by + 10 - seen, at - 8))
    else:                                            # the page gets shorter: nothing may be left empty at its end
        up = min(0, max(0, inner.winfo_reqheight() - by - seen) + inner.winfo_y())
    if getattr(root, "_smooth_mover", None) is None:
        root._smooth_mover = _Mover(getattr(root, "_smooth_own", set()))
    x, _, d = root._smooth
    z = getattr(tk, "PTOS_SCALE", 1)
    if opening:
        x.XMoveWindow(d, ctypes.c_ulong(body.winfo_id()), 0, round(-by * z))
        for g in grow:
            tall = by if g is clip else g.winfo_height() + by
            x.XResizeWindow(d, ctypes.c_ulong(g.winfo_id()), max(1, round(g.winfo_width() * z)), max(1, round(tall * z)))
        x.XSync(ctypes.c_void_p(d.value), 0)
    sign = 1 if opening else -1
    going = [(body, 0, -by if opening else 0, 0, 0 if opening else -by), *((s, a, b, a, b + sign * by) for s, a, b in moves)]
    if up:
        going.append((inner, inner.winfo_x(), inner.winfo_y(), inner.winfo_x(), inner.winfo_y() - up))

    def scrolled(top):
        canvas.yview_moveto(top / max(1, inner.winfo_reqheight()))

    def over():
        if not inner.winfo_exists():                     # somebody has gone to another page meanwhile
            return
        top = up - inner.winfo_y()
        if up < 0 and canvas.winfo_exists():             # first where it is, then shorter: else the old place is seen for a moment
            scrolled(top)
            root.update_idletasks()
        done()
        if up > 0 and canvas.winfo_exists():             # (there is only room for it when the page has got longer)
            root.update_idletasks()
            scrolled(top)
        if clip.winfo_exists():
            no_part(clip)
    return Glide(root, going, ms, over)


class _Colour(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ushort) for n in ("red", "green", "blue", "alpha")]


class _Look(ctypes.Structure):                   # XSetWindowAttributes
    _fields_ = [("background_pixmap", ctypes.c_ulong), ("background_pixel", ctypes.c_ulong), ("border_pixmap", ctypes.c_ulong), ("border_pixel", ctypes.c_ulong),
                ("bit_gravity", ctypes.c_int), ("win_gravity", ctypes.c_int), ("backing_store", ctypes.c_int), ("backing_planes", ctypes.c_ulong),
                ("backing_pixel", ctypes.c_ulong), ("save_under", ctypes.c_int), ("event_mask", ctypes.c_long), ("do_not_propagate_mask", ctypes.c_long),
                ("override_redirect", ctypes.c_int), ("colormap", ctypes.c_ulong), ("cursor", ctypes.c_ulong)]


class _Place(ctypes.Structure):                  # XWindowChanges
    _fields_ = [(n, ctypes.c_int) for n in ("x", "y", "width", "height", "border_width")] + [("sibling", ctypes.c_ulong), ("stack_mode", ctypes.c_int)]


def _render(x, d):
    """What mixes pictures, for one connection: (XRender, its name for the screen's kind of colours, a pencil that also copies what lies in a window)"""
    r = ctypes.CDLL("libXrender.so.1")
    for f in (r.XRenderFindVisualFormat, r.XRenderCreatePicture, r.XRenderCreateSolidFill, x.XCreatePixmap, x.XCreateGC, x.XDefaultVisual, x.XDefaultRootWindow,
              x.XCreateWindow):
        f.restype = ctypes.c_void_p
    kind = ctypes.c_void_p(r.XRenderFindVisualFormat(d, ctypes.c_void_p(x.XDefaultVisual(d, 0))))
    gc = ctypes.c_void_p(x.XCreateGC(d, ctypes.c_ulong(x.XDefaultRootWindow(d)), 0, None))
    x.XSetSubwindowMode(d, gc, 1)
    return r, kind, gc


class Picture:
    """What is seen now of `source` (a window; box: which part, in the screen's pixels), as a picture on another window. mix() lets something else come through
    it: darkness (below a dialog), or what is there by now (Still). The server does it all, no compositor is needed"""

    def __init__(self, root, source, box):
        self.root, self.box, self.on, self.below, self.part, self.mixed = root, box, [], None, 0.0, False
        self.busy = threading.Lock()             # two threads: nobody frees it while the other one still paints with it
        x, _, d = root._smooth
        if getattr(root, "_smooth_render", None) is None:
            root._smooth_render = _render(x, d)
        r, kind, gc = root._smooth_render
        root.update_idletasks()
        known(root)
        x.XSync(ctypes.c_void_p(d.value), 0)
        left, top, w, h = box
        self.pixmaps = [ctypes.c_ulong(x.XCreatePixmap(d, ctypes.c_ulong(source), w, h, 24)) for _ in range(2)]
        x.XCopyArea(d, ctypes.c_ulong(source), self.pixmaps[0], gc, left, top, w, h, 0, 0)         # as it was. The other one: what is shown, from the first mix() on
        self.pictures = [ctypes.c_ulong(r.XRenderCreatePicture(d, p, kind, 0, None)) for p in self.pixmaps]
        x.XSync(d, 0)

    def show_on(self, frame):
        """`frame` has this picture as its ground"""
        x, _, d = self.root._smooth
        frame.configure(bg="")                   # (Tk does not paint it then)
        frame.update_idletasks()
        self.on, self.owner = [frame.winfo_id()], frame
        known(self.root)
        x.XSetWindowBackgroundPixmap(d, ctypes.c_ulong(self.on[0]), self.pixmaps[1 if self.mixed else 0])
        x.XClearArea(d, ctypes.c_ulong(self.on[0]), 0, 0, 0, 0, 1)
        x.XSync(d, 0)
        frame.bind("<Destroy>", lambda e: e.widget is frame and self.owner is frame and self.free(), add="+")

    owner = None                                 # it goes with this one. (A dialog that follows another one takes the picture over)

    def mix(self, x, d, render, part, wait=False):
        """part: how much of the other thing is seen, 0 to 1. (In the thread that moves things, too: then with its connection, and it waits until the server has done it.
        Else the server may hear of the end of this picture, over Tk's connection, before it hears of what was still to be painted with it)"""
        with self.busy:
            if self.pixmaps:                     # (else it is gone already)
                self._mix(x, d, render, part)
                if wait:
                    x.XSync(d, 0)

    def _mix(self, x, d, render, part):
        self.part = part
        r, _, gc = render
        (was, now), (_, _, w, h) = self.pictures, self.box
        strong = ctypes.c_ulong(r.XRenderCreateSolidFill(d, ctypes.byref(_Colour(0, 0, 0, round(65535 * min(1.0, max(0.0, 1 - part)))))))
        for window, a, b, ww, hh in self.below or ():        # (where they lie in the picture, and how big they are)
            sx, sy, dx, dy = max(0, -a), max(0, -b), max(0, a), max(0, b)
            if ww > sx and hh > sy and dx < w and dy < h:
                x.XCopyArea(d, ctypes.c_ulong(window), self.pixmaps[1], gc, sx, sy, min(ww - sx, w - dx), min(hh - sy, h - dy), dx, dy)
        r.XRenderComposite(d, 3 if self.below is not None else 1, was, strong, now, 0, 0, 0, 0, 0, 0, w, h)
        r.XRenderFreePicture(d, strong)
        if self.on and not self.mixed:
            self.mixed = True
            x.XSetWindowBackgroundPixmap(d, ctypes.c_ulong(self.on[0]), self.pixmaps[1])
        for window in self.on:
            x.XClearArea(d, ctypes.c_ulong(window), 0, 0, 0, 0, 0)

    def set(self, part):
        """At once, from Tk's thread"""
        x, _, d = self.root._smooth
        if self.pixmaps and abs(part - self.part) > .004:
            self.mix(x, d, self.root._smooth_render, part)
            x.XFlush(d)

    def free(self):
        x, _, d = self.root._smooth
        with self.busy:
            pixmaps, self.pixmaps = self.pixmaps, []
            if not pixmaps:
                return
            for p in self.pictures:
                self.root._smooth_render[0].XRenderFreePicture(d, p)
            for p in pixmaps:                    # (a window keeps its ground as long as it needs it)
                x.XFreePixmap(d, p)
            x.XFlush(d)


DARK = .55                                       # the page below a dialog


def possible(root):
    return getattr(root, "_smooth", None) is not None and root.winfo_depth() == 24


def dimmed(root, frame, dark=DARK, y=0):
    """What is on `root` now becomes what one sees of `frame` where nothing lies on it: the page below a dialog, `dark`. 0: as bright as before, then the dialog's
    own Glide makes it darker (frame.veil). frame: not mapped yet, `y` below the window's upper edge. False: it does not work here"""
    if not possible(root):
        return False
    import tkinter as tk
    z = getattr(tk, "PTOS_SCALE", 1)
    w, h, top = round(root.winfo_width() * z), round(root.winfo_height() * z), round(y * z)
    if w < 50 or h - top < 10:
        return False
    if getattr(root, "_smooth_still", None):         # (a picture over the whole window: one can't see below it)
        root._smooth_still.end()
    try:
        frame.winfo_id()
        if getattr(frame, "veil", None):
            frame.veil.free()
        frame.veil = Picture(root, root.winfo_id(), (0, top, w, h - top))
        frame.veil.show_on(frame)
        if dark:
            frame.veil.set(dark)
    except (OSError, AttributeError, tk.TclError):
        return False
    return True


class Still:
    """What is seen now stays as a picture, while everything below is made anew (another theme, a page that is drawn again, a list that has just been read). melt():
    the new state comes through it, all of it at once. Taps go to what is below, so nobody has to wait.
    over: the child of the window it lies on (above that one, and below everything else); None: over the whole window, also while all its children are made anew.
    box: which part of it, in our pixels. seen: the picture is all that one sees there, not only `over` itself"""

    def __init__(self, root, over=None, box=None, seen=False):
        import tkinter as tk
        self.root, self.over, self.window, self.glide = root, over, None, None
        z = getattr(tk, "PTOS_SCALE", 1)
        if not possible(root) or not root.winfo_viewable() or over is not None and not over.winfo_ismapped():
            return
        src = over if over is not None else root
        x0, y0, w, h = box or (0, 0, src.winfo_width(), src.winfo_height())
        x0, y0 = max(0, x0), max(0, y0)
        box = [round(v * z) for v in (x0, y0, min(w, src.winfo_width() - x0), min(h, src.winfo_height() - y0))]
        if box[2] < 8 or box[3] < 8:
            return
        try:
            self.picture = Picture(root, src.winfo_id(), box) if not seen else Picture(root, root.winfo_id(), (
                box[0] + round(src.winfo_x() * z), box[1] + round(src.winfo_y() * z), *box[2:]))
            x, _, d = root._smooth
            left, top = (0, 0) if over is None else (round(over.winfo_x() * z), round(over.winfo_y() * z))
            self.at = left + box[0], top + box[1]                    # in the window
            look = _Look(background_pixmap=self.picture.pixmaps[0].value, override_redirect=1)
            parent, a, b = (x.XDefaultRootWindow(d), round(root.winfo_rootx() * z), round(root.winfo_rooty() * z)) if over is None else (root.winfo_id(), 0, 0)
            self.window = ctypes.c_ulong(x.XCreateWindow(d, ctypes.c_ulong(parent), a + self.at[0], b + self.at[1], box[2], box[3], 0, 24, 1, None, 1 << 0 | 1 << 9,
                                                         ctypes.byref(look)))
            ctypes.CDLL("libXext.so.6").XShapeCombineRectangles(d, self.window, 2, 0, 0, None, 0, 0, 0)         # (no finger ever hits it)
            if over is None:
                root._smooth_still = self
            else:
                x.XConfigureWindow(d, self.window, 1 << 5 | 1 << 6, ctypes.byref(_Place(sibling=over.winfo_id(), stack_mode=0)))
            x.XMapWindow(d, self.window)
            x.XSync(d, 0)
        except (OSError, AttributeError):
            self.window = None

    def melt(self, ms=150, done=None):
        """The new state is complete below"""
        self.done = done
        if self.window is None:
            self.end()
            return
        import tkinter as tk
        z = getattr(tk, "PTOS_SCALE", 1)
        there = self.over is not None and self.over.winfo_exists()
        self.root.update_idletasks()
        seen = [self.over] if there else [w for w in self.root.winfo_children() if not isinstance(w, tk.Toplevel) and w.winfo_ismapped()]
        if self.over is None:
            painted(self.root, sorted(seen, key=lambda w: w.winfo_height()), rest=True)
        self.picture.below = [(w.winfo_id(), round(w.winfo_x() * z) - self.at[0], round(w.winfo_y() * z) - self.at[1], round(w.winfo_width() * z), round(w.winfo_height() * z))
                              for w in seen]
        self.picture.on = [self.window.value]
        self.glide = Glide(self.root, [], ms, self.end, lambda t: t, (self.picture, 0.0, 1.0))

    done = None

    def end(self):
        """The picture is gone (also in the middle of it)"""
        glide, self.glide = self.glide, None
        if glide and not glide.over.is_set():
            glide.cancel()
        if self.window is not None:
            x, _, d = self.root._smooth
            x.XDestroyWindow(d, self.window)
            self.picture.free()
            self.window = None
        if getattr(self.root, "_smooth_still", None) is self:
            self.root._smooth_still = None
        done, self.done = self.done, None
        if done:
            done()


class Floating:
    """What is seen of a widget, as a window of its own above everything: it can still be on its way (Glide) while the widget and all around it are made anew"""

    def __init__(self, root, widget):
        import tkinter as tk
        z = getattr(tk, "PTOS_SCALE", 1)
        self.root, (x, _, d) = root, root._smooth
        w, h = max(1, round(widget.winfo_width() * z)), max(1, round(widget.winfo_height() * z))
        picture = Picture(root, widget.winfo_id(), (0, 0, w, h))
        look = _Look(background_pixmap=picture.pixmaps[0].value, override_redirect=1)
        self.id = x.XCreateWindow(d, ctypes.c_ulong(x.XDefaultRootWindow(d)), round(widget.winfo_rootx() * z), round(widget.winfo_rooty() * z), w, h, 0, 24, 1, None,
                                  1 << 0 | 1 << 9, ctypes.byref(look))
        ctypes.CDLL("libXext.so.6").XShapeCombineRectangles(d, ctypes.c_ulong(self.id), 2, 0, 0, None, 0, 0, 0)
        picture.free()                           # (the window keeps it)

    def winfo_id(self):
        return self.id

    def show(self):
        x, _, d = self.root._smooth
        x.XMapRaised(d, ctypes.c_ulong(self.id))
        x.XSync(d, 0)

    def end(self):
        x, _, d = self.root._smooth
        x.XDestroyWindow(d, ctypes.c_ulong(self.id))
        x.XFlush(d)


def through(root, frame):
    """A frame that shows what its parent shows there"""
    x, _, d = root._smooth
    veil = getattr(frame.master, "veil", None)
    if veil is not None:
        frame.winfo_id()
        veil.on.append(frame.winfo_id())
    frame.configure(bg="")
    frame.update_idletasks()
    frame.winfo_id()
    known(root)
    x.XSetWindowBackgroundPixmap(d, ctypes.c_ulong(frame.winfo_id()), ctypes.c_ulong(1))
    x.XClearArea(d, ctypes.c_ulong(frame.winfo_id()), 0, 0, 0, 0, 1)
    x.XSync(d, 0)


def outer(root, widget):
    """The numbers of a Toplevel's windows: its own, and the one that Tk puts around it"""
    x, _, d = root._smooth
    known(root)
    out, top, parent, kids, n = [widget.winfo_id()], ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p(), ctypes.c_uint()
    while len(out) < 4 and x.XQueryTree(d, ctypes.c_ulong(out[-1]), ctypes.byref(top), ctypes.byref(parent), ctypes.byref(kids), ctypes.byref(n)):
        if kids:
            x.XFree(kids)
        if parent.value in (0, top.value):
            break
        out.append(parent.value)
    return out


def rounded(root, widget, r, low=True, windows=None, size=None):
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
    w, h, k = *(round(v * z) for v in size or (widget.winfo_width(), widget.winfo_height())), round(r * z)
    if w < 2 * k or h < 2 * k:
        return
    rows = []
    for y in range(k):
        cut = k - round((k * k - (k - y - .5) ** 2) ** .5)
        rows += [(cut, y, w - 2 * cut, 1)] + ([(cut, h - 1 - y, w - 2 * cut, 1)] if low else [])
    rows.append((0, k, w, h - k * (2 if low else 1)))
    strips = (Strip * len(rows))(*(Strip(*q) for q in rows))
    known(root)                                  # (a window the server has not heard of yet would keep its corners)
    for window in windows or [widget.winfo_id()]:
        ext.XShapeCombineRectangles(d, ctypes.c_ulong(window), 0, 0, 0, strips, len(rows), 0, 0)
    x.XFlush(d)
