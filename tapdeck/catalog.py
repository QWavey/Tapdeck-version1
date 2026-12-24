"""Builds the app list from the desktop menu entries installed on this machine.

Every desktop (KDE Plasma, GNOME, XFCE) reads the same freedesktop .desktop files,
so Tapdeck reads them too. Nothing is hardcoded: what you see is what is installed.
"""
import os
import re
import shlex
import threading

APP_DIRS = [
    os.path.expanduser("~/.local/share/applications"),
    "/usr/local/share/applications",
    "/usr/share/applications",
    "/var/lib/flatpak/exports/share/applications",
    os.path.expanduser("~/.local/share/flatpak/exports/share/applications"),
]

# freedesktop main categories -> tile label and icon key
MAIN_CATEGORIES = {
    "Network": ("Network", "net"),
    "System": ("System tools", "chip"),
    "Utility": ("Utilities", "toolbox"),
    "Development": ("Development", "code"),
    "Office": ("Office", "doc"),
    "Graphics": ("Graphics", "image"),
    "AudioVideo": ("Media", "media"),
    "Audio": ("Media", "media"),
    "Video": ("Media", "media"),
    "Game": ("Games", "game"),
    "Education": ("Education", "book"),
    "Science": ("Science", "book"),
    "Settings": ("Settings", "gear"),
}

# Some distributions (Kali among them) number their own menu sections,
# e.g. "06-wireless-attacks". Those become tiles with a readable label.
NUMBERED = re.compile(r"^(\d\d)-([a-z0-9-]+)$")
NUMBERED_ICONS = {
    "01": "info", "02": "shield", "03": "web", "04": "db", "05": "key",
    "06": "wifi", "07": "code", "08": "bolt", "09": "sniff", "10": "door",
    "11": "search", "12": "doc", "13": "person", "14": "chip",
}

FIELD_CODES = re.compile(r"%(?:(%)|[fFuUdDnNickvm])")      # "%%" is a plain %


class App:                       # (no dataclass: importing that costs the start more than reading the menu)
    cwd = ""                     # the folder it wants to start in (Path=)
    kali = False                 # a tool of Kali's own menu (X-Kali-Package)
    as_root = False              # its own Exec line uses sudo or pkexec (known after start())

    def __init__(self, id, name, comment, exec_line, terminal, categories=(), path="", icon="", keywords=""):
        self.id, self.name, self.comment, self.exec_line, self.terminal = id, name, comment, exec_line, terminal
        self.categories, self.path = list(categories), path
        self.icon = icon         # name in the icon theme, or a file (appicons.py finds and loads it)
        self.keywords = keywords        # as they stand in the menu entry: "SDR;Radio;"

    @property
    def letter(self):
        c = self.name[:1].upper()
        return c if c.isalpha() else "#"

    @property
    def link(self):
        """Only opens a web page (Kali's menu has some: its forum, its bug list)."""
        return re.search(r"\b(xdg-open|exo-open|x-www-browser|sensible-browser|gio open)\b.*https?://", self.exec_line) is not None

    def program(self):
        """The tool's own program name. Menu entries often wrap it, e.g.
        sh -c "nmap -h;${SHELL:-bash}" -> nmap."""
        return self.start()[1]

    def start(self):
        """(what goes first, program): sh -c "cd /opt/x && ./x" -> ("cd /opt/x && ", "./x").
        self.as_root says afterwards whether the entry itself uses sudo or pkexec."""
        self.as_root = False
        argv, first = split_command(self.command()), ""
        if len(argv) >= 2 and os.path.basename(argv[0]) == "exec-in-shell":     # Kali's own wrapper
            argv = ["sh", "-c", " ".join(argv[1:])]
        if len(argv) >= 3 and os.path.basename(argv[0]) in ("sh", "bash", "dash", "zsh") and argv[1] == "-c":
            parts = re.split(r"(&&|;)", argv[2])
            while len(parts) > 2 and parts[2].strip() and split_command(parts[0].strip())[:1] == ["cd"]:
                first += parts[0].strip() + (" && " if parts[1] == "&&" else "; ")
                parts = parts[2:]
            argv = split_command(parts[0].strip()) or argv
        wrapped = False
        while argv and (argv[0] in ("sudo", "env", "pkexec") or "=" in argv[0] or (wrapped and argv[0].startswith("-"))):
            wrapped = wrapped or argv[0] in ("sudo", "env", "pkexec")
            self.as_root = self.as_root or argv[0] in ("sudo", "pkexec")
            argv = argv[1:]
        return first, argv[0] if argv else ""

    def command(self):
        """The Exec line with desktop field codes removed, as a shell string."""
        cmd = FIELD_CODES.sub(lambda m: m.group(1) or (shlex.quote(self.name) if m.group(0) == "%c" else ""), self.exec_line).strip()
        return re.sub(r"\s+", " ", cmd)


class Category:
    def __init__(self, key, label, icon, apps=()):
        self.key, self.label, self.icon, self.apps = key, label, icon, list(apps)


_ESCAPES = {"\\\\": "\\", "\\s": " ", "\\n": "\n", "\\t": "\t", "\\r": "\r"}


def _plain(value):
    """A text as it is meant: menu entries write a backslash as two."""
    return re.sub(r"\\[\\sntr]", lambda m: _ESCAPES[m[0]], value) if "\\" in value else value


