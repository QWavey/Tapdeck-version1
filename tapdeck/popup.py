"""Floating Wi-Fi and Bluetooth windows: hold the tile in the quick panel (or tap its arrow).

Like on a phone: a small window over whatever is open, to switch on/off, see what is near and join or
leave with one tap. "More settings" opens the full page. The work itself (joining, passwords, asking for
sudo) is the code of the full pages in pages_conn.py; only what is drawn differs."""
import tkinter as tk

from .bt import picture
from . import anim, smooth
from .pages_conn import BluetoothPage, WifiPage, _short_bt, adapters, wifi_icon
from .ui import Button, Pressable, ScrollArea, Segmented, Spinner, Switch, draw_icon, round_rect


class PopRow(Pressable):
    """One network or device: icon, name, state; accent when connected, moving dots while busy."""

    def __init__(self, master, pal, icon, title, sub, command, font, small, hot=False, right="", level=None, **kw):
        self.pal, self.icon, self.title, self.sub, self.font, self.small = pal, icon, title, sub, font, small
        self.hot, self.right, self.level = hot, right, level
        line = lambda f: master.tk.call("font", "metrics", f, "-linespace")
        super().__init__(master, command=command, height=max(52, line(font) + line(small) + 10), width=300,
                         bg=master["bg"], **kw)

    def draw(self, pressed):
        from .quick import clip_text
        p = self.pal
        w, h = self.winfo_width(), self.winfo_height()
        base = anim.mix(p["tile"], p["acc"], 0.22) if self.hot else p["tile"]
        round_rect(self, 0, 2, w, h - 2, 12, fill=anim.mix(base, p["acc"], 0.6 * self.press_t), outline="")
        col = p["ink"] if self.hot else p["mut"]
        if self.level is None:
            draw_icon(self, self.icon, 12, (h - 26) / 2, 26, col)
        else:                                      # four signal bars
            for i in range(4):
                x, top = 13 + i * 7, h / 2 + 11 - (i + 1) * 5.5
                self.create_rectangle(x, top, x + 4, h / 2 + 11, outline="",
                                      fill=col if self.level > i * 25 else anim.mix(p["tile"], p["mut"], 0.35))
        rw = self.tk.call("font", "measure", self.small, self.right) + 16 if self.right else 8
        a, b = (self.tk.call("font", "metrics", f, "-linespace") for f in (self.font, self.small))
        top = (h - a - b) / 2                      # both lines as one block in the middle
        self.create_text(54, top, text=clip_text(self, self.title, self.font, w - 62 - rw), anchor="nw",
                         fill=p["fg"], font=self.font)
        self.create_text(54, top + a, text=clip_text(self, self.sub, self.small, w - 62 - rw), anchor="nw",
                         fill=anim.mix(p["mut"], p["fg"], 0.7) if self.hot else p["mut"], font=self.small)
        if self.right:
            self.create_text(w - 12, h / 2, text=self.right, anchor="e", fill=p["fg"] if self.hot else p["acc"], font=self.small)


