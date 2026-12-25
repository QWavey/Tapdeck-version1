"""Wi-Fi, Bluetooth and Update pages. Slow calls run in worker threads (app.bg); the
page re-renders when they finish, as long as it is still the page on screen."""
import os
import re
import secrets
import shlex
import shutil
import sys
import string
import time
import tkinter as tk

from .bt import picture
from . import net as netmod
from . import updater
from .ui import (Button, Expander, ProgressBar, Row, Segmented, Spinner, SwitchRow, card, draw_icon)

ETH_STATES = {"unavailable": "no cable plugged in", "disconnected": "not connected", "connected": "Connected",
              "unmanaged": "not managed by NetworkManager"}
MODE_NAMES = {"managed": "Normal (managed)", "monitor": "Monitor", "AP": "Access point", "unknown": "Unknown"}


def _card(app, parent, icon, title, lines, color=None):
    p = app.pal
    c = card(tk.Frame(parent, bg=p["tile"], padx=14, pady=12))
    c.pack(fill="x", pady=(0, 6))
    cv = tk.Canvas(c, width=52, height=52, bg=p["tile"], highlightthickness=0)
    cv.pack(side="left", anchor="n", padx=(0, 12))
    draw_icon(cv, icon, 4, 4, 44, color or p["ink"])
    col = tk.Frame(c, bg=p["tile"])
    col.pack(side="left", fill="x", expand=True)
    tk.Label(col, text=title, bg=p["tile"], fg=p["fg"], font=app.f_title, anchor="w", justify="left",
             wraplength=app.wrap(470)).pack(fill="x")
    for line in lines:
        tk.Label(col, text=line, bg=p["tile"], fg=p["mut"], font=app.f_body, anchor="w", justify="left",
                 wraplength=app.wrap(470)).pack(fill="x")
    return c


def adapters(wifi):
    """Choices for more than one Wi-Fi adapter: [(name, label)]."""
    return [(w["name"], f"Adapter {w['name']}" if len(wifi) == 2 else w["name"]) for w in wifi]


def _loading(app, parent, text):
    p = app.pal
    f = tk.Frame(parent, bg=p["bg"])
    f.pack(fill="x", pady=20)
    Spinner(f, p, 40).pack()
    tk.Label(f, text=text, bg=p["bg"], fg=p["mut"], font=app.f_body).pack(pady=(8, 0))
    return f


def _anew(page, change):
    """What a page shows changes, in one go"""
    if getattr(page, "area", None) is None:
        change()
    else:
        page.app.replace(page.area, change)


def _section_with_action(app, parent, title, label, cmd, icon="refresh"):
    p = app.pal
    row = tk.Frame(parent, bg=p["bg"])
    row.pack(fill="x", pady=(14, 4))
    tk.Label(row, text=title, bg=p["bg"], fg=p["mut"], font=app.f_small, anchor="w").pack(side="left", padx=4)
    b = Button(row, p, label, icon=icon, command=cmd, font=app.f_small, height=40, width=130)
    b.pack(side="right")
    return b


