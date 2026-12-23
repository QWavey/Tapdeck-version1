"""Tapdeck's look for the login screen: installs it, makes it win, takes it back, and says what is wrong.

SDDM gets a real theme (data/sddm-tapdeck). LightDM's GTK login screen gets Tapdeck's colours
(data/lightdm-tapdeck). GDM can't be themed; switch_to_sddm_script() changes the login screen itself.

SDDM reads /usr/lib/sddm/sddm.conf.d/*, then /etc/sddm.conf.d/*, then /etc/sddm.conf, and the last value
wins. So Tapdeck's own file in conf.d is not enough when a later file names a theme too: that one line is
commented out with "#tapdeck-off " in front, and gets its old text back when the theme is turned off.

login_theme_check() only reads, as the normal user. The scripts run as root (bash)."""
import glob
import os
import re
import shlex

THEME_CONF = "/etc/sddm.conf.d/zz-tapdeck-theme.conf"
SDDM_CONF = "/etc/sddm.conf"
SDDM_DIRS = ("/usr/lib/sddm/sddm.conf.d", "/etc/sddm.conf.d")
THEMES_DIR = "/usr/share/sddm/themes"
LIGHTDM_CONF = "/etc/lightdm/lightdm-gtk-greeter.conf"
LIGHTDM_THEME = "/usr/share/themes/Tapdeck"
# the QML module the theme needs, per Qt version: (its folder, the package it comes in)
QML = {6: ("/usr/lib/*/qt6/qml/QtQuick/qmldir", "qml6-module-qtquick"),
       5: ("/usr/lib/*/qt5/qml/QtQuick.2/qmldir", "qml-module-qtquick2")}

# Shared by all scripts. Paths are written out in full on purpose: this runs as root, and a removal must
# never depend on a variable being set. $R is empty; tests put a folder with a copy of the system there.
HEAD = r"""R=${TAPDECK_ROOT:-}
export LC_ALL=C.UTF-8
umask 022                          # the login screen runs as its own user and must be able to read it all
say() { echo "$*"; }

# every value of [Theme] $1 in file $2 the way SDDM reads it, with "=" in front
values() {
    awk -v key="$1" '{ sub(/#.*/, ""); gsub(/^[ \t]+|[ \t\r]+$/, ""); eq = index($0, "=") }
        eq { k = substr($0, 1, eq - 1); v = substr($0, eq + 1); sub(/[ \t]+$/, "", k); sub(/^[ \t]+/, "", v)
             if (sec == "Theme" && k == key) print "=" v; next }
        /^\[.*\]$/ { sec = substr($0, 2, length($0) - 2) }' "$2"
}
effective() {   # the value of [Theme] $1 that SDDM ends up with
    for f in "$R"/usr/lib/sddm/sddm.conf.d/* "$R"/etc/sddm.conf.d/* "$R/etc/sddm.conf"; do
        [ -f "$f" ] && values "$1" "$f"
    done | tail -n 1 | cut -c 2-
}

# change FILE AWK-ARGS…: rewrite FILE through awk. The old file and the result are kept, so that undo knows
# whether anyone else changed it since. Not in sddm.conf.d: SDDM reads every file there, backups too.
change() {
    file=$1 name=$(basename "$1"); shift
    mkdir -p "$R/var/lib/tapdeck/login-theme" && cp -p "$file" "$R/var/lib/tapdeck/login-theme/$name" &&
    awk "$@" "$file" > "$R/var/lib/tapdeck/login-theme/$name.ours" &&
    cat "$R/var/lib/tapdeck/login-theme/$name.ours" > "$file"      # into the file: owner, rights and links stay
}
restore() {
    [ -f "$1" ] && grep -q '^#tapdeck-' "$1" || return 0
    old=$R/var/lib/tapdeck/login-theme/$(basename "$1")
    if [ -f "$old" ] && cmp -s "$old.ours" "$1"; then
        cat "$old" > "$1"          # nobody touched it since: exactly the old file
    else                           # changed meanwhile: only our own lines go
        sed -i --follow-symlinks -e '/^#tapdeck-begin$/,/^#tapdeck-end$/d' -e 's/^#tapdeck-off //' "$1"
    fi
}
restore_all() {
    for f in "$R"/etc/sddm.conf.d/* "$R/etc/sddm.conf" "$R/etc/lightdm/lightdm-gtk-greeter.conf"; do restore "$f"; done
}
undo() {
    restore_all
    rm -f "$R/etc/sddm.conf.d/zz-tapdeck-theme.conf"
    rm -rf "$R/usr/share/sddm/themes/tapdeck" "$R/usr/share/sddm/themes/.tapdeck-new" \
        "$R/usr/share/themes/Tapdeck" "$R/var/lib/tapdeck/login-theme"
}
fail() {   # never leave a login screen behind that does not work
    undo
    say "$*"
    exit 1
}
"""

