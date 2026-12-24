"""Boot straight into Tapdeck: automatic login through the display manager (SDDM, LightDM,
GDM), plus Tapdeck's XDG autostart. Turning autologin off removes exactly what was added.

SDDM and LightDM get a small drop-in file of their own; GDM's daemon.conf is edited in its
[daemon] section (a backup is kept as daemon.conf.tapdeck-bak). Scripts run as root."""
import getpass
import glob
import json
import os
import re
import shlex
import shutil
import threading

from .logintheme import (login_theme_check, login_theme_on, login_theme_script,  # noqa: F401
                         switch_to_sddm_script)

USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
SDDM_FILE = "/etc/sddm.conf.d/zz-tapdeck-autologin.conf"
LIGHTDM_FILE = "/etc/lightdm/lightdm.conf.d/50-tapdeck-autologin.conf"
SDDM_CONF, LIGHTDM_CONF = "/etc/sddm.conf", "/etc/lightdm/lightdm.conf"      # read after the drop-ins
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


KIOSK_UUID = "tapdeck-kiosk@tapdeck"


def _kiosk_src():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for d in (os.path.join(here, "data", "gnome-tapdeck-kiosk"),
              os.path.expanduser("~/.local/share/tapdeck/data/gnome-tapdeck-kiosk")):
        if os.path.isfile(os.path.join(d, "extension.js")):
            return d
    return None


def on_gnome():
    return "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


def _kiosk_dest():
    return os.path.expanduser(f"~/.local/share/gnome-shell/extensions/{KIOSK_UUID}")


def _kiosk_version(folder):
    try:
        return json.loads(_read(os.path.join(folder, "metadata.json")) or "{}").get("version")
    except ValueError:
        return None


def kiosk_copy():
    """Put this Tapdeck's copy of the GNOME extension in place (new, or older than ours).
    Returns "new" | "updated" | "same", or None when Tapdeck's own files are missing."""
    src, dest = _kiosk_src(), _kiosk_dest()
    if not src:
        return None
    had = os.path.isfile(os.path.join(dest, "extension.js"))
    names = [f for f in ("extension.js", "metadata.json")
             if _read(os.path.join(src, f)) != _read(os.path.join(dest, f))]
    if names:
        os.makedirs(dest, exist_ok=True)
        for f in names:
            shutil.copy(os.path.join(src, f), os.path.join(dest, f))
    return "same" if not names else "updated" if had else "new"


def _kiosk_info():
    """(state, version) of the extension as GNOME runs it now, None when GNOME does not know it yet."""
    from .privileged import run_user
    rc, out = run_user(["gnome-extensions", "info", KIOSK_UUID], timeout=8)
    if rc != 0:
        return None
    state = re.search(r"State:\s*(.+)", out)
    version = re.search(r"Version:\s*(\d+)", out)
    return state.group(1).strip().upper() if state else "", version and int(version.group(1))


def _kiosk_note():
    """In words, what GNOME made of the switched-on extension."""
    info = _kiosk_info()
    if info is None:
        return "starts after you log out and back in"       # Wayland: GNOME looks for new ones at login only
    state, version = info
    if state in ("INACTIVE", "DISABLED", "INITIALIZED"):     # GNOME's main switch: by hand, or after a crash
        return "switched off in GNOME: turn this switch off and on again"
    if version != _kiosk_version(_kiosk_dest()):
        # GNOME still has the copy from before the update (or refused that one)
        return ("works; its update" if "ACTIVE" in state else "the updated one") + " starts after your next login"
    if "OUT OF DATE" in state:
        return "this GNOME version is too new for it: update Tapdeck"
    if "ERROR" in state:
        return "GNOME reports an error in it: update Tapdeck, then log out and back in"
    return "works"


def edge_block_status():
    """{"desktop": "gnome"|"kde"|None, "on": bool, "note": str} for "Block the desktop's edge swipes"."""
    from .privileged import run_user
    d = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    if on_gnome() and shutil.which("gnome-extensions"):
        # the setting, not `gnome-extensions list`: that one leaves out what waits for the next login
        rc, out = run_user(["gsettings", "get", "org.gnome.shell", "enabled-extensions"], timeout=8)
        on = rc == 0 and KIOSK_UUID in out
        return {"desktop": "gnome", "on": on, "note": _kiosk_note() if on else "", "unknown": rc != 0}
    if "KDE" in d:
        tool = shutil.which("kreadconfig6") or shutil.which("kreadconfig5")
        if tool:
            rc, out = run_user([tool, "--file", "kwinrc", "--group", "TouchEdges", "--key", "Top"], timeout=5)
            return {"desktop": "kde", "on": out.strip() == "None", "note": ""}
    return {"desktop": None, "on": False, "note": ""}


