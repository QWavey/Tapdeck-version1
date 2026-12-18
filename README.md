# Tapdeck version 1

Big-tile touch launcher for the **Waveshare PocketTerm35** (3.5", 640 × 480 touchscreen + keyboard).
Works on **KDE Plasma, GNOME and XFCE**, on X11 and Wayland.

![Tapdeck home screen](docs/home.png)

## What it does

- **Big square tiles** (the "BIG-6" layout, picked from [the concepts](concepts/variants.html)): one tile per menu category, plus **All A–Z** and **System**.
- **A–Z lists**: tap a category and its apps drop down alphabetically, with letter headers.
- **Opens in a terminal**: tap an app, then **Open**. It runs in a terminal window; **close the terminal and the app closes with it**.
- **Nav bar on every screen**: Back · Home · Search · Terminal · System. `Esc` goes back too.
- **Search**: on-screen keyboard for touch-only use. Start typing on the real keyboard from any screen to jump straight into search.
- **Status bar**: Wi-Fi name, IP, CPU temperature, battery (only if the hardware reports one; the stock PocketTerm35 has no fuel gauge) and the clock.
- **Drag to scroll** with fling, and taps that don't fire while you scroll.

The app list is **not hardcoded**. Tapdeck reads the standard desktop menu entries (`.desktop` files) that KDE, GNOME and XFCE all use, so it shows exactly what is installed. Distro menu sections such as Kali's numbered ones become their own tiles. Install a tool, then press **System → Reload app list**.

![All screens](docs/screens.png)

## System menu

| Item | What's in it |
|---|---|
| **Look & feel** | Theme (Dark / Graphite / Light / Contrast), 8 accent colours, text size S/M/L, 2/3/4 tiles per row, full screen auto/on/window, status bar and clock on/off |
| **Terminal** | Automatic or a fixed terminal (konsole, gnome-terminal, ptyxis, kgx, xfce4-terminal, qterminal, xterm and more), and what happens when an app ends: **Smart** / Close / Wait |
| **PocketTerm35 setup** | Runs [`setup.sh`](https://github.com/QWavey/Unofficial-Setup-Waveshare-PocketTerm35) in a terminal with Yes/No switches for KDE, NetworkManager, Wi-Fi and reboot, plus a live check list: overlay lines, .dtbo file, Goodix touch, multitouch rule, eth0/wlan0 managed, systemd-networkd masked |
| **Reload app list** | Re-reads the desktop menu |
| **Wi-Fi & network** | Opens `nmtui` in a terminal |
| **Power** | Reboot, power off (both ask first), restart or quit Tapdeck |

**Smart** closes the terminal when the app ends normally, and keeps it open when the app failed or ended within 3 seconds, so you can read the error or usage text.

## Install

On the PocketTerm35, as your normal user (not root):

```bash
git clone https://github.com/QWavey/Tapdeck-version1.git
cd Tapdeck-version1
./install.sh              # app menu entry "Tapdeck"
./install.sh --autostart  # also start it when you log in
```

The only system package it needs is `python3-tk`. The installer asks for sudo once to install it if it's missing. Everything else goes into your home folder:

| Path | What |
|---|---|
| `~/.local/share/tapdeck/` | the app |
| `~/.local/bin/tapdeck` | launcher |
| `~/.local/share/applications/tapdeck.desktop` | menu entry |
| `~/.config/autostart/tapdeck.desktop` | only with `--autostart` |
| `~/.config/tapdeck/settings.json` | your settings |

Remove it with `./uninstall.sh` (`--purge` also deletes the settings).

Run without installing: `python3 -m tapdeck` from this folder. Options: `--fullscreen`, `--windowed`.
Full screen is automatic on screens up to 800 × 600, so it fills the PocketTerm35 and opens as a 640 × 480 window on a bigger monitor.

## How "close the terminal, close the app" works

Each launch writes a tiny script to `$XDG_RUNTIME_DIR/tapdeck/` (it deletes itself when done) and runs it as the terminal's command. The app is the terminal's foreground job, so closing the window sends it a hang-up and it exits. Apps that need root ask for your password in that terminal.

## Files

```
tapdeck/
  app.py        window, pages, nav bar, search, System menu
  ui.py         touch widgets: tiles, rows, buttons, line icons, drag/fling scrolling
  catalog.py    reads .desktop menu entries, builds categories, search
  terminal.py   picks a terminal per desktop, launches apps in it
  settings.py   settings file, themes, accent colours
  sysinfo.py    status bar readings
  setupwrap.py  PocketTerm35 setup page and checks
data/           menu entry and icon
concepts/       the six layout concepts (open variants.html in a browser)
```

## Requirements

Python 3.9+, Tk 8.6 (`python3-tk`), any of the supported terminals. `nmcli`/`nmtui` and `iwgetid` are optional extras for the status bar and Wi-Fi item.
