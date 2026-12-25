"""The other end of tapdeck-ui (uicli.py): a small socket only this user can reach. A program that runs in
one of Tapdeck's own terminals may ask something; the question appears as a normal Tapdeck dialog."""
import json
import os
import select
import socket
import stat
import struct
import threading
import time
import tkinter as tk

from .uicli import KINDS, LIMIT, is_number
from .ui import Button, Pressable, ScrollArea, arm

MAX_TEXT = 4000                    # characters of a question; the dialog scrolls
QUIET = 1.0                        # seconds without a tap or key before a question opens
MAX_WAITING = 8


def clean(req):
    """A checked copy of a request, or None. (It comes from any program: never trust its shape.)"""
    if not isinstance(req, dict) or req.get("kind") not in KINDS or not isinstance(req.get("text"), str):
        return None
    plain = lambda t: "".join(c for c in str(t).expandtabs(4) if c == "\n" or c.isprintable())  # noqa: E731
    text = plain(req["text"])
    out = {"kind": req["kind"], "text": text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + " …", "default": plain(req.get("default") or "")}
    if req["kind"] == "pick":
        words = req.get("choices")
        if not isinstance(words, list) or not words:
            return None
        out["choices"] = [str(w) for w in words[:200]]      # (given back exactly as they came)
    return out


