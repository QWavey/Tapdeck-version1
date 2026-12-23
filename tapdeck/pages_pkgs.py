"""Update → Packages: what is installed, which newer version there is, and an Install button for each."""
import re
import tkinter as tk

from . import missing
from .privileged import run_user
from .ui import Button, Pressable, Spinner, round_rect

PAGE = 40                       # rows drawn by themselves: Kali can have more than a thousand new packages
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9.+-]+(:[a-z0-9]+)?$")


def upgradable():
    """[(package, new version, installed version)] from the package lists that are on the device; None: they
    can't be read."""
    from .updater import parse_upgradable
    rc, out = run_user(["apt", "list", "--upgradable"], timeout=60)
    return parse_upgradable(out.splitlines()) if rc == 0 else None


def details(name):
    """{"text": what it is, "size": download size} from the package lists."""
    rc, out = run_user(["apt-cache", "show", "--no-all-versions", name], timeout=20)
    if rc != 0:
        return {"text": "", "size": ""}
    text = re.search(r"^Description(?:-\w+)?: (.+)$", out, re.M)
    size = re.search(r"^Size: (\d+)$", out, re.M)
    return {"text": text.group(1) if text else "", "size": f"{int(size.group(1)) / 1e6:.1f} MB" if size else ""}


def install_script(names):
    """Root script: bring only these packages up to date (and what they need)."""
    return missing.install_script([n for n in names if NAME_RE.match(n)], "--no-remove --only-upgrade")


def changed_part(old, new):
    """Where two version numbers begin to differ: that part is shown in colour."""
    i = 0
    while i < min(len(old), len(new)) and old[i] == new[i]:
        i += 1
    while i > 0 and new[i - 1:i].isdigit():         # whole numbers: 1.12 -> 1.13, not 1.1[3]
        i -= 1
    return i


def reason(out):
    """The line of apt's output that says what went wrong (in its last try)."""
    lines = [l.strip() for l in re.split(r"^@@TRY.*$", out, flags=re.M)[-1].splitlines()]
    lines = [l for l in lines if l and not l.startswith(("@@", "dlstatus:", "pmstatus:"))]
    if any("remove is disabled" in l for l in lines):
        return "This would remove other programs. Use Update now instead."
    return next((l[2:].strip() for l in lines if l.startswith("E:")), lines[-1] if lines else "it did not work")[:160]


class PackageRow(Pressable):
    """Name, installed version → new version; the button beside it is a widget of its own."""

    def __init__(self, master, app, name, old, new, command):
        self.app, self.pal, self.name, self.old, self.new = app, app.pal, name, old, new
        super().__init__(master, command=command, bg=app.pal["bg"], width=400, height=62)

    def draw(self, pressed):
        p, w, h, a = self.pal, self.winfo_width(), self.winfo_height(), self.app
        from .anim import mix
        from .quick import clip_text
        round_rect(self, 0, 2, w, h - 2, 12, fill=mix(p["tile"], p["tile2"], self.press_t), outline="")
        self.create_text(12, h * 0.33, text=clip_text(self, self.name, a.f_bold, w - 24), anchor="w", fill=p["fg"], font=a.f_bold)
        measure = lambda t: self.tk.call("font", "measure", a.f_small, t)
        x, y = 12, h * 0.70
        old = clip_text(self, self.old or "not installed", a.f_small, w * 0.44)
        self.create_text(x, y, text=old, anchor="w", fill=p["mut"], font=a.f_small)
        x += measure(old + "  ")
        self.create_text(x, y, text="→", anchor="w", fill=p["mut"], font=a.f_small)
        x += measure("→  ")
        cut = changed_part(self.old, self.new)
        self.create_text(x, y, text=self.new[:cut], anchor="w", fill=p["fg"], font=a.f_small)
        self.create_text(x + measure(self.new[:cut]), y, text=clip_text(self, self.new[cut:], a.f_small, w - x - measure(self.new[:cut]) - 8),
                         anchor="w", fill=p["ink"], font=a.f_small)