class _Popup:
    """The window: title with switch, scrolling list, More settings / Done."""
    icon = title = page = ""

    def _open(self):
        app, p = self.app, self.app.pal
        self.token = object()
        win = self.win = app.open_layer()
        self._replaced = False
        win.bind("<Destroy>", self._gone)
        outer = win
        if app.smooth and anim.ENABLED:
            outer.configure(bg=anim.mix(p["bg"], p["acc"], .55), padx=2, pady=2)
            win = tk.Frame(outer, bg=p["bg"])
            win.pack(fill="both", expand=True)
            win.bind("<Configure>", lambda e: e.widget is win and smooth.rounded(app.root, win, 26))
        else:
            win.configure(bg=p["bg"], highlightthickness=2, highlightbackground=p["acc"], highlightcolor=p["acc"])
        head = tk.Frame(win, bg=p["bg"])
        head.pack(fill="x", padx=14, pady=(10, 6))
        cv = tk.Canvas(head, width=34, height=34, bg=p["bg"], highlightthickness=0)
        draw_icon(cv, self.icon, 1, 1, 32, p["ink"])
        cv.pack(side="left", padx=(0, 10))
        tk.Label(head, text=self.title, bg=p["bg"], fg=p["fg"], font=app.f_title).pack(side="left")
        self.sw = Switch(head, p, False, self._power_switch, bg=p["bg"])
        self.sw.pack(side="right")
        self.spin_box = tk.Frame(head, bg=p["bg"], width=34, height=34)
        self.spin_box.pack(side="right", padx=8)
        foot = tk.Frame(win, bg=p["bg"])
        foot.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        Button(foot, p, "More settings", icon="sliders", font=app.f_bold, height=50, width=200,
               command=self._more).pack(side="left", expand=True, fill="x", padx=(0, 8))
        Button(foot, p, "Done", kind="primary", font=app.f_bold, height=50, width=130,
               command=app.close_layer).pack(side="left")
        self.area = ScrollArea(win, p["bg"])
        self.area.pack(fill="both", expand=True, padx=12)
        place = dict(relx=0.5, rely=0.5, anchor="center", relwidth=0.9, relheight=0.6 if app.tall() else 0.86)
        if app.layer_in(outer, **place):
            return
        win.place(**place)
        anim.Animation(win, 170, lambda t: win.winfo_exists() and win.place_configure(rely=0.5 + 0.12 * (1 - t)))

    def alive(self):
        try:
            return bool(self.win.winfo_exists()) and self.app.overlay is self.win
        except tk.TclError:
            return False

    def _gone(self, e):
        """Closed by you, or did a dialog take the screen? A dialog is there right after this window is
        gone; after Done, Back or a tap beside it there is only the page or the quick panel."""
        app = self.app

        def look():
            ov = app.overlay
            self._replaced = ov is not None and not hasattr(ov, "hide") and not hasattr(ov, "under")
        try:
            app.root.after_idle(look)
        except tk.TclError:
            pass                        # Tapdeck is closing

    def _come_back(self):
        """A password dialog took the screen: show this window again when it is gone (not when you closed
        it yourself while something was still running)."""
        if self._replaced and not self.alive() and self.app.overlay is None and \
                not getattr(self.app, "_closing", False) and self.app.stack == self._stack:
            self._open()
            self.render()

    def _spin(self, on):
        if not self.spin_box.winfo_exists():
            return
        have = self.spin_box.winfo_children()
        if on and not have:
            Spinner(self.spin_box, self.app.pal, 30, bg=self.app.pal["bg"]).pack()
        elif not on:
            for w in have:
                w.destroy()

    def _clear(self):
        for w in self.area.inner.winfo_children():
            w.destroy()
        return self.area.inner

    def _note(self, text):
        p = self.app.pal
        tk.Label(self.area.inner, text=text, bg=p["bg"], fg=p["mut"], font=self.app.f_body, justify="left", anchor="w",
                 wraplength=self.app.wrap(510)).pack(fill="x", pady=12, padx=4)

    def _more(self):
        self.app.close_overlay(animate=False)
        self.app.go(self.page)

    def _tell_panel(self):
        q = getattr(self.app, "_quick", None)
        if q is not None and q.winfo_exists():
            q.refresh("wifi" if self.page == "wifi" else "bt")