SDDM_ON = r"""
CONFD=$R/etc/sddm.conf.d
OURS=$CONFD/zz-tapdeck-theme.conf
THEMES=$R/usr/share/sddm/themes

plain() { printf %s "$1" | tr 'A-Z' 'a-z' | tr -cd 'a-z0-9'; }
after() {   # may file $1 be read after ours? SDDM sorts by the system's language, so look at both orders
    a=$(basename "$1") b=$(basename "$OURS")
    [[ "$a" > "$b" || "$(plain "$a")" > "$(plain "$b")" ]]
}

G= QT=6
if [ -x "$R/usr/bin/sddm-greeter-qt6" ]; then G=$R/usr/bin/sddm-greeter-qt6
elif [ -x "$R/usr/bin/sddm-greeter" ]; then G=$R/usr/bin/sddm-greeter QT=5
else fail "SDDM is not installed"; fi

have_qml() {
    if [ $QT = 6 ]; then ls "$R"/usr/lib/*/qt6/qml/QtQuick/qmldir; else ls "$R"/usr/lib/*/qt5/qml/QtQuick.2/qmldir; fi >/dev/null 2>&1
}
if ! have_qml; then
    PKG=qml6-module-qtquick; [ $QT = 6 ] || PKG=qml-module-qtquick2
    say "installing $PKG"
    [ -n "$R" ] || { apt-get -qq update; DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=60 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold install -y -qq "$PKG"; } </dev/null >/dev/null 2>&1
    have_qml || fail "a Qt module is missing and could not be installed: $PKG (are you online?)"
fi

# ---- the theme's files
rm -rf "$R/usr/share/sddm/themes/.tapdeck-new"
mkdir -p "$THEMES/.tapdeck-new" && cp "$SRC"/sddm-tapdeck/* "$THEMES/.tapdeck-new/" || fail "could not copy the login screen"
# a background chosen in KDE's settings survives an update
[ -f "$THEMES/tapdeck/theme.conf.user" ] && cp "$THEMES/tapdeck/theme.conf.user" "$THEMES/.tapdeck-new/"
[ $QT = 6 ] || sed -i '/^QtVersion=/d' "$THEMES/.tapdeck-new/metadata.desktop"     # no number means Qt 5 to SDDM
chmod 755 "$THEMES/.tapdeck-new" && chmod 644 "$THEMES"/.tapdeck-new/* || fail "could not set the theme's rights"

# Load it the way SDDM will (as its own user, so unreadable files show up too), but without a screen.
try_theme() {
    [ -z "$R" ] || return 0
    mkdir -p /var/lib/tapdeck/login-theme
    log=/var/lib/tapdeck/login-theme/try.log
    as=; id sddm >/dev/null 2>&1 && as="runuser -u sddm --"
    $as env -i PATH=/usr/bin:/bin HOME=/nonexistent QML_DISABLE_DISK_CACHE=1 LANG=C.UTF-8 QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \
        QT_FORCE_STDERR_LOGGING=1 QT_LOGGING_RULES="default.debug=true" \
        timeout 20 "$G" --test-mode --theme "$1" > "$log" 2>&1 </dev/null &
    for _ in $(seq 80); do
        grep -qE 'Adding view|Fallback to embedded' "$log" && break
        kill -0 $! 2>/dev/null || break
        sleep 0.25
    done
    kill $! 2>/dev/null; wait $! 2>/dev/null
    why=$(grep -m 1 -oE '[A-Za-z]+\.qml:[0-9].*' "$log")
    grep -q 'Fallback to embedded' "$log" && return 1
    grep -q 'Adding view' "$log" || say "note: the login screen could not be tried out here"
    return 0
}
try_theme "$THEMES/.tapdeck-new" || fail "the login screen does not load: ${why:-unknown error}"
rm -rf "$R/usr/share/sddm/themes/tapdeck"
mv "$THEMES/.tapdeck-new" "$THEMES/tapdeck" || fail "could not install the theme"

# ---- select it: our own file, and no later file may name another theme or another folder of themes
restore_all                        # start from the original files, also when this is a repair
mkdir -p "$CONFD" && chmod 755 "$CONFD" && printf '[Theme]\nCurrent=tapdeck\n' > "$OURS" || fail "could not write $OURS"
chmod 644 "$OURS"
for f in "$CONFD"/* "$R/etc/sddm.conf"; do
    [ -f "$f" ] && [ "$f" != "$OURS" ] || continue
    [ "$f" = "$R/etc/sddm.conf" ] || after "$f" || continue
    [ -n "$(values Current "$f")$(values ThemeDir "$f")" ] || continue
    change "$f" '{ line = $0; sub(/#.*/, "", line); gsub(/^[ \t]+|[ \t\r]+$/, "", line) }
        line ~ /^\[.*\]$/ { sec = line }
        sec == "[Theme]" && line ~ /^(Current|ThemeDir)[ \t]*=/ { print "#tapdeck-off " $0; next }
        { print }' || fail "could not change $f"
    say "turned off another theme setting in ${f#"$R"}"
done
case "$(effective ThemeDir)" in
    ""|/usr/share/sddm/themes|/usr/share/sddm/themes/) ;;
    *) echo 'ThemeDir=/usr/share/sddm/themes' >> "$OURS" ;;
esac
now=$(effective Current)
[ "$now" = tapdeck ] || fail "another setting still wins: ${now:-none}"
say "login screen: Tapdeck"
"""

