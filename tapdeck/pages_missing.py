"""Offers the programs that another program lacks (missing.py finds them): the row on an app's page, the
banner over a terminal tab, and the page with check marks that installs them."""
import re
import time
import tkinter as tk

from . import anim             # (missing.py is large: only read when something needs it)
from .ui import Button, Pressable, ProgressBar, Row, ScrollArea, SwitchRow, round_rect


def _elsewhere(sess, command):
    """The program with which this tab shows another computer (ssh), or None"""
    m = re.match(r"(?:cd [^&;]*(?:&&|;)\s*)?(?:sudo\s+)?(?:\S*/)?(ssh|mosh|telnet)(?=\s|$)", command or "")
    if m:
        return m[1]
    front = getattr(sess, "in_front", None)
    name = front() if front is not None else ""
    return name if name in ("ssh", "mosh", "mosh-client", "telnet") else None


class Watcher:
    """Reads along what one terminal tab prints. feed() runs in the terminal's reader thread and only keeps
    bytes; looking at them happens a few times, in a worker thread."""
    LOOKS = (3000, 9000, 21000)         # ms after the start, and once more when the program ends

    def __init__(self, app, title, command):
        from . import missing
        self.app, self.title, self.command, self.missing = app, title, command, missing
        self.sess = None
        self.head, self.tail, self.full, self.seen = bytearray(), b"", False, 0
        self.offered, self.known, self.quiet_until, self.waiting = set(), set(), 0.0, False
        self.until = time.monotonic() + 20
        if command is not None:
            for ms in self.LOOKS:
                app.root.after(ms, self.look)

    def feed(self, data):
        if self.command is None:                     # a plain shell: wait for a command that does not exist
            self.tail = (self.tail + data)[-4096:]
            if b"ot found" in data and not self.waiting:
                self.waiting = True
                self.app.call_soon(self._soon)
            return
        if not self.full:
            self.head += data
            self.full = len(self.head) > self.missing.HEAD_BYTES or time.monotonic() > self.until
        else:
            self.tail = (self.tail + data)[-self.missing.TAIL_BYTES:]

    def _soon(self):
        # something that prints "not found" all the time must not keep the Pi busy
        wait = max(0.6, self.quiet_until - time.monotonic())
        self.quiet_until = time.monotonic() + wait + 3
        self.app.root.after(int(wait * 1000), self.look)

    def look(self, ended=False):
        app, shell = self.app, self.command is None
        self.waiting = False
        if not app.s["offer_missing"] or self.title in app.s["missing_off"]:
            return
        remote = _elsewhere(self.sess, self.command)
        if remote and shell:                     # what the other computer lacks is not to be installed here
            self.tail = b""
            return
        if shell:
            data = self.tail
        else:
            data = bytes(self.head) if len(self.head) != self.seen else b""
            self.seen = len(self.head)
            if ended:
                data += b"\n" + self.tail
        if not data.strip():
            return
        packages, missing = app.packages, self.missing

        def work():
            wants = missing.find(data)
            if remote:                           # (only ssh itself can be missing here)
                wants = [w for w in wants if w.name == remote]
            if shell:
                # Kali's shell asks by itself whether to install it
                asked = missing.plain(data)
                wants = [w for w in wants if f"'{w.name}' not found, but can be installed" not in asked]
            return (*packages.resolve(wants, shell=shell), set(packages.installed()))
        app.bg(work, self._found)

    def _found(self, res):
        app = self.app
        if not isinstance(res, tuple) or not res[0] or self.sess not in app.sessions:       # (an error: False first)
            return
        items, unknown, here = res
        names = frozenset(i.package for i in items)
        if names <= self.known:                      # at most one offer for the same names
            return
        shell = self.command is None
        if shell:                                    # its last lines still have the commands of before
            items = [i for i in items if i.package not in self.known]
        self.known |= names
        found = {} if shell else app.missing_found.setdefault(self.title, {})
        for name in here & set(found):               # installed since then, in a terminal
            del found[name]
        found.update((i.package, i) for i in items)
        sess = self.sess
        sess.missing = req = Request(self.title, items if shell else list(found.values()), unknown,
                                     None if shell else lambda: app.missing_restart(sess), key="" if shell else self.title)
        if shell:
            text = f"{items[0].wanted or items[0].package} can be installed" + (
                "" if items[0].wanted == items[0].package else f" (package {items[0].package})")
        else:
            text = f"{self.title} misses {count(len(items), 'program')}: {short(items)}"
            if app.run_offer(sess, req, text):       # its run screen says it itself
                return
        app.notify(text, "Install", lambda: app.go("missing", req=req), seconds=6 if shell else 12)
        app._banner.offer = True


