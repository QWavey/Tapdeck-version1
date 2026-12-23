"""Checks the login password of the person using Tapdeck (for its lock screen), through the system's own
password check (PAM). No root needed: PAM's helper may check your own password."""
import ctypes
import ctypes.util
import functools
import os

PROMPT_ECHO_OFF = 1
_SERVICES = ("common-auth", "system-auth", "login")       # Debian/Kali, others


class _Message(ctypes.Structure):
    _fields_ = [("style", ctypes.c_int), ("msg", ctypes.c_char_p)]


class _Response(ctypes.Structure):
    _fields_ = [("resp", ctypes.c_void_p), ("code", ctypes.c_int)]


_CONV = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.POINTER(_Message)),
                         ctypes.POINTER(ctypes.POINTER(_Response)), ctypes.c_void_p)


class _Conv(ctypes.Structure):
    _fields_ = [("conv", _CONV), ("data", ctypes.c_void_p)]


def service():
    for s in _SERVICES:
        if os.path.exists("/etc/pam.d/" + s):
            return s
    return None


@functools.lru_cache(maxsize=1)          # (find_library starts ldconfig)
def _libs():
    pam = ctypes.CDLL(ctypes.util.find_library("pam") or "libpam.so.0")
    libc = ctypes.CDLL(None)
    libc.calloc.restype = ctypes.c_void_p
    libc.calloc.argtypes = [ctypes.c_size_t, ctypes.c_size_t]
    libc.strdup.restype = ctypes.c_void_p
    libc.strdup.argtypes = [ctypes.c_char_p]
    pam.pam_start.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(_Conv), ctypes.POINTER(ctypes.c_void_p)]
    for f in ("pam_authenticate", "pam_end"):
        getattr(pam, f).argtypes = [ctypes.c_void_p, ctypes.c_int]
    return pam, libc


def available():
    try:
        _libs()
    except (OSError, AttributeError, TypeError):
        return False
    return service() is not None


@functools.lru_cache(maxsize=1)
def has_password():
    """False only when it is certain that this account has none to type (empty or locked: automatic login)."""
    import getpass
    import subprocess
    try:
        out = subprocess.run(["passwd", "-S", getpass.getuser()], capture_output=True, text=True, timeout=3,
                             stdin=subprocess.DEVNULL).stdout.split()
    except (OSError, KeyError, subprocess.SubprocessError):
        return True
    return len(out) < 2 or out[1] not in ("NP", "L", "LK")


def check(user, password):
    """True / False; None when the check itself is not possible here."""
    name = service()
    if not name or not password or "\0" in password:
        return None if not name else False
    try:
        pam, libc = _libs()
    except (OSError, AttributeError, TypeError):
        return None
    secret = password.encode("utf-8")

    def talk(n, messages, out, _data):
        # PAM frees this memory itself, so it has to come from C's own calloc/strdup
        mem = libc.calloc(n, ctypes.sizeof(_Response))
        if not mem:
            return 5                                        # PAM_BUF_ERR
        answers = ctypes.cast(mem, ctypes.POINTER(_Response))
        for i in range(n):
            if messages[i].contents.style == PROMPT_ECHO_OFF:
                answers[i].resp = libc.strdup(secret)
        out[0] = answers
        return 0
    conv = _Conv(_CONV(talk), None)
    handle = ctypes.c_void_p()
    if pam.pam_start(name.encode(), user.encode(), ctypes.byref(conv), ctypes.byref(handle)) != 0:
        return None
    rc = pam.pam_authenticate(handle, 0)
    pam.pam_end(handle, rc)
    return rc == 0