LIGHTDM_ON = r"""
CONF=$R/etc/lightdm/lightdm-gtk-greeter.conf
[ -e "$R/usr/share/xgreeters/lightdm-gtk-greeter.desktop" ] || fail "LightDM uses a login screen Tapdeck can't colour (not the GTK one)"
mkdir -p "$R/usr/share/themes/Tapdeck" && cp -r "$SRC"/lightdm-tapdeck/* "$R/usr/share/themes/Tapdeck/" || fail "could not copy the colours"
chmod -R u=rwX,go=rX "$R/usr/share/themes/Tapdeck"
restore_all
mkdir -p "$R/etc/lightdm"
grep -qs '^\[greeter\]' "$CONF" || echo '[greeter]' >> "$CONF"
icons=; [ -d "$R/usr/share/icons/Flat-Remix-Blue-Dark" ] && icons=Flat-Remix-Blue-Dark     # Kali's own, for dark bars
change "$CONF" -v icons="$icons" '
    /^\[/ { sec = $0 }
    sec ~ /^\[greeter\]/ && (/^(background|user-background|theme-name|font-name)[ \t]*=/ || (icons != "" && /^icon-theme-name[ \t]*=/)) {
        print "#tapdeck-off " $0; next }
    { print }
    /^\[greeter\]/ { print "#tapdeck-begin\nbackground=#17181b\nuser-background=false\ntheme-name=Tapdeck\nfont-name=DejaVu Sans 12"
                     if (icons != "") print "icon-theme-name=" icons
                     print "#tapdeck-end" }' || fail "could not change $CONF"
grep -q '^theme-name=Tapdeck$' "$CONF" || fail "could not change $CONF"
say "login screen: Tapdeck's colours"
"""

