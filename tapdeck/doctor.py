"""`tapdeck --doctor`: print what Tapdeck detects on this machine. Read-only, no display needed."""
import os
import platform
import shutil
import sys

TOOLS = ["nmcli", "nmtui", "iw", "iwgetid", "rfkill", "bluetoothctl", "brightnessctl", "xrandr", "xinput", "xset",
         "kscreen-doctor", "wpctl", "pactl", "amixer", "xdg-open", "gio", "udisksctl", "loginctl", "vcgencmd",
         "x11vnc", "spectacle", "gnome-screenshot", "xfce4-screenshooter", "scrot", "grim", "sudo", "ping"]


def _safe(fn, default="error"):
    try:
        return fn()
    except Exception as exc:  # the report must never crash
        return f"{default}: {exc}"


def report():
    from . import audio, bt, catalog, monitor, net, screen, sysinfo, terminal
    from .settings import config_file
    lines = []
    add = lines.append
    add("Tapdeck doctor")
    add(f"  python      {sys.version.split()[0]} on {platform.platform()}")
    try:
        import tkinter
        add(f"  tk          {tkinter.TkVersion}")
    except ImportError:
        add("  tk          MISSING (sudo apt install python3-tk)")
    add(f"  desktop     {os.environ.get('XDG_CURRENT_DESKTOP', '?')}  session {os.environ.get('XDG_SESSION_TYPE', '?')}")
    add(f"  settings    {config_file()}")
    add(f"  terminal    {terminal.pick_terminal('auto') or 'NONE FOUND'}  (installed: {', '.join(terminal.installed_terminals()) or '-'})")
    apps = _safe(catalog.load_apps, [])
    if isinstance(apps, list):
        cats = catalog.build_categories(apps)
        add(f"  apps        {len(apps)} in {len(cats)} tiles: {', '.join(c.label for c in cats[:8])}{' …' if len(cats) > 8 else ''}")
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
    a = _safe(audio.status, {})
    add(f"  audio       {a.get('tool') if isinstance(a, dict) else a}")
    add(f"  status bar  {_safe(sysinfo.snapshot)}")
    thr = _safe(monitor.throttled)
    add(f"  pi power    {'fine' if thr == [] else (thr if thr else 'unknown (no vcgencmd)')}")
    return "\n".join(lines)


def main():
    print(report())
