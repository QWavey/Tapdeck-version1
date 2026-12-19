"""File browsing for the Files page: listing, places, open, rename, new folder, trash.

Trash follows the freedesktop.org Trash spec (files + .trashinfo in ~/.local/share/Trash),
so KDE, GNOME and XFCE can restore anything Tapdeck trashed. `gio trash` is used when present.
"""
import datetime
import os
import shutil
import subprocess
import urllib.parse

from .privileged import run_user

BAD_NAME = ("/", "\0")


def home():
    return os.path.expanduser("~")


def places():
    """[(label, path)] that exist: home, XDG folders, removable drives."""
    res = [("Home", home())]
    for key, label in (("DOWNLOAD", "Downloads"), ("DOCUMENTS", "Documents"), ("PICTURES", "Pictures")):
        path = None
        if shutil.which("xdg-user-dir"):
            try:
                path = subprocess.run(["xdg-user-dir", key], capture_output=True, text=True, timeout=3).stdout.strip()
            except (OSError, subprocess.TimeoutExpired):
                path = None
        path = path or os.path.join(home(), label)
        if os.path.isdir(path) and path != home():
            res.append((label, path))
    user = os.environ.get("USER") or os.path.basename(home())
    for base in (f"/media/{user}", f"/run/media/{user}", "/media"):
        if os.path.isdir(base):
            for d in sorted(os.listdir(base)):
                full = os.path.join(base, d)
                if os.path.ismount(full) or (base != "/media" and os.path.isdir(full)):
                    res.append((d, full))
            break
    return res


def list_dir(path, show_hidden=False, sort="name"):
    """[{"name", "path", "dir", "size", "mtime"}], folders first. Raises OSError."""
    out = []
    with os.scandir(path) as it:
        for e in it:
            if not show_hidden and e.name.startswith("."):
                continue
            try:
                is_dir = e.is_dir()
                st = e.stat(follow_symlinks=True)
                size, mtime = (0 if is_dir else st.st_size), st.st_mtime
            except OSError:
                is_dir, size, mtime = False, 0, 0
            out.append({"name": e.name, "path": e.path, "dir": is_dir, "size": size, "mtime": mtime})
    if sort == "date":
        key = lambda x: -x["mtime"]
    elif sort == "size":
        key = lambda x: -x["size"]
    else:
        key = lambda x: x["name"].lower()
    return sorted([x for x in out if x["dir"]], key=key if sort != "size" else (lambda x: x["name"].lower())) + \
        sorted([x for x in out if not x["dir"]], key=key)