SWITCH = r"""
LINK=$R/etc/systemd/system/display-manager.service
NAME=$R/etc/X11/default-display-manager        # a login screen does not start when this names another one
old=$(readlink "$LINK") was=$(cat "$NAME" 2>/dev/null)
debconf_dm() { echo "sddm shared/default-x-display-manager select $1" | debconf-set-selections >/dev/null 2>&1; }
switch_back() {   # whatever goes wrong (Tapdeck closed in the middle, too): the old login screen starts again
    if [ -n "$was" ]; then echo "$was" > "$NAME"; debconf_dm "$(basename "$was")"; else rm -f "$NAME"; fi
    [ -z "$old" ] || ln -sfn "$old" "$LINK"
}
installed() {
    [ -x "$R/usr/bin/sddm" ] && [ -e "$R/usr/lib/systemd/system/sddm.service" ] &&
        [ "$(dpkg-query -W -f='${db:Status-Status}' sddm 2>/dev/null)" = installed ]
}
is_sddm() {
    case "$(readlink "$LINK")" in */sddm.service) [ "$(cat "$NAME" 2>/dev/null)" = /usr/bin/sddm ] ;; *) return 1 ;; esac
}
make_sddm() {
    is_sddm || ln -sfn /usr/lib/systemd/system/sddm.service "$LINK"
    is_sddm || { say "could not make SDDM the login screen; the old one stays"; exit 1; }
}
trap switch_back EXIT              # before the package: installing it can change the login screen already
if ! installed; then
    say "installing sddm"
    debconf_dm sddm
    { apt-get -qq update; DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=60 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold install -y -qq sddm; } </dev/null >/dev/null 2>&1
    installed || { say "SDDM could not be installed (are you online?)"; exit 1; }
fi
case "$(systemctl is-enabled sddm.service 2>/dev/null)" in
    masked*) say "SDDM is blocked on this system (masked); the old login screen stays"; exit 1 ;;
esac
debconf_dm sddm
echo /usr/bin/sddm > "$NAME"
systemctl enable --force sddm.service >/dev/null 2>&1      # not started now: that would end the running desktop
make_sddm
for d in gdm gdm3 lightdm; do systemctl disable $d.service >/dev/null 2>&1; done     # only now the old one
make_sddm                          # in case that took the link away
trap - EXIT
say "SDDM is the login screen after a restart"
"""


def data_dir():
    """The folder with sddm-tapdeck and lightdm-tapdeck: next to the running Tapdeck, else the installed one."""
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
    if os.path.isdir(os.path.join(here, "sddm-tapdeck")):
        return here
    return os.path.expanduser("~/.local/share/tapdeck/data")


def login_screen(root=""):
    """'sddm' | 'lightdm' | 'gdm' | None: the login screen that really starts. systemd's link decides;
    /etc/X11/default-display-manager can still name an older one."""
    from . import startup
    unit = os.path.basename(os.path.realpath(root + "/etc/systemd/system/display-manager.service"))
    for name in ("sddm", "lightdm", "gdm"):
        if unit.startswith(name):
            return name
    return None if root else startup.display_manager()


def login_theme_on(root=""):
    return os.path.exists(root + THEME_CONF) or "#tapdeck-begin" in _text(root + LIGHTDM_CONF)


def login_theme_script(on, src_dir=None, dm="sddm"):
    """Root script: install and select Tapdeck's login screen (again: repairs and refreshes it), or put
    everything back as it was. When something goes wrong it undoes its changes, says why and exits with 1."""
    if not on:
        return HEAD + "undo\nsay 'login screen: as before'\n"
    if dm not in ("sddm", "lightdm"):
        raise ValueError("this login screen can't be themed")
    return HEAD + f"SRC={shlex.quote(src_dir or data_dir())}\n" + (SDDM_ON if dm == "sddm" else LIGHTDM_ON)


def switch_to_sddm_script(src_dir=None):
    """Root script: make SDDM the login screen from the next start on, with Tapdeck's theme."""
    return HEAD + SWITCH + f"SRC={shlex.quote(src_dir or data_dir())}\n" + SDDM_ON


def _text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _theme_values(text, key):
    """Every value of `key` in the [Theme] sections, read the way SDDM does."""
    section, found = "", []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            name, value = line.split("=", 1)
            if section == "Theme" and name.strip() == key:
                found.append(value.strip())
        elif line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
    return found


