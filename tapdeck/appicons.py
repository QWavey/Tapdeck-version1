"""App pictures from the desktop's icon theme, for the app rows.

Three steps, each as cheap as possible:
  Loader.find   icon name -> file (freedesktop icon theme rules; every theme folder is listed once)
  Loader.load   file -> PNG of the wanted size, kept in ~/.cache/tapdeck/icons (worker thread)
  Icons         the pictures in memory, on the Tk thread; rows get theirs when it is ready
Anything missing (theme, file, Pillow, SVG tools) just means: the row keeps the default icon.
"""
import base64
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk

from .privileged import run_user

EXTS = (".png", ".svg", ".xpm")
VECTOR = (".svg", ".svgz")
PNG_START, PNG_END = b"\x89PNG\r\n\x1a\n", b"IEND\xaeB`\x82"


def _env_dirs(name, default):
    return [d for d in (os.environ.get(name) or default).split(":" if os.name == "posix" else os.pathsep) if d]


def icon_roots():
    """Folders that hold icon themes, the user's own first."""
    home = os.path.expanduser("~")
    data = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    dirs = [os.path.join(data, "icons"), os.path.join(home, ".icons")]
    dirs += [os.path.join(d, "icons") for d in _env_dirs("XDG_DATA_DIRS", "/usr/local/share:/usr/share")]
    # like catalog.APP_DIRS: found even when the session does not list them
    dirs += ["/usr/share/icons", os.path.join(data, "flatpak", "exports", "share", "icons"),
             "/var/lib/flatpak/exports/share/icons"]
    return list(dict.fromkeys(os.path.normpath(d) for d in dirs))


def _ini(path):
    """{section: {key: value}}; forgiving (configparser refuses some real index.theme files)."""
    out, cur = {}, {}
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("[") and line.endswith("]"):
                    cur = out.setdefault(line[1:-1], {})
                elif "=" in line and not line.startswith(("#", ";")):
                    k, v = line.split("=", 1)
                    cur.setdefault(k.strip(), v.strip())
    except OSError:
        pass
    return out


def current_theme():
    """Name of the desktop's icon theme, "" when unknown. KDE and XFCE keep it in a file; GNOME is asked."""
    desk = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    own = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    conf = [own, os.path.join(own, "kdedefaults")] + _env_dirs("XDG_CONFIG_DIRS", "/etc/xdg")
    if "KDE" in desk:
        for d in conf:
            theme = _ini(os.path.join(d, "kdeglobals")).get("Icons", {}).get("Theme")
            if theme:
                return theme
        return "breeze"
    if "XFCE" in desk:
        for d in conf:
            try:
                with open(os.path.join(d, "xfce4", "xfconf", "xfce-perchannel-xml", "xsettings.xml"),
                          encoding="utf-8", errors="replace") as fh:
                    m = re.search(r'name="IconThemeName"[^>]*\bvalue="([^"]+)"', fh.read())
            except OSError:
                continue
            if m:
                return m.group(1)
        rc, out = run_user(["xfconf-query", "-c", "xsettings", "-p", "/Net/IconThemeName"], timeout=5)
        if rc == 0 and out:
            return out.splitlines()[0].strip()
    elif os.name == "posix":
        rc, out = run_user(["gsettings", "get", "org.gnome.desktop.interface", "icon-theme"], timeout=5)
        m = re.search(r"^'([^']+)'", out, re.M)
        if rc == 0 and m:
            return m.group(1)
    for d in conf:
        theme = _ini(os.path.join(d, "gtk-3.0", "settings.ini")).get("Settings", {}).get("gtk-icon-theme-name")
        if theme:
            return theme.strip("\"'")
    return ""


def _plain(name):
    """Some menu entries write Icon=foo.png although only the name belongs there."""
    stem, ext = os.path.splitext(name)
    return stem if ext.lower() in EXTS else name


def _rank(want, px, scalable, path):
    """Sort key: the closest size that is not too small, then vector pictures, then the biggest small one."""
    ext = os.path.splitext(path)[1].lower()
    if ext in VECTOR:
        kind = 0 if px >= want and not scalable else 1
    else:
        kind = 0 if px >= want else 2
    return kind, abs(px - want), EXTS.index(ext)