# ====================================================================== Wi-Fi
class WifiPage:
    settling = False        # just switched on: an empty list says nothing yet
    _load_no = _shown_no = 0

    def __init__(self, app):
        self.app = app
        self.st = getattr(app, "_wifi_seen", None) or (getattr(app, "quick_state", None) or {}).get("wifi") or None      # what was there the last time, until it has been read again
        self.nets = getattr(app, "_last_nets", None)
        self.scanning = False
        self.iface = getattr(app, "_wifi_iface", None)
        app.header("Wi-Fi")
        self.area = app.scroll()
        self.token = object()
        app._page_token = self.token
        if self.st is None:
            _loading(app, self.area.inner, "Reading Wi-Fi status…")
        else:
            app.no_wait()
            self.render()
        self.looking = True                      # first the list that NetworkManager has already, then a real scan (that takes seconds)
        self.load(scan="list", quiet=True)

    def alive(self):
        return self.app._page_token is self.token and self.area.winfo_exists()

    def load(self, scan=False, quiet=False):
        """scan: True = look for networks now, "list" = only read the list NetworkManager has already.
        quiet: nobody has changed anything, so what is on the page already is not drawn again. (After a switch it is, always: it may show what did not work)"""
        net = self.app.net

        def work():
            st = net.status()
            if st.get("nm"):
                try:
                    st["hotspot"] = net.hotspot_state()
                except Exception:
                    st["hotspot"] = None
            nets = None
            if scan and st.get("radio") and st["wifi"]:
                iface = self.iface if any(w["name"] == self.iface for w in st["wifi"]) else netmod.main_adapter(st["wifi"])["name"]
                nets = net.scan(iface) if scan is True else net.scan(iface, rescan=False)
            return st, nets
        self._load_no = no = self._load_no + 1

        def done(res):
            if len(res) == 2 and no < self._shown_no:
                # a slow scan that ends after a newer load: its state is old by now
                res = self.st, res[1] if self.nets is None else None
            elif len(res) == 2:
                self._shown_no = no
            self._loaded(res, quiet)
        self.app.bg(work, done)

    def _loaded(self, res, quiet=False):
        st, nets = res
        before = self._state()
        self.st = self.app._wifi_seen = st
        if nets is not None:
            self.nets = self.app._last_nets = nets
        self.scanning = False
        again, self.looking = self.looking is True, False
        if again and st.get("radio") and st.get("nm"):
            self.looking = "scan"
        if self.alive():
            if not quiet or self._state() != before or not self._list_there():
                _anew(self, self.render)
            elif self._shown() != self.shown:
                _anew(self, self._fill)
            else:
                self._say_looking()
            if self.looking == "scan":
                self.load(scan=True, quiet=True)

    shown = None

    def _shown(self):
        """What the list says"""
        return self.scanning, self.settling and not self.nets, [(n["ssid"], n["in_use"], n["known"], n["security"], n["signal"]) for n in self.nets] if self.nets is not None else None

    looking = False                              # a page that has just been opened looks for networks by itself

    def _state(self):
        """What the page above and below the list depends on. Is it the same as before, then only the list is made anew: a drawer that is open stays open"""
        st = self.st
        return st and (st.get("radio"), st.get("nm"), str(st.get("hotspot")), str(st.get("ethernet")), self.settling, [
            [w.get(k) for k in ("name", "mode", "connection", "state", "ip")] for w in st.get("wifi", ())])

    def _list_there(self):
        box = getattr(self, "list_box", None)
        return box is not None and bool(box.winfo_exists())

    _look_again = None

    def _again(self):
        self._look_again = None
        if self.alive():
            self.load()

    def cur(self):
        w = self.st["wifi"] if self.st else []
        if not w:
            return None
        return next((x for x in w if x["name"] == self.iface), None) or netmod.main_adapter(w)

    def render(self):
        app, p = self.app, self.app.pal
        f = self.area.inner
        for w in f.winfo_children():
            w.destroy()
        st = self.st
        if not st["wifi"]:
            _card(app, f, "wifi", "No Wi-Fi adapter found", ["Check that the adapter is plugged in and its driver is loaded."], p["mut"])
            return
        cur = self.cur()
        self.iface = cur["name"]
        app._wifi_iface = self.iface
        mon = cur["mode"] == "monitor"
        hs_on = bool((st.get("hotspot") or {}).get("active")) and cur["connection"] == netmod.HOTSPOT
        if hs_on and not mon:
            title, color = f"Hotspot \"{st['hotspot']['ssid']}\" is on", p["ink"]
        elif st["radio"] is False:
            title, color = "Wi-Fi is off", p["mut"]
        elif mon:
            title, color = "Monitor mode", "#f2a200"
        elif cur["connection"] and cur["state"].startswith("connecting"):         # (NetworkManager names it already)
            title, color = f"Connecting to {cur['connection']}…", p["ink"]
            if not self._look_again:
                self._look_again = app.root.after(2500, self._again)
        elif cur["connection"]:
            title, color = f"Connected to {cur['connection']}", "#2fbf71"
        else:
            title, color = "Not connected", p["mut"]
        lines = []
        if cur["connection"]:
            extra = []
            if cur["signal"] is not None:
                extra.append(f"signal {cur['signal']}%")
            if cur["channel"]:
                extra.append(f"channel {cur['channel']}")
            if extra:
                extra = " · ".join(extra)
                lines.append(extra[0].upper() + extra[1:])
        if cur["ip"]:
            lines.append(f"IP {cur['ip']}")
        lines.append(f"Adapter {cur['name']}" + ("" if cur["mode"] == "managed" else
                                                 f" · mode: {MODE_NAMES.get(cur['mode'], cur['mode'])}"))
        if hs_on and not mon:
            lines.append("Other devices can join it. Turn the hotspot off to use Wi-Fi again.")
        elif not mon and not cur["connection"]:
            lines.append(f"State: {cur['state']}")
        _card(app, f, "wifi", title, lines, color)

        if len(st["wifi"]) > 1:
            Segmented(f, p, adapters(st["wifi"]), self.iface,
                      self._pick_iface, font=app.f_bold, height=46).pack(fill="x", pady=(0, 6))

        if st["nm"]:
            self.radio_row = SwitchRow(f, p, "Wi-Fi", "on" if st["radio"] else "off", bool(st["radio"]),
                                       self._radio, font=app.f_bold, small=app.f_small)
            self.radio_row.pack(fill="x", pady=(0, 4))
        msub = {True: "capture all traffic on the channel; leaves your network",
                False: f"{cur['name']} does not support monitor mode",
                None: "support unknown (iw not available)"}[cur["monitor_ok"]]
        self.mon_row = SwitchRow(f, p, "Monitor mode", msub, mon, self._monitor, font=app.f_bold, small=app.f_small)
        if cur["monitor_ok"] is False and not mon:
            self.mon_row.switch.disabled = True
            self.mon_row.switch.redraw()
        self.mon_row.pack(fill="x", pady=(0, 4))
        hs = st.get("hotspot")
        if st["nm"] and hs is not None and not mon:
            hsub = (f"sharing \"{hs['ssid']}\" from {self.iface}" if hs_on else "on, from the other adapter" if hs["active"]
                    else (f"others can join this {app.device}" if not hs["exists"] else f"off · \"{hs['ssid']}\""))
            self.hs_row = SwitchRow(f, p, "Hotspot", hsub, hs["active"], self._hotspot, font=app.f_bold, small=app.f_small)
            self.hs_row.pack(fill="x", pady=(0, 4))

        if not st["nm"]:
            tk.Label(f, text="NetworkManager (nmcli) is not installed, so networks can't be listed here.",
                     bg=p["bg"], fg=p["mut"], font=app.f_small, wraplength=app.wrap(580), justify="left").pack(fill="x", pady=8)
            return
        if mon:
            tk.Label(f, text="Turn monitor mode off to see and join networks.", bg=p["bg"], fg=p["mut"],
                     font=app.f_body, anchor="w").pack(fill="x", pady=10, padx=4)
        elif st["radio"]:
            self.scan_btn = _section_with_action(app, f, "Networks", "Scan", self._rescan)
            self.list_box = tk.Frame(f, bg=p["bg"])
            self.list_box.pack(fill="x")
            self._fill()
            Row(f, p, "Other network…", "join a hidden network by name", icon="search", font=app.f_bold,
                small=app.f_small, command=self._hidden, height=58, width=500).pack(fill="x")
        for e in st["ethernet"]:
            app._section(f, "Ethernet")
            Row(f, p, e["name"], ETH_STATES.get(e["state"], e["state"]) + (f" · {e['ip']}" if e["ip"] else ""), icon="net", font=app.f_bold,
                small=app.f_small, chevron=False, height=58, width=500).pack(fill="x")
        tk.Frame(f, bg=p["bg"], height=8).pack()
        Expander(f, p, "Advanced", self._advanced, font=app.f_bold, small=app.f_small,
                 sub="MAC, IP, DNS, hotspot, details").pack(fill="x", pady=(4, 10))

    def _say_looking(self):
        text = "Looking…" if self.looking and self.nets is not None else "Scan"
        if self.scan_btn.text != text:
            self.scan_btn.text = text
            self.scan_btn.redraw()

    def _fill(self):
        """The networks"""
        app, p, f = self.app, self.app.pal, self.list_box
        for w in f.winfo_children():
            w.destroy()
        self.shown = self._shown()
        self._say_looking()
        if self.scanning or self.nets is None or (self.settling and not self.nets):
            _loading(app, f, "Scanning…")
        elif not self.nets:
            tk.Label(f, text="No networks found.", bg=p["bg"], fg=p["mut"], font=app.f_body).pack(pady=10)
        else:
            for n in self.nets:
                bits = []
                if n["in_use"]:
                    bits.append("Connected")
                elif n["known"]:
                    bits.append("Saved")
                bits.append(n["security"] or "Open")
                Row(f, p, n["ssid"], " · ".join(bits), icon=wifi_icon(n), font=app.f_bold, small=app.f_small,
                    hot=n["in_use"], right_text=f"{n['signal']}%",
                    command=lambda n=n: self._net_tap(n), height=62, width=500).pack(fill="x")

    # ---------------- actions
    def _pick_iface(self, name):
        self.iface = name
        self._rescan()                       # the list and "Connected" mark belong to the adapter shown

    def _rescan(self):
        self.scanning = True
        _anew(self, self.render)
        self.load(scan=True, quiet=True)

    def _after_action(self, ok, msg, scan=True):
        if msg:
            self.app.toast(msg)
        back = ok and msg and (msg in ("Wi-Fi on", "Hotspot off") or msg.endswith("monitor mode off"))
        if back:
            # the first networks show up, and the saved one is joined, a few seconds later: look a second time
            self.settling = True
            self.app.root.after(4000, self._settled)
        if self.alive():
            self.load(scan=scan)
        if ok and msg and msg.startswith("Connected to"):
            # hotel / café Wi-Fi: is a login page in the way? (NetworkManager knows)
            self.app.root.after(3000, lambda: self.app.bg(netmod.connectivity, self.app.portal_check))

    def _settled(self):
        self.settling = False
        if self.alive():
            self.load(scan=True)

    def _nm(self, fn, args, root_argv, busy_switch=None, ok_msg="", stdin_text=None, root_script=None):
        """Run a NetworkManager action as the user; if it's refused for lack of rights,
        repeat it as root after asking for the password."""
        app = self.app
        if busy_switch:
            busy_switch.set_busy(True)

        def done(res):
            ok, out, needs_root = res
            if ok or not needs_root:
                if busy_switch:
                    busy_switch.set_busy(False)
                self._after_action(ok, ok_msg if ok else _short(out))
                return
            script = root_script or " ".join(shlex.quote(a) for a in root_argv)
            app.as_root("change network settings", script,
                        lambda rc, out2: (busy_switch and busy_switch.set_busy(False),
                                          self._after_action(rc == 0, ok_msg if rc == 0 else _short(out2))),
                        stdin_text=stdin_text,
                        on_cancel=lambda: (busy_switch and busy_switch.set_busy(False), self._after_action(False, "")))
        app.bg(lambda: fn(*args), done)

    def _radio(self, on):
        self.radio_row.set_sub("turning on…" if on else "turning off…")
        self._nm(self.app.net.set_radio, (on,), ["nmcli", "radio", "wifi", "on" if on else "off"],
                 busy_switch=self.radio_row.switch, ok_msg="Wi-Fi on" if on else "Wi-Fi off")

    def _monitor(self, on):
        sw = self.mon_row.switch
        sw.set_busy(True)
        iface = self.iface
        self.mon_row.set_sub("switching…")

        def done(rc, out):
            sw.set_busy(False)
            self._after_action(rc == 0, f"{iface}: monitor mode {'on' if on else 'off'}" if rc == 0 else _short(out))

        def cancelled():
            sw.set_busy(False)
            sw.set(not on)
            self._after_action(False, "", scan="list")        # the row's text shows the real state again

        self.app.as_root(f"switch {iface} to {'monitor' if on else 'normal'} mode",
                         self.app.net.monitor_script(iface, on), done, on_cancel=cancelled)

    def _net_tap(self, n):
        app = self.app
        ssid = n["ssid"]
        acts = []
        if n["in_use"]:
            acts.append(("Disconnect", "normal", lambda: self._nm(app.net.disconnect, (self.iface,),
                                                                   ["nmcli", "device", "disconnect", self.iface],
                                                                   ok_msg="Disconnected")))
        else:
            acts.append(("Connect", "primary", lambda: self._connect(n)))
        if n["known"]:              # the saved profiles can have other names than the network
            names = n["profiles"]
            acts.append(("Share (QR code)", "normal", lambda: self._share(names[0])))
            acts.append(("Forget network", "danger", lambda: self._nm(app.net.forget, (names,), netmod.forget_argv(names),
                                                                      ok_msg=f"Forgot {ssid}")))
        sub = f"{n['security'] or 'Open network'} · signal {n['signal']}%"
        if n.get("chan"):
            sub += f" · channel {n['chan']} ({netmod.band(n.get('freq'))})"
        acts.append(("Details", "normal", lambda: app.sheet(
            ssid, "\n".join(x for x in (
                f"BSSID: {n.get('bssid') or '?'}",
                f"Channel {n.get('chan') or '?'} · {n.get('freq') or '?'} · {netmod.band(n.get('freq'))}",
                f"Rate: {n.get('rate') or '?'}", f"Security: {n['security'] or 'none (open)'}",
                f"Signal: {n['signal']}%") if x), [], close_label="Close")))
        app.sheet(ssid, sub, acts)

    def _come_back(self):
        """The password dialog was cancelled. The page is still there; the floating window opens again."""

    def _connect(self, n, hidden=False):
        profile = (n.get("profiles") or [None])[0]
        if n["known"] or not n["security"] or n["security"].startswith("OWE"):     # OWE: encrypted, but no password
            self._do_connect(n["ssid"], None, hidden, profile)
            return
        if "802.1X" in n["security"]:
            self.app.toast(netmod.NEEDS_USER)
            return
        # said in the dialog: it would cover a message at the bottom
        self.app.ask_text(f"Password for {n['ssid']}", "Wrong password. Type it again" if n.get("wrong") else
                          "Wi-Fi password", secret=True, ok_label="Connect",
                          on_submit=lambda pw, dlg: (dlg.close(), self._do_connect(n["ssid"], pw, hidden, profile)),
                          on_cancel=self._come_back,
                          validate=lambda pw: None if len(pw) >= 8 or len(pw) in (5, 13) else
                          "WPA: at least 8 characters (old WEP keys: 5 or 13)")

    def _do_connect(self, ssid, pw, hidden=False, profile=None):
        """profile: the saved profile to use (its name can differ from the network's)."""
        app = self.app
        app.toast(f"Connecting to {ssid}…")
        line = lambda argv: " ".join(shlex.quote(a) for a in argv)
        if profile:
            script = netmod.up_script(profile, self.iface)
            if pw:
                change = netmod.modify_argv(profile, {"802-11-wireless-security.psk": ""})[:-1]
                script = f'IFS= read -r PW; {line(change)} "$PW" && {script}'
        else:
            script = line(["nmcli", "device", "wifi", "connect", ssid, "ifname", self.iface]
                          + (["hidden", "yes"] if hidden else []))
            if pw:
                script = f'IFS= read -r PW; {script} password "$PW"'

        def ended(ok, out):
            # wrong password, or a saved network whose password changed: ask for the (new) password
            if not ok and ("secrets" in out.lower() or "password" in out.lower()):
                if self.alive():
                    self._connect({"ssid": ssid, "known": False, "security": "WPA", "profiles": [profile],
                                   "wrong": True}, hidden)
                else:                                # (you are doing something else by now)
                    app.toast(f"Wrong password for {ssid}")
                return
            self._after_action(ok, f"Connected to {ssid}" if ok else _short(out))

        def done(res):
            ok, out, needs_root = res
            if not ok and needs_root:
                app.as_root("join a Wi-Fi network", script, lambda rc, o: ended(rc == 0, o),
                            stdin_text=(pw + "\n") if pw else None, on_cancel=lambda: self._after_action(False, ""))
                return
            ended(ok, out)
        app.bg(lambda: app.net.connect(ssid, pw or None, self.iface, hidden, profile), done)

    # ---------------- hotspot
    def _hotspot(self, on):
        app = self.app
        sw = self.hs_row.switch
        hs = self.st.get("hotspot") or {}
        if not on:
            sw.set_busy(True)
            self._nm(app.net.hotspot_off, (), ["nmcli", "connection", "down", "id", netmod.HOTSPOT],
                     busy_switch=sw, ok_msg="Hotspot off")
            return
        if hs.get("exists"):
            self._start_hotspot(None, None)
            return
        self._ask_hotspot(lambda ssid, pw: self._start_hotspot(ssid, pw), on_cancel=lambda: sw.set(False))

    def _ask_hotspot(self, then, on_cancel=None):
        app = self.app
        call = app.device if app.device not in ("device", "phone") else "Tapdeck"
        suggestion = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(10))

        def got_name(name, dlg):
            dlg.close()
            name = name.strip() or call
            app.ask_text("Hotspot password", "At least 8 characters (a random one is filled in)", secret=False,
                         initial=suggestion, ok_label="Start", on_cancel=on_cancel,
                         validate=netmod.hotspot_password_error,
                         on_submit=lambda pw, d2: (d2.close(), then(name, pw)))
        app.ask_text("Hotspot name", "What others see in their Wi-Fi list", initial=(self.st.get("hotspot") or {}).get("ssid") or call,
                     ok_label="Next", on_submit=got_name, on_cancel=on_cancel, validate=netmod.hotspot_name_error)

    def _start_hotspot(self, ssid, pw):
        app = self.app
        sw = getattr(self, "hs_row", None) and self.hs_row.switch
        if sw and sw.winfo_exists():
            sw.set_busy(True)
        app.toast("Starting hotspot…")
        self._nm(app.net.hotspot_on, (self.iface, ssid, pw), [], busy_switch=sw if sw and sw.winfo_exists() else None,
                 ok_msg="Hotspot on", root_script=netmod.hotspot_script(self.iface, ssid),
                 stdin_text=(pw + "\n") if pw else None)

    # ---------------- advanced drawer
    def _advanced(self, body):
        app, p = self.app, self.app.pal
        holder = tk.Frame(body, bg=p["bg"])
        holder.pack(fill="x")
        _loading(app, holder, "Reading details…")
        cur = self.cur()
        net = app.net

        def work():
            d = net.iface_details(cur["name"])
            conn = net.connection_settings(cur["connection"]) if cur.get("connection") else None
            return d, conn
        app.bg(work, lambda res: self._advanced_show(holder, res))

    def _kv(self, parent, rows):
        p, app = self.app.pal, self.app
        box = card(tk.Frame(parent, bg=p["tile"], padx=14, pady=8))
        box.pack(fill="x", pady=(0, 6))
        for k, v in rows:
            r = tk.Frame(box, bg=p["tile"])
            r.pack(fill="x", pady=1)
            tk.Label(r, text=k, bg=p["tile"], fg=p["mut"], font=app.f_small, width=14, anchor="w").pack(side="left")
            tk.Label(r, text=v or "–", bg=p["tile"], fg=p["fg"], font=app.f_small, anchor="w", justify="left",
                     wraplength=app.wrap(400)).pack(side="left", fill="x", expand=True)

    def _advanced_show(self, holder, res):
        if not holder.winfo_exists():
            return
        app, p = self.app, self.app.pal
        for w in holder.winfo_children():
            w.destroy()
        d, conn = res
        cur = self.cur()
        app._section(holder, f"Interface {cur['name']}")
        self._kv(holder, [("MAC address", d.get("mac")), ("Driver", d.get("driver")),
                          ("Modes", ", ".join(d.get("modes") or []))])
        Row(holder, p, "Wi-Fi country", f"now: {d.get('country') or 'unknown'} · sets allowed channels and power",
            icon="web", font=app.f_bold, small=app.f_small, height=62, width=500,
            command=lambda: self._set_country(d.get("country") or "")).pack(fill="x", pady=(0, 4))
        name = cur.get("connection")
        if conn and name:
            app._section(holder, f"This network: {name}")
            SwitchRow(holder, p, "Connect automatically", "join when in range", conn["connection.autoconnect"] == "yes",
                      lambda v: self._modify(name, {"connection.autoconnect": "yes" if v else "no"}, reapply=False),
                      font=app.f_bold, small=app.f_small).pack(fill="x", pady=(0, 4))
            SwitchRow(holder, p, "Random MAC address", "use a new random MAC for this network",
                      conn["802-11-wireless.cloned-mac-address"] == "random",
                      lambda v: self._modify(name, {"802-11-wireless.cloned-mac-address": "random" if v else "permanent"}),
                      font=app.f_bold, small=app.f_small).pack(fill="x", pady=(0, 4))
            if conn["ipv4.method"] == "manual":
                ip_sub = f"Static {conn['ipv4.addresses']} · gw {conn['ipv4.gateway'] or '–'} · dns {conn['ipv4.dns'] or '–'}"
            else:
                ip_sub = "Automatic (DHCP)" + (f" · dns {conn['ipv4.dns']}" if conn["ipv4.dns"] else "")
            if name != netmod.HOTSPOT:        # the hotspot gives out addresses itself: DHCP or a fixed one breaks it
                Row(holder, p, "IP settings", ip_sub, icon="net", font=app.f_bold, small=app.f_small,
                    command=lambda: self._ip_settings(name, conn), height=62, width=500).pack(fill="x")
            Row(holder, p, "Show saved password", "reads it from NetworkManager", icon="key", font=app.f_bold,
                small=app.f_small, command=lambda: self._show_pw(name), height=62, width=500).pack(fill="x")
        app._section(holder, "Saved networks")
        saved_box = tk.Frame(holder, bg=p["bg"])
        saved_box.pack(fill="x")
        tk.Label(saved_box, text="Loading…", bg=p["bg"], fg=p["mut"], font=app.f_small).pack(anchor="w", padx=4)

        def show_saved(items):
            if not saved_box.winfo_exists():
                return
            for w in saved_box.winfo_children():
                w.destroy()
            if not isinstance(items, list) or not items:
                tk.Label(saved_box, text="No saved Wi-Fi networks.", bg=p["bg"], fg=p["mut"], font=app.f_small).pack(anchor="w", padx=4)
                return
            for n in items:
                sub = ("connected · " if n["active"] else "") + ("joins automatically" if n["autoconnect"] else "manual only")
                Row(saved_box, p, n["name"], sub, icon="wifi", font=app.f_bold, small=app.f_small, hot=n["active"],
                    height=56, width=500, command=lambda n=n: self._saved_menu(n)).pack(fill="x")
        app.bg(app.net.saved_networks, show_saved)
        app._section(holder, "Troubleshooting")
        Row(holder, p, "Test connection", "router → DNS → internet (contacts deb.debian.org)", icon="refresh",
            font=app.f_bold, small=app.f_small, command=self._conn_test, height=62, width=500).pack(fill="x")
        hs = self.st.get("hotspot")
        if hs is not None:
            app._section(holder, "Hotspot")
            if hs.get("exists"):
                Row(holder, p, "Show QR code to join", "phones scan it to connect to the hotspot", icon="wifi",
                    font=app.f_bold, small=app.f_small, height=62, width=500,
                    command=lambda: self._share(netmod.HOTSPOT)).pack(fill="x")
            Row(holder, p, "Hotspot name & password", f"now: {hs['ssid']}" if hs.get("ssid") else "not set up yet",
                icon="wifi", font=app.f_bold, small=app.f_small, height=62, width=500,
                command=self._hotspot_settings).pack(fill="x")

    def _hotspot_settings(self):
        """Changing name/password (re)starts the hotspot: say so first when it is off (Wi-Fi stops)."""
        hs = self.st.get("hotspot") or {}
        if self.st["radio"] is False or self.cur()["mode"] == "monitor":
            self.app.toast("Turn Wi-Fi on and monitor mode off first")
            return
        go = lambda: self._ask_hotspot(lambda ssid, pw: self._start_hotspot(ssid, pw))
        if hs.get("active"):
            go()
        else:
            self.app.confirm("Start the hotspot?", "Saving a new name and password starts the hotspot now. "
                             f"{self.iface} then stops being connected to Wi-Fi.", "Continue", go)

    def _share(self, conn_name):
        """Show a QR code phones can scan to join. Needs the saved password (may ask for sudo)."""
        from .qr import wifi_payload
        app = self.app

        hidden = []

        def show(ssid, pw):
            app.show_qr(ssid, wifi_payload(ssid, pw or None, hidden=any(hidden)),
                        [f"Password: {pw}" if pw else "Open network", "Point a phone camera at the code to join."])

        def show_secured(ssid, pw):
            if pw:                      # without it the code would wrongly say "open network"
                show(ssid, pw)
            else:
                app.toast("The password of this network can't be read, so there is no code")

        def work():
            """(ssid, saved_password() result, or None for an open network)"""
            info = app.net.profile_info(conn_name)
            if info is None:
                return conn_name, (False, "", False)
            hidden.append(app.net.is_hidden(conn_name))
            if info["security"] in ("", "owe"):
                return info["ssid"], None
            if info["security"] not in ("wpa-psk", "sae"):          # user name login or WEP: nothing to share
                return info["ssid"], (False, "", False)
            return info["ssid"], app.net.saved_password(conn_name)

        def got(res):
            if len(res) != 2:           # an error from app.bg
                app.toast(_short(res[1]))
                return
            ssid, secret = res
            if secret is None:
                show(ssid, "")
                return
            ok, out, needs_root = secret
            if ok or not needs_root:
                show_secured(ssid, out if ok else "")
            else:
                script = f"nmcli --escape no -s -g 802-11-wireless-security.psk connection show id 2>/dev/null {shlex.quote(conn_name)}"
                app.as_root("read the Wi-Fi password for the QR code", script,
                            lambda rc, o: show_secured(ssid, netmod.last_line(o, strip=False) if rc == 0 else ""))
        app.bg(work, got)

    def _set_country(self, current):
        app = self.app

        def done(code, dlg):
            dlg.close()
            code = code.strip().upper()
            app.as_root("set the Wi-Fi country", f"iw reg set {code}",
                        lambda rc, out: (app.toast(f"Wi-Fi country set to {code}" if rc == 0 else _short(out)),
                                         self.alive() and self.load()))
        app.ask_text("Wi-Fi country", "Two letters, e.g. DE, AT, CH, GB, US (lasts until reboot)",
                     initial=current if current not in ("00", "") else "", ok_label="Set", on_submit=done,
                     validate=lambda t: None if re.fullmatch(r"[A-Za-z]{2}", t.strip()) else "Use two letters, e.g. DE")

    def _saved_menu(self, n):
        app, name = self.app, n["name"]
        acts = []
        if not n["active"]:
            acts.append(("Connect", "primary", lambda: self._do_connect(name, None, profile=name)))
        acts.append(("Don't join automatically" if n["autoconnect"] else "Join automatically", "normal",
                     lambda: self._modify(name, {"connection.autoconnect": "no" if n["autoconnect"] else "yes"}, reapply=False)))
        acts.append(("Share (QR code)", "normal", lambda: self._share(name)))
        acts.append(("Forget network", "danger", lambda: self._nm(app.net.forget, ([name],), netmod.forget_argv([name]),
                                                                  ok_msg=f"Forgot {name}")))
        app.sheet(name, "saved network", acts)

    def _conn_test(self):
        app = self.app
        app.toast("Testing connection…")

        def show(res):
            if not isinstance(res, list):
                app.toast("Test failed")
                return
            lines = [("✓ " if ok else "✗ ") + f"{step}: {detail}" for step, ok, detail in res]
            verdict = "Everything works" if all(r[1] for r in res) else "Something is wrong"
            app.sheet(verdict, "\n".join(lines), [], close_label="Close")
        app.bg(app.session.connection_test, show)

    def _modify(self, name, props, reapply=True):
        app = self.app
        argv = netmod.modify_argv(name, props)
        script = " ".join(shlex.quote(a) for a in argv)
        if reapply:
            script += f" && nmcli connection up id {shlex.quote(name)}"
        app.toast("Applying…")
        self._nm(app.net.modify, (name, props, reapply), argv, ok_msg="Saved", root_script=script)

    def _ip_settings(self, name, conn):
        app = self.app

        def dhcp():
            self._modify(name, {"ipv4.method": "auto", "ipv4.addresses": "", "ipv4.gateway": "", "ipv4.dns": "",
                                "ipv4.ignore-auto-dns": "no"})     # DNS from the router again (after "DNS only")

        def static():
            vals = {}

            def ask_dns(gw, d):
                d.close()
                vals["gw"] = gw.strip()
                app.ask_text("DNS servers", "e.g. 1.1.1.1 9.9.9.9 (empty = the router)",
                             initial=conn["ipv4.dns"].replace(",", " "), ok_label="Save",
                             on_submit=lambda dns, d2: (d2.close(), self._modify(name, {
                                 "ipv4.method": "manual", "ipv4.addresses": vals["ip"], "ipv4.gateway": vals["gw"],
                                 "ipv4.dns": ",".join(dns.split()) or vals["gw"]})))      # (with a fixed address the router tells none)

            def ask_gw(ip, d):
                d.close()
                ip = ip.strip()
                vals["ip"] = ip if "/" in ip else ip + "/24"
                app.ask_text("Gateway", "Usually your router, e.g. 192.168.1.1", initial=conn["ipv4.gateway"],
                             ok_label="Next", on_submit=ask_dns, validate=_ip_ok)
            app.ask_text("Static IP address", "Address with prefix, e.g. 192.168.1.50/24",
                         initial=conn["ipv4.addresses"].split(",")[0] if conn["ipv4.addresses"] else "",
                         ok_label="Next", on_submit=ask_gw, validate=_cidr_ok)

        def dns_only():
            app.ask_text("DNS servers", "Keep DHCP for the address, use these DNS servers",
                         initial=conn["ipv4.dns"].replace(",", " "), ok_label="Save",
                         on_submit=lambda dns, d: (d.close(), self._modify(name, {"ipv4.dns": ",".join(dns.split()),
                                                                                  "ipv4.ignore-auto-dns": "yes" if dns.strip() else "no"})))
        app.sheet("IP settings", name, [("Automatic (DHCP)", "primary" if conn["ipv4.method"] != "manual" else "normal", dhcp),
                                        ("Static address…", "primary" if conn["ipv4.method"] == "manual" else "normal", static),
                                        ("Custom DNS only…", "normal", dns_only)])

    def _show_pw(self, name):
        app = self.app

        def done(res):
            ok, out, needs_root = res
            if ok:
                app.sheet(name, f"Password: {out}", [], close_label="Close")
            elif needs_root:
                script = f"nmcli --escape no -s -g 802-11-wireless-security.psk connection show id 2>/dev/null {shlex.quote(name)}"
                app.as_root("read the saved Wi-Fi password", script,
                            lambda rc, o: app.sheet(name, f"Password: {netmod.last_line(o, strip=False)}" if rc == 0 and o.strip()
                                                    else "No password saved (open network?)", [], close_label="Close"))
            else:
                app.toast(_short(out))
        app.bg(lambda: app.net.saved_password(name), done)

    def _hidden(self):
        def got_name(name, dlg):
            dlg.close()
            name = name.strip()
            if name:
                self.app.ask_text(f"Password for {name}", "Leave empty for an open network", secret=True,
                                  ok_label="Connect",
                                  on_submit=lambda pw, d2: (d2.close(), self._do_connect(name, pw or None, hidden=True)))
        self.app.ask_text("Hidden network", "Network name (SSID)", ok_label="Next", on_submit=got_name)


