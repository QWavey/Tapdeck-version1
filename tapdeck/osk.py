"""The desktop's own on-screen keyboard (GNOME, KDE/Maliit, onboard, squeekboard) can pop up over
Tapdeck. Tapdeck has its own keyboard, so it offers (once) to turn the system one off."""
import os
import re
import shutil
import subprocess

from .privileged import run_user


def _kde_cfg():
    for tool in ("kreadconfig6", "kreadconfig5"):
        if shutil.which(tool):
            return tool
    return None


def detect():
    """List of what is on: 'gnome', 'kde=<its .desktop file>', 'onboard', 'squeekboard'."""
    on = []
    if shutil.which("gsettings"):
        rc, out = run_user(["gsettings", "get", "org.gnome.desktop.a11y.applications", "screen-keyboard-enabled"])
        if rc == 0 and out.strip() == "true":
            on.append("gnome")
    tool = _kde_cfg()
    if tool:
        rc, out = run_user([tool, "--file", "kwinrc", "--group", "Wayland", "--key", "InputMethod"])
        # (fcitx and ibus are no keyboards on the screen: they write Chinese, Japanese …)
        if rc == 0 and out.strip() and not re.search("fcitx|ibus", out, re.I):
            on.append("kde=" + out.strip())
    for name in ("onboard", "squeekboard"):
        if shutil.which("pgrep"):
            rc, _ = run_user(["pgrep", "-x", name])
            if rc == 0:
                on.append(name)
    return on


# GNOME's keyboard also opens by itself after a touch, even when it is off in its settings. Tapdeck's shell
# extension stops that over Tapdeck, as long as this (or "gnome") is on the list of what was switched off.
TOUCH = "gnome-touch"


def found(off=()):
    """detect(), and GNOME's keyboard that comes after a touch, unless it is in `off` (what Tapdeck switched off)."""
    on = detect()
    if not on and not any(x.startswith("gnome") for x in off):
        from .startup import edge_block_status
        st = edge_block_status()
        if st["desktop"] == "gnome" and st["on"]:        # (without the extension Tapdeck can't change it)
            on.append(TOUCH)
    return on


def _autostart(name):
    """(file, text) of the entry that keeps this keyboard from starting at login."""
    return (os.path.expanduser(f"~/.config/autostart/{name}-autostart.desktop"),
            f"[Desktop Entry]\nType=Application\nName={name}\nHidden=true\n")


BACKUP = ".tapdeck-backup"       # your own autostart file waits under this name (the desktop ignores it)


def _is_ours(auto, text):
    with open(auto, encoding="utf-8", errors="replace") as fh:
        return fh.read() == text


def _kde(which):
    """KDE's entry in the list, or None ("kde" alone: noted by a Tapdeck before 1.15)."""
    return next((w for w in which if w == "kde" or w.startswith("kde=")), None)


def disable(which):
    """Turn off what detect() found. Returns (ok, message)."""
    errors = []
    if "gnome" in which:
        rc, out = run_user(["gsettings", "set", "org.gnome.desktop.a11y.applications", "screen-keyboard-enabled", "false"])
        if rc != 0:
            errors.append(out)
    if _kde(which):
        w = "kwriteconfig6" if shutil.which("kwriteconfig6") else "kwriteconfig5"
        rc, out = run_user([w, "--file", "kwinrc", "--group", "Wayland", "--key", "InputMethod", ""])
        if rc != 0:
            errors.append(out)
        for q in ("qdbus6", "qdbus"):
            if shutil.which(q):
                run_user([q, "org.kde.KWin", "/KWin", "reconfigure"])
                break
    for name in ("onboard", "squeekboard"):
        if name in which:
            auto, text = _autostart(name)
            try:
                os.makedirs(os.path.dirname(auto), exist_ok=True)
                if os.path.exists(auto) and not _is_ours(auto, text):
                    os.replace(auto, auto + BACKUP)
                with open(auto, "w", encoding="utf-8") as fh:
                    fh.write(text)
            except OSError as exc:
                errors.append(str(exc))
            subprocess.run(["pkill", "-x", name], capture_output=True)
    return (not errors), "; ".join(e for e in errors if e)


KDE_IM_FILES = ["/usr/share/applications/org.kde.plasma.keyboard.desktop",
                "/usr/share/applications/com.github.maliit.keyboard.desktop"]


def enable(which=None):
    """Turn the system keyboard back on. `which` = what Tapdeck turned off earlier (or None: best effort)."""
    which = which or []
    errors, done = [], [TOUCH] if TOUCH in which else []
    if ("gnome" in which or not which) and shutil.which("gsettings"):
        rc, out = run_user(["gsettings", "set", "org.gnome.desktop.a11y.applications", "screen-keyboard-enabled", "true"])
        (done if rc == 0 else errors).append("gnome" if rc == 0 else out)
    if _kde(which) or not which:
        im = (_kde(which) or "")[4:] or next((f for f in KDE_IM_FILES if os.path.exists(f)), None)
        w = "kwriteconfig6" if shutil.which("kwriteconfig6") else ("kwriteconfig5" if shutil.which("kwriteconfig5") else None)
        if im and w:
            rc, out = run_user([w, "--file", "kwinrc", "--group", "Wayland", "--key", "InputMethod", im])
            if rc == 0:
                done.append("kde")
                for q in ("qdbus6", "qdbus"):
                    if shutil.which(q):
                        run_user([q, "org.kde.KWin", "/KWin", "reconfigure"])
                        break
    for name in ("onboard", "squeekboard"):
        if name in which or (not which and shutil.which(name)):
            auto, text = _autostart(name)
            try:
                if os.path.exists(auto) and _is_ours(auto, text):
                    os.remove(auto)                  # only the override Tapdeck wrote
                if os.path.exists(auto + BACKUP) and not os.path.exists(auto):
                    os.replace(auto + BACKUP, auto)
            except OSError as exc:
                errors.append(str(exc))
            if shutil.which(name):
                subprocess.Popen([name], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                done.append(name)
    if not done and not errors:
        return False, "no system keyboard found on this desktop"
    return (not errors), "; ".join(e for e in errors if e)
