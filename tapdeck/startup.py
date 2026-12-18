"""Boot straight into Tapdeck: automatic login through the display manager (SDDM, LightDM,
GDM), plus Tapdeck's XDG autostart. Turning autologin off removes exactly what was added.

SDDM and LightDM get a small drop-in file of their own; GDM's daemon.conf is edited in its
[daemon] section (a backup is kept as daemon.conf.tapdeck-bak). Scripts run as root."""
import getpass
import os
import re
import shlex

USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
SDDM_FILE = "/etc/sddm.conf.d/zz-tapdeck-autologin.conf"
LIGHTDM_FILE = "/etc/lightdm/lightdm.conf.d/50-tapdeck-autologin.conf"
GDM_FILE = "/etc/gdm3/daemon.conf"
SESSION_DIRS = ["/usr/share/xsessions", "/usr/share/wayland-sessions"]


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def display_manager():
    """'sddm' | 'lightdm' | 'gdm' | None"""
    dm = (_read("/etc/X11/default-display-manager") or "").strip()
    for name in ("sddm", "lightdm", "gdm"):
        if name in os.path.basename(dm):
            return name
    for name, unit in (("sddm", "sddm.service"), ("lightdm", "lightdm.service"), ("gdm", "gdm.service"),
                       ("gdm", "gdm3.service")):
        if os.path.realpath("/etc/systemd/system/display-manager.service").endswith(unit):
            return name
    return None


def current_user():
    try:
        return getpass.getuser()
    except Exception:
        return os.environ.get("USER", "")


def current_session():
    """The session file name (without .desktop) of the running desktop, if it can be found."""
    for name in (os.environ.get("DESKTOP_SESSION"), os.environ.get("XDG_SESSION_DESKTOP")):
        if not name:
            continue
        name = os.path.basename(name)
        for d in SESSION_DIRS:
            if os.path.exists(os.path.join(d, name + ".desktop")):
                return name
    return None


THEME_CONF = "/etc/sddm.conf.d/zz-tapdeck-theme.conf"


KIOSK_UUID = "tapdeck-kiosk@tapdeck"


def _kiosk_src():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for d in (os.path.join(here, "data", "gnome-tapdeck-kiosk"),
              os.path.expanduser("~/.local/share/tapdeck/data/gnome-tapdeck-kiosk")):
        if os.path.isfile(os.path.join(d, "extension.js")):
            return d
    return None


def edge_block_status():
    """{"desktop": "gnome"|"kde"|None, "on": bool} for "Block the desktop's edge swipes"."""
    import shutil
    from .privileged import run_user
    d = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    if "GNOME" in d and shutil.which("gnome-extensions"):
        rc, out = run_user(["gnome-extensions", "list", "--enabled"], timeout=8)
        return {"desktop": "gnome", "on": rc == 0 and KIOSK_UUID in out}
    if "KDE" in d:
        tool = shutil.which("kreadconfig6") or shutil.which("kreadconfig5")
        if tool:
            rc, out = run_user([tool, "--file", "kwinrc", "--group", "TouchEdges", "--key", "Top"], timeout=5)
            return {"desktop": "kde", "on": out.strip() == "None"}
    return {"desktop": None, "on": False}


def edge_block(on):
    """Turn the desktop's touch edge swipes off (on=True) or back on. Returns (ok, message)."""
    import shutil
    from .privileged import run_user
    st = edge_block_status()
    if st["desktop"] == "gnome":
        if on:
            src = _kiosk_src()
            if not src:
                return False, "the Tapdeck kiosk extension files are missing (update Tapdeck)"
            dest = os.path.expanduser(f"~/.local/share/gnome-shell/extensions/{KIOSK_UUID}")
            os.makedirs(dest, exist_ok=True)
            for f in ("metadata.json", "extension.js"):
                shutil.copy(os.path.join(src, f), os.path.join(dest, f))
            run_user(["gsettings", "set", "org.gnome.shell", "disable-user-extensions", "false"], timeout=5)
            rc, out = run_user(["gnome-extensions", "enable", KIOSK_UUID], timeout=8)
            if rc != 0:
                # a new extension is only found after logging in again (Wayland); enable it then
                _add_enabled_extension(KIOSK_UUID)
                return True, "On after you log out and back in"
            return True, "Desktop swipes are off"
        rc, out = run_user(["gnome-extensions", "disable", KIOSK_UUID], timeout=8)
        return rc == 0, "Desktop swipes are back" if rc == 0 else out.strip()[-100:]
    if st["desktop"] == "kde":
        tool = shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")
        args = [tool, "--file", "kwinrc", "--group", "TouchEdges", "--key", "Top"]
        rc, out = run_user(args + (["None"] if on else ["--delete"]), timeout=5)
        for q in ("qdbus6", "qdbus"):
            if shutil.which(q):
                run_user([q, "org.kde.KWin", "/KWin", "reconfigure"], timeout=5)
                break
        return rc == 0, ("Desktop swipe from the top is off" if on else "Desktop swipe is back") if rc == 0 else out
    return False, "only for GNOME and KDE"