class Installs:
    """The packages that are installed one after the other. Kept on the app, not on the page: it goes on when you
    leave the page, and the page shows it again when you come back."""

    def __init__(self, app):
        self.app = app
        self.queue, self.now, self.state = [], None, {}        # state: package -> "done" | error text
        self.tried = {}              # package -> the version that state is about
        self.running = False         # something is really at work (not: Tapdeck still asks for the password)

    def page(self):
        page = self.app.current_page
        return page if isinstance(page, PackagesPage) and page.alive() else None

    def show(self, *names):
        page = self.page()
        for n in names if page else ():
            page.slot(n)

    def add(self, names, versions):
        new = [n for n in names if n not in self.queue and n != self.now and self.state.get(n) != "done"]
        self.queue += new
        self.tried.update((n, versions.get(n)) for n in new)
        self.show(*new)
        self.next()

    def drop(self):
        gone, self.queue = self.queue, []
        self.show(*gone)

    def next(self):
        app = self.app
        if self.now is not None:
            return
        job = app.update_job
        if getattr(app, "_update_starting", False) or \
                job is not None and job.state == "running" and job.kind in ("update", "repair"):
            self.drop()                              # the system update installs them all
        if not self.queue:
            self.running = False
            return
        name = self.now = self.queue.pop(0)
        self.show(name)

        def start():
            self.running = True
            app.root_runner.run(install_script([name]), on_done=lambda rc, out: self.done(name, rc, out))

        def cancelled():
            self.now, self.running = None, False
            self.show(name)
            self.drop()
        app.as_root(f"install {name}", None, None, then=start, on_cancel=cancelled)

    def done(self, name, rc, out):
        app = self.app
        self.now = None
        self.state[name] = "done" if rc == 0 else reason(out)
        if rc == 0:
            app.s.set("updates_available", max(0, int(app.s["updates_available"] or 0) - 1))
            job = app.update_job
            if getattr(job, "upgradable", None):     # what "Only check" found
                job.upgradable = [i for i in job.upgradable if i[0] != name]
        page = self.page()
        self.show(name)
        if page and page.items:
            page.count()
        if rc != 0:
            app.notify(f"{name}{'' if page else ' could not be installed'}: {self.state[name]}", seconds=8)
        self.next()