def count(n, what):
    return f"{n} {what}" + ("" if n == 1 else "s")


def short(items):
    names = [i.package for i in items]
    return ", ".join(names if len(names) < 5 else names[:3] + [f"and {len(names) - 3} more"])


class Request:
    """What the page shows: packages to choose from, and what may start again afterwards."""

    def __init__(self, title, items, unknown=(), restart=None, key="", again=""):
        self.title, self.items, self.unknown, self.restart, self.key = title, items, list(unknown), restart, key
        self.again = again or f"Start {title} again"             # what restart() does, for its button
        self.ticked = {i.package for i in items if i.level != "optional"}
        self.job = None


class CheckRow(Pressable):
    """A package with a check mark: tap anywhere on it."""

    def __init__(self, master, pal, item, on, on_change, font, small):
        self.pal, self.item, self.on, self.on_change, self.font, self.small = pal, item, on, on_change, font, small
        self.title = item.package
        super().__init__(master, command=self._toggle, bg=pal["bg"], width=500, height=62)

    def _toggle(self):
        self.on = not self.on
        self.redraw()
        self.on_change(self.item.package, self.on)

    def draw(self, pressed):
        from .missing import size_text
        from .quick import clip_text
        p, w, h = self.pal, self.winfo_width(), self.winfo_height()
        round_rect(self, 0, 3, w, h - 3, 12, fill=anim.mix(p["tile"], p["tile2"], self.press_t), outline="")
        y = (h - 28) / 2
        round_rect(self, 14, y, 42, y + 28, 8, fill=p["acc"] if self.on else p["tile2"], outline="" if self.on else p["mut"])
        if self.on:
            self.create_line(20, y + 14, 26, y + 21, 36, y + 8, fill=p["on_acc"], width=4, capstyle="round", joinstyle="round")
        size = size_text(self.item.size)
        room = w - 58 - 14
        if size:
            self.create_text(w - 14, h * 0.34, text=size, anchor="e", fill=p["mut"], font=self.small)
        name = clip_text(self, self.item.package, self.font, room - (90 if size else 0))
        self.create_text(58, h * 0.34, text=name, anchor="w", fill=p["fg"], font=self.font)
        self.create_text(58, h * 0.70, text=clip_text(self, self.item.text, self.small, room), anchor="w", fill=p["mut"],
                         font=self.small)


