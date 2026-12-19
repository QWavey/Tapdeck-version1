"""Quick settings: tap the status bar and this panel slides down from the top.
Big Wi-Fi and Bluetooth toggles, brightness, and shortcuts. Tap outside to close."""
import time
import tkinter as tk

from . import anim, sound
from .ui import Button, Pressable, Segmented, Slider, draw_icon, round_rect


class QuickToggle(Pressable):
    """Square-ish toggle tile: accent when on, grey when off, pulsing while busy."""

    def __init__(self, master, pal, icon, label, on_tap, font=None, small=None, **kw):
        self.pal, self.icon, self.label, self.font, self.small = pal, icon, label, font, small
        self.on, self.sub, self.busy, self.known = False, "…", False, False
        super().__init__(master, command=on_tap, bg=kw.pop("bg", pal["tile"]), **kw)

    def set(self, on, sub, known=True):
        self.on, self.sub, self.known, self.busy = on, sub, known, False
        self.redraw()

    def set_busy(self):
        self.busy = True
        self._pulse(0)

    def _pulse(self, i):
        if not self.busy or not self.winfo_exists():
            return
        self._phase = i
        self.redraw()
        self._root().after(60, self._pulse, i + 1)

    def draw(self, pressed):
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        base = p["acc"] if self.on else p["tile2"]
        if self.busy:
            import math
            base = anim.mix(base, p["bg"], 0.25 + 0.25 * math.sin(getattr(self, "_phase", 0) / 2.5))
        fill = anim.mix(base, p["bg"], 0.25 * self.press_t)
        fg = p["on_acc"] if self.on else p["fg"]
        mut = p["on_acc"] if self.on else p["mut"]
        round_rect(self, 0, 0, w, h, 16, fill=fill, outline="")
        draw_icon(self, self.icon, 16, (h - 36) / 2, 36, fg)
        self.create_text(66, h * 0.38, text=self.label, anchor="w", fill=fg, font=self.font)
        self.create_text(66, h * 0.68, text=self.sub, anchor="w", fill=mut, font=self.small, width=w - 76)


