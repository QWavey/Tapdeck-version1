"""Start Tapdeck at login through the XDG autostart folder (KDE, GNOME, XFCE all read it)."""
import os
import shutil
import sys

AUTO_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart")
AUTO_FILE = os.path.join(AUTO_DIR, "tapdeck.desktop")


def _exec_line():
    launcher = shutil.which("tapdeck") or os.path.expanduser("~/.local/bin/tapdeck")
    if os.path.exists(launcher):
        return launcher
    # running from a checkout: start this interpreter in this folder
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return f'sh -c "cd \\"{here}\\" && exec {sys.executable} -m tapdeck"'


def enabled():
    try:
        with open(AUTO_FILE, encoding="utf-8") as fh:
            txt = fh.read()
        return "Hidden=true" not in txt and "X-GNOME-Autostart-enabled=false" not in txt
    except OSError:
        return False


def set_enabled(on):
    try:
        if not on:
            if os.path.exists(AUTO_FILE):
                os.remove(AUTO_FILE)
            return True, ""
        os.makedirs(AUTO_DIR, exist_ok=True)
        with open(AUTO_FILE, "w", encoding="utf-8") as fh:
            fh.write("[Desktop Entry]\nType=Application\nName=Tapdeck\nComment=Big-tile touch launcher\n"
                     f"Exec={_exec_line()}\nIcon=tapdeck\nTerminal=false\nX-GNOME-Autostart-enabled=true\n")
        return True, ""
    except OSError as exc:
        return False, exc.strerror or str(exc)