class WifiPopup(_Popup, WifiPage):
    icon, title, page = "wifi", "Wi-Fi", "wifi"

    def __init__(self, app):
        self.app = app
        self.st = (getattr(app, "quick_state", None) or {}).get("wifi") or None
        self.nets = getattr(app, "_last_nets", None)      # the last list right away; the scan updates it
        self.scanning, self.busy = True, None
        self._warming = False                             # just switched on: the networks are still to come
        self.iface = getattr(app, "_wifi_iface", None)
        self._stack = list(app.stack)
        self._open()
        self.render()
        self.load(scan=True)

    def _loaded(self, res, quiet=False):
        if not (isinstance(res, tuple) and len(res) == 2 and isinstance(res[0], dict)):
            self.scanning = False
            if self.alive():
                self.render()
            return
        if res[1] is not None:
            self.app._last_nets = res[1]
        super()._loaded(res)

    def render(self):
        app, p, st = self.app, self.app.pal, self.st
        keep = self.area.canvas.canvasy(0)
        scanning = self.scanning or self._warming
        f = self._clear()
        self._spin(scanning or bool(self.busy))
        if st is None:
            self._note("Looking for Wi-Fi…")
            return
        self.sw.set(bool(st.get("radio")), animate=False)
        cur = self.cur()
        if cur is None or not st.get("nm"):
            self._note("No Wi-Fi adapter found." if cur is None else "NetworkManager is not installed.")
            return
        self.iface = app._wifi_iface = cur["name"]
        if not st.get("radio"):
            self._note("Wi-Fi is off. Switch it on to see the networks near you.")
            return
        if len(st["wifi"]) > 1:
            Segmented(f, p, adapters(st["wifi"]), self.iface, self._pick_iface,
                      font=app.f_small, height=38).pack(fill="x", pady=(0, 4))
        if cur["mode"] == "monitor":
            self._note(f"{cur['name']} is in monitor mode. Turn it off under More settings to join a network.")
            return
        if not self.nets:
            self._note("Scanning…" if scanning else "No networks found.")
        for n in self.nets or []:
            here, joining = n["in_use"] and not self.busy, self.busy == n["ssid"]
            state = "Connecting…" if joining else ("Connected" if here else ("Saved" if n["known"] else ""))
            PopRow(f, p, wifi_icon(n), n["ssid"], " · ".join(x for x in (state, n["security"] or "Open") if x),
                   lambda n=n: self._net_tap(n), app.f_bold, app.f_small, hot=here or joining, level=n["signal"],
                   right="Disconnect" if here else "").pack(fill="x")
        self.area.update_idletasks()
        self.area.canvas.yview_moveto(max(0, keep) / max(1, self.area.inner.winfo_reqheight()))

    def _net_tap(self, n):
        if self.busy:
            return
        if n["in_use"]:
            self.busy = " "
            self.render()
            self._nm(self.app.net.disconnect, (self.iface,), ["nmcli", "device", "disconnect", self.iface],
                     ok_msg="Disconnected")
        else:
            self._connect(n)

    def _do_connect(self, ssid, pw, hidden=False, profile=None):
        self.busy = ssid
        self._come_back()
        if self.alive():
            self.render()
        super()._do_connect(ssid, pw, hidden, profile)

    def _connect(self, n, hidden=False):
        self.busy = None
        super()._connect(n, hidden)

    def _after_action(self, ok, msg, scan="list"):
        self.busy = None
        self._warming = self._warming and ok
        if self._warming:            # networks show up a few seconds after switching on
            self.app.root.after(4000, self._second_look)
        self._come_back()
        super()._after_action(ok, msg, scan=scan)
        self._tell_panel()

    def _second_look(self):
        self._warming = False        # also when closed: the same window can open again
        if self.alive():
            self.scanning = True
            self.render()
            self.load(scan=True)

    def _power_switch(self, on):
        self._warming = on
        self._nm(self.app.net.set_radio, (on,), ["nmcli", "radio", "wifi", "on" if on else "off"], busy_switch=self.sw)


