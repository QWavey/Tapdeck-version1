"""PocketTerm35 setup page: runs setup.sh from QWavey/Unofficial-Setup-Waveshare-PocketTerm35
in a terminal (so its own questions are answered there), plus quick checks of the result."""
import os
import shlex
import subprocess
import threading
import tkinter as tk

from . import terminal
from .ui import Button, SwitchRow

REPO_URL = "https://github.com/QWavey/Unofficial-Setup-Waveshare-PocketTerm35"
CLONE_DIR = os.path.expanduser("~/Unofficial-Setup-Waveshare-PocketTerm35")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def find_setup(custom=""):
    for p in [custom, os.environ.get("TAPDECK_SETUP", ""),
              os.path.join(HERE, "upstream", "setup.sh"),
              os.path.join(CLONE_DIR, "setup.sh")]:
        if p and os.path.isfile(p):
            return p
    return None


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def _run(argv):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=4)
        return r.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None


def checks():
    """List of (state, title, detail). state: ok | warn | bad | info."""
    out = []
    model = (_read("/proc/device-tree/model") or "").replace("\x00", "").strip()
    out.append(("info" if model else "warn", "Board", model or "not a Raspberry Pi (or unknown)"))
    gen = "5" if "Pi 5" in model else "4" if "Pi 4" in model else None
    kernel = os.uname().release if hasattr(os, "uname") else "?"
    out.append(("ok" if kernel.startswith("6.12.34+rpt") else "info", "Kernel", kernel))

    cfg_path = next((p for p in ("/boot/firmware/config.txt", "/boot/config.txt") if os.path.isfile(p)), None)
    cfg = _read(cfg_path) if cfg_path else None
    if cfg is None:
        out.append(("warn", "Boot config", "config.txt not found"))
    else:
        lines = {l.strip() for l in cfg.splitlines()}
        want = ["dtparam=i2c_arm=on", "dtoverlay=dwc2,dr_mode=host"]
        if gen:
            want.append(f"dtoverlay=waveshare-35dpi-{gen}b")
        missing = [w for w in want if w not in lines]
        out.append(("bad" if missing else "ok", "Display overlay lines",
                    "missing: " + ", ".join(missing) if missing else f"all present in {cfg_path}"))
        if gen:
            dtbo = os.path.join(os.path.dirname(cfg_path), "overlays", f"waveshare-35dpi-{gen}b.dtbo")
            out.append(("ok" if os.path.isfile(dtbo) else "bad", "Overlay file", dtbo))

    devices = _read("/proc/bus/input/devices") or ""
    out.append(("ok" if "Goodix" in devices else "warn", "Touch controller",
                "Goodix GT911 found" if "Goodix" in devices else "Goodix touchscreen not listed"))
    out.append(("ok" if os.path.isfile("/etc/udev/rules.d/99-touchscreen.rules") else "warn",
                "Multitouch rule", "/etc/udev/rules.d/99-touchscreen.rules"))

    nm = _run(["nmcli", "-t", "-f", "DEVICE,STATE", "device"])
    if nm is None:
        out.append(("warn", "NetworkManager", "nmcli not available"))
    else:
        states = dict(l.split(":", 1) for l in nm.splitlines() if ":" in l)
        bad = [d for d in ("eth0", "wlan0") if states.get(d, "").startswith("unmanaged")]
        detail = ", ".join(f"{d}: {states[d]}" for d in ("eth0", "wlan0") if d in states) or "no eth0/wlan0"
        out.append(("bad" if bad else "ok", "Network devices", detail))
    networkd = _run(["systemctl", "is-enabled", "systemd-networkd"])
    if networkd:
        off = networkd in ("masked", "masked-runtime", "disabled", "not-found")
        runs = _run(["systemctl", "is-active", "systemd-networkd"]) == "active"
        out.append(("ok" if off and not runs else "warn", "Second network service",
                    "systemd-networkd is off, as it should be" if off and not runs else
                    f"systemd-networkd is {'running' if runs else networkd} and can disturb Wi-Fi. The setup script turns it off."))
    dm = _read("/etc/X11/default-display-manager")
    if dm:
        out.append(("info", "Display manager", dm.strip()))
    out.append(("info", "Desktop", os.environ.get("XDG_CURRENT_DESKTOP", "unknown")))
    return out


