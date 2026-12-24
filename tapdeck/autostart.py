"""Start Tapdeck at login through the XDG autostart folder (KDE, GNOME, XFCE all read it)."""
import os
import shutil
import sys

AUTO_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart")
AUTO_FILE = os.path.join(AUTO_DIR, "tapdeck.desktop")


def _quote(arg):
    """Quote one Exec argument per the Desktop Entry spec (double quotes; \\ " ` $ escaped)."""
    if not any(c in arg for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return arg
    return '"' + "".join("\\" + c if c in '"`$\\' else c for c in arg) + '"'


def _entry_lines():
    """Exec (and Path for a checkout) for the autostart entry."""
    launcher = shutil.which("tapdeck") or os.path.expanduser("~/.local/bin/tapdeck")
    if os.path.exists(launcher):
        return [f"Exec={_quote(launcher)}"]
    # running from a checkout: this interpreter, with the checkout as working directory
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return [f"Exec={_quote(sys.executable)} -m tapdeck", f"Path={here}"]


# Start after the desktop is up (KDE phase 2 = after the panel/desktop; GNOME delay in seconds),
# and never in a text-only session.
AUTOSTART_EXTRA = ("Icon=tapdeck\nTerminal=false\nX-GNOME-Autostart-enabled=true\nX-GNOME-Autostart-Delay=3\n"
                   "X-KDE-autostart-phase=2\nX-KDE-autostart-after=panel\n")


def enabled():
    try:
        with open(AUTO_FILE, encoding="utf-8") as fh:
            txt = fh.read()
        return "\nExec=" in txt and "Hidden=true" not in txt and "X-GNOME-Autostart-enabled=false" not in txt
    except OSError:
        return False


def set_enabled(on):
    try:
        if not on:
            if os.path.exists(AUTO_FILE):
                os.remove(AUTO_FILE)
            return True, ""
        os.makedirs(AUTO_DIR, exist_ok=True)
        with open(AUTO_FILE + ".new", "w", encoding="utf-8") as fh:             # (a full disk must not empty the one that works)
            fh.write("[Desktop Entry]\nType=Application\nName=Tapdeck\nComment=Big-tile touch launcher\n"
                     + "".join(l + "\n" for l in _entry_lines())
                     + AUTOSTART_EXTRA)
        os.replace(AUTO_FILE + ".new", AUTO_FILE)
        return True, ""
    except OSError as exc:
        return False, exc.strerror or str(exc)