# ====================================================================== Bluetooth
class BluetoothPage:
    st = devs = None
    scanning = False

    def __init__(self, app):
        self.app = app
        self.st, self.devs = getattr(app, "_bt_seen", None) or (None, None)      # as it was the last time, until the new state has been read
        self.scanning = False
        app.header("Bluetooth")
        self.area = app.scroll()
        self.token = object()
        app._page_token = self.token
        if self.st is None:
            _loading(app, self.area.inner, "Reading Bluetooth status…")
        else:
            app.no_wait()
            self.render()
        self.load(quiet=True)

    def alive(self):
        return self.app._page_token is self.token and self.area.winfo_exists()

    def load(self, scan=False, quiet=False):
        """quiet: see WifiPage.load"""
        bt = self.app.bt

        def work():
            st = bt.status()
            if scan and st.get("powered"):
                devs = bt.scan()
                st = bt.status()                 # it may have been switched off during those 8 seconds
                return st, devs if st.get("powered") else []
            return st, bt.devices() if st.get("powered") else []
        self.app.bg(work, lambda res: self._loaded(res, scan, quiet))

    def _loaded(self, res, scan=False, quiet=False):
        before = self.st, self.devs, self.scanning
        self.st, self.devs = res
        self.app._bt_seen = self.st, self.devs
        if scan or not self.st.get("powered"):
            self.scanning = False                # another load that ends during a scan does not end the scan
        if self.alive() and (not quiet or (self.st, self.devs, self.scanning) != before):       # (the same as before: a drawer that is open stays open)
            _anew(self, self.render)

    def render(self):
        app, p = self.app, self.app.pal
        f = self.area.inner
        for w in f.winfo_children():
            w.destroy()
        st = self.st
        if not st["available"]:
            _card(app, f, "info", "Bluetooth tools missing", ["Install them: sudo apt install bluez"], p["mut"])
            return
        if st.get("service") is False:
            _card(app, f, "info", "The Bluetooth service is not running", ["It was stopped, or it is not set to start."], p["mut"])
            Button(f, p, "Start it", icon="bt", kind="primary", font=app.f_bold, height=60, width=400,
                   command=self._start_service).pack(fill="x", pady=(8, 0))
            return
        if not st["controller"]:
            _card(app, f, "info", "No Bluetooth adapter", ["No controller was found (or it is blocked)."], p["mut"])
            if not st["blocked"]:
                return
        on = st["powered"]
        connected = [d for d in self.devs if d["connected"]]
        title = "Bluetooth is off" if not on else (f"Connected to {connected[0]['name']}" if connected else "Bluetooth is on")
        lines = []
        if st["name"]:
            lines.append(f"This device's name: {st['name']}")
        if st["blocked"]:
            lines.append("Blocked by rfkill; turning it on unblocks it.")
        if len(connected) > 1:
            lines.append(f"{len(connected)} devices connected")
        _card(app, f, "bt", title, lines, "#3d7eff" if on else p["mut"])
        self.row = SwitchRow(f, p, "Bluetooth", "on" if on else "off", on, self._power, font=app.f_bold, small=app.f_small)
        self.row.pack(fill="x", pady=(0, 4))
        if not on:
            return
        _section_with_action(app, f, "Devices", "Scan", self._scan)
        if self.scanning:
            _loading(app, f, "Looking for devices nearby (8 s)…")
        if not self.devs and not self.scanning:
            tk.Label(f, text="No devices yet. Put a device in pairing mode and tap Scan.", bg=p["bg"], fg=p["mut"],
                     font=app.f_body, wraplength=app.wrap(560), justify="left").pack(fill="x", pady=10, padx=4)
        for d in self.devs:
            sub = "Connected" if d["connected"] else ("Paired" if d["paired"] else "Not paired")
            Row(f, p, d["name"], sub + " · " + d["mac"], icon=picture(d), font=app.f_bold,
                small=app.f_small, hot=d["connected"], command=lambda d=d: self._dev_tap(d), height=62, width=500).pack(fill="x")
        tk.Frame(f, bg=p["bg"], height=8).pack()
        Expander(f, p, "Advanced", self._advanced, font=app.f_bold, small=app.f_small,
                 sub="visibility, adapter name").pack(fill="x", pady=(4, 10))

    def _advanced(self, body):
        app, p = self.app, self.app.pal
        holder = tk.Frame(body, bg=p["bg"])
        holder.pack(fill="x")
        _loading(app, holder, "Reading adapter…")

        def show(info):
            if not holder.winfo_exists():
                return
            for w in holder.winfo_children():
                w.destroy()
            if not isinstance(info, dict):
                tk.Label(holder, text="Adapter details unavailable.", bg=p["bg"], fg=p["mut"], font=app.f_body).pack(pady=6)
                return
            bt = app.bt
            mins = round((info.get("visible_secs") or 0) / 60)          # (0: until you switch it off)
            SwitchRow(holder, p, "Visible to others", f"other devices can find this {app.device}" +
                      (f", for {mins} minutes" if mins > 1 else ""),
                      info["discoverable"], lambda v: self._act(bt.set_discoverable, (v,), "Visible" if v else "Hidden"),
                      font=app.f_bold, small=app.f_small).pack(fill="x", pady=(0, 4))
            SwitchRow(holder, p, "Accept pairing requests", "new devices may ask to connect", info["pairable"],
                      lambda v: self._act(bt.set_pairable, (v,), "Pairing on" if v else "Pairing off"),
                      font=app.f_bold, small=app.f_small).pack(fill="x", pady=(0, 4))
            Row(holder, p, "Adapter name", f"{info['alias'] or '?'} · {info['address'] or ''}", icon="bt",
                font=app.f_bold, small=app.f_small, height=62, width=500,
                command=lambda: app.ask_text("Bluetooth name", "What other devices see", initial=info["alias"] or "",
                                             ok_label="Save",
                                             validate=lambda n: None if re.match(r"^[\w .\-]{1,40}$", n)
                                             else "Letters, digits, spaces, . _ - (max 40)",
                                             on_submit=lambda n, d: (d.close(), self._act(bt.set_alias, (n.strip(),),
                                                                                           f"Renamed to {n.strip()}")))).pack(fill="x")
        app.bg(app.bt.adapter_info, show)

    def _act(self, fn, args, ok_msg, switch=None):
        app = self.app
        if switch:
            switch.set_busy(True)

        def done(res):
            ok, out, needs_root = res
            if switch:
                switch.set_busy(False)
            if not ok and needs_root and getattr(fn, "__name__", "") == "set_power":
                on = args[0]
                script = ("rfkill unblock bluetooth; " if on else "") + f"bluetoothctl power {'on' if on else 'off'}"
                app.as_root("change Bluetooth power", script,
                            lambda rc, o: (app.toast(ok_msg if rc == 0 else _short_bt(o)), self.alive() and self.load()),
                            on_cancel=lambda: self.alive() and self.load())
                return
            app.toast(ok_msg if ok else _short_bt(out))
            if self.alive():
                self.load()
        app.bg(lambda: fn(*args), done)

    def _start_service(self):
        app = self.app

        def done(rc, out):
            app.toast("Bluetooth service started" if rc == 0 else _short_bt(out))
            app.root.after(2000, self._look_again)          # it needs a moment to find the adapter
        app.as_root("start the Bluetooth service", "systemctl enable --now bluetooth", done, on_cancel=self._look_again)

    def _look_again(self):
        if self.alive():
            self.load()

    def _pair(self, d):
        self.app.toast(f"Pairing with {d['name']}…")
        self._act(self.app.bt.pair, (d["mac"], self._pair_questions(d["name"])), f"Paired with {d['name']}")

    def _pair_questions(self, name):
        """The `ask` for bt.pair (which see): shows a pairing code or asks for it. Any way to close the
        window without an answer (Cancel, Back, a tap beside it) cancels the pairing."""
        app, shown = self.app, []

        def show(kind, code, reply):
            if shown and app.overlay is shown.pop():
                app.close_overlay()                         # answered on the other device, or a new question
            if kind is None:
                return
            answered = []

            def answer(text):
                if not answered:
                    answered.append(True)
                    reply(text)
                    if text is not None:
                        app.toast(f"Pairing with {name}…")

            def gone(e):
                if e.widget is ov:
                    try:
                        app.root.after_idle(answer, None)   # after the button's own answer
                    except tk.TclError:
                        pass                                # Tapdeck is closing
            if kind == "confirm":
                app.confirm(f"Code {code}", f"Does {name} show the same code? Confirm it there too.", "Yes, the same",
                            lambda: answer("yes"))
            elif kind == "accept":
                app.confirm("Allow pairing?", f"A device nearby asks to pair. Allow it only when it is {name}.", "Allow", lambda: answer("yes"))
            elif kind == "show":
                app.sheet(f"Code {code}", f"Type this code on {name}, then press Enter there.", [],
                          close_label="Cancel pairing")
            else:
                digits = kind == "passkey"
                app.ask_text(f"Code for {name}", "The number the device shows" if digits else
                             "The device's PIN (often 0000 or 1234)", ok_label="Pair",
                             on_submit=lambda text, dlg: (dlg.close(), answer(text.strip())),
                             validate=lambda t: None if re.fullmatch(r"[0-9]{1,6}" if digits else r"[ -~]{1,16}", t.strip())
                             else ("Up to 6 digits" if digits else "1 to 16 letters or digits"))
            ov = app.overlay
            shown.append(ov)
            ov.bind("<Destroy>", gone, add="+")
        return lambda *a: app.call_soon(show, *a)           # bt.pair runs in a worker thread

    def _power(self, on):
        self.row.set_sub("turning on…" if on else "turning off…")
        self._act(self.app.bt.set_power, (on,), "Bluetooth on" if on else "Bluetooth off", switch=self.row.switch)

    def _scan(self):
        self.scanning = True
        self.render()
        self.load(scan=True)

    def _dev_tap(self, d):
        bt = self.app.bt
        acts = []
        if d["connected"]:
            acts.append(("Disconnect", "normal", lambda: self._act(bt.disconnect, (d["mac"],), f"{d['name']} disconnected")))
        elif d["paired"]:
            acts.append(("Connect", "primary", lambda: (self.app.toast(f"Connecting to {d['name']}…"),
                                                        self._act(bt.connect, (d["mac"],), f"{d['name']} connected"))))
        else:
            acts.append(("Pair and connect", "primary", lambda: self._pair(d)))
        acts.append(("Details", "normal", lambda: self._dev_info(d)))
        if d["paired"]:
            acts.append(("Remove device", "danger", lambda: self._act(bt.remove, (d["mac"],), f"{d['name']} removed")))
        self.app.sheet(d["name"], d["mac"], acts)

    def _dev_info(self, d):
        app, bt = self.app, self.app.bt

        def show(info):
            if not isinstance(info, dict):
                app.toast("No details available")
                return
            lines = [f"Address: {d['mac']}", f"Type: {info['type'] or 'unknown'}",
                     f"Battery: {info['battery']}%" if info["battery"] is not None else "Battery: not reported",
                     f"Trusted: {'yes (reconnects by itself)' if info['trusted'] else 'no'}"]
            app.sheet(info["name"], "\n".join(lines), [
                ("Untrust" if info["trusted"] else "Trust", "normal",
                 lambda: self._act(bt.set_trusted, (d["mac"], not info["trusted"]),
                                   "Untrusted" if info["trusted"] else "Trusted"))], close_label="Close")
        app.bg(lambda: bt.device_info(d["mac"]), show)


