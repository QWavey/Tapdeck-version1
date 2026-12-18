"""Tapdeck: touch launcher for the PocketTerm35 (640 x 480). Layout: BIG-6 concept."""
import os
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

from . import catalog, setupwrap, sysinfo, terminal
from .settings import ACCENTS, TEXT_SCALE, THEMES, Settings
from .ui import (Button, Gestures, NavButton, Pressable, Row, ScrollArea, Segmented, Swatches, Tile,
                 draw_icon, round_rect)

APP_NAME = "Tapdeck"
VERSION = "1.0.0"


class Tapdeck:
    def __init__(self, root, args):
        self.root = root
        self.args = args
        self.s = Settings()
        self.stack = []          # navigation history: list of (page_name, kwargs)
        self.status = {}
        self.toast_job = None
        self.apps, self.cats = [], []
        root.title(APP_NAME)
        root.minsize(480, 360)
        self._geometry()
        Pressable.gestures = Gestures(root)
        root.bind("<Escape>", lambda e: self.back())
        root.bind("<Key>", self._key)
        self.reload_apps()
        self.build()
        self.go("home", reset=True)
        self._tick_status()

    # ------------------------------------------------------------ window and style
    def _geometry(self):
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        fs = self.s["fullscreen"]
        if self.args.windowed:
            fs = "off"
        elif self.args.fullscreen:
            fs = "on"
        full = fs == "on" or (fs == "auto" and sw <= 800 and sh <= 600)
        if full:
            self.root.geometry(f"{sw}x{sh}+0+0")
            self.root.attributes("-fullscreen", True)
        else:
            self.root.attributes("-fullscreen", False)
            self.root.geometry("640x480")

    def _fonts(self):
        k = TEXT_SCALE[self.s["text_size"]]
        fam = "DejaVu Sans"
        if fam not in tkfont.families(self.root):
            fam = tkfont.nametofont("TkDefaultFont").actual("family")
        px = lambda n: -max(9, round(n * k))
        self.f_body = (fam, px(17))
        self.f_bold = (fam, px(17), "bold")
        self.f_title = (fam, px(22), "bold")
        self.f_tile = (fam, px(19), "bold")
        self.f_small = (fam, px(13))
        self.f_nav = (fam, px(12))
        self.f_status = (fam, px(13))
        self.f_key = (fam, px(19), "bold")

    def build(self):
        """(Re)build the whole window from the current settings."""
        for w in self.root.winfo_children():
            w.destroy()
        self.pal = p = self.s.palette()
        self._fonts()
        self.root.configure(bg=p["bg"])
        self.status_bar = tk.Canvas(self.root, height=32, bg=p["bar"], highlightthickness=0)
        if self.s["show_status"]:
            self.status_bar.pack(side="top", fill="x")
            self.status_bar.bind("<Configure>", lambda e: self._draw_status())
        self.nav = tk.Frame(self.root, bg=p["bar"], height=74)
        self.nav.pack(side="bottom", fill="x")
        self.nav.pack_propagate(False)
        self.body = tk.Frame(self.root, bg=p["bg"])
        self.body.pack(side="top", fill="both", expand=True)
        self.overlay = None

    def _build_nav(self, active):
        for w in self.nav.winfo_children():
            w.destroy()
        items = [("back", "Back", self.back), ("home", "Home", lambda: self.go("home", reset=True)),
                 ("search", "Search", lambda: self.go("search")), ("term", "Terminal", self.open_terminal),
                 ("sys", "System", lambda: self.go("system"))]
        for i, (icon, label, cmd) in enumerate(items):
            b = NavButton(self.nav, self.pal, icon, label, command=cmd, font=self.f_nav,
                          active=(icon == active), width=100, height=74)
            b.grid(row=0, column=i, sticky="nsew")
            self.nav.columnconfigure(i, weight=1, uniform="nav")
        self.nav.rowconfigure(0, weight=1)

    # ------------------------------------------------------------ status bar
    def _tick_status(self):
        def work():
            snap = sysinfo.snapshot()
            self.root.after(0, lambda: self._set_status(snap))
        threading.Thread(target=work, daemon=True).start()
        self.root.after(10000, self._tick_status)
        self.root.after(1000, self._clock)

    def _clock(self):
        self._draw_status()

    def _set_status(self, snap):
        self.status = snap
        self._draw_status()

    def _draw_status(self):
        c = self.status_bar
        if not self.s["show_status"] or not c.winfo_exists():
            return
        c.delete("all")
        w = c.winfo_width()
        p = self.pal
        c.create_text(12, 16, text=APP_NAME, anchor="w", fill=p["fg"], font=self.f_bold)
        parts = []
        st = self.status
        if st.get("ssid"):
            parts.append(st["ssid"])
        if st.get("ip"):
            parts.append(st["ip"])
        if st.get("temp") is not None:
            parts.append(f"{st['temp']:.0f}°C")
        if st.get("battery") is not None:
            parts.append(f"{st['battery']}%")
        if self.s["show_clock"]:
            parts.append(time.strftime("%H:%M"))
        c.create_text(w - 12, 16, text="   ".join(parts), anchor="e", fill=p["mut"], font=self.f_status)
        if self.s["show_clock"]:
            self.root.after(30000, self._clock)

    # ------------------------------------------------------------ navigation
    def go(self, page, reset=False, push=True, **kw):
        if reset:
            self.stack = []
        if push:
            self.stack.append((page, kw))
        self.close_overlay()
        for w in self.body.winfo_children():
            w.destroy()
        getattr(self, "page_" + page)(**kw)
        nav_active = {"home": "home", "search": "search"}.get(page, "sys" if page.startswith("sys") or page == "setup" else None)
        self._build_nav(nav_active)

    def back(self):
        if self.overlay:
            self.close_overlay()
            return
        if len(self.stack) > 1:
            self.stack.pop()
            page, kw = self.stack[-1]
            self.go(page, push=False, **kw)
        else:
            self.go("home", reset=True)

    def refresh(self):
        page, kw = self.stack[-1] if self.stack else ("home", {})
        self.go(page, push=False, **kw)

    def _key(self, e):
        # typing a letter anywhere outside a text field starts a search
        if isinstance(e.widget, tk.Entry):
            return
        if e.char and e.char.isprintable() and e.char.strip() and not (e.state & 0x4):
            if not self.stack or self.stack[-1][0] != "search":
                self.go("search", initial=e.char)

    # ------------------------------------------------------------ shared pieces
    def header(self, title, sub=""):
        h = tk.Frame(self.body, bg=self.pal["bg"])
        h.pack(fill="x", padx=14, pady=(10, 4))
        tk.Label(h, text=title, bg=self.pal["bg"], fg=self.pal["fg"], font=self.f_title).pack(side="left")
        if sub:
            tk.Label(h, text=sub, bg=self.pal["bg"], fg=self.pal["mut"], font=self.f_small).pack(side="right")
        return h

    def scroll(self):
        area = ScrollArea(self.body, bg=self.pal["bg"])
        area.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        return area

    def letter_rows(self, parent, apps, on_tap=None):
        """A–Z list with a letter header line before each new letter."""
        last = None
        for app in apps:
            if app.letter != last:
                last = app.letter
                tk.Label(parent, text=last, bg=self.pal["bg"], fg=self.pal["acc"], font=self.f_bold,
                         anchor="w").pack(fill="x", padx=6, pady=(8, 0))
            Row(parent, self.pal, app.name, app.comment, icon="term", font=self.f_bold, small=self.f_small,
                command=(lambda a=app: (on_tap or self.open_app_page)(a)), height=64, width=500).pack(fill="x")

    def toast(self, text):
        if self.toast_job:
            self.root.after_cancel(self.toast_job)
        old = getattr(self, "_toast_w", None)
        if old and old.winfo_exists():
            old.destroy()
        p = self.pal
        t = tk.Label(self.root, text=text, bg=p["fg"], fg=p["bg"], font=self.f_bold, padx=16, pady=10)
        t.place(relx=0.5, rely=0.8, anchor="center")
        self._toast_w = t
        self.toast_job = self.root.after(2600, t.destroy)

    def confirm(self, title, text, yes_label, on_yes, danger=False):
        p = self.pal
        self.close_overlay()
        ov = tk.Frame(self.root, bg=p["bar"])
        ov.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.overlay = ov
        box = tk.Frame(ov, bg=p["tile"], padx=20, pady=18)
        box.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.86)
        tk.Label(box, text=title, bg=p["tile"], fg=p["fg"], font=self.f_title, anchor="w").pack(fill="x")
        tk.Label(box, text=text, bg=p["tile"], fg=p["mut"], font=self.f_body, anchor="w", justify="left",
                 wraplength=480).pack(fill="x", pady=(6, 16))
        row = tk.Frame(box, bg=p["tile"])
        row.pack(fill="x")
        Button(row, p, "Cancel", command=self.close_overlay, font=self.f_bold, height=64, width=200, bg=p["tile"]).pack(side="left", expand=True, fill="x", padx=(0, 8))
        Button(row, p, yes_label, command=lambda: (self.close_overlay(), on_yes()), kind="danger" if danger else "primary",
               font=self.f_bold, height=64, width=200, bg=p["tile"]).pack(side="left", expand=True, fill="x")

    def close_overlay(self):
        if self.overlay is not None:
            self.overlay.destroy()
            self.overlay = None

    # ------------------------------------------------------------ apps
    def reload_apps(self):
        self.apps = catalog.load_apps()
        self.cats = catalog.build_categories(self.apps)

    def launch(self, app):
        ok, msg = terminal.open_in_terminal(app.name, app.command(), self.s["terminal"], self.s["hold"])
        self.toast(f"{app.name}: {msg}" if ok else msg)

    def open_terminal(self):
        ok, msg = terminal.open_shell(self.s["terminal"])
        self.toast(msg)

    @staticmethod
    def _n(n):
        return f"{n} app" if n == 1 else f"{n} apps"

    # ------------------------------------------------------------ pages
    def page_home(self):
        p = self.pal
        area = self.scroll()
        grid = area.inner
        cols = self.s["columns"]
        tiles = [("az", "All A–Z", self._n(len(self.apps)), lambda: self.go("all"))]
        for c in self.cats:
            tiles.append((c.icon, c.label, self._n(len(c.apps)), lambda c=c: self.go("category", key=c.key)))
        tiles.append(("sys", "System", "look, setup, power", lambda: self.go("system")))
        if not self.apps:
            tk.Label(grid, text="No apps found in the desktop menu.", bg=p["bg"], fg=p["mut"], font=self.f_body).grid(
                row=99, column=0, columnspan=cols, pady=8)
        tile_h = 170 if cols <= 3 else 140
        for i, (icon, label, sub, cmd) in enumerate(tiles):
            t = Tile(grid, p, icon, label, sub, command=cmd, hot=(i == 0), font=self.f_tile, small=self.f_small,
                     width=180, height=tile_h)
            t.grid(row=i // cols, column=i % cols, sticky="nsew", padx=4, pady=4)
        for c in range(cols):
            grid.columnconfigure(c, weight=1, uniform="tile")

    def page_all(self):
        self.header("All apps", f"{len(self.apps)} · A–Z")
        area = self.scroll()
        self.letter_rows(area.inner, self.apps)

    def page_category(self, key):
        cat = next((c for c in self.cats if c.key == key), None)
        if not cat:
            self.go("home", reset=True)
            return
        self.header(cat.label, f"{len(cat.apps)} · A–Z")
        area = self.scroll()
        self.letter_rows(area.inner, cat.apps)

    def open_app_page(self, app):
        self.go("app", app_id=app.id)

    def page_app(self, app_id):
        app = next((a for a in self.apps if a.id == app_id), None)
        if not app:
            self.back()
            return
        p = self.pal
        box = tk.Frame(self.body, bg=p["bg"])
        box.pack(fill="both", expand=True, padx=16, pady=12)
        top = tk.Canvas(box, height=56, bg=p["bg"], highlightthickness=0)
        top.pack(fill="x")
        draw_icon(top, "term", 0, 8, 40, p["acc"])
        top.create_text(56, 28, text=app.name, anchor="w", fill=p["fg"], font=self.f_title)
        if app.comment:
            tk.Label(box, text=app.comment, bg=p["bg"], fg=p["mut"], font=self.f_body, anchor="w", justify="left",
                     wraplength=580).pack(fill="x", pady=(4, 0))
        tk.Label(box, text="Opens in a terminal window. Close the terminal and the app closes with it.",
                 bg=p["bg"], fg=p["mut"], font=self.f_small, anchor="w", justify="left", wraplength=580).pack(fill="x", pady=(10, 0))
        cmd = tk.Label(box, text="$ " + app.command(), bg=p["tile"], fg=p["fg"], font=("DejaVu Sans Mono", self.f_small[1]),
                       anchor="w", justify="left", wraplength=580, padx=10, pady=8)
        cmd.pack(fill="x", pady=(10, 0))
        row = tk.Frame(box, bg=p["bg"])
        row.pack(side="bottom", fill="x")
        Button(row, p, "Open", icon="term", command=lambda: self.launch(app), kind="primary", font=self.f_key,
               height=72, width=260).pack(side="left", expand=True, fill="x", padx=(0, 8))
        Button(row, p, "Back", command=self.back, font=self.f_key, height=72, width=200).pack(side="left", expand=True, fill="x")

    # ------------------------------------------------------------ search
    def page_search(self, initial=""):
        p = self.pal
        top = tk.Frame(self.body, bg=p["bg"])
        top.pack(fill="x", padx=12, pady=(10, 4))
        var = tk.StringVar(value=initial)
        entry = tk.Entry(top, textvariable=var, font=self.f_title, bg=p["tile"], fg=p["fg"], insertbackground=p["acc"],
                         relief="flat", highlightthickness=2, highlightcolor=p["acc"], highlightbackground=p["line"])
        entry.pack(side="left", fill="x", expand=True, ipady=8)
        kb_state = {"on": True}
        results = ScrollArea(self.body, bg=p["bg"])
        kb = tk.Frame(self.body, bg=p["bar"])

        def render(*_):
            for w in results.inner.winfo_children():
                w.destroy()
            found = catalog.search(self.apps, var.get())
            if not var.get().strip():
                tk.Label(results.inner, text="Type with the keyboard or tap the keys.", bg=p["bg"], fg=p["mut"],
                         font=self.f_body).pack(pady=12)
            elif not found:
                tk.Label(results.inner, text="No match.", bg=p["bg"], fg=p["mut"], font=self.f_body).pack(pady=12)
            for app in found[:40]:
                Row(results.inner, p, app.name, app.comment, font=self.f_bold, small=self.f_small,
                    command=lambda a=app: self.open_app_page(a), height=60, width=500).pack(fill="x")
            results.scroll_top()

        def type_key(k):
            if k == "⌫":
                var.set(var.get()[:-1])
            elif k == "space":
                var.set(var.get() + " ")
            elif k == "clear":
                var.set("")
            else:
                var.set(var.get() + k)
            entry.icursor("end")

        def toggle_kb():
            kb_state["on"] = not kb_state["on"]
            if kb_state["on"]:
                kb.pack(side="bottom", fill="x", before=results)
            else:
                kb.pack_forget()
            kbtn.kind = "primary" if kb_state["on"] else "normal"
            kbtn.redraw()

        kbtn = Button(top, p, "", icon="kbd", command=toggle_kb, kind="primary", font=self.f_bold, height=52, width=64)
        kbtn.pack(side="left", padx=(8, 0))
        rows = ["qwertyuiop", "asdfghjkl⌫", "zxcvbnm-.", ]
        for r, keys in enumerate(rows):
            fr = tk.Frame(kb, bg=p["bar"])
            fr.pack(fill="x", padx=4, pady=(4 if r == 0 else 2, 0))
            for k in keys:
                Button(fr, p, k, command=lambda k=k: type_key(k), font=self.f_key, height=44, width=50,
                       bg=p["bar"]).pack(side="left", expand=True, fill="x", padx=2)
        fr = tk.Frame(kb, bg=p["bar"])
        fr.pack(fill="x", padx=4, pady=(2, 4))
        Button(fr, p, "clear", command=lambda: type_key("clear"), font=self.f_bold, height=44, width=100, bg=p["bar"]).pack(side="left", padx=2)
        Button(fr, p, "space", command=lambda: type_key("space"), font=self.f_bold, height=44, width=300, bg=p["bar"]).pack(side="left", expand=True, fill="x", padx=2)
        Button(fr, p, "hide", command=toggle_kb, font=self.f_bold, height=44, width=100, bg=p["bar"]).pack(side="left", padx=2)
        kb.pack(side="bottom", fill="x")
        results.pack(fill="both", expand=True, padx=10, pady=(4, 4))

        def physical_key(e):
            if kb_state["on"] and e.char and e.char.isprintable():
                toggle_kb()  # someone is typing on the real keyboard; give the list the room

        def enter(e):
            found = catalog.search(self.apps, var.get())
            if found:
                self.open_app_page(found[0])

        entry.bind("<Key>", physical_key)
        entry.bind("<Return>", enter)
        var.trace_add("write", render)
        render()
        entry.focus_set()
        entry.icursor("end")

    # ------------------------------------------------------------ system
    def page_system(self):
        self.header("System")
        area = self.scroll()
        p = self.pal
        items = [
            ("palette", "Look & feel", "theme, accent colour, text size, tiles", lambda: self.go("sys_look")),
            ("term", "Terminal", f"which terminal, what happens when an app ends", lambda: self.go("sys_term")),
            ("setup", "PocketTerm35 setup", "display overlay, KDE, network, touch", lambda: self.go("setup")),
            ("refresh", "Reload app list", f"{len(self.apps)} apps from the desktop menu", self._reload),
            ("wifi", "Wi-Fi & network", "connect with nmtui in a terminal", self._net),
            ("power", "Power", "reboot, power off, quit Tapdeck", lambda: self.go("sys_power")),
            ("info", "About", f"{APP_NAME} {VERSION}", lambda: self.go("sys_about")),
        ]
        for icon, title, sub, cmd in items:
            Row(area.inner, p, title, sub, icon=icon, font=self.f_bold, small=self.f_small, command=cmd,
                height=66, width=500).pack(fill="x")

    def _reload(self):
        self.reload_apps()
        self.toast(f"{len(self.apps)} apps loaded")
        self.refresh()

    def _net(self):
        if terminal.shutil.which("nmtui"):
            ok, msg = terminal.open_in_terminal("Network", "nmtui", self.s["terminal"], "close")
            self.toast(msg)
        else:
            self.toast("nmtui not found (package network-manager)")

    def _section(self, parent, title):
        tk.Label(parent, text=title, bg=self.pal["bg"], fg=self.pal["mut"], font=self.f_small, anchor="w").pack(
            fill="x", padx=4, pady=(12, 4))

    def _set(self, key, value, rebuild=True):
        self.s.set(key, value)
        if rebuild:
            page, kw = self.stack[-1]
            self.build()
            self.go(page, push=False, **kw)
            self._draw_status()

    def page_sys_look(self):
        self.header("Look & feel")
        area = self.scroll()
        f = area.inner
        p = self.pal
        self._section(f, "Theme")
        Segmented(f, p, [(k, k.capitalize()) for k in THEMES], self.s["theme"], lambda v: self._set("theme", v),
                  font=self.f_bold).pack(fill="x")
        self._section(f, "Accent colour")
        Swatches(f, p, ACCENTS, self.s["accent"], lambda v: self._set("accent", v), size=52).pack(anchor="w")
        self._section(f, "Text size")
        Segmented(f, p, [("S", "Small"), ("M", "Medium"), ("L", "Large")], self.s["text_size"],
                  lambda v: self._set("text_size", v), font=self.f_bold).pack(fill="x")
        self._section(f, "Home tiles per row")
        Segmented(f, p, [(2, "2 · huge"), (3, "3 · big"), (4, "4 · more")], self.s["columns"],
                  lambda v: self._set("columns", v), font=self.f_bold).pack(fill="x")
        self._section(f, "Full screen")
        Segmented(f, p, [("auto", "Auto"), ("on", "On"), ("off", "Window")], self.s["fullscreen"],
                  lambda v: (self.s.set("fullscreen", v), self._geometry()), font=self.f_bold).pack(fill="x")
        self._section(f, "Status bar")
        Segmented(f, p, [(True, "Show"), (False, "Hide")], self.s["show_status"],
                  lambda v: self._set("show_status", v), font=self.f_bold).pack(fill="x")
        self._section(f, "Clock")
        Segmented(f, p, [(True, "Show"), (False, "Hide")], self.s["show_clock"],
                  lambda v: self._set("show_clock", v), font=self.f_bold).pack(fill="x")
        tk.Frame(f, bg=p["bg"], height=12).pack()

    def page_sys_term(self):
        self.header("Terminal")
        area = self.scroll()
        f = area.inner
        p = self.pal
        found = terminal.installed_terminals()
        current = terminal.pick_terminal(self.s["terminal"])
        self._section(f, f"Used now: {current or 'none found'}")
        Row(f, p, "Automatic", "pick the terminal that fits this desktop", icon="refresh", font=self.f_bold,
            small=self.f_small, hot=self.s["terminal"] == "auto", chevron=False,
            command=lambda: self._set("terminal", "auto"), height=60, width=500).pack(fill="x")
        for t in found:
            Row(f, p, t, "", icon="term", font=self.f_bold, small=self.f_small, hot=self.s["terminal"] == t,
                chevron=False, command=lambda t=t: self._set("terminal", t), height=56, width=500).pack(fill="x")
        self._section(f, "When an app ends")
        Segmented(f, p, [("auto", "Smart"), ("close", "Close"), ("wait", "Wait")], self.s["hold"],
                  lambda v: self._set("hold", v, rebuild=False), font=self.f_bold).pack(fill="x")
        tk.Label(f, text="Smart closes the terminal when the app ends normally, and keeps it open when the app "
                         "failed or ended within 3 seconds, so you can read the message.",
                 bg=p["bg"], fg=p["mut"], font=self.f_small, justify="left", wraplength=560, anchor="w").pack(fill="x", pady=6)
        Button(f, p, "Test terminal", icon="term", command=self.open_terminal, font=self.f_bold, height=60,
               width=300).pack(fill="x", pady=(8, 12))

    def page_sys_power(self):
        self.header("Power")
        area = self.scroll()
        p = self.pal
        rows = [
            ("refresh", "Reboot", "restart the PocketTerm", lambda: self.confirm(
                "Reboot?", "Unsaved work in other apps is lost.", "Reboot", lambda: self._power("reboot"), danger=True)),
            ("power", "Power off", "shut the PocketTerm down", lambda: self.confirm(
                "Power off?", "Unsaved work in other apps is lost.", "Power off", lambda: self._power("poweroff"), danger=True)),
            ("refresh", "Restart Tapdeck", "reload the launcher", self._restart),
            ("x", "Quit Tapdeck", "close the launcher", self.root.destroy),
        ]
        for icon, title, sub, cmd in rows:
            Row(area.inner, p, title, sub, icon=icon, font=self.f_bold, small=self.f_small, command=cmd,
                height=66, width=500, chevron=False).pack(fill="x")

    def _power(self, what):
        # systemctl goes through logind, which lets the user on the active local seat do this
        if not terminal.run_detached(["systemctl", what]):
            terminal.open_in_terminal("Power", f"sudo systemctl {what}", self.s["terminal"], "wait")

    def _restart(self):
        self.root.destroy()
        os.execv(sys.executable, [sys.executable, "-m", "tapdeck"] + sys.argv[1:])

    def page_sys_about(self):
        self.header("About")
        p = self.pal
        f = tk.Frame(self.body, bg=p["bg"])
        f.pack(fill="both", expand=True, padx=16)
        text = (f"{APP_NAME} {VERSION}\n\n"
                "Touch launcher for the Waveshare PocketTerm35.\n"
                "The app list comes from the desktop menu (.desktop files), so it shows what is installed.\n\n"
                f"Desktop: {os.environ.get('XDG_CURRENT_DESKTOP', 'unknown')}\n"
                f"Session: {os.environ.get('XDG_SESSION_TYPE', 'unknown')}\n"
                f"Terminal: {terminal.pick_terminal(self.s['terminal']) or 'none'}\n"
                f"Settings: {self.s.path}")
        tk.Label(f, text=text, bg=p["bg"], fg=p["fg"], font=self.f_body, justify="left", anchor="nw",
                 wraplength=600).pack(fill="both", expand=True)

    # ------------------------------------------------------------ PocketTerm35 setup
    def page_setup(self):
        setupwrap.page(self)
