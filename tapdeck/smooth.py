"""Panels and sheets that move as one finished picture. Without a compositor the X server forgets what a window showed as soon as another one lies over it: while
a panel slides, every widget on it and below it is drawn anew in every step, and on a big screen one sees that. With the X extension Composite each big part of the
window (header, page, bar, panel) keeps its picture, moving it is only a copy then. A full-size part costs its area times 4 bytes."""
import ctypes
import ctypes.util
import os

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
    ours = kind(lambda at, event: 0 if at == d.value or not before else before[0](at, event))
    old = x.XSetErrorHandler(ours)
    if old:
        before.append(kind(old))
    root._smooth_quiet = ours, before
    return True


def part(widget, how="XCompositeRedirectSubwindows"):
    """The parts of this one keep their pictures too (the frame the pages lie in, what is scrolled)"""
    x, comp, d = widget._root()._smooth
    window = widget.winfo_id()
    x.XSync(ctypes.c_void_p(d.value), 0)
    widget.tk.call("update", "idletasks") if not widget.winfo_ismapped() else None
    getattr(comp, how)(d, ctypes.c_ulong(window), AUTOMATIC)
    x.XFlush(d)


def no_part(widget):
    part(widget, "XCompositeUnredirectSubwindows")