def _add_enabled_extension(uuid):
    from .privileged import run_user
    rc, out = run_user(["gsettings", "get", "org.gnome.shell", "enabled-extensions"], timeout=5)
    if rc != 0 or uuid in out:
        return
    items = re.findall(r"'([^']+)'", out) + [uuid]
    run_user(["gsettings", "set", "org.gnome.shell", "enabled-extensions",
              "[" + ", ".join(f"'{i}'" for i in items) + "]"], timeout=5)


def login_theme_on():
    return os.path.exists(THEME_CONF)


def login_theme_script(on, src_dir):
    """Root script: install/select the Tapdeck SDDM theme, or go back to the previous theme."""
    q = shlex.quote
    if not on:
        return f"rm -f {q(THEME_CONF)}"
    return (f"mkdir -p /usr/share/sddm/themes/tapdeck && cp {q(src_dir)}/* /usr/share/sddm/themes/tapdeck/ && "
            "(command -v sddm-greeter-qt6 >/dev/null && ! grep -q '^QtVersion' /usr/share/sddm/themes/tapdeck/metadata.desktop "
            "&& echo QtVersion=6 >> /usr/share/sddm/themes/tapdeck/metadata.desktop || true) && "
            f"mkdir -p /etc/sddm.conf.d && printf '[Theme]\\nCurrent=tapdeck\\n' > {q(THEME_CONF)}")


def autologin_status():
    """{"dm", "enabled", "user"}"""
    dm = display_manager()
    enabled, user = False, None
    if dm == "sddm":
        txt = _read(SDDM_FILE) or ""
        m = re.search(r"^User=(.+)$", txt, re.M)
        enabled, user = bool(m), (m.group(1).strip() if m else None)
    elif dm == "lightdm":
        txt = _read(LIGHTDM_FILE) or ""
        m = re.search(r"^autologin-user=(.+)$", txt, re.M)
        enabled, user = bool(m), (m.group(1).strip() if m else None)
    elif dm == "gdm":
        txt = _read(GDM_FILE) or ""
        enabled = bool(re.search(r"^AutomaticLoginEnable\s*=\s*true", txt, re.M | re.I))
        m = re.search(r"^AutomaticLogin\s*=\s*(.+)$", txt, re.M)
        user = m.group(1).strip() if m else None
    return {"dm": dm, "enabled": enabled, "user": user}


def autologin_script(dm, on, user, session=None):
    """Root script that turns automatic login on or off for `user`."""
    if not USER_RE.match(user or ""):
        raise ValueError("bad user name")
    if session is not None and not re.match(r"^[\w.+-]{1,64}$", session):
        session = None
    q = shlex.quote
    if dm == "sddm":
        if not on:
            return f"rm -f {q(SDDM_FILE)}"
        body = f"[Autologin]\nUser={user}\n" + (f"Session={session}.desktop\n" if session else "") + "Relogin=false\n"
        return f"mkdir -p /etc/sddm.conf.d && printf %s {q(body)} > {q(SDDM_FILE)}"
    if dm == "lightdm":
        if not on:
            return f"rm -f {q(LIGHTDM_FILE)}"
        body = (f"[Seat:*]\nautologin-user={user}\nautologin-user-timeout=0\n"
                + (f"autologin-session={session}\n" if session else ""))
        return (f"mkdir -p /etc/lightdm/lightdm.conf.d && printf %s {q(body)} > {q(LIGHTDM_FILE)} && "
                f"(getent group autologin >/dev/null && gpasswd -a {q(user)} autologin >/dev/null || true)")
    if dm == "gdm":
        f = q(GDM_FILE)
        drop = f"sed -i -E '/^#?\\s*AutomaticLogin(Enable)?\\s*=/d' {f}"
        if not on:
            return f"[ -f {f} ] && {drop} || true"
        add = (f"if grep -q '^\\[daemon\\]' {f}; then sed -i '/^\\[daemon\\]/a AutomaticLoginEnable=true\\n"
               f"AutomaticLogin={user}' {f}; else printf '\\n[daemon]\\nAutomaticLoginEnable=true\\n"
               f"AutomaticLogin={user}\\n' >> {f}; fi")
        return f"[ -f {f}.tapdeck-bak ] || cp -p {f} {f}.tapdeck-bak; {drop}; {add}"
    raise ValueError("no supported display manager (SDDM, LightDM or GDM) found")
