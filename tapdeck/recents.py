"""What is open, as cards with their live pictures: on PocketTerm OS a program of the system shows that page (usr/lib/ptos/recents there), over Tapdeck and over every other program.
Tapdeck only helps: it says which terminals run and draws them while somebody looks, knows the names and icons of the apps, and goes home when a finger says so. Anywhere else, and
when that program does not answer, there is the list of switcher.py.

Both talk in short messages (JSON) over two sockets in XDG_RUNTIME_DIR. Nobody waits for the other one."""
import base64
import json
import os
import socket
import time
import tkinter as tk
import tkinter.font as tkfont

from . import smooth, windows
from .pages_run import RunPage
from .pages_term import TerminalPage

THEIRS, OURS = "ptos-recents", "ptos-recents-tapdeck"
LOOK = 140                       # ms: a terminal on a card is drawn so often when something in it has changed


def _place(name):
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", name)


SHELLS = {"sh", "ash", "bash", "dash", "fish", "ksh", "mksh", "tcsh", "csh", "zsh"}
HOLDERS = {"sudo", "su", "doas"}         # they only wait for what they have started


def _processes():
    """{number: (parent, session, name)} of everything that runs"""
    out = {}
    for name in os.listdir("/proc") if os.path.isdir("/proc") else ():
        if name.isdigit():
            try:
                with open(f"/proc/{name}/stat", "rb") as fh:
                    head, rest = fh.read().rsplit(b")", 1)
                state, parent, _, session = rest.split()[:4]
                if state != b"Z":
                    out[int(name)] = int(parent), int(session), head.split(b"(", 1)[1].decode("utf-8", "replace")
            except (OSError, ValueError, IndexError):
                pass                             # ended a moment ago
    return out


