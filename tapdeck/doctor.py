"""`tapdeck --doctor`: print what Tapdeck detects on this machine. Read-only, no display needed."""
import os
import platform
import shutil
import sys

TOOLS = ["nmcli", "nmtui", "iw", "iwgetid", "rfkill", "bluetoothctl", "brightnessctl", "xrandr", "xinput", "xset",
         "kscreen-doctor", "wpctl", "pactl", "amixer", "xdg-open", "gio", "udisksctl", "loginctl", "vcgencmd",
         "spectacle", "gnome-screenshot", "xfce4-screenshooter", "scrot", "grim", "sudo", "ping"]


def _safe(fn, default="error"):
    try:
        return fn()
    except Exception as exc:  # the report must never crash
        return f"{default}: {exc}"


def usb_c_port():
    """What is plugged into the Pi's USB-C (dwc2) controller. Decides whether a plug-and-play USB
    link to a PC is possible: the port can only be a USB device if nothing needs it as a host."""
    import glob
    for bus in glob.glob("/sys/bus/usb/devices/usb*"):
        try:
            drv = os.path.basename(os.readlink(os.path.join(bus, "device", "driver")))
        except OSError:
            continue
        if drv != "dwc2":
            continue
        n = os.path.basename(bus)[3:]
        devs = []
        for d in glob.glob(f"/sys/bus/usb/devices/{n}-*"):
            if ":" in os.path.basename(d):
                continue
            try:
                with open(os.path.join(d, "product")) as fh:
                    devs.append(fh.read().strip())
            except OSError:
                devs.append(os.path.basename(d))
        if devs:
            return (f"host mode, in use by: {', '.join(devs)} -> a USB link to a PC is NOT possible "
                    "without losing that device")
        return "host mode, nothing plugged in -> a plug-and-play USB link to a PC IS possible"
    if os.path.exists("/sys/class/udc") and os.listdir("/sys/class/udc"):
        return "device mode available (" + ", ".join(os.listdir("/sys/class/udc")) + ")"
    return "no dwc2 USB-C controller found"


def report():
    from . import audio, bt, catalog, monitor, net, screen, sysinfo, terminal
    from .settings import config_file
    lines = []
    add = lines.append
    add("Tapdeck doctor")
    add(f"  python      {sys.version.split()[0]} on {platform.platform()}")
    try:
        import tkinter
        add(f"  tk          {getattr(tkinter, 'TkVersion', '?')}")
    except ImportError:
        add("  tk          MISSING (sudo apt install python3-tk)")
    add(f"  desktop     {os.environ.get('XDG_CURRENT_DESKTOP', '?')}  session {os.environ.get('XDG_SESSION_TYPE', '?')}")
    from . import device, powerbutton

    def types():                         # (these two need Tk, and a missing Tk is what this may have to report)
        from . import floatkeys
        return floatkeys.usable() and bool(floatkeys.XKeys())

    def icon_themes():
        from . import appicons
        return " > ".join(appicons.Loader([]).chain())
    add(f"  device      {_safe(device.name)}, phone: {_safe(device.is_phone)}, free of camera and corners: {_safe(device.safe_area)}")
    add("  power button " + (_safe(lambda: ", ".join(f"{d['name']} ({'readable' if d['readable'] else 'not readable yet'})"
                                                     for d in powerbutton.devices() if d["only_power"])) or "-"))
    add(f"  typing into other programs  {_safe(types, 'no')}")
    add(f"  settings    {config_file()}")
    add(f"  terminal    {terminal.pick_terminal('auto') or 'NONE FOUND'}  (installed: {', '.join(terminal.installed_terminals()) or '-'})")
    from . import term as _term
    engine = os.path.dirname(_term.pyte.__file__) if _term.pyte else "MISSING"
    add(f"  term engine {'bundled' if '_vendor' in engine else 'system'} pyte ({engine}); "
        f"shell start via {'setsid -c' if shutil.which('setsid') else 'pty.fork (setsid missing)'}")
    try:
        from PIL import ImageTk  # noqa: F401
        pil = "yes"
    except ImportError:
        pil = "no (JPEG in the viewer: sudo apt install python3-pil python3-pil.imagetk)"
    shots = [t for t in ("gnome-screenshot", "spectacle", "xfce4-screenshooter", "grim", "scrot", "import") if shutil.which(t)]
    add(f"  viewer      Pillow {pil}; mpv {'yes' if shutil.which('mpv') else 'no'}")
    add(f"  screenshot  tools: {', '.join(shots) or 'none (the desktop screenshot service is tried)'}")
    apps = _safe(catalog.load_apps, [])
    if isinstance(apps, list):
        cats = catalog.build_categories(apps)
        add(f"  apps        {len(apps)} in {len(cats)} tiles: {', '.join(c.label for c in cats[:8])}{' …' if len(cats) > 8 else ''}")
    svg = "rsvg-convert" if shutil.which("rsvg-convert") else "python3-gi if there (better: sudo apt install librsvg2-bin)"
    add(f"  app icons   themes {_safe(icon_themes)}; SVG through {svg}")
    have = [t for t in TOOLS if shutil.which(t)]
    missing = [t for t in TOOLS if t not in have]
    add(f"  tools       {', '.join(have) or '-'}")
    add(f"  missing     {', '.join(missing) or '-'}")
    st = _safe(net.status, {})
    if isinstance(st, dict):
        add(f"  wifi        NetworkManager {'yes' if st.get('nm') else 'no'}, radio {st.get('radio')}")
        for w in st.get("wifi", []):
            add(f"    {w['name']:<8} mode {w['mode']}, monitor supported: {w['monitor_ok']}, {w['state']}, "
                f"{w['connection'] or '-'}, ip {w['ip'] or '-'}")
        for e in st.get("ethernet", []):
            add(f"    {e['name']:<8} {e['state']}, ip {e['ip'] or '-'}")
    b = _safe(bt.status, {})
    if isinstance(b, dict):
        add(f"  bluetooth   tools {b.get('available')}, adapter {b.get('controller') or '-'}, powered {b.get('powered')}, "
            f"rfkill blocked {b.get('blocked')}")
    s = _safe(screen.status, {})
    r = _safe(screen.rotation, {})
    bl = _safe(screen.blanking, {})
    add(f"  screen      brightness via {s.get('mode') if isinstance(s, dict) else s}, rotation via "
        f"{r.get('how') if isinstance(r, dict) else r}, screen-off timer {bl.get('supported') if isinstance(bl, dict) else bl}")
    for line in _safe(screen.ways, []) or []:
        add(f"    {line}")
    a = _safe(audio.status, {})
    add(f"  audio       {a.get('tool') if isinstance(a, dict) else a}")
    add(f"  status bar  {_safe(sysinfo.snapshot)}")
    add(f"  usb-c port  {_safe(usb_c_port)}")
    thr = _safe(monitor.throttled)
    add(f"  pi power    {'fine' if thr == [] else (thr if thr else 'unknown (no vcgencmd)')}")
    return "\n".join(lines)


def main():
    print(report())