def page(app):
    p = app.pal
    s = app.s
    app.header("PocketTerm35 setup")
    area = app.scroll()
    f = area.inner
    path = find_setup(s["setup_script"])
    opts = app.__dict__.setdefault("_setup_opts", {"desktop": True, "network": True, "wifi": False, "reboot": False})

    app._section(f, "Setup script")
    if path:
        tk.Label(f, text=path, bg=p["bg"], fg=p["fg"], font=app.f_small, anchor="w", wraplength=app.wrap(580),
                 justify="left").pack(fill="x", padx=4)
    else:
        tk.Label(f, text="The setup script prepares screen, touch and Wi-Fi of the PocketTerm35. It is not on this device yet.",
                 bg=p["bg"], fg=p["mut"], font=app.f_body, anchor="w", justify="left", wraplength=app.wrap(580)).pack(fill="x", padx=4)

    def download():
        if app.preview:
            app.toast("Preview: would download setup.sh with git")
            return
        if os.path.isdir(os.path.join(CLONE_DIR, ".git")):
            cmd = f"git -C {shlex.quote(CLONE_DIR)} pull --ff-only"
        else:
            cmd = f"git clone {REPO_URL} {shlex.quote(CLONE_DIR)}"
        ok, msg = terminal.open_in_terminal("Get setup.sh", cmd, s["terminal"], "wait")
        app.toast(msg + " · reopen this page when done")

    Button(f, p, "Update the setup script" if path else "Download the setup script", icon="refresh", command=download,
           font=app.f_bold, height=58, width=300).pack(fill="x", pady=(6, 0))

    if path:
        app._section(f, "What the script should do")
        for key, label in (("desktop", "Switch to KDE Plasma (removes XFCE)"),
                           ("network", "Hand Wi-Fi and LAN to NetworkManager"),
                           ("wifi", "Ask for a Wi-Fi network to save"),
                           ("reboot", "Reboot when finished")):
            SwitchRow(f, p, label, "", opts[key], lambda v, k=key: opts.__setitem__(k, v),
                      font=app.f_bold, small=app.f_small, height=58).pack(fill="x", pady=(0, 4))
        tk.Label(f, text="The boot overlay and the multitouch rule always run. The script asks before it removes "
                         "XFCE and before it restarts the network. Answer in the terminal.",
                 bg=p["bg"], fg=p["mut"], font=app.f_small, anchor="w", justify="left", wraplength=app.wrap(580)).pack(fill="x", padx=4, pady=8)

        def run():
            flags = []
            if not opts["desktop"]:
                flags.append("--skip-desktop")
            if not opts["network"]:
                flags.append("--skip-network")
            if opts["wifi"]:
                flags.append("--wifi")
            if opts["reboot"]:
                flags.append("--reboot")
            cmd = "sudo bash " + shlex.quote(path) + "".join(" " + x for x in flags)
            if app.preview:
                app.toast("Preview: would run " + " ".join(["setup.sh"] + flags))
                return
            ok, msg = terminal.open_in_terminal("PocketTerm35 setup", cmd, s["terminal"], "wait")
            app.toast(msg)

        Button(f, p, "Run setup in terminal", icon="term", kind="primary", font=app.f_key, height=68,
               width=300, command=lambda: app.confirm(
                   "Run PocketTerm35 setup?",
                   "It changes boot config, desktop and network settings. Every changed file is backed up "
                   "as <file>.pocketterm-bak. You'll be asked for your password in the terminal.",
                   "Run", run)).pack(fill="x", pady=(0, 4))

    app._section(f, "Current state")
    holder = tk.Frame(f, bg=p["bg"])
    holder.pack(fill="x")
    tk.Label(holder, text="Checking…", bg=p["bg"], fg=p["mut"], font=app.f_body).pack(pady=8)
    colors = {"ok": "#2fbf71", "warn": "#f2c200", "bad": "#f0524f", "info": p["mut"]}
    marks = {"ok": "OK", "warn": "!", "bad": "X", "info": "i"}

    def show(results):
        if not holder.winfo_exists():
            return
        for w in holder.winfo_children():
            w.destroy()
        for state, title, detail in results:
            r = tk.Frame(holder, bg=p["tile"], padx=10, pady=6)
            r.pack(fill="x", pady=2)
            tk.Label(r, text=marks[state], bg=colors[state], fg="#141414", font=app.f_bold, width=3).pack(side="left", padx=(0, 10))
            col = tk.Frame(r, bg=p["tile"])
            col.pack(side="left", fill="x", expand=True)
            tk.Label(col, text=title, bg=p["tile"], fg=p["fg"], font=app.f_bold, anchor="w").pack(fill="x")
            tk.Label(col, text=detail, bg=p["tile"], fg=p["mut"], font=app.f_small, anchor="w", justify="left",
                     wraplength=app.wrap(480)).pack(fill="x")

    if app.preview:
        show([("info", "Preview mode", "checks run on the PocketTerm itself"),
              ("ok", "Display overlay lines", "example: all present in /boot/firmware/config.txt"),
              ("ok", "Touch controller", "example: Goodix GT911 found"),
              ("warn", "Second network service", "example: systemd-networkd is enabled and can disturb Wi-Fi. The setup "
                                                "script turns it off.")])
    else:
        threading.Thread(target=lambda: app.call_soon(show, checks()), daemon=True).start()