def open_default(path):
    """Open with the desktop's default app (xdg-open), detached."""
    if not shutil.which("xdg-open"):
        return False, "xdg-open not installed"
    try:
        subprocess.Popen(["xdg-open", path], start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        from .terminal import notify_launch
        notify_launch()
        return True, ""
    except OSError as exc:
        return False, str(exc)


def valid_name(name):
    name = name.strip()
    if not name or name in (".", "..") or any(c in name for c in BAD_NAME):
        return "Not a valid name"
    return None


def rename(path, new_name):
    err = valid_name(new_name)
    if err:
        return False, err
    target = os.path.join(os.path.dirname(path), new_name.strip())
    if os.path.exists(target):
        return False, "A file with that name already exists"
    try:
        os.rename(path, target)
        return True, target
    except OSError as exc:
        return False, exc.strerror or str(exc)


def free_name(folder, name):
    """'name', or 'name (2)', 'name (3)'… so nothing in `folder` is overwritten."""
    if not os.path.exists(os.path.join(folder, name)):
        return name
    stem, ext = os.path.splitext(name)
    if name.startswith(".") and not ext:
        stem, ext = name, ""
    n = 2
    while os.path.exists(os.path.join(folder, f"{stem} ({n}){ext}")):
        n += 1
    return f"{stem} ({n}){ext}"


def paste(mode, src, folder):
    """Copy or move `src` into `folder` (never overwrites). Returns (ok, new_path_or_message)."""
    src = os.path.abspath(src)
    folder = os.path.abspath(folder)
    if not os.path.exists(src):
        return False, "The file is gone"
    if os.path.isdir(src) and (folder == src or folder.startswith(src + os.sep)):
        return False, "A folder can't go inside itself"
    if mode == "move" and os.path.dirname(src) == folder:
        return False, "It is already here"
    target = os.path.join(folder, free_name(folder, os.path.basename(src)))
    try:
        if mode == "move":
            shutil.move(src, target)
        elif os.path.isdir(src):
            shutil.copytree(src, target, symlinks=True)
        else:
            shutil.copy2(src, target)
        return True, target
    except (OSError, shutil.Error) as exc:
        return False, getattr(exc, "strerror", None) or str(exc)[:120]


def mkdir(parent, name):
    err = valid_name(name)
    if err:
        return False, err
    try:
        os.mkdir(os.path.join(parent, name.strip()))
        return True, ""
    except OSError as exc:
        return False, exc.strerror or str(exc)


def _trash_dir():
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(home(), ".local", "share")
    return os.path.join(base, "Trash")


def trash(path):
    """Move to the desktop Trash. Returns (ok, message)."""
    if shutil.which("gio"):
        rc, out = run_user(["gio", "trash", path])
        if rc == 0:
            return True, ""
    tdir = _trash_dir()
    files, info = os.path.join(tdir, "files"), os.path.join(tdir, "info")
    try:
        os.makedirs(files, exist_ok=True)
        os.makedirs(info, exist_ok=True)
        base = os.path.basename(path.rstrip("/"))
        name, n = base, 1
        while os.path.exists(os.path.join(files, name)) or os.path.exists(os.path.join(info, name + ".trashinfo")):
            n += 1
            name = f"{base}.{n}"
        with open(os.path.join(info, name + ".trashinfo"), "w", encoding="utf-8") as fh:
            fh.write("[Trash Info]\nPath=%s\nDeletionDate=%s\n" % (
                urllib.parse.quote(os.path.abspath(path)), datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")))
        shutil.move(path, os.path.join(files, name))
        return True, ""
    except OSError as exc:
        return False, exc.strerror or str(exc)


TEXT_EXT = {".txt", ".md", ".py", ".sh", ".conf", ".cfg", ".ini", ".json", ".yaml", ".yml", ".log", ".csv",
            ".xml", ".html", ".css", ".js", ".c", ".h", ".rules", ".service", ".desktop", ".toml"}


def kind(entry):
    if entry["dir"]:
        return "folder"
    ext = os.path.splitext(entry["name"])[1].lower()
    if ext in TEXT_EXT:
        return "text"
    if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"):
        return "image"
    if ext in (".mp3", ".wav", ".ogg", ".flac", ".mp4", ".mkv", ".webm", ".avi"):
        return "media"
    if ext in (".pcap", ".pcapng", ".cap"):
        return "capture"
    return "file"


def index_names(root_dir, depth=3, limit=4000):
    """[(name, path)] of files under root_dir, a few folder levels deep, hidden folders skipped.
    For finding files by name in Search; stops at `limit` entries so it stays quick."""
    out, level = [], [root_dir]
    # breadth-first: every folder's top level first, so one huge folder can't use up the whole limit
    for _ in range(depth):
        nxt = []
        for cur in level:
            try:
                entries = sorted(os.scandir(cur), key=lambda e: e.name)
            except OSError:
                continue
            for e in entries:
                if e.name.startswith("."):
                    continue
                try:
                    is_dir = e.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if is_dir:
                    if e.name not in ("node_modules", "__pycache__"):
                        nxt.append(e.path)
                else:
                    out.append((e.name, e.path))
                    if len(out) >= limit:
                        return out
        level = nxt
    return out


def find_names(index, query, n=5):
    q = query.strip().lower()
    if len(q) < 2:
        return []
    starts = [x for x in index if x[0].lower().startswith(q)]
    inside = [x for x in index if q in x[0].lower() and not x[0].lower().startswith(q)]
    return (starts + inside)[:n]


def mount_of(dev, mounts="/proc/mounts"):
    """Where /dev/<dev> (or one of its partitions, e.g. sdb1) is mounted, or None."""
    try:
        with open(mounts, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) >= 2 and parts[0].startswith("/dev/" + dev):
                    return parts[1].replace("\\040", " ")
    except OSError:
        pass
    return None


def removable_mount(path):
    """The mount point of a removable drive that `path` is on, or None."""
    p = os.path.abspath(path)
    while True:
        if os.path.ismount(p) and (p.startswith("/media/") or p.startswith("/run/media/")):
            return p
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def eject(mount_point):
    """Unmount (and power off) a removable drive. Returns (ok, message)."""
    if shutil.which("gio"):
        rc, out = run_user(["gio", "mount", "-e", mount_point], timeout=30)
        if rc == 0:
            return True, ""
    if shutil.which("udisksctl") and shutil.which("findmnt"):
        rc, dev = run_user(["findmnt", "-no", "SOURCE", mount_point])
        dev = dev.strip()
        if rc == 0 and dev.startswith("/dev/"):
            rc, out = run_user(["udisksctl", "unmount", "-b", dev], timeout=30)
            if rc != 0:
                return False, out or "unmount failed (is a file still open?)"
            run_user(["udisksctl", "power-off", "-b", dev], timeout=30)
            return True, ""
    return False, "no gio or udisksctl to eject with"