def _words(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            return [w.decode("utf-8", "replace") for w in fh.read().split(b"\0") if w]
    except OSError:
        return []


def _idle(pid, name):
    """A shell that waits for a command, or what holds one (sudo -i). One that works through a script has the script's name or -c among its words"""
    words = _words(pid)
    if name in SHELLS:
        return all(w.startswith("-") for w in words[1:]) and not any(not w.startswith("--") and "c" in w for w in words[1:])
    return name in HOLDERS and all(w.startswith("-") for w in words[1:] if w != "root")


def running(sess):
    """The name of what runs in this terminal, "" when it is only a shell that waits. Everything counts that would end with it: also what was started with &, and what runs as root behind
    sudo, which has a terminal of its own"""
    pid = getattr(sess, "pid", None)
    if not pid or not sess.alive or getattr(sess, "_over", False):
        return ""
    all_ = _processes()
    if pid not in all_:
        return ""
    ours, more = {pid} | {p for p, (_, session, _) in all_.items() if session == pid}, True
    while more:
        more = {p for p, (parent, *_) in all_.items() if parent in ours} - ours
        ours |= more
    busy = [p for p in sorted(ours) if not _idle(p, all_[p][2])]
    if not busy:
        return ""
    try:
        front = os.tcgetpgrp(sess.fd)
    except (OSError, TypeError, AttributeError):
        front = 0
    plain = [p for p in busy if all_[p][2] not in SHELLS | HOLDERS]
    best = front if front in plain else (plain or busy[-1:])[0]
    name, words = all_[best][2], _words(best)
    if name in SHELLS | HOLDERS:                 # a script, or sudo with a program: that one's name
        name = next((os.path.basename(w) for w in words[1:] if not w.startswith("-") and " " not in w), "") or sess.title
    return name


class _At:
    """The app as a page sees it on which this tab is in front"""

    def __init__(self, app, sess):
        self._app, self.term_cur = app, app.sessions.index(sess)

    def __getattr__(self, name):
        return getattr(self._app, name)


class Peek:
    """A terminal as big as our window, beside it, where nobody sees it but the X server: the card shows this one. (The page itself is built anew each time and can only show one.)"""

    def _peek(self, app, sess, run):
        from . import pages_term
        self.real, self.sess, self.run = app, sess, run
        root, p = app.root, app.pal
        w, h = root.winfo_width(), root.winfo_height()
        self.ctrl = self.alt = self.kb_on = self.over = False
        self.app, self._armed, self.token = _At(app, sess), 0.0, None
        size = app.s["term_font"]
        self.font = tkfont.Font(family=self._mono(), size=-size)
        self.bold = tkfont.Font(family=self._mono(), size=-size, weight="bold")
        self._measure()
        self.frame = f = tk.Frame(root, bg=p["bg"])
        f.place(x=w + 50, y=0, width=w, height=h)
        if app.status_bar.winfo_ismapped():
            bar = tk.Frame(f, bg=p["bar"], height=app.bar_h())
            bar.pack(fill="x")
            bar.veil = smooth.Picture(root, app.status_bar.winfo_id(), (0, 0, *(round(v * getattr(tk, "PTOS_SCALE", 1)) for v in (w, app.bar_h()))))      # (as it is now)
            bar.veil.show_on(bar)
        low = app.nav_h()
        tk.Frame(f, bg=p["bg" if app.nav_style() != "bar" else "bar"], height=low).pack(side="bottom", fill="x")
        body = tk.Frame(f, bg=pages_term.CHROME)
        body.pack(fill="both", expand=True)
        self.top = tk.Frame(body, bg=pages_term.CHROME)
        self.top.pack(fill="x")
        self.bottom = tk.Frame(body, bg=pages_term.CHROME)
        self.bottom.pack(side="bottom", fill="x")
        self.canvas = tk.Canvas(body, bg=pages_term.TBG, highlightthickness=0, takefocus=0)
        self.canvas.pack(fill="both", expand=True)
        self._keyrow()
        self._tabs()
        root.update_idletasks()
        self._draw(sess)
        smooth.painted(root, f)
        self.job = root.after(LOOK, self._look)

    def session(self):
        return self.sess

    def _look(self):
        self.job = None
        if not self.frame.winfo_exists() or self.sess not in self.real.sessions:
            return
        s, page = self.sess, self.real.current_page
        theirs = isinstance(page, TerminalPage) and page.session() is s          # (the page itself draws it as well: whoever comes second finds nothing new)
        if s.dirty or theirs:
            was = s.dirty
            self._draw(s)
            s.dirty = was and theirs
        self.job = self.real.root.after(LOOK, self._look)

    def end(self):
        if self.job:
            self.real.root.after_cancel(self.job)
        if self.frame.winfo_exists():
            self.frame.destroy()

    def _none(self, *_):
        pass
    _newest_btn = _ended_bar = _grab_keys = _copy_mark_btn = _show_mark = _tick = _none


class PeekTerminal(Peek, TerminalPage):
    def __init__(self, app, sess, run=None):
        self._peek(app, sess, run)


class PeekRun(Peek, RunPage):
    def __init__(self, app, sess, run):
        self._peek(app, sess, run)


class Recents:
    def __init__(self, app):
        self.app, self.on, self.peeks, self._job, self._said = app, False, {}, None, None
        self.scale = getattr(tk, "PTOS_SCALE", 1)
        self.sock = None
        try:
            if os.path.lexists(_place(OURS)):
                os.unlink(_place(OURS))
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            self.sock.bind(_place(OURS))
            self.sock.setblocking(False)
            app.root.tk.createfilehandler(self.sock, tk.READABLE, self._read)
        except OSError:
            self.sock = None
        self.soon()

    # ------------------------------------------------------------ saying something
    def say(self, **what):
        """False: that program does not run"""
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
                s.setblocking(False)
                s.sendto(json.dumps(what).encode(), _place(THEIRS))
            return True
        except OSError:
            return False

    def shows_keys(self):
        """Are the three buttons below other programs, too? That program draws them, so only when it is there"""
        if self.sock is None or not self.app.three_keys():
            return False
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
                s.connect(_place(THEIRS))                # (says nothing, wakes nobody)
            return True
        except OSError:
            return False

    def soon(self):
        """Another page, or something opened over it: says so as soon as Tk has time, once"""
        if self._job is None and self.sock is not None:
            self._job = self.app.root.after(15, self._tell)          # (not "idle": that also runs in the middle of a page change)

    def state(self):
        app = self.app
        page = app.stack[-1][0] if app.stack else ""
        sess = self._in_front()
        cover = app.cover.open() if hasattr(app, "cover") else False
        return {"page": page, "session": self._id(sess) if sess is not None and sess.alive else None, "nav": app.nav_style(), "three": app.three_keys(), "cover": cover,
                "busy": app.overlay is not None or cover or not app.s["welcomed"]}

    def _tell(self, again=False):
        self._job = None
        if getattr(self.app, "_closing", False):
            return
        now = self.state(), [(c["id"], c["name"]) for c in self.cards()]
        if now != self._said or again:
            self._said = now
            self.say(state=now[0], cards=self.cards())

    def cover(self):
        """The lock page or the screen saver comes now"""
        self._said = None
        self.say(state={**self.state(), "cover": True, "busy": True})
        self.soon()

    def open(self, keys=False):
        """That page, please. (Again: it goes.) False: there is none"""
        return self.sock is not None and self.say(say="open", keys=keys)

    def lead(self, what, x, y):
        """A finger that came from our lower edge: the page follows it from now on. False: nobody there"""
        if self.sock is None or what == "finger" and (self.app.overlay is not None or self.app.cover.open()):
            return False
        return self.say(**{what: (round(x * self.scale), round(y * self.scale))})

    # ------------------------------------------------------------ the terminals
    @staticmethod
    def _id(sess):
        return f"tab {id(sess)}"

    def _in_front(self):
        page = getattr(self.app, "current_page", None)
        return page.session() if isinstance(page, TerminalPage) else None

    def _find(self, i):
        return next((s for s in self.app.sessions if self._id(s) == i), None)

    def cards(self):
        seen = self._in_front()
        if seen is not None:
            seen.seen = time.time()
        return [{"id": self._id(s), "name": s.title, "used": getattr(s, "seen", None) or s.started} for s in self.app.sessions if s.alive]

    # ------------------------------------------------------------ being told something
    def _read(self, *_):
        while True:
            try:
                data = self.sock.recv(1 << 18)
            except OSError:
                return
            try:
                m = json.loads(data)
                fn = getattr(self, "_do_" + str(m.get("do")), None)
            except (ValueError, AttributeError):
                continue
            if fn:
                fn(m)

    def _do_hello(self, m):
        """It has begun anew"""
        self._do_over(m)
        self._tell(True)

    def _do_cards(self, m):
        self._tell(True)

    def _do_begin(self, m):
        self.on = True
        self.app.float_keys.update()

    def _do_over(self, m):
        self.on = False
        for p in self.peeks.values():
            p.end()
        self.peeks = {}
        self.app.float_keys.update()

    def _do_peek(self, m):
        app, sess = self.app, self._find(m.get("id"))
        if not self.on or sess is None or not getattr(app, "smooth", False):
            return
        if m["id"] in self.peeks:                        # (asked again: its card is a new one)
            self.say(peek=m["id"], window=self.peeks[m["id"]].frame.winfo_id())
            return
        run = next((r for r in app.runs if r.sess is sess), None)
        p = self.peeks[m["id"]] = PeekRun(app, sess, run) if run is not None and run.state == "running" else PeekTerminal(app, sess)
        smooth.known(app.root)
        self.say(peek=m["id"], window=p.frame.winfo_id())

    def _at_once(self, fn):
        """To another page without the way there: nobody sees it, the cards lie over it. (With one: only then a page that is kept is taken, that is much faster)"""
        app = self.app
        fn()
        slide = getattr(app, "_slide", None)
        if slide:
            slide[0].cancel()
            app._slide, app.sliding_in = None, False
            slide[1]()
            for after in app.after_slide:
                after()
        app.root.update_idletasks()
        if getattr(app, "smooth", False):
            smooth.known(app.root)

    def _no_icon(self):
        """The page with an app's icon that waits for its window (pages_main.opening): nobody comes back to that one"""
        f, self.app._opening = self.app._opening, None
        if f is not None and f.winfo_exists():
            f.destroy()

    def _do_home(self, m):
        app = self.app
        if app.cover.open() or getattr(app, "_closing", False):
            return
        self._no_icon()
        app.come_front()
        if app.overlay is not None or not app.stack or app.stack[-1][0] != "home":
            self._at_once(lambda: app.go("home", reset=True, direction=-1 if app.stack and app.stack[-1][0] != "home" else 0))
        elif getattr(app.current_page, "on_back", None):
            app.current_page.on_back()                   # (an icon that is being moved)
        app.root.focus_force()
        self._tell()
        self.say(there="home")

    def _do_aside(self, m):
        self._no_icon()
        self.app.step_aside()

    def _do_open(self, m):
        app, sess = self.app, self._find(m.get("id"))
        if sess is None or app.cover.open():
            return
        self._no_icon()
        app.come_front()
        run = next((r for r in app.runs if r.sess is sess), None)

        def there():
            if run is not None:                          # started from a form: it has a page of its own
                if app.stack[-1] != ("run", {"n": run.id}):
                    app.go("run", n=run.id)
                return
            app.term_cur = app.sessions.index(sess)
            if app.stack and app.stack[-1][0] == "terminal" and app.overlay is None:
                app.current_page._switch(app.term_cur)
            else:
                app.go("terminal")
        if self._in_front() is not sess or app.overlay is not None:
            self._at_once(there)
        self.say(there=m["id"])

    def _do_end(self, m):
        """These terminals are to be closed, their cards were pushed up. Only an idle shell goes just like that. Where something runs nothing happens, and the page with the cards asks; it
        says "sure" when somebody has tapped Close. (A word of its own: a program of the system from before it knew the question sends another one, and nothing is lost)"""
        asks = []
        for i in m.get("ids") or []:
            sess = self._find(i)
            what = "" if sess is None or m.get("sure") is True else running(sess)
            if what:
                asks.append({"id": i, "what": what})
                continue
            p = self.peeks.pop(i, None)
            if p:
                p.end()
            if sess is not None:
                self.app.term_close(sess)
        if asks:
            self.say(asks=asks)
        self._tell(True)

    def _do_names(self, m):
        """Which apps are these windows? [{"id", "wm_class", "app_id", "title"}] -> their names and icons (PNG)"""
        app, size = self.app, max(16, min(512, int(m.get("size") or 32)))
        want = [(w["id"], *windows.describe(windows._window(w["id"], w.get("title"), w.get("wm_class"), w.get("app_id")), app.apps)) for w in m.get("of", []) if "id" in w]
        loader = app.icons.loader

        def load():
            got = loader.load([(icon, size) for _, _, icon in want if icon])
            return got if isinstance(got, dict) else {}

        def done(got):
            for i, name, icon in want:
                data = got.get((icon, size)) if isinstance(got, dict) else None
                self.say(names=[{"id": i, "name": name, "icon": base64.b64encode(data).decode() if isinstance(data, bytes) else None}])
        app.bg(load, done)
