"""Monitor page: four live cards (CPU, temperature, memory, disk) with sparklines,
and an Advanced drawer with per-core load, clock, network rate and top processes."""
import tkinter as tk

from .monitor import human_bytes, human_duration
from .ui import Expander, Row, Spark

GREEN, YELLOW, RED = "#2fbf71", "#f2a200", "#f0524f"


def _level(v, warn, bad):
    return RED if v >= bad else (YELLOW if v >= warn else GREEN)


class StatCard(tk.Frame):
    def __init__(self, master, app, title):
        p = app.pal
        super().__init__(master, bg=p["tile"], padx=12, pady=8)
        self.title = tk.Label(self, text=title, bg=p["tile"], fg=p["mut"], font=app.f_small, anchor="w")
        self.title.pack(fill="x")
        self.value = tk.Label(self, text="…", bg=p["tile"], fg=p["fg"], font=app.f_title, anchor="w")
        self.value.pack(fill="x")
        self.sub = tk.Label(self, text="", bg=p["tile"], fg=p["mut"], font=app.f_small, anchor="w")
        self.sub.pack(fill="x")
        self.spark = Spark(self, p, height=40)
        self.spark.pack(fill="x", pady=(4, 0))

    def update(self, value, sub, frac, color):
        if not self.winfo_exists():
            return
        self.value.configure(text=value, fg=color)
        self.sub.configure(text=sub)
        self.spark.push(frac, color)