# ====================================================================== Update
# its own folder (nobody else can put a file there), short time limits, and a reason when it fails
# Only this file from Kali's own server, no mirror, and only when it holds nothing but Kali's keys: whoever gets a
# key in here can install anything. (Fingerprints: https://www.kali.org/blog/new-kali-archive-signing-key/)
KEY_SCRIPT = r"""d=$(mktemp -d) && cd "$d" || exit 1
trap 'rm -rf "$d"' EXIT
no() { echo "$1"; exit 1; }
wget -q -T 20 -t 3 --max-redirect=0 -O key.gpg https://archive.kali.org/archive-keyring.gpg && [ -s key.gpg ] ||
    no "The key could not be downloaded. Check the internet connection and the clock, then try again."
known=" 827C8569F2518CC677FECA1AED65462EC8D5E4C5 44C6513A8E4FB3D30875F758ED444FF07D8D0BF6 "
if command -v gpg >/dev/null 2>&1; then
    found=$(GNUPGHOME="$d" gpg --batch --show-keys --with-colons key.gpg 2>/dev/null |
        awk -F: '$1 == "pub" { main = 1 } $1 == "fpr" && main { print $10; main = 0 }')
    [ -n "$found" ] || no "What was downloaded is not a key. Nothing was changed."
    for f in $found; do
        case $known in *" $f "*) ;; *) no "This is not a key of Kali that Tapdeck knows. Nothing was changed. Update Tapdeck first." ;; esac
    done
else
    echo "603374c107a90a69d983dbcb4d31e0d6eedfc325  key.gpg" | sha1sum -c --status ||
        no "This is not the key of Kali that Tapdeck knows. Nothing was changed. Update Tapdeck first."
fi
install -m 644 key.gpg "${TAPDECK_KEYRING:-/usr/share/keyrings/kali-archive-keyring.gpg}"
"""