def _entries(d):
    """[(id, path)] of the menu entries in a folder. One in a subfolder is called after both: wine/x.desktop -> wine-x.desktop"""
    out = []
    for fn in sorted(os.listdir(d)):
        path = os.path.join(d, fn)
        if fn.endswith(".desktop"):
            out.append((fn, path))
        elif "." not in fn and os.path.isdir(path):
            for top, _, names in os.walk(path):
                out += [(os.path.relpath(os.path.join(top, n), d).replace(os.sep, "-"), os.path.join(top, n)) for n in sorted(names) if n.endswith(".desktop")]
    return out


def _parse_desktop(path):
    entry, section = {}, None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("[") and line.endswith("]"):
                    section = line[1:-1]
                    continue
                if section != "Desktop Entry" or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                entry.setdefault(k.strip(), _plain(v.strip()))
    except OSError:
        return None
    return entry


def _visible(e, desktop):
    if e.get("Type", "Application") != "Application":
        return False
    if e.get("NoDisplay", "").lower() == "true" or e.get("Hidden", "").lower() == "true":
        return False
    if not e.get("Exec") or not e.get("Name"):
        return False
    only = [x for x in e.get("OnlyShowIn", "").split(";") if x]
    never = [x for x in e.get("NotShowIn", "").split(";") if x]
    if only and not any(d in only for d in desktop):
        return False
    if any(d in never for d in desktop):
        return False
    try_exec = e.get("TryExec")
    if try_exec and not _which(try_exec):
        return False
    return True


def _which(prog):
    if os.path.isabs(prog):
        return os.access(prog, os.X_OK)
    for d in os.environ.get("PATH", "/usr/bin:/bin").split(os.pathsep):
        if os.access(os.path.join(d, prog), os.X_OK):
            return True
    return False


def load_apps(dirs=None):
    desktop = [d for d in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":") if d]
    seen, apps = set(), []
    override = os.environ.get("TAPDECK_APP_DIRS")
    if override and not dirs:
        dirs = [d for d in override.split(os.pathsep) if d]
    for d in dirs or APP_DIRS:
        try:
            found = _entries(d)
        except OSError:                    # not there, or not ours to read
            continue
        for fn, path in found:
            if fn in seen:
                continue
            seen.add(fn)  # earlier dirs override later ones, like the desktops do
            e = _parse_desktop(path)
            if not e or not _visible(e, desktop):
                continue
            apps.append(App(
                id=fn[:-8],
                name=e.get("Name"),
                comment=e.get("Comment", "") or e.get("GenericName", ""),
                exec_line=e.get("Exec"),
                terminal=e.get("Terminal", "").lower() == "true",
                categories=[c for c in e.get("Categories", "").split(";") if c],
                path=path,
                icon=e.get("Icon", ""),
                keywords=e.get("Keywords", ""),
            ))
            apps[-1].kali, apps[-1].cwd = bool(e.get("X-Kali-Package")), e.get("Path", "")
    apps.sort(key=lambda a: a.name.lower())
    return apps


def _pretty(slug):
    words = slug.replace("-", " ").split()
    small = {"and", "of", "the", "to"}
    return " ".join(w if w in small else w.capitalize() for w in words)


DIR_DIRS = [os.path.expanduser("~/.local/share/desktop-directories"), "/usr/local/share/desktop-directories",
            "/usr/share/desktop-directories"]


def directory_name(key, dirs=None):
    """Display name of a menu section from its .directory file (e.g. Kali's
    06-wireless-attacks.directory -> 'Wireless Attacks'), or None."""
    for d in dirs or DIR_DIRS:
        e = _parse_desktop(os.path.join(d, key + ".directory"))
        if e and e.get("Name"):
            return e["Name"]
    return None


def build_categories(apps, dir_dirs=None):
    """Group apps into tiles. Numbered distro sections win over generic ones."""
    cats, names = {}, {}             # names: section -> what its .directory file calls it (read once each)
    for app in apps:
        keys = []
        numbered = [c for c in app.categories if NUMBERED.match(c)]
        # only the top-level numbered section ("06-..."), not sub-sections ("06-01-...")
        tops = [c for c in numbered if re.match(r"^\d\d-[a-z]", c)]
        if tops:
            for c in tops:
                n, slug = NUMBERED.match(c).groups()
                if c not in names:
                    names[c] = directory_name(c, dir_dirs) or _pretty(slug)
                keys.append((c, names[c], NUMBERED_ICONS.get(n, "tool")))
        else:
            for c in app.categories:
                if c in MAIN_CATEGORIES:
                    label, icon = MAIN_CATEGORIES[c]
                    keys.append((label, label, icon))
                    break
        if not keys:
            keys.append(("Kali", "Kali", "sniff") if app.kali else ("Other", "Other", "dots"))
        for key, label, icon in keys:
            cat = cats.setdefault(key, Category(key, label, icon))
            if app not in cat.apps:
                cat.apps.append(app)
    ordered = sorted(cats.values(), key=lambda c: (not NUMBERED.match(c.key), c.key.lower()))
    return ordered


def search(apps, text):
    t = text.strip().lower()
    if not t:
        return []
    starts = [a for a in apps if a.name.lower().startswith(t)]
    rest = [a for a in apps if a not in starts and (t in a.name.lower() or t in a.comment.lower() or t in a.id.lower())]
    return starts + rest


def read_ahead():
    """Reads the menu in a thread, beside the imports at the start: hundreds of small files on an SD card. Returns a
    function that waits for it: (apps, categories), or None when it failed."""
    res = []

    def work():
        try:
            apps = load_apps()
            res.append((apps, build_categories(apps)))
        except Exception:
            pass                             # (read again without the thread)
    t = threading.Thread(target=work, daemon=True)
    t.start()
    return lambda: (t.join(), res[0] if res else None)[1]


def split_command(cmd):
    try:
        return shlex.split(cmd)
    except ValueError:
        return cmd.split()