def open_quick(app, drag=False):
    p = app.pal
    ov = app._open_overlay()
    ov.configure(bg=p["bg"])
    panel = tk.Frame(ov, bg=p["tile"], padx=12, pady=12)
    closing = {"v": False}
    # While the panel slides, results that would add widgets (sliders, mode buttons) wait:
    # re-laying out a moving frame is what made the slide stutter on the Pi.
    moving = {"v": True, "queue": []}

    def when_still(fn):
        def run(*a):
            if moving["v"]:
                moving["queue"].append(lambda: fn(*a))
            else:
                fn(*a)
        return run

    def still():
        moving["v"] = False
        q, moving["queue"] = moving["queue"], []
        for fn in q:
            fn()

    def close():
        if closing["v"] or app.overlay is not ov:
            return
        closing["v"] = True
        h = panel.winfo_height()
        moving["v"] = True
        anim.Animation(panel, 200, lambda t: panel.winfo_exists() and panel.place_configure(y=-h * t),
                       done=app.close_overlay, ease=anim.ease_in_out)

    ov.bind("<ButtonRelease-1>", lambda e: close() if e.widget is ov else None)

    # -- toggles
    row = tk.Frame(panel, bg=p["tile"])
    row.pack(fill="x")
    wifi = QuickToggle(row, p, "wifi", "Wi-Fi", lambda: tap_wifi(), font=app.f_bold, small=app.f_small,
                       width=280, height=86)
    wifi.pack(side="left", expand=True, fill="x", padx=(0, 6))
    bt = QuickToggle(row, p, "bt", "Bluetooth", lambda: tap_bt(), font=app.f_bold, small=app.f_small,
                     width=280, height=86)
    bt.pack(side="left", expand=True, fill="x")
    for t in (wifi, bt):
        t.on_long = None
    wifi.on_long = lambda: (app.close_overlay(), app.go("wifi"))
    bt.on_long = lambda: (app.close_overlay(), app.go("bluetooth"))
    tk.Label(panel, text="Tap to switch · hold for details", bg=p["tile"], fg=p["mut"], font=app.f_small,
             anchor="w").pack(fill="x", pady=(4, 0))

    # -- brightness
    brow = tk.Frame(panel, bg=p["tile"])
    brow.pack(fill="x", pady=(10, 0))
    sun = tk.Canvas(brow, width=40, height=44, bg=p["tile"], highlightthickness=0)
    sun.pack(side="left")
    draw_icon(sun, "sys", 4, 6, 32, p["mut"])
    bnote = tk.Label(brow, text="Reading brightness…", bg=p["tile"], fg=p["mut"], font=app.f_small, anchor="w")
    bnote.pack(side="left", fill="x", expand=True, padx=8)
    state = {"mode": None, "last": 0.0}

    def bright(v, final):
        now = time.monotonic()
        if not final and now - state["last"] < 0.12:
            return
        state["last"] = now

        def done(res):
            ok, msg, script = res
            if not ok and script and final:
                app.as_root("change the screen brightness", script, lambda rc, out: None)
        app.bg(lambda: app.screen.set_level(state["mode"], v), done)

    # -- volume
    vrow = tk.Frame(panel, bg=p["tile"])
    vrow.pack(fill="x", pady=(6, 0))
    vstate = {"tool": None, "muted": False, "last": 0.0}
    mute_btn = Pressable(vrow, command=lambda: toggle_mute(), width=40, height=44, bg=p["tile"])

    def draw_mute(pressed):
        mute_btn.delete("all")
        draw_icon(mute_btn, "mute" if vstate["muted"] else "speaker", 4, 6, 32,
                  p["acc"] if vstate["muted"] else p["mut"])
    mute_btn.draw = draw_mute
    mute_btn.pack(side="left")
    vnote = tk.Label(vrow, text="Reading volume…", bg=p["tile"], fg=p["mut"], font=app.f_small, anchor="w")
    vnote.pack(side="left", fill="x", expand=True, padx=8)

    def volume(v, final):
        now = time.monotonic()
        if not final and now - vstate["last"] < 0.12:
            return
        vstate["last"] = now
        # once the new volume is set, a short chime lets you hear how loud it is
        app.bg(lambda: app.audio.set_volume(vstate["tool"], v),
               lambda r: (r is not False and not (isinstance(r, tuple) and r and r[0] is False)
                          and not vstate["muted"] and app.s["tap_sound"] != "off" and sound.play(app.s["tap_sound"], "level")))

    def toggle_mute():
        if not vstate["tool"]:
            return
        vstate["muted"] = not vstate["muted"]
        mute_btn.redraw()
        app.bg(lambda: app.audio.set_muted(vstate["tool"], vstate["muted"]))

    # -- performance mode
    prow = tk.Frame(panel, bg=p["tile"])
    prow.pack(fill="x", pady=(8, 0))
    pstate = {"how": None}

    def set_perf(mode):
        def done(res):
            ok, msg, script = res
            if not ok and script:
                app.as_root("change the performance mode", script,
                            lambda rc, o: app.toast(("Mode: " + dict(perf.MODES)[mode]) if rc == 0 else o[-90:]))
            else:
                app.toast(("Mode: " + dict(perf.MODES)[mode]) if ok else msg[:90])
        if app.preview:
            app.toast("Preview: mode " + dict(perf.MODES)[mode])
            return
        app.bg(lambda: perf.set_mode(pstate["how"], mode), done)

    def show_perf(st):
        if not prow.winfo_exists() or not isinstance(st, dict) or not st.get("how"):
            return
        pstate["how"] = st["how"]
        Segmented(prow, p, perf.MODES, st["mode"], set_perf, font=app.f_small, height=44).pack(fill="x")
    from . import perf
    if app.preview:
        show_perf({"how": "ppd", "mode": "balanced"})
    else:
        app.bg(perf.status, when_still(show_perf))

    # -- shortcuts
    sc = tk.Frame(panel, bg=p["tile"])
    sc.pack(fill="x", pady=(12, 0))
    shortcuts = [("update", "Update", lambda: app.go("update")), ("term", "Terminal", app.open_terminal),
                 ("image", "Display", lambda: app.go("display")), ("power", "Power", lambda: app.go("sys_power"))]
    for i, (icon, label, fn) in enumerate(shortcuts):
        Button(sc, p, label, icon=icon, command=lambda fn=fn: (app.close_overlay(), fn()), font=app.f_small,
               height=56, width=120, bg=p["tile"]).pack(side="left", expand=True, fill="x", padx=(0 if i == 0 else 6, 0))
    row2 = tk.Frame(panel, bg=p["tile"])
    row2.pack(fill="x", pady=(8, 0))
    Button(row2, p, "Screenshot", icon="image", command=app.take_screenshot, font=app.f_small, height=50,
           width=200, bg=p["tile"]).pack(side="left", expand=True, fill="x")
    Button(row2, p, "Restart Tapdeck", icon="refresh", font=app.f_small, height=50, width=200, bg=p["tile"],
           command=lambda: (app.close_overlay(), app.confirm(
               "Restart Tapdeck?", "Use this when Tapdeck is slow or stuck (also: Ctrl+Alt+R). "
               "Programs in Tapdeck terminal tabs are closed.", "Restart", app._restart))).pack(
        side="left", expand=True, fill="x", padx=(6, 0))
    grip = tk.Canvas(panel, height=18, bg=p["tile"], highlightthickness=0)
    grip.pack(fill="x", pady=(10, 0))
    grip.bind("<Configure>", lambda e: (grip.delete("all"), round_rect(grip, e.width / 2 - 28, 6, e.width / 2 + 28, 12, 3,
                                                                          fill=p["mut"], outline="")))
    grip.bind("<ButtonRelease-1>", lambda e: close())

    panel.place(x=0, y=0, relwidth=1)
    panel.update_idletasks()
    h = panel.winfo_reqheight()
    panel.place_configure(y=-h)
    if not drag:
        anim.Animation(panel, 260, lambda t: panel.winfo_exists() and panel.place_configure(y=round(-h * (1 - t))),
                       done=still)

    def follow(dy):
        """While the finger drags down from the status bar, the panel moves with it."""
        if panel.winfo_exists():
            panel.place_configure(y=min(0, -h + max(0, dy)))

    def settle(dy, velocity=0.0):
        """Finger lifted: open if pulled far or fast enough, otherwise slide back up."""
        if not panel.winfo_exists():
            return
        y0 = min(0, -h + max(0, dy))
        if dy > h * 0.33 or velocity > 0.6:
            anim.Animation(panel, 180, lambda t: panel.winfo_exists() and panel.place_configure(y=round(y0 * (1 - t))),
                           done=still)
        else:
            closing["v"] = True
            anim.Animation(panel, 160, lambda t: panel.winfo_exists() and panel.place_configure(y=y0 + (-h - y0) * t),
                           done=app.close_overlay)
    ctl = {"follow": follow, "settle": settle, "close": close, "ov": ov}
    app.quick_ctl = ctl

    # -- live state
    def load():
        res = {}
        try:
            st = app.net.status()
            res["wifi"] = (st.get("radio"), next((w["connection"] for w in st["wifi"] if w["connection"]), None),
                           st.get("nm"))
        except Exception:
            res["wifi"] = (None, None, False)
        try:
            b = app.bt.status()
            res["bt"] = (b.get("powered"), b.get("controller"), b.get("available"))
        except Exception:
            res["bt"] = (None, None, False)
        try:
            res["audio"] = app.audio.status()
        except Exception:
            res["audio"] = {"tool": None, "volume": 0, "muted": False}
        try:
            res["screen"] = app.screen.status(app.s["bright_method"])
        except Exception:
            res["screen"] = {"mode": None, "value": 1.0, "detail": "unavailable"}
        return res

    def show(res):
        if not panel.winfo_exists():
            return
        on, ssid, nm = res["wifi"]
        wifi.set(bool(on), (ssid or "on, not connected") if on else ("off" if nm else "NetworkManager missing"), nm)
        bon, ctrl, avail = res["bt"]
        bt.set(bool(bon), ("on" if bon else "off") if ctrl else ("no adapter" if avail else "bluez missing"),
               bool(ctrl))
        au = res["audio"]
        vstate.update(tool=au["tool"], muted=au["muted"])
        mute_btn.redraw()
        if au["tool"]:
            if vnote.winfo_exists():
                vnote.destroy()
                Slider(vrow, p, au["volume"], volume, height=44, bg=p["tile"]).pack(side="left", fill="x", expand=True, padx=8)
        elif vnote.winfo_exists():
            vnote.configure(text="Volume: no audio control found")
        scr = res["screen"]
        state["mode"] = scr["mode"]
        if scr["mode"]:
            if state.get("slider") is None:
                bnote.destroy()
                state["slider"] = Slider(brow, p, scr["value"], bright, height=44, bg=p["tile"])
                state["slider"].pack(side="left", fill="x", expand=True, padx=8)
        elif bnote.winfo_exists():
            bnote.configure(text="Brightness: " + scr["detail"])

    def tap_wifi():
        if wifi.busy:
            return
        if not wifi.known:
            app.go("wifi")
            app.close_overlay()
            return
        target = not wifi.on
        wifi.set_busy()

        def done(res):
            ok, out, needs_root = res
            if not ok and needs_root:
                app.as_root("switch Wi-Fi", f"nmcli radio wifi {'on' if target else 'off'}",
                            lambda rc, o: app.bg(load, show))
                return
            app.bg(load, show)
        app.bg(lambda: app.net.set_radio(target), done)

    def tap_bt():
        if bt.busy:
            return
        if not bt.known:
            app.go("bluetooth")
            app.close_overlay()
            return
        target = not bt.on
        bt.set_busy()

        def done(res):
            ok, out, needs_root = res
            if not ok and needs_root:
                script = ("rfkill unblock bluetooth; " if target else "") + f"bluetoothctl power {'on' if target else 'off'}"
                app.as_root("switch Bluetooth", script, lambda rc, o: app.bg(load, show))
                return
            app.bg(load, show)
        app.bg(lambda: app.bt.set_power(target), done)

    app.bg(load, when_still(show))
    return ctl