def edge_block(on):
    """Turn the desktop's touch edge swipes off (on=True) or back on. Returns (ok, message).
    On GNOME this is the Tapdeck kiosk extension, which in on-top mode also hides the bars."""
    from .privileged import run_user
    st = edge_block_status()
    if st["desktop"] == "gnome":
        if on:
            if not kiosk_copy():
                return False, "the Tapdeck kiosk extension files are missing (update Tapdeck)"
            run_user(["gsettings", "set", "org.gnome.shell", "disable-user-extensions", "false"], timeout=5)
            rc, out = run_user(["gnome-extensions", "enable", KIOSK_UUID], timeout=8)
            if rc != 0:
                # a new extension is only found after logging in again (Wayland); enable it then
                _list_extension("disabled-extensions", False)
                _list_extension("enabled-extensions", True)
                return True, "On after you log out and back in"
            return True, "Desktop swipes are off"
        rc, out = run_user(["gnome-extensions", "disable", KIOSK_UUID], timeout=8)
        if rc != 0:                                     # not known to GNOME yet: take it off the list
            _list_extension("enabled-extensions", False)
        return True, "Desktop swipes are back"
    if st["desktop"] == "kde":
        tool = shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")
        key = lambda t, name: [t, "--file", "kwinrc", "--group", "TouchEdges", "--key", name]  # noqa: E731
        # what you had set there yourself waits beside it, under a name that KDE does not know
        rc, out = run_user(key(tool.replace("kwrite", "kread"), "Top" if on else "TapdeckTop"), timeout=5)
        old = out.strip() if rc == 0 else ""
        if on and old and old != "None":
            run_user(key(tool, "TapdeckTop") + [old], timeout=5)
        rc, out = run_user(key(tool, "Top") + (["None"] if on else [old] if old else ["--delete"]), timeout=5)
        if old and not on and rc == 0:
            run_user(key(tool, "TapdeckTop") + ["--delete"], timeout=5)
        for q in ("qdbus6", "qdbus"):
            if shutil.which(q):
                run_user([q, "org.kde.KWin", "/KWin", "reconfigure"], timeout=5)
                break
        return rc == 0, ("Desktop swipe from the top is off" if on else "Desktop swipe is back") if rc == 0 else out
    return False, "only for GNOME and KDE"


def _list_extension(key, listed):
    """Put the kiosk extension on one of GNOME's extension lists, or take it off."""
    from .privileged import run_user
    rc, out = run_user(["gsettings", "get", "org.gnome.shell", key], timeout=5)
    if rc != 0 or (KIOSK_UUID in out) == listed:
        return
    items = [i for i in re.findall(r"'([^']+)'", out) if i != KIOSK_UUID] + ([KIOSK_UUID] if listed else [])
    run_user(["gsettings", "set", "org.gnome.shell", key,
              "[" + ", ".join(f"'{i}'" for i in items) + "]"], timeout=5)