class BluetoothPopup(_Popup, BluetoothPage):
    icon, title, page = "bt", "Bluetooth", "bluetooth"

    def __init__(self, app):
        self.app = app
        self.st = (getattr(app, "quick_state", None) or {}).get("bt") or None
        self.devs, self.scanning, self.busy = getattr(app, "_last_devs", None), False, None
        self._stack = list(app.stack)
        self._open()
        self.render()
        self.load()

    def _loaded(self, res, scan=False, quiet=False):
        if isinstance(res, tuple) and len(res) == 2 and isinstance(res[0], dict):
            self.app._last_devs = res[1]
            super()._loaded(res, scan)
            return
        self.scanning = False
        if self.alive():
            self.render()

    def render(self):
        app, p, st = self.app, self.app.pal, self.st
        f = self._clear()
        self._spin(self.scanning or bool(self.busy) or st is None or self.devs is None)
        if st is None:
            self._note("Reading Bluetooth…")
            return
        self.sw.set(bool(st.get("powered")), animate=False)
        if st.get("service") is False:
            self._note("The Bluetooth service is not running.")
            Button(f, p, "Start it", icon="bt", kind="primary", font=app.f_bold, height=52, width=300,
                   command=self._start_service).pack(fill="x")
            return
        if not st.get("available") or not (st.get("controller") or st.get("blocked")):
            self._note("No Bluetooth adapter found." if st.get("available") else "Bluetooth tools are missing (bluez).")
            return
        if not st.get("powered"):
            self._note("Bluetooth is off. Switch it on to use your devices.")
            return
        for d in self.devs or []:
            busy = self.busy == d["mac"]
            state = "Connecting…" if busy else ("Connected" if d["connected"] else ("Paired" if d["paired"] else "New device"))
            PopRow(f, p, picture(d), d["name"], state, lambda d=d: self._dev_tap(d), app.f_bold, app.f_small,
                   hot=d["connected"] or busy,
                   right="Disconnect" if d["connected"] else ("" if d["paired"] or busy else "Pair")).pack(fill="x")
        if self.devs is not None and not self.devs and not self.scanning:
            self._note("No devices yet. Put a device in pairing mode, then look for it.")
        PopRow(f, p, "search", "Looking for devices…" if self.scanning else "Look for new devices",
               "takes about 8 seconds", (lambda: None) if self.scanning else self._scan, app.f_bold,
               app.f_small).pack(fill="x")

    def _dev_tap(self, d):
        if self.busy:
            return
        bt = self.app.bt
        self.busy = d["mac"]
        self.render()
        if d["connected"]:
            self._act(bt.disconnect, (d["mac"],), f"{d['name']} disconnected")
        elif d["paired"]:
            self._act(bt.connect, (d["mac"],), f"{d['name']} connected")
        else:
            self._pair(d)

    def load(self, scan=False):
        self.busy = None
        self._come_back()
        super().load(scan)

    def _look_again(self):
        self.load()                  # a password dialog may have taken the screen
        self._tell_panel()

    def _act(self, fn, args, ok_msg, switch=None):
        """Like the page, but the list also comes back when something failed."""
        app = self.app

        def done(res):
            ok, out, needs_root = res
            if switch and switch.winfo_exists():
                switch.set_busy(False)
            if not ok and needs_root and fn == app.bt.set_power:
                on = args[0]
                script = ("rfkill unblock bluetooth; " if on else "") + f"bluetoothctl power {'on' if on else 'off'}"
                app.as_root("change Bluetooth power", script, lambda rc, o: (self.load(), self._tell_panel()),
                            on_cancel=self.load)
                return
            self.busy = None
            self._come_back()        # the question about a pairing code took the screen
            app.toast(ok_msg if ok else _short_bt(out))
            if self.alive():
                self.load()
            self._tell_panel()
        if switch:
            switch.set_busy(True)
        app.bg(lambda: fn(*args), done)

    def _power_switch(self, on):
        if (self.st or {}).get("service") is False:       # bluetoothctl would wait for it for a long time
            self.sw.set(False)
            self._start_service()
            return
        self._act(self.app.bt.set_power, (on,), "Bluetooth on" if on else "Bluetooth off", switch=self.sw)


def open_popup(app, kind):
    return (WifiPopup if kind == "wifi" else BluetoothPopup)(app)
