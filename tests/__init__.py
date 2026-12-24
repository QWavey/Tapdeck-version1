"""On a developer's Windows PC the tests stay out of the way: their windows open on a desktop of their own that
nobody sees (they take no focus), and they make no sound. (TAPDECK_SHOW_TESTS=1 shows them.)"""
import faulthandler
import os
import sys


def _quiet():
    import ctypes
    import winsound
    winsound.PlaySound = lambda *a, **k: None
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateDesktopW.restype = ctypes.c_void_p
    user.CreateDesktopW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p]
    user.SetThreadDesktop.argtypes = [ctypes.c_void_p]
    desk = user.CreateDesktopW("TapdeckTests", None, None, 0, 0x10000000, None)        # GENERIC_ALL
    return bool(desk and user.SetThreadDesktop(desk))                                 # (before the first window)


HIDDEN = os.name == "nt" and not os.environ.get("TAPDECK_SHOW_TESTS") and _quiet()


def _no_phone():
    """A laptop's battery and no keyboard in sight (WSL, a server): that is no phone here, or half of the pages differ."""
    from tapdeck import device
    real = device.is_phone
    device.is_phone = lambda *a: real(*a) if a else device.ptos()
    area = device.safe_area                      # (nor the camera hole of the phone whose system is built here)
    device.safe_area = lambda *a: area(*a) if a else area(os.devnull)


_no_phone()


def press(widget, *keys):
    """Key presses for `widget`. Other tests run beside this one and take the keyboard: get it back first."""
    root = widget._root()
    for key in keys:
        for _ in range(60):
            widget.focus_force()
            root.after(20, root.quit)
            root.mainloop()
            if root.focus_get() is widget:
                break
        widget.event_generate(f"<KeyPress-{key}>")
        if widget.winfo_exists():
            widget.event_generate(f"<KeyRelease-{key}>")


# a part that is still at work after so long says where (it goes on: a slow computer is no error)
if sys.__stderr__ is not None:
    faulthandler.dump_traceback_later(float(os.environ.get("TAPDECK_TESTS_STUCK", 150)), file=sys.__stderr__)
