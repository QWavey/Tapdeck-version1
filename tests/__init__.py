"""On a developer's Windows PC the tests stay out of the way: their windows open on a desktop of their own that
nobody sees (they take no focus), and they make no sound. (TAPDECK_SHOW_TESTS=1 shows them.)"""
import os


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