def wifi_icon(n):
    """As many arcs as the signal is strong, with a lock when the network needs a password."""
    return f"wifi{1 if n['signal'] < 40 else 2 if n['signal'] < 70 else 3}" + ("_lock" if n["security"] else "")


def chain(s):
    """The commands behind "Update now", in the order they run. (apt's full-upgrade and dist-upgrade are the
    same thing, so it runs once.)"""
    return (["sudo apt update", "sudo apt full-upgrade -y" if s["upd_full"] else "sudo apt upgrade -y"]
            + (["sudo apt autoremove -y"] if s["upd_autoremove"] else []) + (["sudo apt clean"] if s["upd_clean"] else [])
            + ["sudo reboot (only if the update needs it" + (")" if s["upd_reboot"] else "; it asks first)")])


class UpdatePage:
    """Simple: one Update button (and Check). Advanced: upgrade mode, autoremove, clean, repair."""

    def __init__(self, app):
        self.app = app
        self.show_log = False
        app.header("System update")
        self.area = app.scroll()
        self.box = self.area.inner
        self.reboot = False
        self.online = None
        app.bg(lambda: app.reboot_required(), self._reboot_known)
        app.bg(app.online, self._online_known)
        self.render()

    def _online_known(self, ok):
        self.online = ok is True
        if ok is False and not self.app.preview:
            self.app.bg(netmod.connectivity, self._portal_known)

    def _portal_known(self, state):
        if state == "portal" and self.box.winfo_exists():
            self.portal = True
        if self.box.winfo_exists() and (self.app.update_job is None or self.app.update_job.state != "running"):
            self.render()

    def _reboot_known(self, need):
        if self.reboot == (need is True):
            return                            # drawn like that already
        self.reboot = need is True
        if self.box.winfo_exists() and (self.app.update_job is None or self.app.update_job.state != "running"):
            self.render()

    def render(self):
        app, p = self.app, self.app.pal
        if not self.box.winfo_exists():
            return
        for w in self.box.winfo_children():
            w.destroy()
        job = app.update_job
        last = app.s["last_update"]
        if self.reboot and not (job and job.state == "running"):
            bar = tk.Frame(self.box, bg="#f2a200", padx=12, pady=8)
            bar.pack(fill="x", pady=(0, 6))
            # the button first: it keeps its width, and large text wraps instead
            Button(bar, p, "Reboot", kind="danger", font=app.f_bold, height=44, width=110, bg="#f2a200",
                   command=lambda: app._confirm_power("Reboot", "reboot")).pack(side="right", padx=(8, 0))
            tk.Label(bar, text="A reboot is needed to finish the last update.", bg="#f2a200", fg="#141414",
                     font=app.f_bold, anchor="w", justify="left", wraplength=app.wrap(460)).pack(side="left", fill="x", expand=True)
        if job is None or job.state != "running":
            if job is None and self.online is False:
                if getattr(self, "portal", False):
                    _card(app, self.box, "wifi_off", "This Wi-Fi needs a login",
                          ["You are connected, but the network shows a login page first (hotel, café, guest Wi-Fi).",
                           "Log in, then come back here."], "#f2a200")
                    Button(self.box, p, "Log in", icon="web", kind="primary", font=app.f_key, height=64, width=400,
                           command=app.open_portal).pack(fill="x", pady=(8, 0))
                else:
                    _card(app, self.box, "wifi_off", "No internet connection",
                          ["Updates need the internet. Connect to Wi-Fi or plug in a cable, then come back.",
                           f"Last update: {last}" if last else "Not updated from Tapdeck yet"], "#f2a200")
                    Button(self.box, p, "Open Wi-Fi", icon="wifi", kind="primary", font=app.f_key, height=64,
                           width=400, command=lambda: app.go("wifi")).pack(fill="x", pady=(8, 0))
            elif job is None:
                _card(app, self.box, "update", "Ready to update",
                      [f"Last update: {last}" if last else "Not updated from Tapdeck yet",
                       "Update now runs all the commands below, one after the other."])
            else:
                ok = job.state == "done"
                took = int((job.finished or time.time()) - job.started)
                ended = f"Finished in {took // 60} min {took % 60} s" if took >= 0 else \
                    time.strftime("Finished on %d %b, %H:%M", time.localtime(job.finished))      # while Tapdeck was closed
                problem = getattr(job, "problem", None)
                _card(app, self.box, "shield" if ok else ("wifi_off" if problem == "offline" else "x"), job.summary(),
                      ([ended] + job.notes()) if ok else [job.detail] + job.notes(),
                      ("#f2a200" if job.partial else "#2fbf71") if ok else "#f0524f")
                fix = None if ok else {"offline": ("Open Wi-Fi", "wifi", lambda: app.go("wifi")),
                                       "repair": ("Repair interrupted installs", "refresh",
                                                  lambda: self.start("repair")),
                                       "key": ("Install the current signing key", "shield", self._fix_key)}.get(problem)
                if fix:
                    Button(self.box, p, fix[0], icon=fix[1], kind="primary", font=app.f_bold, height=60, width=400,
                           command=fix[2]).pack(fill="x", pady=(8, 0))
                if ok and job.kind == "check" and job.upgradable:
                    Button(self.box, p, f"See {len(job.upgradable)} packages: old and new version, install one by one",
                           icon="doc", kind="primary", font=app.f_bold, height=60, width=400,
                           command=lambda: app.go("packages", items=list(job.upgradable))).pack(fill="x", pady=(8, 0))
            fix_shown = job is not None and job.state == "failed" and getattr(job, "problem", None) in ("offline", "repair", "key")
            Button(self.box, p, "Update now", icon="update",
                   kind="normal" if (self.online is False or fix_shown) else "primary",
                   font=app.f_key, height=72, width=400,
                   command=lambda: self.start("update")).pack(fill="x", pady=(8, 0))
            row = tk.Frame(self.box, bg=p["bg"])
            row.pack(fill="x", pady=(8, 0))
            Button(row, p, "Only check", icon="search", font=app.f_bold, height=56, width=150,
                   command=lambda: self.start("check")).pack(side="left", expand=True, fill="x", padx=(0, 6))
            Button(row, p, "Packages", icon="doc", font=app.f_bold, height=56, width=150,
                   command=lambda: app.go("packages")).pack(side="left", expand=True, fill="x", padx=(0, 6 if job else 0))
            if job is not None:
                Button(row, p, "Hide details" if self.show_log else "Show details", font=app.f_bold, height=56,
                       width=200, command=self.toggle_log).pack(side="left", expand=True, fill="x")
        else:
            _card(app, self.box, "refresh", f"Step {max(1, job.step)} of {job.total}: {job.step_label}",
                  [f"Keep the {app.device} powered. You can leave this page; it keeps going."])
            self.bar = ProgressBar(self.box, p, height=16)
            self.bar.pack(fill="x", pady=(6, 4))
            self.bar.set(job.progress)
            self.pct = tk.Label(self.box, text="", bg=p["bg"], fg=p["fg"], font=app.f_bold, anchor="w")
            self.pct.pack(fill="x")
            self.detail = tk.Label(self.box, text="", bg=p["bg"], fg=p["mut"], font=app.f_small, anchor="w",
                                   justify="left", wraplength=app.wrap(600))
            self.detail.pack(fill="x")
            row = tk.Frame(self.box, bg=p["bg"])
            row.pack(fill="x", pady=(8, 0))
            Button(row, p, "Hide details" if self.show_log else "Show details", font=app.f_bold, height=52,
                   width=200, command=self.toggle_log).pack(side="left", expand=True, fill="x", padx=(0, 6))
            Button(row, p, "Watch in terminal", icon="term", font=app.f_bold, height=52, width=200,
                   command=self.watch).pack(side="left", expand=True, fill="x")
        if self.show_log and job is not None:
            self.log = tk.Text(self.box, bg=p["bar"], fg=p["fg"], font=("DejaVu Sans Mono", app.f_small[1]),
                               relief="flat", height=9, wrap="char", highlightthickness=0)
            self.log.pack(fill="x", pady=(8, 0))
            self.log.insert("end", "\n".join(filter(None, (_log_line(l) for l in job.log[-300:]))))
            self.log.see("end")
            self.log.configure(state="disabled")
        if job is None or job.state != "running":
            app._section(self.box, "What “Update now” runs")
            self.cmds = tk.Frame(self.box, bg=p["bar"], padx=12, pady=8)
            self.cmds.pack(fill="x", pady=(0, 6))
            self._commands()
            from . import __version__
            app._section(self.box, f"Tapdeck app · version {__version__}")
            latest = app.s["tapdeck_latest"]
            from .selfupdate import is_newer
            if latest and is_newer(latest, __version__) and latest != getattr(app, "_auto_installed", None) \
                    and not getattr(app, "_auto_installing", False):
                Button(self.box, p, f"Install Tapdeck {latest}", icon="update", kind="primary", font=app.f_bold,
                       height=56, width=400, command=lambda: self._tapdeck_install(latest)).pack(fill="x", pady=(0, 6))
            Button(self.box, p, "Check for new Tapdeck updates", icon="refresh", font=app.f_bold, height=56,
                   width=400, command=self._tapdeck_check).pack(fill="x")
            tk.Frame(self.box, bg=p["bg"], height=6).pack()
            Expander(self.box, p, "Advanced", self._advanced, font=app.f_bold, small=app.f_small,
                     sub="upgrade mode, cleanup, repair, GitHub").pack(fill="x", pady=(4, 10))
        self.update_view()
        app.repaint()
        if job is not None and job.state == "running" and self._on_change not in job.listeners:
            job.listeners.append(self._on_change)

    def _commands(self):
        """The numbered list; drawn again when a switch under Advanced changes it."""
        app, p = self.app, self.app.pal
        for w in self.cmds.winfo_children():
            w.destroy()
        for i, cmd in enumerate(chain(app.s), 1):
            tk.Label(self.cmds, text=f"{i}  {cmd}", bg=p["bar"], fg=p["fg"], font=("DejaVu Sans Mono", app.f_small[1]),
                     anchor="w").pack(fill="x")

    def _switch(self, key, on):
        self.app.s.set(key, on)
        if self.cmds.winfo_exists():
            self._commands()

    def _advanced(self, body):
        app, p = self.app, self.app.pal
        for key, title, sub in (("upd_full", "Full upgrade", "like apt full-upgrade; off = safe 'apt upgrade' "
                                                               "that never removes packages"),
                                ("upd_autoremove", "Remove unused packages", "apt autoremove after upgrading"),
                                ("upd_clean", "Clean the download cache", "apt clean; frees space on the SD card")):
            SwitchRow(body, p, title, sub, app.s[key], lambda v, k=key: self._switch(k, v), font=app.f_bold,
                      small=app.f_small).pack(fill="x", pady=(0, 4))
        SwitchRow(body, p, "Reboot by itself when needed", "after an update that needs it, with 30 seconds to say no",
                  app.s["upd_reboot"], lambda v: self._switch("upd_reboot", v), font=app.f_bold,
                  small=app.f_small).pack(fill="x", pady=(0, 4))
        Row(body, p, "Repair interrupted installs", "finishes installs that were cut off",
            icon="tool", font=app.f_bold, small=app.f_small, command=lambda: self.start("repair"),
            height=62, width=500).pack(fill="x", pady=(4, 0))
        SwitchRow(body, p, "Check automatically", "every 3 hours: new Tapdeck version and system updates (shows a notice)",
                  app.s["auto_update"], lambda v: app.s.set("auto_update", v), font=app.f_bold,
                  small=app.f_small).pack(fill="x", pady=(4, 0))
        SwitchRow(body, p, "Install Tapdeck updates automatically",
                  "a new Tapdeck version is installed in the background; you choose when to restart",
                  app.s["auto_install"], lambda v: app.s.set("auto_install", v), font=app.f_bold,
                  small=app.f_small).pack(fill="x", pady=(4, 0))
        has = bool(app.s["github_token"])
        Row(body, p, "GitHub token for Tapdeck updates", ("token saved · tap to change or remove" if has else
            "normally not needed; helps when GitHub limits the update check"), icon="key",
            font=app.f_bold, small=app.f_small, command=self._token, height=62, width=500).pack(fill="x", pady=(4, 0))

    # ---------------- Tapdeck's own updates (GitHub Releases)
    def _token(self):
        app = self.app
        app.ask_text("GitHub token", "A fine-grained token with read access to Tapdeck-version1 (empty = remove)",
                     secret=True, ok_label="Save",
                     on_submit=lambda t, d: (d.close(), app.s.set("github_token", t.strip()),
                                             app.toast("Token saved" if t.strip() else "Token removed")))

    def _fix_key(self):
        """Expired Kali signing key: fetch the current keyring package straight from the archive."""
        app = self.app

        def done(rc, out):
            app._key_fixing = False
            app.toast("Key installed: update again" if rc == 0 else out.strip()[-160:] or "The key could not be installed")

        def go():
            if getattr(app, "_key_fixing", False):
                return
            app._key_fixing = True
            app.toast("Installing the current signing key…")
            app.root_runner.run(KEY_SCRIPT, on_done=done)
        app.as_root("install the current Kali signing key", None, None, then=go)

    def _tapdeck_check(self):
        app = self.app
        su = app.selfupdate
        from . import __version__
        app.toast("Checking GitHub for Tapdeck updates…")

        def work():
            try:
                return su.latest_release(app.s["github_token"] or os.environ.get("GITHUB_TOKEN"))
            except Exception as exc:          # keep the error kind for the right message and buttons
                return exc

        def done(res):
            if isinstance(res, dict):
                app.s.set("tapdeck_latest", res["tag"])
                if su.is_newer(res["tag"], __version__):
                    notes = "\n".join(l for l in res["notes"].splitlines() if l.strip())[:420]
                    app.sheet(f"{res['name']} is available", f"You have {__version__}. Released {res['published']}.\n{notes}",
                              [("Install update", "primary", lambda: self._tapdeck_install(res["tag"]))],
                              close_label="Later")
                else:
                    app.toast(f"Tapdeck {__version__} is the newest version")
                return
            self.show_update_error("Can't check for Tapdeck updates", res)
        app.bg(work, done)

    def show_update_error(self, title, err, retry=None):
        """One place that turns an update error into a clear sheet with the buttons that can fix it."""
        app = self.app
        kind = getattr(err, "kind", "other")
        msg = err[1] if isinstance(err, tuple) and len(err) > 1 else str(err)
        acts = []
        from .selfupdate import NET_KINDS
        net = kind in NET_KINDS
        retry = retry or self._tapdeck_check
        if net:
            acts.append(("Open Wi-Fi", "primary", lambda: app.go("wifi")))
            acts.append(("Try again", "normal", retry))
        elif kind in ("auth", "rate", "notfound", "other"):
            acts.append(("Add GitHub token…", "normal", self._token))
            if shutil.which("gh") and not app.preview:
                from . import terminal
                acts.insert(0, ("Log in with gh (terminal)", "primary",
                                lambda: app.term_new("GitHub login", "gh auth login", force=True) if app.phone and app.term_usable()
                                else terminal.open_in_terminal("GitHub login", "gh auth login", app.s["terminal"], "wait")))
        else:
            acts.append(("Try again", "primary", retry))
        app.sheet(title, msg, acts, close_label="Close", icon="wifi_off" if net else None)

    def _tapdeck_install(self, tag):
        app = self.app
        su = app.selfupdate
        if getattr(app, "_auto_installing", False):          # here or by "Install Tapdeck updates automatically"
            app.toast("Tapdeck is being installed already")
            return
        app._auto_installing = True
        from .selfupdate import load_all_parts
        load_all_parts()

        def ended(ok):
            app._auto_installing = False
            if ok:
                app._auto_installed = tag                    # don't offer it again while the restart waits
            if app.update_job is None or app.update_job.state != "running":
                self.render()

        def ask_restart():
            app.confirm("Tapdeck updated", f"{app.copy_note()}{tag} is installed. Restart Tapdeck to use it?", "Restart",
                        lambda: self._restart_new(su))
        if app.term_usable():
            # run the installer in the Tapdeck terminal: every [ OK ] / [FAIL] check is visible and
            # sudo can ask for the password there when new system packages are needed
            def ready(src):
                if not isinstance(src, str):
                    ended(False)
                    self.show_update_error("Tapdeck update failed", src, retry=lambda: self._tapdeck_install(tag))
                    return

                def finished(sess):
                    app._system_work -= 1
                    if hasattr(su, "cleanup"):
                        su.cleanup(src)                # the download is installed now: remove it
                    # Tapdeck itself comes first: stopped at the password or the extra programs, it is there
                    there = sess.exit_code != 0 and hasattr(su, "installed_version") and \
                        su.parse_version(su.installed_version() or "0") == su.parse_version(tag)
                    ended(sess.exit_code == 0 or there)
                    if there:
                        app.confirm("Tapdeck updated", f"{app.copy_note()}{tag} is installed, but some extra programs may "
                                    "be missing. Restart Tapdeck to use it?", "Restart", lambda: self._restart_new(su))
                    elif sess.exit_code == 0:
                        ask_restart()
                    else:
                        app.sheet("Tapdeck update failed", "It was stopped before it was finished. Start it again."
                                  if getattr(sess, "killed", False) else
                                  f"{tag} was not installed; the version you have keeps working. The terminal shows "
                                  "what went wrong (look for FAIL).", [], close_label="Close")
                sess = app.term_new(f"Update {tag}", f"bash {shlex.quote(src)}/install.sh", on_done=finished, force=True)
                if sess is None:
                    ended(False)                       # it did not start here: on_done never comes
                else:
                    app._system_work += 1
                    sess.restart = lambda: self._tapdeck_install(tag)      # (the download is gone by then)
            app.toast(f"Downloading {tag}…")
            def fetch():
                try:
                    return su.prepare_release(tag, app.s["github_token"] or os.environ.get("GITHUB_TOKEN"))
                except Exception as exc:
                    return exc
            app.bg(fetch, ready)
            return
        log = lambda text: app.call_soon(app.toast, text)

        def done(res):
            ended(isinstance(res, str))
            if isinstance(res, str):
                ask_restart()
            else:
                msg = res[1] if isinstance(res, tuple) and len(res) > 1 else str(res)
                app.sheet("Tapdeck update failed", msg, [], close_label="Close")
        app.bg(lambda: su.install_release(tag, app.s["github_token"] or os.environ.get("GITHUB_TOKEN"), log), done)

    def _restart_new(self, su):
        app = self.app
        if app.preview:
            app.toast("Preview: Tapdeck would restart now")
            return
        cmd = su.restart_command()
        if cmd:
            app.shutdown()
            os.execv(cmd[0], cmd + [a for a in sys.argv[1:] if a.startswith("--")])
        app._restart()

    def _on_change(self):
        if not self.box.winfo_exists():
            raise RuntimeError("page gone")  # removes this listener
        job = self.app.update_job
        if job.state != "running" or getattr(self, "_shown_step", None) != job.step:
            if job.state != "running":
                self.app.bg(self.app.reboot_required, self._reboot_known)
            self.render()
            return
        self.update_view()

    def update_view(self):
        job = self.app.update_job
        if not job or job.state != "running" or not hasattr(self, "bar") or not self.bar.winfo_exists():
            return
        self._shown_step = job.step
        self.bar.set(job.progress)
        self.pct.configure(text=f"{int(job.progress * 100)} %" + ("  ·  repairing, then it goes on" if job.healing else ""))
        self.detail.configure(text=job.healing + "…" if job.healing else job.detail)
        if self.show_log and getattr(self, "log", None) is not None and self.log.winfo_exists():
            l = _log_line(job.log[-1]) if job.log else ""
            if l:
                self.log.configure(state="normal")
                self.log.insert("end", "\n" + l)
                self.log.see("end")
                self.log.configure(state="disabled")

    def toggle_log(self):
        self.show_log = not self.show_log
        self.render()

    WATCH = "System update"

    def watch(self):
        """The same log live in a terminal tab. The update itself runs on its own: closing the tab stops nothing."""
        app = self.app
        there = next((s for s in app.sessions if s.alive and s.title == self.WATCH), None)
        if there is None:
            app.term_new(self.WATCH, updater.watch_command(), force=True)
        else:
            app.term_cur = app.sessions.index(there)
            app.go("terminal")

    def start(self, kind="update"):
        app = self.app
        if (app.update_job and app.update_job.state == "running") or getattr(app, "_update_starting", False):
            return
        single = app.pkg_installs is not None and app.pkg_installs.running        # (those make way: Installs.next)
        if kind != "check" and not single and app.update_running():
            app.toast("Something else is being installed. Try again when it is finished.")
            return
        app._update_starting = True
        s = app.s
        script = {"update": lambda: updater.build_script(s["upd_full"], s["upd_autoremove"], s["upd_clean"]),
                  "check": lambda: updater.CHECK_SCRIPT, "repair": lambda: updater.REPAIR_SCRIPT}[kind]()
        reason = {"update": "update the system", "check": "check for updates", "repair": "repair the package system"}[kind]

        def go():
            app._update_starting = False
            job = updater.UpdateJob()
            job.kind = kind
            app.update_job = job

            app.root_runner.run(script, on_line=job.feed, on_done=lambda rc, out: app.update_finished(job, rc))
            if self.box.winfo_exists():
                self.render()
        app.as_root(reason, None, None, then=go, on_cancel=lambda: setattr(app, "_update_starting", False))