def leave_desktop():
    """For uninstall.sh: the desktop gets its edge swipes, its keyboard, the key Ctrl+Alt+R and its own settings back."""
    from . import osk
    from .guard import Guard
    from .privileged import run_user
    from .rescue import GNOME_PATH
    from .settings import Settings
    if edge_block_status()["on"]:
        edge_block(False)
    d = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    if shutil.which("gsettings"):
        schema = "org.gnome.settings-daemon.plugins.media-keys"
        rc, out = run_user(["gsettings", "get", schema, "custom-keybindings"], timeout=5)
        if rc == 0 and GNOME_PATH in out:
            rest = [p for p in re.findall(r"'([^']+)'", out) if p != GNOME_PATH]
            run_user(["gsettings", "set", schema, "custom-keybindings",
                      "[" + ", ".join(f"'{p}'" for p in rest) + "]"], timeout=5)
            run_user(["gsettings", "reset-recursively", f"{schema}.custom-keybinding:{GNOME_PATH}"], timeout=5)
    if "XFCE" in d and shutil.which("xfconf-query"):
        run_user(["xfconf-query", "-c", "xfce4-keyboard-shortcuts", "-p", "/commands/custom/<Primary><Alt>r", "-r"],
                 timeout=5)
    entry = os.path.expanduser("~/.local/share/applications/tapdeck-restart.desktop")
    if os.path.exists(entry):
        os.remove(entry)
        tool = shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")
        if tool:
            base = [tool, "--file", "kglobalshortcutsrc"]
            for args in (["--group", "services", "--group", "tapdeck-restart.desktop", "--key", "_launch"],
                         ["--group", "tapdeck-restart.desktop", "--key", "_launch"],
                         ["--group", "tapdeck-restart.desktop", "--key", "_k_friendly_name"]):
                run_user(base + args + ["--delete"], timeout=5)
    s = Settings()
    if s["rescue_key"]:
        s.set("rescue_key", "")         # the settings stay: a new install must set the key up again
    if s["osk_disabled"] and osk.enable(s["osk_disabled"])[0]:
        s.set("osk_disabled", [])
    # what a Tapdeck that lost its power could not put back (dock, screen saver, power button): no other comes
    guard = Guard()
    guard.give_back(list(guard._load().get("before") or {}))


_follow_lock = threading.Lock()


DOCKS = re.compile(r"dash-to-dock|dash-to-panel|ubuntu-dock")
FULL_VERSION = 4            # the extension hides the bars without on-top mode, too, since this version


def hide_docks(guard, on_top):
    """GNOME starts a new extension only at the next login. Until ours runs, a dock would lie over Tapdeck's own
    bar: switch the dock itself off as long as Tapdeck runs. Returns the names of those that are off."""
    from .guard import GnomeExtension
    from .privileged import run_user
    state, version = _kiosk_info() or ("", None)
    if state in ("ACTIVE", "ENABLED") and (on_top or (version or 0) >= FULL_VERSION):
        show_docks(guard)
        return []
    rc, out = run_user(["gnome-extensions", "list", "--enabled"], timeout=8)
    docks = [GnomeExtension(u) for u in out.split() if DOCKS.search(u) and re.fullmatch(r"[\w.@+-]+", u)] if rc == 0 else []
    return guard.take({d: "off" for d in docks}) if docks else []


def show_docks(guard):
    from .guard import GnomeExtension
    guard.give_back(kind=GnomeExtension.KIND)


def follow_guarded(guard, on_top, full, owner, aside=False):
    """What has to go away only while Tapdeck runs: GNOME's dock (until our extension takes over), and
    XFCE's Alt+Tab in on-top mode. aside: an app is in front. There Alt+Tab works, it leads back to Tapdeck."""
    from . import bars
    if on_gnome():
        hide_docks(guard, on_top) if (on_top or full) and owner != "off" else show_docks(guard)
    elif on_top and not aside:
        guard.take(bars.window_keys())
    else:
        guard.give_back(kind=bars.WINDOW_KEYS)


def follow_on_top(on, owner, full=False):
    """The desktop's own bars go away together with on-top mode, and come back with it. On GNOME also when
    Tapdeck only fills the screen (full). Runs at every start too, which keeps the installed extension as new
    as Tapdeck.
    owner = who switched the GNOME extension on: "" nobody, "on_top" this function, "user" the switch
    in Startup; "off" = the user switched it off, so it stays off.
    Returns (owner, message for the user or "")."""
    from . import bars
    with _follow_lock:                  # two quick taps on the switch: one after the other
        st = edge_block_status()
        if st["desktop"] != "gnome":
            bars.take_over() if on else bars.give_back()
            return owner, ""
        if st.get("unknown"):           # GNOME did not answer: that is nobody's choice
            return owner, ""
        on = on or full
        copied = kiosk_copy() if st["on"] else None
        if on and owner != "off":
            if st["on"]:
                return owner or "user", ("The update of Tapdeck's GNOME extension starts after your next login"
                                         if copied == "updated" else "")
            fresh = not os.path.isdir(_kiosk_dest())
            if owner == "on_top" and not fresh:
                return "off", ""        # switched off in GNOME's Extensions app: that counts as well
            ok, msg = edge_block(True)
            if not ok:
                return owner, msg
            return "on_top", "The desktop's bars go away after your next login" if fresh else ""
        if not on and owner == "on_top":
            edge_block(False)
            return "", ""
        return owner, ""