def effective(key, root=""):
    """(value, file) of the [Theme] setting SDDM ends up with; (None, None) when no file sets it."""
    files = []
    for d in SDDM_DIRS:
        names = [n for n in glob.glob(root + d + "/*") if os.path.isfile(n)]
        # sorted as most languages do: capitals and punctuation don't count
        files += sorted(names, key=lambda n: (re.sub(r"[^a-z0-9]", "", os.path.basename(n).lower()), n))
    value = where = None
    for path in files + [root + SDDM_CONF]:
        for v in _theme_values(_text(path), key):
            value, where = v, path[len(root):].replace(os.sep, "/")
    return value, where


def _unreadable(folder):
    """The first file or folder the login screen's own user could not read, or None."""
    paths, parent = [folder] + glob.glob(folder + "/*"), os.path.dirname(folder)
    while parent != os.path.dirname(parent):
        paths.append(parent)
        parent = os.path.dirname(parent)
    for p in paths:
        try:
            need = 0o005 if os.path.isdir(p) else 0o004
            if os.stat(p).st_mode & need != need:
                return p
        except OSError:
            return p
    return None


def _outdated(installed, bundled):
    """True when a file of the theme is missing or not the one this Tapdeck brings."""
    for path in glob.glob(bundled + "/*"):
        mine, there = _text(path), _text(os.path.join(installed, os.path.basename(path)))
        if path.endswith("metadata.desktop"):       # its QtVersion line depends on the system
            mine, there = (re.sub(r"(?m)^QtVersion=.*\n?", "", t) for t in (mine, there))
        if mine != there:
            return True
    return False


OLD = "an older version of it is installed"


def _sddm_problem(root, src):
    folder = root + THEMES_DIR + "/tapdeck"
    if not os.path.isdir(folder):
        return "its files are missing"
    bad = _unreadable(folder) if os.name == "posix" and not root else None
    if bad:
        return f"the login screen may not read {bad}"
    value, where = effective("Current", root)
    if value != "tapdeck":
        return f"another setting wins: {where} says “{value}”" if where else "no theme is selected"
    themes, where = effective("ThemeDir", root)
    if (themes or THEMES_DIR).rstrip("/") != THEMES_DIR:
        return f"another setting wins: {where} looks for themes in {themes}"
    qt = 6 if os.path.exists(root + "/usr/bin/sddm-greeter-qt6") else 5
    asked = re.search(r"(?m)^QtVersion=(\d+)", _text(folder + "/metadata.desktop"))
    if (int(asked.group(1)) if asked else 5) != qt:
        return f"it is set up for another Qt version than SDDM uses (Qt {qt})"
    module, package = QML[qt]
    if not glob.glob(root + module):
        return f"a Qt module is missing: {package}"
    return OLD if _outdated(folder, os.path.join(src, "sddm-tapdeck")) else None


def _lightdm_problem(root, src):
    if "\ntheme-name=Tapdeck\n" not in _text(root + LIGHTDM_CONF):
        return f"{LIGHTDM_CONF} does not use Tapdeck's colours"
    same = all(_text(root + LIGHTDM_THEME + f) == _text(src + "/lightdm-tapdeck" + f)
               for f in ("/index.theme", "/gtk-3.0/gtk.css"))
    return None if same else OLD


def login_theme_check(root="", src_dir=None):
    """{"dm", "on", "ok", "text", "action"}: does Tapdeck's login screen really show? text says it in words;
    action is "repair", "switch" (only SDDM can show it) or None."""
    dm, on = login_screen(root), login_theme_on(root)
    res = {"dm": dm, "on": on, "ok": False, "text": "", "action": None}
    if dm == "gdm":
        res.update(action="switch", text="Your login screen is GDM, GNOME's own. It can't be themed: Tapdeck's "
                                         "login screen needs SDDM instead.")
    elif dm is None:
        res["text"] = "No SDDM or LightDM login screen found, so there is nothing to theme."
    elif not on:
        res["ok"] = True
    else:
        problem = (_sddm_problem if dm == "sddm" else _lightdm_problem)(root, src_dir or data_dir())
        if problem == OLD:
            res.update(action="repair", text="The login screen is from an older Tapdeck, or parts are missing.")
        elif problem:
            res.update(action="repair", text=f"Tapdeck's login screen does not show: {problem}.")
        else:
            res.update(ok=True)
    return res
