"""Update → Packages: what is installed, which newer version there is, and an Install button for each."""
import re
import shlex
import tkinter as tk

from .privileged import run_user
from .ui import Button, Pressable, Spinner, round_rect

PAGE = 40                       # rows drawn at once: Kali can have more than a thousand new packages
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9.+-]*(:[a-z0-9]+)?$")
# never a question nobody sees, and wait a moment when another installer is at work
APT = ("DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a UCF_FORCE_CONFFOLD=1 apt-get -o DPkg::Lock::Timeout=60 "
       "-o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold -o Dpkg::Use-Pty=0")


def upgradable():
    """[(package, new version, installed version)] from the package lists that are on the device."""
    from .updater import parse_upgradable
    rc, out = run_user(["apt", "list", "--upgradable"], timeout=60)
    return parse_upgradable(out.splitlines()) if rc == 0 else []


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
    names = [n for n in names if NAME_RE.match(n)]
    return f"{APT} install -y --only-upgrade {' '.join(map(shlex.quote, names))} </dev/null 2>&1"


def changed_part(old, new):
    """Where two version numbers begin to differ: that part is shown in colour."""
    i = 0
    while i < min(len(old), len(new)) and old[i] == new[i]:
        i += 1
    while i > 0 and new[i - 1:i].isdigit():         # whole numbers: 1.12 -> 1.13, not 1.1[3]
        i -= 1
    return i


def reason(out):
    """The line of apt's output that says what went wrong."""
    lines = [l.strip() for l in out.splitlines() if l.strip()]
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
                         anchor="w", fill=p["acc"], font=a.f_small)


class PackagesPage:
    def __init__(self, app, items=None):
        self.app = app
        p = app.pal
        self.items, self.filter, self.shown = items, "", PAGE
        self.queue, self.now, self.state = [], None, {}        # state: package -> "done" | error text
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
        self.items = items if isinstance(items, list) else []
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
        left = sum(1 for i in self.items if self.state.get(i[0]) != "done")
        self.all.pack_forget()
        self.find.pack_forget()
        if not self.items:
            self.info.configure(text="Every package has its newest version, as far as this device knows. "
                                     "“Only check” on the Update page asks the servers.")
            return
        self.info.configure(text=(f"{len(items)} of {len(self.items)} match “{self.filter}”" if self.filter else
                                  f"{left} package{'s' if left != 1 else ''} with a newer version"))
        self.all.pack(side="right")
        self.find.pack(side="right", padx=(0, 6))
        for name, new, old in items[:self.shown]:
            r = tk.Frame(f, bg=p["bg"])
            r.pack(fill="x", pady=(0, 2))
            slot = tk.Frame(r, bg=p["bg"], width=112, height=62)
            slot.pack(side="right", padx=(6, 0))
            slot.pack_propagate(False)
            PackageRow(r, app, name, old, new, lambda n=name, o=old, v=new: self._details(n, o, v)).pack(
                side="left", fill="x", expand=True)
            self.slots[name] = slot
            self._slot(name)
        if len(items) > self.shown:
            Button(f, p, f"Show more ({len(items) - self.shown})", font=app.f_bold, height=54, width=400,
                   command=self._more).pack(fill="x", pady=8)

    def _slot(self, name):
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

    def _more(self):
        self.shown += PAGE
        self.render()

    def _search(self):
        if self.filter:
            self.filter = ""
            self.render()
            return
        self.app.ask_text("Find a package", "Part of its name", ok_label="Find",
                          on_submit=lambda t, d: (d.close(), self._filter(t)))

    def _filter(self, text):
        if self.alive():
            self.filter, self.shown = text.strip().lower(), PAGE
            self.render()

    def _details(self, name, old, new):
        app = self.app

        def show(d):
            if not self.alive() or not isinstance(d, dict):
                return
            err = self.state.get(name)
            lines = [d.get("text") or "", f"Installed: {old or 'no'}", f"New: {new}" + (f"   ({d['size']} to load)" if d.get("size") else "")]
            if err and err != "done":
                lines.append("Last try: " + err)
            acts = [] if err == "done" or name == self.now or name in self.queue else [
                ("Install", "primary", lambda: self.install([name]))]
            app.sheet(name, "\n".join(x for x in lines if x), acts, close_label="Close")
        app.bg(lambda: app.pkg_backend.details(name) if app.preview else details(name), show)

    # ---------------- installing, one after the other
    def install(self, names):
        app = self.app
        if app.update_job is not None and app.update_job.state == "running":
            app.toast("The system update is running: it installs them all")
            return
        new = [n for n in names if n not in self.queue and n != self.now and self.state.get(n) != "done"]
        self.queue += new
        for n in new:
            self._slot(n)
        if self.now is None:
            self._next()

    def _next(self):
        if self.now is not None or not self.queue:
            return
        name = self.now = self.queue.pop(0)
        self._slot(name)

        def done(rc, out):
            self.now = None
            self.state[name] = "done" if rc == 0 else reason(out)
            if rc == 0:
                self.app.s.set("updates_available", max(0, int(self.app.s["updates_available"] or 0) - 1))
            if self.alive():
                self._slot(name)
                if rc != 0:
                    self.app.notify(f"{name}: {self.state[name]}", seconds=8)
                else:
                    left = sum(1 for i in self.items if self.state.get(i[0]) != "done")
                    if not self.filter:
                        self.info.configure(text=f"{left} package{'s' if left != 1 else ''} with a newer version")
            elif rc != 0:
                self.app.notify(f"{name} could not be installed: {self.state[name]}", seconds=8)
            self._next()

        def cancelled():
            waiting, self.queue, self.now = [name] + self.queue, [], None
            for n in waiting:
                self._slot(n)
        self.app.as_root(f"install {name}", install_script([name]), done, on_cancel=cancelled)

    def _all(self):
        n = len(self._visible())
        if self.filter:
            self.app.confirm(f"Install {n} packages?", "The ones that match your search, one after the other.", "Install",
                             lambda: self.install([i[0] for i in self._visible()]))
        else:
            # everything is what "Update now" does, in one go and with its self-repair
            self.app.go("update")
            page = self.app.current_page
            if hasattr(page, "start"):
                page.start("update")