def _drop_ins(own):
    """The files read together with `own`: SDDM takes everything in its folder, LightDM only *.conf."""
    return os.path.dirname(own) + ("/*" if own == SDDM_FILE else "/*.conf")


def _autologin_user(own, last, key, section=None):
    """(user, file) of the automatic login that counts: the last value wins, whoever wrote it (KDE's
    settings and /etc/sddm.conf too, not only Tapdeck's own file). (None, None) when it is off."""
    user = where = None
    for path in sorted({own, *glob.glob(_drop_ins(own))}) + [last]:
        now = ""
        for line in (_read(path) or "").splitlines():
            line = line.strip()
            m = re.match(r"\[(.*)\]$", line)
            if m:
                now = m.group(1)
            elif section in (None, now) and re.match(key + r"\s*=", line):
                user = line.split("=", 1)[1].strip() or None
                where = path if user else None
    return user, where


def autologin_status():
    """{"dm", "enabled", "user"}, and "file" when something else than Tapdeck set it up"""
    dm = display_manager()
    enabled, user, where = False, None, None
    if dm == "sddm":
        user, where = _autologin_user(SDDM_FILE, SDDM_CONF, "User", "Autologin")
        enabled = bool(user)
    elif dm == "lightdm":
        user, where = _autologin_user(LIGHTDM_FILE, LIGHTDM_CONF, "autologin-user")
        enabled = bool(user)
    elif dm == "gdm":
        txt = _read(GDM_FILE) or ""
        enabled = bool(re.search(r"^AutomaticLoginEnable\s*=\s*true", txt, re.M | re.I))
        m = re.search(r"^AutomaticLogin\s*=\s*(.+)$", txt, re.M)
        user = m.group(1).strip() if m else None
    st = {"dm": dm, "enabled": enabled, "user": user}
    if where not in (None, SDDM_FILE, LIGHTDM_FILE):
        st["file"] = where
    return st


def _autologin_off(own, last, sed):
    """Root script: our file goes; the same setting in any other file is commented out. (Not with
    "#tapdeck-off": the login screen's script turns those lines on again. No backup copies: SDDM reads
    every file in its folder.)"""
    return (f"rm -f {own} && for f in {_drop_ins(own)} {last}; do "
            f"[ ! -f \"$f\" ] || sed -i --follow-symlinks -E {shlex.quote(sed)} \"$f\" || exit 1; done")


def _autologin_on(own, last, sed, body):
    """Root script: our file. `last` is read after it, and there even an empty "User=" would win: commented out."""
    return (f"{{ [ ! -f {last} ] || sed -i --follow-symlinks -E {shlex.quote(sed)} {last}; }} && "
            f"mkdir -p {os.path.dirname(own)} && printf %s {shlex.quote(body)} > {own}")


def autologin_script(dm, on, user, session=None):
    """Root script that turns automatic login on or off for `user`."""
    if not USER_RE.match(user or ""):
        raise ValueError("bad user name")
    if session is not None and not re.match(r"^[\w.+-]{1,64}$", session):
        session = None
    q = shlex.quote
    if dm == "sddm":
        if not on:
            return _autologin_off(SDDM_FILE, SDDM_CONF,
                                  r"/^\s*\[Autologin\]/,/^\s*\[/ s/^\s*User\s*=\s*\S/#off-by-tapdeck &/")
        body = f"[Autologin]\nUser={user}\n" + (f"Session={session}.desktop\n" if session else "") + "Relogin=false\n"
        keys = "User|Session" if session else "User"
        return _autologin_on(SDDM_FILE, SDDM_CONF, r"/^\s*\[Autologin\]/,/^\s*\[/ s/^\s*(" + keys +
                             r")\s*=/#off-by-tapdeck &/", body)
    if dm == "lightdm":
        if not on:
            return _autologin_off(LIGHTDM_FILE, LIGHTDM_CONF, r"s/^\s*autologin-user\s*=\s*\S/#off-by-tapdeck &/")
        body = (f"[Seat:*]\nautologin-user={user}\nautologin-user-timeout=0\n"
                + (f"autologin-session={session}\n" if session else ""))
        keys = "user|session" if session else "user"
        return (_autologin_on(LIGHTDM_FILE, LIGHTDM_CONF, r"s/^\s*autologin-(" + keys + r")\s*=/#off-by-tapdeck &/", body) +
                f" && (getent group autologin >/dev/null && gpasswd -a {q(user)} autologin >/dev/null || true)")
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