class MissingMixin:
    """What the rest of Tapdeck uses: missing_watch(), missing_row(), and the page "missing"."""

    @property
    def packages(self):
        if getattr(self, "_packages", None) is None:
            if self.preview:
                from .preview import PreviewPackages as cls
            else:
                from .missing import Packages as cls
            self._packages = cls()
        return self._packages

    @property
    def missing_found(self):
        """{app name: {package: Item}} that programs asked for since Tapdeck started."""
        if getattr(self, "_missing_found", None) is None:
            self._missing_found = {}
        return self._missing_found

    def missing_watch(self, title, command):
        """For a new terminal tab: reads along, or None when that is not wanted."""
        return Watcher(self, title.removeprefix("# "), command) if self.s["offer_missing"] else None

    def can_look_for(self, name):
        """Could this be a program that some package brings?"""
        return self.s["offer_missing"] and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]{1,40}", name) is not None

    def offer_programs(self, names, then, again):
        """You want these programs and they are not here: the page that installs them, if a package has them.
        then(): what may follow the install; again: that in words."""
        from .missing import Want
        here, packages = self.stack[-1] if self.stack else None, self.packages
        self.toast("Looking for a package…")

        def found(res):
            if self.overlay is not None or self.cover.open() or (self.stack[-1] if self.stack else None) is not here:
                return                               # you went on to something else
            if not isinstance(res, tuple) or not res[0]:
                self.toast(f"No package was found that has {' or '.join(names)}")
                return

            def follow():
                if self.stack and self.stack[-1] == ("missing", {"req": req}):
                    self.stack.pop()                 # (it is done; Back leads to where you were before)
                then()
            if self._toast_w.winfo_exists():
                self._toast_w.destroy()              # (it would lie over the page's button)
            req = Request(names[0], res[0], res[1], follow, again=again)
            self.go("missing", req=req)
        self.bg(lambda: packages.resolve([Want(n) for n in names]), found)

    def missing_restart(self, sess):
        if sess in self.sessions or getattr(sess, "restart", None):
            self.term_restart(sess)
        else:
            self.term_new(sess.title, sess.command)

    def missing_row(self, box, top, app):
        """On an app's page: "3 extras not installed", as soon as that is known. It comes a moment after the page,
        so it stands where nothing has to move away under a finger: beside the name, or below everything."""
        if not self.s["offer_missing"] or app.name in self.s["missing_off"]:
            return
        place = tk.Frame(box, bg=self.pal["bg"], height=1)
        place.pack(fill="x")

        def known(res):
            if not isinstance(res, tuple) or res[0] is False or not place.winfo_exists():
                return
            if top.winfo_width() <= 1:              # not laid out yet: the place depends on the width
                self.root.after(40, known, res)
                return
            extras, here = res
            items = {i.package: i for i in extras}
            here = here | self.packages.fresh
            items.update((k, i) for k, i in self.missing_found.get(app.name, {}).items() if k not in here)
            if not items:
                return
            items = list(items.values())
            req = Request(app.name, items, (), lambda: self.launch(app), key=app.name)
            text = count(len(items), "extra") + " not installed"

            def show():
                self.go("missing", req=req)

            def width(font, t):
                return int(self.root.tk.call("font", "measure", font, t))
            need = width(self.f_small, text) + 60
            if top.winfo_width() - 56 - width(self.f_title, app.name) - 16 >= need:
                Button(top, self.pal, text, icon="toolbox", font=self.f_small, height=44, width=need, command=show).place(
                    relx=1.0, rely=0.5, anchor="e")
            else:
                Row(place, self.pal, text, short(items), icon="toolbox", font=self.f_bold, small=self.f_small, height=60,
                    width=500, command=show).pack(fill="x", pady=(0, 8))
        self.bg(lambda: (self.packages.extras(app), set(self.packages.installed())), known)

    def _missing_never(self, key, never):
        off = [x for x in self.s["missing_off"] if x != key]
        self.s.set("missing_off", off + [key] if never else off)

    def set_offer_missing(self, on):
        self.s.set("offer_missing", on)
        if on:
            self.s.set("missing_off", [])            # switched on again: also for the apps you had silenced

    # ------------------------------------------------------------ the page
    def page_missing(self, req):
        from .missing import size_text
        job = req.job
        banner = getattr(self, "_banner", None)
        if getattr(banner, "offer", False) and banner.winfo_exists():
            banner.destroy()                         # this page is its answer
        self.header(f"Extras for {req.title}" if req.key else "Install")
        if job and job.state != "failed":
            (self._missing_running if job.state == "running" else self._missing_done)(req)
            return
        p = self.pal
        foot = tk.Frame(self.body, bg=p["bg"])
        foot.pack(side="bottom", fill="x", padx=16, pady=(4, 10))
        go = Button(foot, p, "", icon="update", kind="primary", font=self.f_key, height=62, width=300,
                    command=lambda: self._missing_install(req))
        go.pack(side="left", expand=True, fill="x", padx=(0, 8))
        Button(foot, p, "Back", command=self.back, font=self.f_key, height=62, width=160).pack(side="left", fill="x")

        def label():
            chosen = [i for i in req.items if i.package in req.ticked]
            size = size_text(sum(i.size for i in chosen))
            go.text = "Nothing chosen" if not chosen else f"Install {len(chosen)}" + (f" · {size}" if size else "")
            go.redraw()

        def tick(package, on):
            (req.ticked.add if on else req.ticked.discard)(package)
            label()
        area = ScrollArea(self.body, bg=p["bg"])
        area.pack(fill="both", expand=True, padx=16)
        f = area.inner
        if job:
            tk.Label(f, text=job.why, bg=p["tile"], fg=p["fg"], font=self.f_body, anchor="w", justify="left", wraplength=self.wrap(570),
                     padx=12, pady=10).pack(fill="x", pady=(2, 6))
        for level, title in (("printed", f"{req.title} asked for" if req.key else "Not installed"),
                             ("recommended", "Recommended"), ("optional", "Optional")):
            part = [i for i in req.items if i.level == level]
            if part:
                self._section(f, title)
            for i in part:
                CheckRow(f, p, i, i.package in req.ticked, tick, self.f_bold, self.f_small).pack(fill="x")
        if req.unknown:
            self._section(f, "Not in the package lists of this system")
        for w in req.unknown:
            row = tk.Frame(f, bg=p["tile"])
            row.pack(fill="x", pady=3)
            if w.url:
                Button(row, p, "Open", font=self.f_small, height=44, width=80, bg=p["tile"],
                       command=lambda w=w: self._missing_web(w.url)).pack(side="right", padx=10, pady=6)
            tk.Label(row, text=w.name, bg=p["tile"], fg=p["fg"], font=self.f_bold, anchor="w").pack(
                fill="x", padx=14, pady=(8, 0 if w.url else 8))
            if w.url:
                tk.Label(row, text=w.url, bg=p["tile"], fg=p["mut"], font=self.f_small, anchor="w", justify="left",
                         wraplength=self.wrap(450)).pack(fill="x", padx=14, pady=(0, 8))
        if req.key:
            SwitchRow(f, p, "Don't show again for this app", "", req.key in self.s["missing_off"],
                      lambda v: self._missing_never(req.key, v), font=self.f_bold, small=self.f_small,
                      height=58).pack(fill="x", pady=(12, 8))
        label()

    def _missing_web(self, url):
        if self.preview:
            self.toast(f"Preview: would open {url}")
            return
        ok, msg = self.files_backend.open_default(url)
        self.toast("Opening the web page…" if ok else msg)

    def _missing_running(self, req):
        p, job = self.pal, req.job
        f = tk.Frame(self.body, bg=p["bg"])
        f.pack(fill="both", expand=True, padx=16, pady=(4, 10))
        text = tk.Label(f, bg=p["bg"], fg=p["fg"], font=self.f_body, anchor="w")
        text.pack(fill="x", pady=(0, 6))
        bar = ProgressBar(f, p)
        bar.pack(fill="x")
        tk.Label(f, text="You can leave this page, it goes on.", bg=p["bg"], fg=p["mut"], font=self.f_small, anchor="w").pack(
            side="bottom", fill="x", pady=(6, 0))
        log = tk.Label(f, bg=p["tile"], fg=p["mut"], font=("DejaVu Sans Mono", self.f_small[1]), anchor="sw", justify="left",
                       padx=10, pady=8)
        log.pack(fill="both", expand=True, pady=(10, 0))

        def draw():
            if not log.winfo_exists():
                return
            if job.state != "running":               # it ended under the quick panel or a dialog: when that is gone
                if not self._missing_show(req):
                    self.root.after(300, draw)
                return
            if self.is_away():
                self.root.after(1000, draw)
                return
            text.configure(text=job.text[:70])
            bar.set(job.part or None)
            lines = [x for x in job.log[-60:] if x.strip() and not x.startswith(("dlstatus:", "pmstatus:", "@@"))]
            log.configure(text="\n".join(x[:90] for x in lines[-12:]))
            self.root.after(300, draw)
        draw()

    def _missing_done(self, req):
        p = self.pal
        f = tk.Frame(self.body, bg=p["bg"])
        f.pack(fill="both", expand=True, padx=16, pady=(20, 10))
        tk.Label(f, text="Installed", bg=p["bg"], fg=p["fg"], font=self.f_title, anchor="w").pack(fill="x")
        tk.Label(f, text=", ".join(req.job.packages), bg=p["bg"], fg=p["mut"], font=self.f_body, anchor="w", justify="left",
                 wraplength=self.wrap(590)).pack(fill="x", pady=(4, 20))
        if req.restart:
            Button(f, p, req.again, icon="term", kind="primary", font=self.f_key, height=68, width=400,
                   command=req.restart).pack(fill="x", pady=(0, 8))
        Button(f, p, "Back", command=self.back, font=self.f_key, height=62, width=400).pack(fill="x")

    def _missing_install(self, req):
        chosen = [i.package for i in req.items if i.package in req.ticked]
        if not chosen:
            self.toast("Tap what you want to install")
            return
        if self.update_running():
            self.toast("Something else is being installed. Try again when it is finished.")
            return
        from . import missing
        script = missing.install_script(chosen)

        def start():
            job = req.job = self._missing_job = missing.InstallJob(chosen)
            self._missing_show(req)
            run = self.packages.play if self.preview else self.root_runner.run
            run(script, on_line=job.feed, on_done=lambda rc, out: self._missing_end(req, rc))
        self.as_root("install " + (chosen[0] if len(chosen) == 1 else f"{len(chosen)} packages"), None, None, then=start)

    def _missing_show(self, req):
        """Draws the page again when it is the one in front."""
        front = bool(self.stack) and self.stack[-1] == ("missing", {"req": req}) and self.overlay is None
        if front:
            self.refresh()
        return front

    def _missing_end(self, req, rc):
        job = req.job
        job.end(rc)
        self.packages.forget()
        if rc == 0:
            self.packages.fresh.update(job.packages)
            for found in self.missing_found.values():
                for name in job.packages:
                    found.pop(name, None)
            req.items = [i for i in req.items if i.package not in job.packages]
        if self._missing_show(req):
            return
        if rc:
            self.notify("Not installed: " + job.why, "Show", lambda: self.go("missing", req=req), seconds=12)
        elif req.restart:
            self.notify(f"Installed. {req.again}?", "Start", req.restart, seconds=12)
        else:
            self.notify(f"Installed: {', '.join(job.packages)}")