class Loader:
    """Finds and renders icons. Used by one worker thread at a time; no Tk in here."""

    def __init__(self, names, roots=None, theme=None, pixmaps="/usr/share/pixmaps"):
        self.roots = icon_roots() if roots is None else roots
        self.theme, self.pixmaps = theme, pixmaps
        self.names = {_plain(n) for n in names if n and not os.path.isabs(n)}
        self._chain = None
        self._tables = {}        # theme -> {icon name: [(pixel size, scalable, path)]}
        self._rsvg = shutil.which("rsvg-convert")

    # ------------------------------------------------------------ finding the file
    def _index(self, theme):
        for r in self.roots:
            info = _ini(os.path.join(r, theme, "index.theme"))
            if "Icon Theme" in info:
                return info
        return None

    def chain(self):
        """The themes to look in, in order: the current one, what it inherits, hicolor."""
        if self._chain is None:
            out = []

            def add(theme):
                info = self._index(theme) if theme and theme != "hicolor" and theme not in out else None
                if info:
                    out.append(theme)
                    for parent in info["Icon Theme"].get("Inherits", "").split(","):
                        add(parent.strip())
            add(current_theme() if self.theme is None else self.theme)
            for usual in ("Adwaita", "breeze"):      # theme unknown or not installed
                if not out:
                    add(usual)
            self._chain = out + ["hicolor"]
        return self._chain

    def _folders(self, theme):
        """[(subfolder, pixel size, scalable)] of a theme."""
        info, out = self._index(theme), []
        if info:
            head = info["Icon Theme"]
            for sub in dict.fromkeys((head.get("Directories", "") + "," + head.get("ScaledDirectories", "")).split(",")):
                d = info.get(sub.strip())
                try:
                    out.append((sub.strip(), int(d["Size"]) * int(d.get("Scale", 1)), d.get("Type") == "Scalable"))
                except (TypeError, KeyError, ValueError):
                    pass                              # not described: the standard says skip it
            return out
        for r in self.roots:                          # hicolor without its index file: the names tell the size
            for size in _listdir(os.path.join(r, theme)):
                m = re.match(r"(\d+)x\d+$|scalable$", size)
                if m:
                    out += [(f"{size}/{sub}", int(m.group(1) or 128), not m.group(1))
                            for sub in _listdir(os.path.join(r, theme, size))]
        return list(dict.fromkeys(out))

    def _table(self, theme):
        """Where a theme has the icons of the installed apps. Lists each folder once for all apps and keeps
        only their names: big themes have a hundred thousand files."""
        if theme not in self._tables:
            files = {n + e for n in self.names for e in EXTS}
            table = self._tables[theme] = {}
            for sub, px, scalable in self._folders(theme):
                for r in self.roots:
                    folder = os.path.join(r, theme, sub)
                    for fn in files.intersection(_listdir(folder)):
                        table.setdefault(fn[:-4], []).append((px, scalable, os.path.join(folder, fn)))
        return self._tables[theme]

    def find(self, name, size):
        """Path of the icon file that suits `size` pixels best, or None."""
        if not name:
            return None
        if os.path.isabs(name):
            return next((name + e for e in ("",) + EXTS if os.path.isfile(name + e)), None)
        name = _plain(name)
        if name not in self.names:
            self.names.add(name)
            self._tables = {}
        for theme in self.chain():
            hits = self._table(theme).get(name)
            if hits:
                return min(hits, key=lambda h: _rank(size, *h))[2]
        for d in self.roots + [self.pixmaps]:         # loose files outside any theme
            for e in EXTS:
                path = os.path.join(d, name + e)
                if os.path.isfile(path):
                    return path
        return None

    # ------------------------------------------------------------ rendering
    def load(self, batch):
        """{(name, size): PNG bytes or None} for a list of (name, size)."""
        out, rest = {}, []
        for key in batch:
            out[key] = None
            try:
                path = self.find(*key)
                if not path:
                    continue
                cached = cache_file(path, key[1])
                out[key] = _read_png(cached)
                if out[key]:
                    continue
                data, final = self._render(path, key[1])
                out[key] = data
                if data and final:
                    _store(cached, data)
                elif not data:
                    rest.append((key, path, cached))
            except Exception:                         # one odd file must not cost the others their picture
                pass
        # what is left needs the desktop's own picture library: one helper process for all of them
        rest = [r for r in rest if os.path.splitext(r[1])[1].lower() in VECTOR + (".xpm",)]
        for (key, _path, cached), data in zip(rest, gdk_render([(p, k[1]) for k, p, _c in rest])):
            if data:
                out[key] = data
                _store(cached, data)
        return out

    def _render(self, path, size):
        """(PNG bytes or None, final). Not final: still in its original size, not worth keeping."""
        if os.path.splitext(path)[1].lower() in VECTOR:
            if not self._rsvg:
                return None, False
            try:
                r = subprocess.run([self._rsvg, "-a", "-w", str(size), "-h", str(size), "-f", "png", path],
                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                return None, False
            return (r.stdout, True) if r.returncode == 0 and _whole(r.stdout) else (None, False)
        try:
            from PIL import Image
        except ImportError:
            return _read_png(path), False             # Tk shrinks it by a whole number
        try:
            with Image.open(path) as im:
                im = im.convert("RGBA")
                k = size / max(im.size)
                im = im.resize([max(1, round(n * k)) for n in im.size], Image.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, "PNG")
                return buf.getvalue(), True
        except Exception:                             # broken, or a kind Pillow can't read
            return None, False


def _listdir(path):
    try:
        return os.listdir(path)
    except OSError:
        return []


GDK_HELPER = """import base64, sys, gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf
for line in sys.stdin:
    size, path = line.rstrip("\\n").split("\\t", 1)
    try:
        pic = GdkPixbuf.Pixbuf.new_from_file_at_size(path, int(size), int(size))
        print(base64.b64encode(pic.save_to_bufferv("png", [], [])[1]).decode(), flush=True)
    except Exception:
        print(flush=True)
"""


def gdk_render(jobs):
    """[PNG bytes or None] for [(path, size)], through GdkPixbuf in a helper process (python3-gi).
    It stays out of our own process: GTK libraries and Tk in one program don't mix well."""
    if not jobs or os.name != "posix":
        return [None] * len(jobs)
    try:
        r = subprocess.run([shutil.which("python3") or sys.executable, "-c", GDK_HELPER], capture_output=True, timeout=20,
                           input="".join(f"{size}\t{path}\n" for path, size in jobs).encode("utf-8", "surrogateescape"))
        out = [base64.b64decode(line) for line in r.stdout.split(b"\n")]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        out = []
    return [d if _whole(d) else None for d in (out + [b""] * len(jobs))[:len(jobs)]]


# ---------------------------------------------------------------- rendered pictures on disk
def cache_file(path, size):
    """A changed icon file gets a new name here, so an old picture is never shown."""
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    key = hashlib.sha1(f"{path}|{os.stat(path).st_mtime_ns}|{size}".encode("utf-8", "surrogateescape")).hexdigest()
    return os.path.join(base, "tapdeck", "icons", key + ".png")


def _whole(data):
    return data.startswith(PNG_START) and PNG_END in data[-64:]


def _read_png(path):
    """The file's bytes when it is a complete PNG (power loss can leave half a file)."""
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return None
    return data if _whole(data) else None


def _store(path, data):
    tmp = f"{path}.{os.getpid()}"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except OSError:
        pass                                          # disk full or read-only: works without


def grey(data):
    """A PNG in shades of grey (as it is without Pillow). For names that start with "grey:"."""
    if not data:
        return data
    try:
        import base64
        import io
        from PIL import Image
        raw = data if isinstance(data, bytes) and data[:4] == b"\x89PNG" else base64.b64decode(data)
        out = io.BytesIO()
        Image.open(io.BytesIO(raw)).convert("RGBA").convert("LA").save(out, "PNG")
        return out.getvalue() if raw is data else base64.b64encode(out.getvalue())
    except Exception:
        return data


# ---------------------------------------------------------------- pictures in memory (Tk thread)
class Icons:
    """Keeps every picture once, independent of the widgets: rebuilding a page (or the whole window after
    a theme change) uses the same ones again."""
    count = 0
    BATCH = 8            # rendered per round, so pictures appear little by little

    def __init__(self, app):
        self.app = app
        self.pics = {}               # (name, size) -> PhotoImage, or None: has no picture
        self._job = None
        self.reset([])

    def reset(self, names):
        """The app list was read (again): look up everything anew, there may be new icons."""
        self._old = self.pics        # widgets still show these; freed here on the Tk thread next time
        self.pics = {}
        self.waiting = {}            # (name, size) -> [(widget, ready)]
        self.loader = self.app.icon_loader(names)
        self._busy = False

    def get(self, name, size):
        """The picture if it is in memory, else None."""
        return self.pics.get((name, size))

    def show(self, widget, name, size, ready):
        """Calls ready(picture): now if it is in memory, otherwise when it is loaded and `widget` still
        exists. Never called for an app without a picture."""
        key = (name, size)
        if not name:
            return
        if key in self.pics:
            if self.pics[key]:
                ready(self.pics[key])
            return
        self.waiting.setdefault(key, []).append((widget, ready))
        self._later(20)

    def ahead(self, names, size):
        """While nothing happens: so they are there when a page shows them. Otherwise letters come in and turn into pictures one after another"""
        for name in dict.fromkeys(n for n in names if n):
            self.show(self.app.root, name, size, lambda pic: None)

    def soon(self, name, size, seconds):
        """The picture, also when it has to be read first (from the disk that takes a few milliseconds). None: it has none, or it takes longer"""
        key = name, size
        if not name or key in self.pics or self._busy:
            return self.pics.get(key)
        got, px = [], round(size * getattr(tk, "PTOS_SCALE", 1))
        reader = threading.Thread(target=lambda: got.append(self.loader.load([(name, px)]).get((name, px))), daemon=True)
        reader.start()
        reader.join(seconds)
        if got:
            self.pics[key] = self._picture(got[0], size)
        return self.pics.get(key)

    def _later(self, ms):
        if not self._job and not self._busy:
            self._job = self.app.root.after(ms, self._next)

    def _next(self):
        self._job = None
        if self._busy:
            return
        # pages left meanwhile (or search results typed away) don't need theirs any more
        self.waiting = {k: alive for k, v in self.waiting.items() if (alive := [x for x in v if x[0].winfo_exists()])}
        if not self.waiting:
            return
        if getattr(self.app, "_slide", None):         # let the page slide in smoothly first
            return self._later(60)
        if self.app.is_away():                        # behind another app: leave the processor to it
            return self._later(3000)
        batch, loader = list(self.waiting)[:self.BATCH], self.loader
        self._busy = True
        # (a screen with very small pixels, PocketTerm OS: Tk is told sizes for 411 pixels, a picture named "hd..." has all the real ones)
        z = getattr(tk, "PTOS_SCALE", 1)
        big = {key: (key[0].removeprefix("grey:"), round(key[1] * z)) for key in batch}

        def load():
            res = loader.load(list(big.values()))
            return {key: (grey(res.get(b)) if key[0].startswith("grey:") else res.get(b)) for key, b in big.items()} if isinstance(res, dict) else None
        self.app.bg(load, lambda res: self._done(loader, batch, res))

    def _done(self, loader, batch, res):
        if loader is not self.loader:
            return                                    # reset meanwhile
        self._busy = False
        for key in batch:
            pic = self.pics[key] = self._picture(res.get(key) if isinstance(res, dict) else None, key[1])
            for widget, ready in self.waiting.pop(key, []):
                if pic and widget.winfo_exists():
                    ready(pic)
        self._later(1)

    def _picture(self, data, size):
        if not data:
            return None
        try:
            hd = {}
            if hasattr(tk, "PTOS_SCALE"):
                Icons.count += 1
                hd = {"name": f"hd_app{Icons.count}"}
            pic = tk.PhotoImage(master=self.app.root, data=data, format="png", **hd)
        except tk.TclError:
            return None
        f = -(-max(pic.width(), pic.height()) // size)      # without Pillow: whole-number shrinking
        return pic.subsample(f) if f > 1 else pic
