"""Monitor page: four live cards (CPU, temperature, memory, disk) with sparklines,
and an Advanced drawer with per-core load, clock, network rate and top processes."""
import shutil
import tkinter as tk

from .monitor import human_bytes, human_duration
from . import startup, ui
from .ui import Expander, Pressable, Row, Spark, SwitchRow

GREEN, YELLOW, RED = "#2fbf71", "#f2a200", "#f0524f"


def _level(v, warn, bad):
    return RED if v >= bad else (YELLOW if v >= warn else GREEN)


class StatCard(tk.Frame):
    def __init__(self, master, app, title):
        p = app.pal
        super().__init__(master, bg=p["tile"], padx=12, pady=8)
        ui.card(self)
        self.title = tk.Label(self, text=title, bg=p["tile"], fg=p["mut"], font=app.f_small, anchor="w")
        self.title.pack(fill="x")
        self.value = tk.Label(self, text="…", bg=p["tile"], fg=p["fg"], font=app.f_title, anchor="w")
        self.value.pack(fill="x")
        self.sub = tk.Label(self, text="", bg=p["tile"], fg=p["mut"], font=app.f_small, anchor="w")
        self.sub.pack(fill="x")
        self.spark = Spark(self, p, height=90 if app.tall() else 40)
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
            c.grid(row=i // 2, column=i % 2, sticky="nsew", padx=(0, 3) if i % 2 == 0 else (3, 0), pady=3)
            self.cards[key] = c
        grid.columnconfigure(0, weight=1, uniform="c")
        grid.columnconfigure(1, weight=1, uniform="c")
        self.info = tk.Label(f, text="", bg=p["bg"], fg=p["mut"], font=app.f_small, anchor="w", justify="left",
                             wraplength=app.wrap(600))
        self.info.pack(fill="x", padx=6, pady=(6, 0))
        self.warn = tk.Label(f, text="", bg=p["bg"], fg=RED, font=app.f_bold, anchor="w", justify="left", wraplength=app.wrap(600))
        # cooling fan: shown only when one is found
        self.fan_box = tk.Frame(f, bg=p["bg"])
        self.fan_box.pack(fill="x", pady=(6, 0))
        self.fan_lbl = None
        self.fan_rpm = None
        self._fan_job = None
        if getattr(app, "_monitor_seen", None):
            app.no_wait()
        if getattr(app, "_fan_seen", None):
            self._fan_show(app._fan_seen)
        app.bg(self._fan_status, self._fan_show)
        from . import cool
        if app.preview or cool.settings():       # (other desktops have nothing that pauses)
            SwitchRow(f, p, "Keep cool", cool.what(), app.s["keep_cool"],
                      lambda v: (app.s.set("keep_cool", v), app.apply_cool()), font=app.f_bold,
                      small=app.f_small).pack(fill="x", pady=(8, 0))
        self.adv = None
        Expander(f, p, "Advanced", self._advanced, font=app.f_bold, small=app.f_small,
                 sub="cores, clock, network, processes").pack(fill="x", pady=(8, 10))
        self.sampler = None
        if getattr(app, "_monitor_seen", None):      # the last values, until there are new ones
            self._values(app._monitor_seen)
        app.bg(lambda: (app.monitor.sampler(), app.monitor.throttled()), self._started)

    def alive(self):
        return self.app._page_token is self.token and self.area.winfo_exists()

    def _battery(self):
        """Battery line for the info text (read at most every 10 s; it changes slowly)."""
        import time as _t
        if self.app.preview:
            return {"percent": 76, "status": "Discharging", "minutes": 142}
        if _t.monotonic() - getattr(self, "_bat_at", 0) > 10:
            from .sysinfo import battery_details
            self._bat_at, self._bat = _t.monotonic(), battery_details()
        return getattr(self, "_bat", None)

    # ---------------- fan
    def _fan_status(self):
        from . import fan
        if self.app.preview:
            return {"present": True, "rpm": 2950, "level": 1, "max": 4, "percent": 29,
                    "profile": getattr(self.app, "_preview_fan", "auto")}
        return fan.status()

    def _fan_show(self, st):
        from . import fan
        if not self.alive() or not isinstance(st, dict) or not st.get("present"):
            return
        app, p = self.app, self.app.pal
        app._fan_seen = st
        if self.fan_lbl is None:
            app.replace(self.area, lambda: self._fan_card(st))
        if self.fan_lbl is not None and self.fan_lbl.winfo_exists():
            self.fan_lbl.configure(text=fan.describe(st))
        self.fan_rpm = st.get("rpm")
        if self._fan_job:                      # one timer, also when the card was drawn again meanwhile
            app.root.after_cancel(self._fan_job)
        self._fan_job = app.root.after(2000, self._fan_tick)

    def _fan_card(self, st):
        from . import fan
        from .ui import Segmented
        app, p = self.app, self.app.pal
        if self.fan_lbl is None:
            card = ui.card(tk.Frame(self.fan_box, bg=p["tile"], padx=12, pady=8))
            card.pack(fill="x")
            top = tk.Frame(card, bg=p["tile"])
            top.pack(fill="x")
            cv = tk.Canvas(top, width=30, height=30, bg=p["tile"], highlightthickness=0)
            from .ui import draw_icon
            draw_icon(cv, "fan", 1, 1, 28, p["mut"])
            cv.pack(side="left", padx=(0, 8))
            self.fan_lbl = tk.Label(top, text="", bg=p["tile"], fg=p["fg"], font=app.f_bold, anchor="w")
            self.fan_lbl.pack(side="left", fill="x", expand=True)
            Segmented(card, p, fan.LABELS, st["profile"] if st["profile"] in dict(fan.LABELS) else "auto",
                      self._fan_set, font=app.f_small, height=46).pack(fill="x", pady=(6, 0))
            tk.Label(card, text="Automatic is the normal setting. Quiet starts the fan later, Cool earlier. "
                                "Takes full effect after a restart.",
                     bg=p["tile"], fg=p["mut"], font=app.f_small, anchor="w", justify="left",
                     wraplength=app.wrap(560)).pack(fill="x", pady=(4, 0))
            self.fan_lbl.configure(text=fan.describe(st))

    def _fan_tick(self):
        self._fan_job = None
        if not self.alive():
            return
        if self.app.is_away():                 # nobody looks: read nothing
            self._fan_job = self.app.root.after(2000, self._fan_tick)
            return
        self.app.bg(self._fan_status, self._fan_show)

    def _fan_set(self, profile):
        from . import fan
        app = self.app
        name = dict(fan.LABELS)[profile]
        if app.preview:
            app._preview_fan = profile
            app.toast(f"Preview: fan profile {name}")
            return
        script = fan.profile_script(profile)

        def redraw():                          # back to what config.txt really says
            if self.alive():
                for w in self.fan_box.winfo_children():
                    w.destroy()
                self.fan_lbl = None
                app.bg(self._fan_status, self._fan_show)
        if not script:
            app.toast("No config.txt found: fan profiles need a Raspberry Pi")
            redraw()
            return

        def done(rc, out):
            app.toast(f"Fan: {name} (fully after a restart)" if rc == 0 else out.strip()[-100:])
            if rc != 0:
                redraw()
        app.as_root("change the fan profile", script, done, on_cancel=redraw)

    def _started(self, res):
        if not self.alive():
            return
        self.sampler, thr = res
        if thr:
            self.warn.configure(text="Power/heat: " + "; ".join(thr) +
                                ". Use a stronger power supply or improve cooling.")
            self.warn.pack(fill="x", padx=6, after=self.info)        # (without a warning it takes no room)
        self._tick()

    def _tick(self):
        if not self.alive():
            return
        if self.app.is_away():                 # screen saver, or another app in front: rest
            self.app.root.after(2000, self._tick)
            return
        self.app.bg(self.sampler.sample, self._show)

    def _show(self, s):
        if not self.alive():
            return
        if not isinstance(s, dict):          # one failed reading: try again next second
            self.app.root.after(self.INTERVAL, self._tick)
            return
        self.app._monitor_seen = s
        self._values(s)
        self.app.root.after(self.INTERVAL, self._tick)

    def _values(self, s):
        c = self.cards
        c["cpu"].update(f"{s['cpu']:.0f} %", f"{s['freq']:.0f} MHz" if s.get("freq") else "", s["cpu"] / 100,
                        _level(s["cpu"], 70, 90))
        t = s.get("temp")
        if t is None:
            c["temp"].update("–", "no sensor", 0, self.app.pal["mut"])
        else:
            note = "throttles at 80 °C" if t >= 70 else "fine"
            fan_rpm = getattr(self, "fan_rpm", None)
            if fan_rpm is not None:
                note = ("fan off" if fan_rpm == 0 else f"fan {fan_rpm} rpm") + (" · hot" if t >= 70 else "")
            c["temp"].update(f"{t:.0f} °C", note, (t - 30) / 55, _level(t, 70, 80))
        m = s["mem"]
        mf = m["used"] / m["total"] if m["total"] else 0
        c["mem"].update(f"{mf * 100:.0f} %", f"{human_bytes(m['used'])} of {human_bytes(m['total'])}", mf, _level(mf * 100, 80, 92))
        d = s["disk"]
        free = d.get("free", d["total"] - d["used"])
        df = d["used"] / max(1, d["used"] + free)
        c["disk"].update(f"{df * 100:.0f} %", f"{human_bytes(free)} free", df, _level(df * 100, 85, 95))
        text = f"Running for {human_duration(s.get('uptime'))}"
        bat = self._battery()
        if bat and bat.get("percent") is not None:
            text += f"\nBattery {bat['percent']} % · {bat['status'].lower()}"
            if bat.get("minutes"):
                h, m = divmod(bat["minutes"], 60)
                text += f" · about {h} h {m:02d} min " + ("until full" if bat["status"] == "Charging" else "left")
        self.info.configure(text=text)
        if self.adv and self.adv["frame"].winfo_exists():
            if self.adv["frame"].winfo_viewable():
                self._adv_update(s)
            else:
                self.adv["n"] = 4              # drawer closed: the processes are read again when it opens

    # ---------------- advanced
    def _advanced(self, body):
        app, p = self.app, self.app.pal
        fr = tk.Frame(body, bg=p["bg"])
        fr.pack(fill="x")
        app._section(fr, "CPU cores")
        cores = tk.Canvas(fr, height=70, bg=p["tile"], highlightthickness=0)
        cores.pack(fill="x")
        load = tk.Label(fr, text="", bg=p["bg"], fg=p["mut"], font=app.f_small, anchor="w")
        load.pack(fill="x", padx=4, pady=(4, 0))
        app._section(fr, "Network (all interfaces)")
        netl = tk.Label(fr, text="…", bg=p["tile"], fg=p["fg"], font=app.f_body, anchor="w", padx=12, pady=8)
        netl.pack(fill="x")
        app._section(fr, "Top processes (tap to end one)")
        procs = tk.Frame(fr, bg=p["bg"])
        procs.pack(fill="x")
        self.adv = {"frame": fr, "cores": cores, "load": load, "net": netl, "procs": procs, "rows": [], "n": 0}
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
            cv.create_text(x + bw / 2, h - 10, text=f"core {i}  {v:.0f}%" if bw > 78 else f"{v:.0f}%" if bw > 34 else "", fill=p["mut"], font=self.app.f_small)
        if s.get("load"):
            self.adv["load"].configure(text="Load over 1, 5 and 15 min: " + "  ".join(f"{v:.2f}" for v in s["load"]))
        self.adv["net"].configure(text=f"down {human_bytes(s['rx'])}/s   ·   up {human_bytes(s['tx'])}/s")
        self.adv["n"] += 1
        if self.adv["n"] % 5 == 0:
            self._load_procs()

    def _load_procs(self):
        self.app.bg(lambda: self.app.monitor.top_processes(12 if self.app.tall() else 6), self._show_procs)

    def _show_procs(self, procs):
        if not self.adv or not self.adv["procs"].winfo_exists() or not isinstance(procs, list):
            return
        app, p = self.app, self.app.pal
        holder, rows = self.adv["procs"], self.adv["rows"]
        if any(r.pressed or r is Pressable.last_tap for r in rows):
            return                             # a finger is on one: it must not become another process
        # the rows stay and only change their text: the keyboard highlight and taps survive that
        for r in rows[len(procs):]:
            r.destroy()
        del rows[len(procs):]
        for i, pr in enumerate(procs):
            if i == len(rows):
                rows.append(Row(holder, p, "", icon="sys", font=app.f_bold, small=app.f_small, height=56, width=500))
                rows[i].pack(fill="x")
            r = rows[i]
            r.title, r.sub = pr["name"], f"pid {pr['pid']} · {pr['user']} · mem {pr['mem']:.1f}%"
            r.right_text = f"{pr['cpu']:.0f}% cpu"
            r.command = lambda pr=pr: self._end(pr)
            r.redraw()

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
    touched = False

    def __init__(self, app):
        from .ui import Segmented, Slider, SwitchRow  # noqa: F401 (used in render)
        self.app = app
        app.header("Display")
        self.area = app.scroll()
        self.token = object()
        app._page_token = self.token
        from .pages_conn import _loading
        seen = getattr(app, "_display_seen", None)       # as it was the last time, until it has been read again
        if seen:
            app.no_wait()
            self._loaded(seen)
        else:
            _loading(app, self.area.inner, "Reading display settings…")
        scr = app.screen
        from . import hz
        app.bg(lambda: (scr.status(app.s["bright_method"]), scr.rotation(), scr.blanking(), None if app.preview else hz.status()), self._loaded)

    def alive(self):
        return self.app._page_token is self.token and self.area.winfo_exists()

    def _loaded(self, res):
        if not self.alive() or not isinstance(res, tuple) or len(res) != 4:
            return
        if self.touched:                                 # changed here before this was read: what the finger does counts, and its slider is not taken away
            return
        if res == getattr(self, "seen", None):
            return
        self.bri, self.rot, self.blank, self.hz = self.seen = self.app._display_seen = res
        self.can_lock = self.app.can_check_password()
        self.app.replace(self.area, self.render)

    def render(self):
        from .ui import Segmented, Slider, SwitchRow
        app, p = self.app, self.app.pal
        f = self.area.inner
        for w in f.winfo_children():
            w.destroy()
        app._section(f, "Brightness")
        if self.bri["mode"]:
            box = ui.card(tk.Frame(f, bg=p["tile"], padx=10, pady=4))
            box.pack(fill="x")
            Slider(box, p, self.bri["value"], self._bright, height=52, bg=p["tile"]).pack(fill="x")
            how = {"xrandr": "Software dimming (xrandr)", "own": "Tapdeck (the light behind the screen stays as it is)",
                   "soft": "Soft Brightness Plus (GNOME extension)", "kscreen": "KDE screen brightness",
                   "ddc": "Monitor brightness over DDC/CI"}.get(self.bri["mode"], self.bri["mode"])
            if self.bri["mode"] != "backlight":
                tk.Label(f, text="Dimmed by: " + how, bg=p["bg"], fg=p["mut"], font=app.f_small, anchor="w").pack(fill="x", padx=4)
        else:
            tk.Label(f, text=self.bri["detail"] + "." if self.bri.get("login") else "Not adjustable: " + self.bri["detail"] + ("." if not startup.on_gnome() else
                             ". Tapdeck can dim it itself: switch on “Block the desktop's edge swipes” (System → Startup → Advanced), then log out and in once."), bg=p["bg"], fg=p["mut"], font=app.f_small,
                     anchor="w", justify="left", wraplength=app.wrap(580)).pack(fill="x", padx=4)
        from . import sense
        self.sense = sense.status() or {}                # (None on every computer but PocketTerm OS)
        if self.sense.get("can_light") and self.bri["mode"] == "backlight":
            SwitchRow(f, p, "Follow the light", "brighter in the sun, darker at night. When it is not right, pull the slider: it remembers that", self.sense["light"],
                      lambda v: self._sense("light", v), font=app.f_bold, small=app.f_small).pack(fill="x", pady=(6, 0))
        if self.sense and self.rot["how"] == "xrandr":
            app._section(f, "Rotation")
            if self.sense["can_turn"]:
                SwitchRow(f, p, "Auto-rotate", "the picture turns with the phone. Off: a small button appears when you turn it", self.sense["turn"],
                          lambda v: self._sense("turn", v), font=app.f_bold, small=app.f_small).pack(fill="x", pady=(0, 6))
            self._ways(f)
        if self.hz:
            app._section(f, "Pictures per second")
            self.hz_seg = Segmented(f, p, [(r, f"{float(r):.0f} Hz") for r in self.hz["rates"]], self.hz["now"], self._hz, font=app.f_small, height=48)
            self.hz_seg.pack(fill="x")
            tk.Label(f, text="More looks smoother, fewer save battery. The power modes decide themselves: power saver takes the fewest, performance the most."
                     if shutil.which("ptos-hz") else "More looks smoother, fewer save battery.", bg=p["bg"], fg=p["mut"], font=app.f_small,
                     anchor="w", justify="left", wraplength=app.wrap(580)).pack(fill="x", padx=4, pady=(4, 0))
        from .cover import SAVER_OPTS
        app._section(f, "Screen saver (clock, then screen off)")

        def saver(v):
            app.s.set("saver_secs", v)
            self._adv_open = False

            def shown(st):                       # the desktop's own timer is back: read it again
                if self.alive():
                    if isinstance(st, dict) and "supported" in st:
                        self.blank = st
                    self.render()
            if v:
                app.apply_saver()
                app.root.after(250, lambda: self.alive() and self.render())
            else:
                app.apply_saver(lambda _r: app.bg(app.screen.blanking, shown))
        Segmented(f, p, SAVER_OPTS, app.s["saver_secs"], saver, font=app.f_small, height=48).pack(fill="x")
        ask = SwitchRow(f, p, "Ask for the password afterwards", "your login password, after more than 5 seconds"
                        if self.can_lock else "not possible: this account has no password to ask for",
                        app.s["saver_lock"] and self.can_lock, lambda v: app.s.set("saver_lock", v), font=app.f_bold,
                        small=app.f_small)
        ask.pack(fill="x", pady=(4, 0))
        ask.switch.disabled = not self.can_lock
        own = app.s["saver_secs"] > 0                    # then the desktop's own timers are off
        if self.blank["supported"] and not own:
            tk.Frame(f, bg=p["bg"], height=8).pack()
            SwitchRow(f, p, "Keep screen on", "until you log out", self.blank["seconds"] == 0,
                      lambda v: self._blank(0 if v else (app.s["blank_secs"] or 600)),
                      font=app.f_bold, small=app.f_small).pack(fill="x")
        elif not own:
            tk.Label(f, text="With Never, the desktop's own screen saver and screen-off time apply.", bg=p["bg"],
                     fg=p["mut"], font=app.f_small, anchor="w", justify="left", wraplength=app.wrap(580)
                     ).pack(fill="x", padx=4, pady=(6, 0))

        def adv(body):
            from .screen import METHOD_LABELS
            app._section(body, "Brightness control")
            Segmented(body, p, METHOD_LABELS[:4], app.s["bright_method"] if app.s["bright_method"] in
                      dict(METHOD_LABELS[:4]) else None, self._method, font=app.f_small, height=48).pack(fill="x")
            Segmented(body, p, METHOD_LABELS[4:], app.s["bright_method"] if app.s["bright_method"] in
                      dict(METHOD_LABELS[4:]) else None, self._method, font=app.f_small, height=48).pack(fill="x", pady=(4, 0))
            tk.Label(body, text="If the slider does nothing, try Tapdeck or another one. "
                                "Unavailable ones fall back to Automatic.", bg=p["bg"], fg=p["mut"], font=app.f_small,
                     anchor="w", justify="left", wraplength=app.wrap(580)).pack(fill="x", padx=4, pady=(4, 0))
            if not self.sense:
                app._section(body, "Rotation" + ("" if self.rot["how"] else " (not supported in this session)"))
            if self.rot["how"] and not self.sense:
                self._ways(body)
                tk.Label(body, text=f"Output {self.rot['output']} · the touchscreen is turned with it. A wrong choice "
                                    f"turns back by itself after {self.REVERT_S} s.", bg=p["bg"], fg=p["mut"],
                         font=app.f_small, anchor="w", justify="left", wraplength=app.wrap(580)).pack(fill="x", padx=4, pady=(4, 0))
            if self.blank["supported"] and not own:
                app._section(body, "Turn the screen off after (until you log out)")
                cur = self.blank["seconds"] if self.blank["seconds"] in dict(BLANK_OPTS) else None
                Segmented(body, p, BLANK_OPTS, cur, lambda v: (app.s.set("blank_secs", v), self._blank(v)),
                          font=app.f_small, height=50).pack(fill="x")
            tk.Frame(body, bg=p["bg"], height=10).pack()
        tk.Frame(f, bg=p["bg"], height=8).pack()
        self.adv = Expander(f, p, "Advanced", adv, font=app.f_bold, small=app.f_small,
                            sub="brightness control, " + ("" if self.sense else "rotation, ") + "screen-off timer", open_=getattr(self, "_adv_open", False))
        self.adv.pack(fill="x")

    sense = {}

    def _ways(self, where):
        from .ui import Segmented
        self.rot_seg = Segmented(where, self.app.pal, ROT_LABELS, self.rot["value"], self._rotate, font=self.app.f_small, height=50)
        self.rot_seg.pack(fill="x")

    def _sense(self, what, on):
        """The switches of PocketTerm OS' own program"""
        from . import sense
        app = self.app

        def done(res):
            if isinstance(res, tuple) and not res[0]:
                app.toast((res[1] or "This did not work").strip()[-100:])
                self._again()
            elif on:                                     # it is another brightness, or another way, in a moment
                app.root.after(1600, self._read_again)
        app.bg(lambda: sense.switch(what, on), done)

    def _read_again(self):
        """What the picture and the light are like by now"""
        app = self.app

        def known(res):
            if self.alive() and isinstance(res, tuple) and len(res) == 2 and app.overlay is None and res != (self.bri, self.rot):
                self.bri, self.rot = res
                self._again()
        if self.alive():
            app.bg(lambda: (app.screen.status(app.s["bright_method"]), app.screen.rotation()), known)

    def _again(self):
        """Draw the page again, with the drawer as it is."""
        if self.alive():
            self._adv_open = self.adv.is_open
            self.render()

    def _hz(self, rate):
        from . import hz
        app, self.touched = self.app, True

        def done(res):
            if not self.alive() or not self.hz_seg.winfo_exists():
                return
            now = res[1] if isinstance(res, tuple) else None
            if now:
                self.hz = now
                self.hz_seg.set_value(now["now"])        # what it really is: a power mode may have the last word
            app.toast("Screen: " + f"{float(self.hz['now']):.0f} Hz" if res[0][0] else (res[0][1] or "This did not work")[:100])
        app.bg(lambda: (hz.choose(self.hz, rate), hz.status()), done)

    def _method(self, m):
        app = self.app
        self.touched = True
        app.s.set("bright_method", m)
        self._adv_open = True                 # stay in the drawer after the page redraws
        scr = app.screen

        def done(st):
            if not self.alive() or not isinstance(st, dict):
                return
            self.bri = st
            if m != "auto" and st["mode"] != m:
                from .screen import METHOD_LABELS
                app.toast(f"{dict(METHOD_LABELS)[m]} is not available here; using {st['mode'] or 'none'}")
            self.render()
        before = self.bri["mode"]

        def look():
            st = scr.status(m)
            if before in ("xrandr", "soft") and st["mode"] != before:      # what it darkened would stay dark
                scr.set_level(before, 1.0)
            if st["mode"] != "own" and app.s["dim"] < 1:         # another way from now on: ours must not stay on top of it
                scr.set_level("own", 1.0)
                app.root.after(0, lambda: app.s.set("dim", 1.0))
            return st
        app.bg(look, done)

    def _bright(self, v, final):
        import time
        self.touched = True
        self.bri["value"] = v                    # the page may be drawn again before it is read anew
        now = time.monotonic()
        if not final and now - getattr(self, "_last", 0) < 0.12:
            return
        self._last = now
        app = self.app

        def real(msg=""):                        # it did not work: say so, and show how bright it really is
            if msg.strip():
                app.toast(msg.strip()[-100:])

            def known(st):
                if isinstance(st, dict) and self.alive():
                    self.bri = st
                    self._again()
            app.bg(lambda: app.screen.status(app.s["bright_method"]), known)

        def done(res):
            ok, msg, script = res
            if not ok and script and final:
                app.as_root("change the screen brightness", script, lambda rc, out: rc and
                            real(out or "Could not change the brightness"), on_cancel=real)
            elif not ok and final:
                real(str(msg or "") or "Could not change the brightness")
            elif final and mode == "own":
                app.s.set("dim", round(v, 3))    # (the extension begins with it after the next login)
        mode = self.bri["mode"]
        app.bg(lambda: app.screen.set_level(mode, v), done)

    def _blank(self, secs):
        app, self.touched = self.app, True

        def done(res):
            if res[0]:
                self.blank["seconds"] = secs
                app.toast("Screen stays on" if secs == 0 else f"Screen turns off after {secs // 60} min")
            else:
                app.toast(str(res[1])[:100])
            self._again()                        # the switch and the times above show the same thing
        app.bg(lambda: app.screen.set_blanking(secs), done)

    def _rotate(self, value):
        app, self.touched = self.app, True
        old = self.rot["value"]
        if getattr(self, "_turning", None):      # one at a time: a second tap would turn it back by itself
            self.rot_seg.set_value(self._turning)
            return
        if value == old:
            return
        self._turning = value

        def applied(res):
            self._turning = None
            ok, msg = res[0], str(res[1])
            if not ok:
                app.toast(msg[:100] or "Rotation failed")
                if self.alive() and self.rot_seg.winfo_exists():
                    self.rot_seg.set_value(old)      # still the old one
                return
            self.rot["value"] = value
            self._ask_keep(old)
        app.bg(lambda: app.screen.set_rotation(self.rot, value), applied)

    def _ask_keep(self, old):
        app = self.app
        left = {"n": self.REVERT_S}
        self._keep = False
        app.confirm("Keep this rotation?", f"Turning back in {left['n']} s…", "Keep", lambda: self._kept())
        ov = app.overlay
        msg = [w for w in app.overlay.winfo_children()[-1].winfo_children() if isinstance(w, tk.Label)][1]
        self._revert_old = old

        def tick():
            if self._keep:
                return
            if app.overlay is not ov:       # Cancel or Back, or another window took its place
                self._revert()
                return
            left["n"] -= 1
            if left["n"] <= 0:
                app.close_overlay()
                self._revert()
                return
            msg.configure(text=f"Turning back in {left['n']} s…")
            app.root.after(1000, tick)
        app.root.after(1000, tick)

    def _kept(self):
        self._keep = True
        if self.rot["how"] == "xrandr" and not self.app.preview:   # X11 forgets it at logout: set again at start (restore_rotation)
            self.app.s.set("rotation", self.rot["value"])
            if self.sense:                               # there ptos-sense puts it back at the start, before anybody sees it
                from . import sense
                self.app.bg(sense.keep)
        self.app.toast("Rotation kept")

    def _revert(self):
        app, old = self.app, self._revert_old
        self._turning = old

        def back():
            """(did it work, message, how the picture stands now)"""
            now = app.screen.rotation()["value"] if self.sense else self.rot["value"]
            if now != self.rot["value"]:                 # Auto-rotate has turned it meanwhile, the way the phone is held: that is right then
                return True, "", now
            return (*app.screen.set_rotation(self.rot, old), old)

        def done(res):
            self._turning = None
            if res[0]:
                self.rot["value"] = res[2]
                app.toast("Rotation turned back")
            else:
                app.toast(str(res[1])[:100] or "Turning back failed")
            if self.alive():
                self.render()
        app.bg(back, done)


def restore_rotation(app):
    """X11 forgets a rotation when the session ends: put the one that was kept back after start."""
    from . import sense
    want = app.s["rotation"]
    if app.preview or not want or sense.there():
        return

    def work():
        info = app.screen.rotation()
        if info["how"] != "xrandr" or info["value"] == want:
            return False, ""
        return app.screen.set_rotation(info, want)

    def done(res):
        if res[0]:
            app._geometry()                    # the screen has other sides now
        elif res[1]:
            app.toast("Rotation: " + str(res[1])[:100])
    app.bg(work, done)