def _ip_ok(text):
    import ipaddress
    t = text.strip()
    if not t:
        return None
    try:
        ipaddress.IPv4Address(t)
        return None
    except ValueError:
        return "Not an IPv4 address"


def _cidr_ok(text):
    import ipaddress
    t = text.strip()
    try:
        ipaddress.IPv4Interface(t if "/" in t else t + "/24")
        return None
    except ValueError:
        return "Use an address like 192.168.1.50/24"


def _log_line(line):
    """Readable log line, or None for machine status lines."""
    if line.startswith(("dlstatus:", "pmstatus:", "@@DONE", "@@TRY 1", "@@PARTIAL", "@@UPGRADABLE")):
        return None
    if line.startswith("@@HEAL "):
        return "-- repairing: " + line[7:]
    if line.startswith("@@TRY "):
        return f"-- trying again ({line[6:].strip()} of 4)"
    if line.startswith("@@WARN "):
        return "-- " + line[7:]
    if line.startswith("@@STEP "):
        parts = line.split(" ", 3)
        return f"== {parts[3] if len(parts) > 3 else ''} =="
    return line


def _short(text):
    from .net import explain_nmcli
    nice = explain_nmcli(text)
    if nice:
        return nice
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    msg = lines[-1] if lines else "Failed"
    msg = msg.replace("Error: ", "")
    return msg[:110]


def _short_bt(text):
    """Why something with Bluetooth failed. (_short() would explain it with advice about the Wi-Fi router.)"""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()] or ["Failed"]
    msg = next((l for l in reversed(lines) if l.startswith(("Failed to", "Paired, but"))), lines[-1])
    if any(t in msg for t in ("page-timeout", "timed out", "AuthenticationTimeout")):
        return ("Paired, but it could not connect. " if msg.startswith("Paired, but") else "") + \
            "The device did not answer. Switch it on and bring it closer."
    return msg[:110]
