"""Share the screen with Tapdeck Link on a PC: x11vnc (X11 sessions) plus a UDP beacon so
the PC app finds the PocketTerm by itself. The password is random per share, kept in a
0600 file under $XDG_RUNTIME_DIR, never on a command line."""
import json
import os
import secrets
import shutil
import socket
import string
import subprocess
import threading
import time

from . import __version__

PORT = 5900
BEACON_PORT = 47035
RUN_DIR = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or os.path.expanduser("~/.cache"), "tapdeck")


def new_password():
    # VNC passwords are at most 8 characters; avoid look-alikes (0/O, 1/l/I)
    alphabet = "".join(c for c in string.ascii_letters + string.digits if c not in "0O1lI")
    return "".join(secrets.choice(alphabet) for _ in range(8))


def support():
    """(ok, reason). Screen sharing needs an X11 session and x11vnc."""
    if os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return False, "this is a Wayland session; log in with the X11 session (e.g. 'Plasma (X11)') to share the screen"
    if not os.environ.get("DISPLAY"):
        return False, "no X display found"
    if not shutil.which("x11vnc"):
        return False, "x11vnc is not installed"
    return True, ""


class Sharer:
    def __init__(self):
        self.proc = None
        self.password = None
        self.view_only = False
        self._beacon_stop = threading.Event()

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, view_only=False):
        """Returns (ok, message)."""
        ok, why = support()
        if not ok:
            return False, why
        self.stop()
        self.password = new_password()
        self.view_only = view_only
        os.makedirs(RUN_DIR, mode=0o700, exist_ok=True)
        pwfile = os.path.join(RUN_DIR, "link.pass")
        fd = os.open(pwfile, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(self.password + "\n")
        argv = ["x11vnc", "-display", os.environ["DISPLAY"], "-rfbport", str(PORT), "-forever", "-shared",
                "-passwdfile", pwfile, "-ncache", "0", "-quiet", "-noxrecord", "-nopw"]
        if view_only:
            argv.append("-viewonly")
        try:
            self.proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.PIPE, start_new_session=True)
        except OSError as exc:
            return False, str(exc)
        time.sleep(1.0)
        if self.proc.poll() is not None:
            err = (self.proc.stderr.read() or b"").decode("utf-8", "replace").strip().splitlines()
            self.proc = None
            return False, (err[-1] if err else "x11vnc stopped right away")
        self._beacon_stop.clear()
        threading.Thread(target=self._beacon, daemon=True).start()
        return True, ""

    def stop(self):
        self._beacon_stop.set()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def _beacon(self):
        msg = json.dumps({"tapdeck": 1, "name": socket.gethostname(), "port": PORT,
                          "version": __version__}).encode()
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        while not self._beacon_stop.is_set() and self.running():
            try:
                s.sendto(msg, ("255.255.255.255", BEACON_PORT))
            except OSError:
                pass
            self._beacon_stop.wait(2)
        s.close()