class PackagesPage:
    queue = property(lambda self: self.jobs.queue)
    now = property(lambda self: self.jobs.now)
    state = property(lambda self: self.jobs.state)

    def __init__(self, app, items=None):
        self.app = app
        if app.pkg_installs is None:
            app.pkg_installs = Installs(app)
        self.jobs = app.pkg_installs
        p = app.pal
        self.items, self.filter = items, ""
        self.slots = {}
        app.header("Packages", "")
        top = tk.Frame(app.body, bg=p["bg"])
        top.pack(fill="x", padx=12, pady=(0, 4))
        self.info = tk.Label(top, text="Reading the package lists…", bg=p["bg"], fg=p["mut"], font=app.f_small, anchor="w",
                             justify="left", wraplength=app.wrap(380))
        self.info.pack(side="left", fill="x", expand=True)
        self.all = Button(top, p, "Install all", kind="primary", font=app.f_bold, height=48, width=140, command=self._all)
        self.find = Button(top, p, "", icon="search", font=app.f_bold, height=48, width=56, command=self._search)
        self.area = app.scroll()
        if items is None:
            app.bg(app.pkg_backend.upgradable if app.preview else upgradable, self._loaded)
        else:
            self._loaded(items)

    def alive(self):
        return self.area.winfo_exists()

    def _loaded(self, items):
        if not self.alive():
            return
        if not isinstance(items, list):
            self.info.configure(text="The package lists could not be read.")
            Button(self.area.inner, self.app.pal, "Try again", icon="refresh", font=self.app.f_bold, height=54, width=300,
                   command=self.app.refresh).pack(fill="x", pady=8)
            return
        self.items = items
        for name, new, _ in self.items:
            if name != self.now and self.jobs.tried.get(name, new) != new:
                self.state.pop(name, None)           # there is a newer one since then
        self.render()

    def _visible(self):
        f = self.filter
        return [i for i in self.items if f in i[0]]

    def render(self):
        app, p, f = self.app, self.app.pal, self.area.inner
        for w in f.winfo_children():
            w.destroy()
        self.slots = {}
        items = self._visible()
        self.all.pack_forget()
        self.find.pack_forget()
        if not self.items:
            self.info.configure(text="Every package has its newest version, as far as this device knows. "
                                     "“Only check” on the Update page asks the servers.")
            return
        self.count()
        self.all.pack(side="right")
        self.find.pack(side="right", padx=(0, 6))
        self._rows(items, 0)

    def _rows(self, items, start):
        """The packages from number `start` on, PAGE of them."""
        app, p, f, end = self.app, self.app.pal, self.area.inner, start + PAGE

        def build(item):
            name, new, old = item
            r = tk.Frame(f, bg=p["bg"])
            r.pack(fill="x", pady=(0, 2))
            slot = tk.Frame(r, bg=p["bg"], width=112, height=62)
            slot.pack(side="right", padx=(6, 0))
            slot.pack_propagate(False)
            PackageRow(r, app, name, old, new, lambda n=name, o=old, v=new: self._details(n, o, v)).pack(
                side="left", fill="x", expand=True)
            self.slots[name] = slot
            self.slot(name)

        def done():
            if len(items) > end:
                more = Button(f, p, f"Show more ({len(items) - end})", font=app.f_bold, height=54, width=400,
                              command=lambda: (more.destroy(), self._rows(items, end)))
                more.pack(fill="x", pady=8)
        app.in_batches(f, items[start:end], build, done=done)

    def count(self):
        left = sum(1 for i in self.items if self.state.get(i[0]) != "done")
        self.info.configure(text=(f"{len(self._visible())} of {len(self.items)} match “{self.filter}”" if self.filter else
                                  f"{left} package{'s' if left != 1 else ''} with a newer version"))

    def slot(self, name):
        """What stands beside a package: Install, a wheel, a tick, or Again."""
        slot = self.slots.get(name)
        if slot is None or not slot.winfo_exists():
            return
        for w in slot.winfo_children():
            w.destroy()
        app, p, st = self.app, self.app.pal, self.state.get(name)
        if name == self.now:
            Spinner(slot, p, 34).place(relx=0.5, rely=0.5, anchor="center")
        elif name in self.queue:
            tk.Label(slot, text="waiting", bg=p["bg"], fg=p["mut"], font=app.f_small).place(relx=0.5, rely=0.5, anchor="center")
        elif st == "done":
            tk.Label(slot, text="✓ new", bg=p["bg"], fg="#2fbf71", font=app.f_bold).place(relx=0.5, rely=0.5, anchor="center")
        else:
            Button(slot, p, "Again" if st else "Install", kind="danger" if st else "normal", font=app.f_bold, height=54, width=112,
                   command=lambda: self.install([name])).place(x=0, rely=0.5, anchor="w", relwidth=1)

    def _search(self):
        if self.filter:
            self.filter = ""
            self.render()
            return
        self.app.ask_text("Find a package", "Part of its name", ok_label="Find",
                          on_submit=lambda t, d: (d.close(), self._filter(t)))

    def _filter(self, text):
        if self.alive():
            self.filter = text.strip().lower()
            self.render()

    def _details(self, name, old, new):
        app = self.app

        def show(d):
            # (something else was opened meanwhile, maybe the password question: it stays)
            if not self.alive() or app.overlay is not None or not isinstance(d, dict):
                return
            err = self.state.get(name)
            lines = [d.get("text") or "", f"Installed: {old or 'no'}", f"New: {new}" + (f"   ({d['size']} to load)" if d.get("size") else "")]
            if err and err != "done":
                lines.append("Last try: " + err)
            acts = [] if err == "done" or name == self.now or name in self.queue else [
                ("Install", "primary", lambda: self.install([name]))]
            app.sheet(name, "\n".join(x for x in lines if x), acts, close_label="Close")
        app.bg(lambda: app.pkg_backend.details(name) if app.preview else details(name), show)

    def install(self, names):
        app = self.app
        if app.update_job is not None and app.update_job.state == "running":
            app.toast("The system update is running: it installs them all" if app.update_job.kind != "check" else
                      "Tapdeck still looks for updates. Try again in a moment.")
            return
        if not self.jobs.running and app.update_running():       # extras of an app, or from before a restart
            app.toast("Something else is being installed. Try again when it is finished.")
            return
        self.jobs.add(names, {i[0]: i[1] for i in self.items})

    def _all(self):
        n = len(self._visible())
        if self.filter:
            self.app.confirm(f"Install {n} packages?", "The ones that match your search, one after the other.", "Install",
                             lambda: self.install([i[0] for i in self._visible()]))
        else:
            # everything is what "Update now" does, in one go and with its self-repair
            self.jobs.queue.clear()
            if self.app.stack and self.app.stack[-1][0] == "packages":
                self.app.stack[-1] = ("packages", {})        # Back reads the list anew
            self.app.go("update")
            page = self.app.current_page
            if hasattr(page, "start"):
                page.start("update")