class MonitorPage:
    INTERVAL = 1000

    def __init__(self, app):
        self.app = app
        p = app.pal
        app.header("System monitor")
        self.area = app.scroll()
        f = self.area.inner
        self.token = object()
        app._page_token = self.token
        grid = tk.Frame(f, bg=p["bg"])
        grid.pack(fill="x")
        self.cards = {}
        for i, (key, title) in enumerate((("cpu", "CPU"), ("temp", "Temperature"), ("mem", "Memory"), ("disk", "Storage"))):
            c = StatCard(grid, app, title)
            c.grid(row=i // 2, column=i % 2, sticky="nsew", padx=3, pady=3)
            self.cards[key] = c
        grid.columnconfigure(0, weight=1, uniform="c")
        grid.columnconfigure(1, weight=1, uniform="c")
        self.info = tk.Label(f, text="", bg=p["bg"], fg=p["mut"], font=app.f_small, anchor="w", justify="left",
                             wraplength=600)
        self.info.pack(fill="x", padx=6, pady=(6, 0))
        self.warn = tk.Label(f, text="", bg=p["bg"], fg=RED, font=app.f_bold, anchor="w", justify="left", wraplength=600)
        self.warn.pack(fill="x", padx=6)
        self.adv = None
        Expander(f, p, "Advanced", self._advanced, font=app.f_bold, small=app.f_small,
                 sub="cores, clock, network, processes").pack(fill="x", pady=(8, 10))
        self.sampler = None
        app.bg(lambda: (app.monitor.sampler(), app.monitor.throttled()), self._started)

    def alive(self):
        return self.app._page_token is self.token and self.area.winfo_exists()

    def _started(self, res):
        if not self.alive():
            return
        self.sampler, thr = res
        if thr:
            self.warn.configure(text="Power/heat: " + "; ".join(thr) +
                                ". Use a stronger power supply or improve cooling.")
        self._tick()

    def _tick(self):
        if not self.alive():
            return
        self.app.bg(self.sampler.sample, self._show)

    def _show(self, s):
        if not self.alive():
            return
        if not isinstance(s, dict):          # one failed reading: try again next second
            self.app.root.after(self.INTERVAL, self._tick)
            return
        c = self.cards
        c["cpu"].update(f"{s['cpu']:.0f} %", f"{s['freq']:.0f} MHz" if s.get("freq") else "", s["cpu"] / 100,
                        _level(s["cpu"], 70, 90))
        t = s.get("temp")
        if t is None:
            c["temp"].update("–", "no sensor", 0, self.app.pal["mut"])
        else:
            c["temp"].update(f"{t:.0f} °C", "throttles at 80 °C" if t >= 70 else "fine", (t - 30) / 55, _level(t, 70, 80))
        m = s["mem"]
        mf = m["used"] / m["total"] if m["total"] else 0
        c["mem"].update(f"{mf * 100:.0f} %", f"{human_bytes(m['used'])} of {human_bytes(m['total'])}", mf, _level(mf * 100, 80, 92))
        d = s["disk"]
        df = d["used"] / d["total"] if d["total"] else 0
        c["disk"].update(f"{df * 100:.0f} %", f"{human_bytes(d['total'] - d['used'])} free", df, _level(df * 100, 85, 95))
        load = s.get("load")
        self.info.configure(text=f"Up {human_duration(s.get('uptime'))}" +
                            (f" · load {load[0]:.2f} {load[1]:.2f} {load[2]:.2f}" if load else ""))
        if self.adv and self.adv["frame"].winfo_exists():
            self._adv_update(s)
        self.app.root.after(self.INTERVAL, self._tick)

    # ---------------- advanced
    def _advanced(self, body):
        app, p = self.app, self.app.pal
        fr = tk.Frame(body, bg=p["bg"])
        fr.pack(fill="x")
        app._section(fr, "CPU cores")
        cores = tk.Canvas(fr, height=70, bg=p["tile"], highlightthickness=0)
        cores.pack(fill="x")
        app._section(fr, "Network (all interfaces)")
        netl = tk.Label(fr, text="…", bg=p["tile"], fg=p["fg"], font=app.f_body, anchor="w", padx=12, pady=8)
        netl.pack(fill="x")
        app._section(fr, "Top processes (tap to end one)")
        procs = tk.Frame(fr, bg=p["bg"])
        procs.pack(fill="x")
        self.adv = {"frame": fr, "cores": cores, "net": netl, "procs": procs, "n": 0}
        self._load_procs()

    def _adv_update(self, s):
        p = self.app.pal
        cv = self.adv["cores"]
        cv.delete("all")
        w, h = cv.winfo_width(), cv.winfo_height()
        n = max(1, len(s["cores"]))
        bw = (w - 16) / n
        for i, v in enumerate(s["cores"]):
            x = 8 + i * bw
            cv.create_rectangle(x + 4, 10, x + bw - 4, h - 22, fill=p["tile2"], outline="")
            top = (h - 22) - (h - 32) * v / 100
            cv.create_rectangle(x + 4, top, x + bw - 4, h - 22, fill=_level(v, 70, 90), outline="")
            cv.create_text(x + bw / 2, h - 10, text=f"core {i}  {v:.0f}%", fill=p["mut"], font=self.app.f_small)
        self.adv["net"].configure(text=f"down {human_bytes(s['rx'])}/s   ·   up {human_bytes(s['tx'])}/s")
        self.adv["n"] += 1
        if self.adv["n"] % 5 == 0:
            self._load_procs()

    def _load_procs(self):
        self.app.bg(lambda: self.app.monitor.top_processes(6), self._show_procs)

    def _show_procs(self, procs):
        if not self.adv or not self.adv["procs"].winfo_exists() or not isinstance(procs, list):
            return
        app, p = self.app, self.app.pal
        holder = self.adv["procs"]
        for w in holder.winfo_children():
            w.destroy()
        for pr in procs:
            Row(holder, p, pr["name"], f"pid {pr['pid']} · {pr['user']} · mem {pr['mem']:.1f}%", icon="sys",
                font=app.f_bold, small=app.f_small, right_text=f"{pr['cpu']:.0f}% cpu",
                command=lambda pr=pr: self._end(pr), height=56, width=500).pack(fill="x")

    def _end(self, pr):
        app = self.app

        def do():
            def done(res):
                ok, msg, needs_root = res
                if not ok and needs_root:
                    app.as_root(f"end {pr['name']}", f"kill -TERM {int(pr['pid'])}",
                                lambda rc, o: (app.toast(f"{pr['name']} ended" if rc == 0 else o.strip()[:100]),
                                               self._load_procs()))
                    return
                app.toast(f"{pr['name']} ended" if ok else msg)
                self._load_procs()
            app.bg(lambda: app.monitor.end_process(pr["pid"]), done)
        app.confirm(f"End {pr['name']}?", f"Process {pr['pid']} ({pr['user']}) gets asked to quit. Unsaved work "
                    "in it is lost.", "End process", do, danger=True)


# ====================================================================== Display
ROT_LABELS = [("normal", "Normal"), ("left", "Left"), ("right", "Right"), ("inverted", "Upside down")]
BLANK_OPTS = [(60, "1 min"), (300, "5 min"), (600, "10 min"), (1800, "30 min")]


class DisplayPage:
    REVERT_S = 12

    def __init__(self, app):
        from .ui import Segmented, Slider, SwitchRow  # noqa: F401 (used in render)
        self.app = app
        app.header("Display")
        self.area = app.scroll()
        self.token = object()
        app._page_token = self.token
        from .pages_conn import _loading
        _loading(app, self.area.inner, "Reading display settings…")
        scr = app.screen
        app.bg(lambda: (scr.status(), scr.rotation(), scr.blanking()), self._loaded)

    def alive(self):
        return self.app._page_token is self.token and self.area.winfo_exists()

    def _loaded(self, res):
        if not self.alive() or not isinstance(res, tuple) or len(res) != 3:
            return
        self.bri, self.rot, self.blank = res
        self.render()

    def render(self):
        from .ui import Segmented, Slider, SwitchRow
        app, p = self.app, self.app.pal
        f = self.area.inner
        for w in f.winfo_children():
            w.destroy()
        app._section(f, "Brightness")
        if self.bri["mode"]:
            box = tk.Frame(f, bg=p["tile"], padx=10, pady=4)
            box.pack(fill="x")
            Slider(box, p, self.bri["value"], self._bright, height=52, bg=p["tile"]).pack(fill="x")
            tk.Label(f, text="Backlight" if self.bri["mode"] == "backlight" else "Software dimming (xrandr)",
                     bg=p["bg"], fg=p["mut"], font=app.f_small, anchor="w").pack(fill="x", padx=4)
        else:
            tk.Label(f, text="Not adjustable: " + self.bri["detail"], bg=p["bg"], fg=p["mut"], font=app.f_body,
                     anchor="w").pack(fill="x", padx=4)
        if self.blank["supported"]:
            tk.Frame(f, bg=p["bg"], height=8).pack()
            SwitchRow(f, p, "Keep screen on", "never blank or turn the display off", self.blank["seconds"] == 0,
                      lambda v: self._blank(0 if v else (app.s["blank_secs"] or 600)),
                      font=app.f_bold, small=app.f_small).pack(fill="x")

        def adv(body):
            app._section(body, "Rotation" + ("" if self.rot["how"] else " (not supported in this session)"))
            if self.rot["how"]:
                Segmented(body, p, ROT_LABELS, self.rot["value"], self._rotate, font=app.f_small, height=50).pack(fill="x")
                tk.Label(body, text=f"Output {self.rot['output']} · the touchscreen is turned with it. A wrong choice "
                                    f"turns back by itself after {self.REVERT_S} s.", bg=p["bg"], fg=p["mut"],
                         font=app.f_small, anchor="w", justify="left", wraplength=580).pack(fill="x", padx=4, pady=(4, 0))
            if self.blank["supported"]:
                app._section(body, "Turn the screen off after")
                cur = self.blank["seconds"] if self.blank["seconds"] in dict(BLANK_OPTS) else None
                Segmented(body, p, BLANK_OPTS, cur, lambda v: (app.s.set("blank_secs", v), self._blank(v)),
                          font=app.f_small, height=50).pack(fill="x")
            tk.Frame(body, bg=p["bg"], height=10).pack()
        tk.Frame(f, bg=p["bg"], height=8).pack()
        Expander(f, p, "Advanced", adv, font=app.f_bold, small=app.f_small, sub="rotation, screen-off timer").pack(fill="x")

    def _bright(self, v, final):
        import time
        now = time.monotonic()
        if not final and now - getattr(self, "_last", 0) < 0.12:
            return
        self._last = now
        app = self.app

        def done(res):
            ok, msg, script = res
            if not ok and script and final:
                app.as_root("change the screen brightness", script, lambda rc, out: None)
        app.bg(lambda: app.screen.set_level(self.bri["mode"], v), done)

    def _blank(self, secs):
        app = self.app
        app.bg(lambda: app.screen.set_blanking(secs),
               lambda res: app.toast(("Screen stays on" if secs == 0 else f"Screen turns off after {secs // 60} min")
                                     if res[0] else res[1][:100]))
        self.blank["seconds"] = secs

    def _rotate(self, value):
        app = self.app
        old = self.rot["value"]
        if value == old:
            return

        def applied(res):
            ok, msg = res
            if not ok:
                app.toast(msg[:100] or "Rotation failed")
                return
            self.rot["value"] = value
            self._ask_keep(old)
        app.bg(lambda: app.screen.set_rotation(self.rot, value), applied)

    def _ask_keep(self, old):
        app = self.app
        left = {"n": self.REVERT_S}
        app.confirm("Keep this rotation?", f"Turning back in {left['n']} s…", "Keep", lambda: self._kept())
        msg = [w for w in app.overlay.winfo_children()[0].winfo_children() if isinstance(w, tk.Label)][1]
        self._revert_old = old

        def tick():
            if app.overlay is None or getattr(self, "_keep", False):
                if app.overlay is None and not getattr(self, "_keep", False):
                    self._revert()  # Cancel or Back = turn back now
                return
            left["n"] -= 1
            if left["n"] <= 0:
                app.close_overlay()
                self._revert()
                return
            msg.configure(text=f"Turning back in {left['n']} s…")
            app.root.after(1000, tick)
        self._keep = False
        app.root.after(1000, tick)

    def _kept(self):
        self._keep = True
        self.app.toast("Rotation kept")

    def _revert(self):
        app, old = self.app, self._revert_old
        app.bg(lambda: app.screen.set_rotation(self.rot, old),
               lambda res: (self.rot.__setitem__("value", old), app.toast("Rotation turned back"),
                            self.alive() and self.render()))


# ====================================================================== Share screen (Tapdeck Link)
class SharePage:
    def __init__(self, app):
        from .ui import Button, SwitchRow  # noqa: F401
        self.app = app
        app.header("Share screen")
        self.area = app.scroll()
        self.render()

    def render(self):
        from .ui import Button, SwitchRow
        from . import sysinfo
        app, p = self.app, self.app.pal
        f = self.area.inner
        for w in f.winfo_children():
            w.destroy()
        sh = app.sharer
        on = sh.running()
        card = tk.Frame(f, bg=p["tile"], padx=14, pady=12)
        card.pack(fill="x", pady=(0, 6))
        if on:
            ip = (app.status.get("ip") if hasattr(app, "status") else None) or sysinfo.ip_address() or "?"
            tk.Label(card, text="Sharing the screen", bg=p["tile"], fg="#2fbf71", font=app.f_title, anchor="w").pack(fill="x")
            tk.Label(card, text=f"On the PC: open Tapdeck Link. Address {ip}", bg=p["tile"], fg=p["fg"],
                     font=app.f_body, anchor="w", justify="left", wraplength=560).pack(fill="x", pady=(4, 0))
            tk.Label(card, text=sh.password or "", bg=p["tile"], fg=p["acc"], font=(app.f_title[0], -40, "bold"),
                     anchor="w").pack(fill="x", pady=(6, 0))
            tk.Label(card, text="password" + (" · the PC can only watch" if sh.view_only else ""), bg=p["tile"],
                     fg=p["mut"], font=app.f_small, anchor="w").pack(fill="x")
        else:
            tk.Label(card, text="Not sharing", bg=p["tile"], fg=p["fg"], font=app.f_title, anchor="w").pack(fill="x")
            tk.Label(card, text="Turn it on, then open Tapdeck Link on your PC (TapdeckLink.bat in the Tapdeck "
                                "folder). Both must be on the same network, or the PC joins this PocketTerm's hotspot.",
                     bg=p["tile"], fg=p["mut"], font=app.f_body, anchor="w", justify="left", wraplength=560).pack(fill="x", pady=(4, 0))
        self.row = SwitchRow(f, p, "Share screen with a PC", "a new password each time", on, self._toggle,
                             font=app.f_bold, small=app.f_small)
        self.row.pack(fill="x", pady=(0, 4))
        ok, why = app.share_support()
        if not ok:
            tk.Label(f, text="Can't share yet: " + why, bg=p["bg"], fg="#f2a200", font=app.f_small, anchor="w",
                     justify="left", wraplength=580).pack(fill="x", padx=4, pady=4)
            if "not installed" in why:
                Button(f, p, "Install x11vnc", icon="update", kind="primary", font=app.f_bold, height=56, width=300,
                       command=self._install).pack(fill="x", pady=(2, 6))

        def adv(body):
            SwitchRow(body, p, "Watch only", "the PC sees the screen but can't tap or type", app.s["share_viewonly"],
                      lambda v: app.s.set("share_viewonly", v), font=app.f_bold, small=app.f_small).pack(fill="x", pady=(0, 4))
            tk.Label(body, text="USB cable: the Pi 5 can only be a USB device on its USB-C port, and the PocketTerm "
                                "uses that port in host mode (dtoverlay=dwc2,dr_mode=host), most likely for its "
                                "keyboard. So Tapdeck Link uses the network: Wi-Fi, Ethernet, or the PocketTerm's "
                                "own hotspot when there is no router.", bg=p["bg"], fg=p["mut"], font=app.f_small,
                     anchor="w", justify="left", wraplength=580).pack(fill="x", padx=4, pady=6)
        tk.Frame(f, bg=p["bg"], height=6).pack()
        Expander(f, p, "Advanced", adv, font=app.f_bold, small=app.f_small, sub="watch only, USB").pack(fill="x", pady=(4, 10))

    def _toggle(self, on):
        app = self.app
        sw = self.row.switch
        if not on:
            app.sharer.stop()
            app.toast("Screen sharing off")
            self.render()
            return
        sw.set_busy(True)

        def done(res):
            ok, msg = res if isinstance(res, tuple) and len(res) == 2 else (False, str(res))
            if sw.winfo_exists():
                sw.set_busy(False)
            if not ok:
                if sw.winfo_exists():
                    sw.set(False)
                app.toast("Can't share: " + msg[:100])
            if self.area.winfo_exists():
                self.render()
        app.bg(lambda: app.sharer.start(app.s["share_viewonly"]), done)

    def _install(self):
        app = self.app
        app.toast("Installing x11vnc…")
        script = "export DEBIAN_FRONTEND=noninteractive; apt-get install -y x11vnc"
        app.as_root("install x11vnc", script,
                    lambda rc, out: (app.toast("x11vnc installed" if rc == 0 else out.strip()[-100:]),
                                     self.area.winfo_exists() and self.render()))