def parents(pid, proc="/proc"):
    """A process and everything it was started from. (sudo gives its program a terminal of its own, so the
    terminal alone doesn't tell where a question comes from.)"""
    out = []
    while pid > 1 and pid not in out and len(out) < 64:
        out.append(pid)
        try:
            with open(f"{proc}/{pid}/stat", encoding="utf-8", errors="replace") as fh:
                pid = int(fh.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return out


class Server:
    """on_ask(request, pids, answer) is called in the reading thread; answer(dict) may come from any thread.
    on_gone(request): the program went away before it got its answer."""

    def __init__(self, on_ask, on_gone=lambda req: None):
        self.on_ask, self.on_gone = on_ask, on_gone
        self.sock, self.path, self.closed = None, None, False
        self.waiting = threading.BoundedSemaphore(MAX_WAITING)

    def start(self, folder=None):
        """True when it listens. The folder has to be private to this user."""
        folder = folder or os.environ.get("XDG_RUNTIME_DIR")
        if not folder or not hasattr(socket, "AF_UNIX"):
            return False
        try:
            st = os.stat(folder)
            if st.st_uid != os.getuid() or not stat.S_ISDIR(st.st_mode) or st.st_mode & 0o022:
                return False
            path = os.path.join(folder, "tapdeck-ui.sock")
            if os.path.lexists(path):
                os.unlink(path)            # from a Tapdeck that crashed: only one runs at a time
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.bind(path)
            os.chmod(path, 0o600)
            s.listen(8)
        except OSError:
            return False
        self.path = path
        self.serve(s)
        return True

    def serve(self, sock):
        self.sock = sock
        threading.Thread(target=self._loop, daemon=True).start()

    def stop(self):
        self.closed = True
        try:
            if self.path:
                os.unlink(self.path)
        except OSError:
            pass
        if self.sock is not None:
            self.sock.close()

    def _loop(self):
        while not self.closed:
            try:
                ready, _, _ = select.select([self.sock], [], [], 60)       # (closing alone does not wake accept)
                conn = self.sock.accept()[0] if ready else None
            except (OSError, ValueError):
                return
            if conn is None:
                continue
            if self.waiting.acquire(blocking=False):
                threading.Thread(target=self._serve, args=(conn,), daemon=True).start()
            else:
                conn.close()

    @staticmethod
    def peer(conn):
        """The process at the other end, or None when it is another user. (root may ask: sudo.)"""
        if not hasattr(socket, "SO_PEERCRED"):
            return 0
        pid, uid, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        return pid if uid in (os.getuid(), 0) else None

    def _serve(self, conn):
        try:
            with conn:
                pid = self.peer(conn)
                req = clean(self._read(conn)) if pid is not None else None
                if req is None:
                    return
                done, box = threading.Event(), []

                def answer(res):
                    if not done.is_set():
                        box.append(res)
                        done.set()
                self.on_ask(req, parents(pid) if pid else [], answer)
                while not done.wait(1.0):               # (an answer wakes it at once)
                    if self.closed:
                        return
                    if select.select([conn], [], [], 0)[0] and not conn.recv(1):
                        self.on_gone(req)          # Ctrl+C in the script: its dialog closes too
                        return
                if box[0] is not None:             # None: not for us, tapdeck-ui asks in the terminal then
                    conn.sendall(json.dumps(box[0]).encode("utf-8") + b"\n")
        except (OSError, ValueError):
            pass
        finally:
            self.waiting.release()

    @staticmethod
    def _read(conn):
        conn.settimeout(5)
        got = b""
        while not got.endswith(b"\n"):
            data = conn.recv(4096)
            if not data or len(got) > LIMIT:
                return None
            got += data
        conn.settimeout(None)
        return json.loads(got)


class Asker:
    """Shows the questions one after another as Tapdeck dialogs."""

    def __init__(self, app):
        self.app, self.queue, self.now, self.job = app, [], None, None

    def ask(self, req, run, answer):
        if req["kind"] == "log":
            if run is not None:
                run.note = req["text"].split("\n")[0][:120]
            answer({"ok": True})
            return
        self.queue.append((req, run, answer))
        self.next()

    def gone(self, req):
        self.queue = [q for q in self.queue if q[0] is not req]
        if self.now and self.now[0] is req:
            ov, self.now = self.now[1], None
            if self.app.overlay is ov and ov is not None:
                self.app.close_overlay()
            self.next()

    def next(self):
        """The next question, as soon as nothing else is open."""
        app = self.app
        if self.job:
            app.root.after_cancel(self.job)
            self.job = None
        if not self.queue or self.now:
            return
        # never under fingers that are busy with something else: they would answer it unread
        if app.overlay is not None or app.cover.open() or time.monotonic() - app._last_touch < QUIET or \
                Pressable.gestures and Pressable.gestures.start is not None:         # (a finger rests on the screen)
            self.job = app.root.after(2000 if app.cover.open() else 300, self.next)
            return
        req, run, answer = self.queue.pop(0)

        def done(res):
            if self.now and self.now[0] is req:
                self.now = None
                answer(res)
                app.root.after(120, self.next)
        self.now = (req, None)
        self.show(req, "Script: " + run.title if run is not None else "A script", done)
        ov = app.overlay
        if ov is not None and self.now:
            self.now = (req, ov)
            arm(ov, 0.6)
            # closed in any other way (Cancel, Esc, Back, another dialog): no answer. Later: OK closes it as well
            # (a message has nothing to cancel)
            left = {"ok": req["kind"] == "alert"}
            ov.bind("<Destroy>", lambda e: e.widget is ov and not getattr(app, "_closing", False)
                    and app.root.after(30, done, left), add="+")

    def show(self, req, who, done):
        from .numberpad import NumberPad
        from .pages_form import cut, pick, wrap
        app, kind, text = self.app, req["kind"], req["text"]
        value = lambda v: done({"ok": True, "value": v})  # noqa: E731
        # a question that fits is the title; a long one goes below, whole, and who asks is the title
        fits = "\n" not in text and cut(text, app.f_title, app.wrap(460)) == text
        title, below = (text, who) if fits else (cut(who, app.f_title, app.wrap(460)), text)
        if kind == "ask-number":
            NumberPad(app, cut(who, app.f_bold, app.wrap(380)), "\n".join(wrap(text, app.f_small, app.wrap(610), 3)), lambda t, d: (value(t.strip()), d.close()), initial=req["default"],
                      validate=lambda t: None if is_number(t.strip()) else "Type a number", needed=True)
        elif kind == "ask-text":
            app.ask_text(cut(who, app.f_bold, app.wrap(380)), "\n".join(wrap(text, app.f_small, app.wrap(600), 3)),
                         lambda t, d: (value(t), d.close()), initial=req["default"])
        elif kind == "pick":
            pick(app, title, [(c, "", lambda c=c: value(c)) for c in req["choices"]], below)
        else:
            self.message(title, below, (lambda: done({"ok": True})) if kind == "confirm" else None, quiet=fits)

    def message(self, title, text, yes, quiet):
        """A question with Yes and No, or a message with OK. A long text scrolls, the buttons always stay.
        quiet: the text only says who asks."""
        app, p = self.app, self.app.pal
        _, ov, come = app.leaf(.6)
        row = tk.Frame(ov, bg=p["bar"])
        row.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        close = Button(row, p, "No" if yes else "OK", command=app.close_overlay, kind="normal" if yes else "primary",
                       font=app.f_key, height=70, width=200, bg=p["bar"])
        close.pack(side="left", expand=True, fill="x")
        if yes:
            Button(row, p, "Yes", command=lambda: (yes(), app.close_overlay()), kind="primary", font=app.f_key, height=70,
                   width=200, bg=p["bar"]).pack(side="left", expand=True, fill="x", padx=(10, 0))
        tk.Label(ov, text=title, bg=p["bar"], fg=p["fg"], font=app.f_title, anchor="w", justify="left",
                 wraplength=app.wrap(600)).pack(fill="x", padx=16, pady=(16, 6))
        area = ScrollArea(ov, bg=p["bar"])
        area.pack(fill="both", expand=True, padx=12)
        tk.Label(area.inner, text=text, bg=p["bar"], fg=p["mut" if quiet else "fg"], font=app.f_body, anchor="w", justify="left",
                 wraplength=app.wrap(600)).pack(fill="x", padx=4)
        if yes:
            app.keynav._set(close, sound=False)   # a stray Enter means No, as in the terminal: [y/N]
        come()
