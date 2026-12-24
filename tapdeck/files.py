"""File browsing for the Files page: listing, places, open, rename, new folder, trash.

Trash follows the freedesktop.org Trash spec (files + .trashinfo in ~/.local/share/Trash),
so KDE, GNOME and XFCE can restore anything Tapdeck trashed. `gio trash` is used when present.

Copies and moves to another drive are written under a hidden temporary name and get their real name
only when they are complete; the original of a move is deleted last.
"""
import atexit
import datetime
import errno
import functools
import itertools
import os
import re
import shutil
import stat
import subprocess
import threading
import time
import urllib.parse

from .privileged import run_user

BAD_NAME = ("/", "\0")
NO_LINKS = "links don't work on this drive"
WHOLE_DRIVE = "This is a whole drive: open it and choose what is in it"
TWIN_NAMES = "this drive can't keep two names that differ only in upper/lower case"
CANT_STORE = "This drive can't store that name (no : ? * \" < > | allowed): rename it first"
MOUNTS = "/proc/self/mounts"
LOCAL_FS = {"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "vfat", "msdos", "exfat", "ntfs", "ntfs3", "fuseblk",
            "hfsplus", "udf", "tmpfs", "overlay"}
_names = threading.Lock()        # looking for a free name and taking it: one at a time
_temp_no = itertools.count(int(time.time()))     # (never the number of an old leftover: a restart keeps the pid)
_PART = re.compile(r"\.tapdeck-(\d{1,9})-\d+\.part")
_jobs = {}                       # hidden name of every running copy -> Event: set when it has to stop


def home():
    return os.path.expanduser("~")


@functools.lru_cache(maxsize=None)
def _xdg_dir(key):
    """(A program of its own: too slow for every folder that is opened.)"""
    return subprocess.run(["xdg-user-dir", key], capture_output=True, text=True, timeout=3).stdout.strip()


def places():
    """[(label, path)] that exist: home, XDG folders, removable drives."""
    res = [("Home", home())]
    for key, label in (("DOWNLOAD", "Downloads"), ("DOCUMENTS", "Documents"), ("PICTURES", "Pictures")):
        path = None
        if shutil.which("xdg-user-dir"):
            try:
                path = _xdg_dir(key)
            except (OSError, subprocess.TimeoutExpired):
                path = None
        path = path or os.path.join(home(), label)
        if os.path.isdir(path) and path != home():
            res.append((label, path))
    user = os.environ.get("USER") or os.path.basename(home())
    for base in (f"/media/{user}", f"/run/media/{user}", "/media"):
        if os.path.isdir(base):
            drives, plain = [], []
            try:
                names = sorted(os.listdir(base))
            except OSError:
                names = []
            for d in names:
                full = os.path.join(base, d)
                if os.path.ismount(full):
                    drives.append((d, full))
                elif base != "/media" and os.path.isdir(full):
                    plain.append((d, full))      # often only left over from a drive that was pulled out
            res += drives + plain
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
    folder, new = os.path.dirname(path), new_name.strip()
    target = os.path.join(folder, new)
    if target == path:
        return True, path
    try:
        with _names:
            if not os.path.lexists(target):
                os.rename(path, target)
            elif _same_entry(path, target):
                # USB sticks (FAT, exFAT) ignore upper/lower case: only a detour changes it there
                between = os.path.join(folder, free_name(folder, "tapdeck-renaming" + os.path.splitext(new)[1]))
                os.rename(path, between)
                try:
                    os.rename(between, target)
                except OSError:
                    os.rename(between, path)
                    raise
            else:
                return False, "A file with that name already exists"
        return True, target
    except OSError as exc:
        return False, _why(exc)


def _same_entry(path, target):
    """True when both names are one entry of the folder, written in upper or lower case."""
    a, b = os.path.basename(path), os.path.basename(target)
    if a.lower() != b.lower() or b in os.listdir(os.path.dirname(path) or "."):
        return False                             # (an entry of its own: a hard link is the same file too)
    return os.path.samestat(os.lstat(path), os.lstat(target))


def free_name(folder, name):
    """'name', or 'name (2)', 'name (3)'… so nothing in `folder` is overwritten.
    A link whose target is missing takes its name too (exists() would not see it)."""
    if not os.path.lexists(os.path.join(folder, name)):
        return name
    stem, ext = os.path.splitext(name)
    if name.startswith(".") and not ext:
        stem, ext = name, ""
    n = 2
    while os.path.lexists(os.path.join(folder, f"{stem} ({n}){ext}")):
        n += 1
    return f"{stem} ({n}){ext}"


def _into_place(path, folder, name, stop=None):
    """Give `path` its (free) name in `folder`. Returns the new path. Raises OSError."""
    with _names:
        if stop:
            _go_on(stop)                         # its files are being removed: then it is not complete any more
        target = os.path.join(folder, free_name(folder, name))
        os.rename(path, target)
    return target


def _why(exc):
    text = getattr(exc, "strerror", None) or str(exc)[:120]
    if getattr(exc, "errno", None) == errno.EINVAL and text == os.strerror(errno.EINVAL):
        for f in (getattr(exc, "filename", None), getattr(exc, "filename2", None)):
            if isinstance(f, str) and set(os.path.basename(f)) & set(':?*"<>|\\'):
                return CANT_STORE                # FAT and exFAT only say "Invalid argument"
    return text


def _mounts():
    """[(mount point, file system)], [] when unknown."""
    try:
        with open(MOUNTS, encoding="utf-8", errors="surrogateescape") as fh:
            rows = [line.split() for line in fh]
    except OSError:
        return []
    plain = lambda s: re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), s)      # a space is written \040
    return [(plain(r[1]), r[2]) for r in rows if len(r) > 2]


def _drive_inside(path):
    """Why the folder `path` must not be trashed or deleted: a drive or share is connected in it. Or None."""
    if os.path.isdir(path) and not os.path.islink(path):
        top = os.path.realpath(path).rstrip(os.sep) + os.sep
        for point, _ in _mounts():
            if point.startswith(top):
                return f"A drive is connected inside this folder ({os.path.basename(point)})"
    return None


def _cant_remove(path, inside=True):
    """Why `path` can't be taken away from where it is, or None. Asked before anything is copied.
    inside: look through a whole folder too (needed when it is deleted, not when it is only renamed)."""
    if not os.path.islink(path) and (os.path.ismount(path) or os.path.realpath(path) in [m for m, _ in _mounts()]):
        return WHOLE_DRIVE                       # (ismount() does not see a folder that is mounted a second time)
    parent = os.path.dirname(path)
    no = "You may not remove it from here (no permission, or write-protected)"
    if not os.access(parent, os.W_OK | os.X_OK):
        return no
    try:
        st = os.stat(parent)
        if st.st_mode & stat.S_ISVTX and hasattr(os, "geteuid") and \
                os.geteuid() not in (0, st.st_uid, os.lstat(path).st_uid):
            return no                            # like /tmp: only the owner may delete there
    except OSError as exc:
        return _why(exc)
    if inside and os.path.isdir(path) and not os.path.islink(path):
        why = _drive_inside(path)
        if why:
            return why
        unread = []
        for cur, dirs, names in os.walk(path, onerror=unread.append):
            if cur != path and os.path.ismount(cur):
                return f"A drive is connected inside this folder ({os.path.basename(cur)})"
            if (dirs or names) and not os.access(cur, os.W_OK | os.X_OK):
                return f"You may not remove everything in it ({os.path.basename(cur)})"
        if unread:
            return "You may not open every folder in it"
    return None


def _copy(src, dst, as_link, done, missed, stop):
    """Copy a file, link or folder to `dst`, which doesn't exist yet. done: (source, copy, stat) of all that
    arrived, a folder after its content. missed: errors of single items in a folder. stop: Event, set when it
    has to end. Raises OSError."""
    st = os.lstat(src) if as_link else os.stat(src)
    if stat.S_ISLNK(st.st_mode):
        try:
            os.symlink(os.readlink(src), dst, target_is_directory=os.path.isdir(src))
        except OSError as exc:
            if exc.errno in (errno.EPERM, errno.EOPNOTSUPP, errno.ENOTSUP, errno.ENOSYS):     # FAT, exFAT
                raise OSError(exc.errno, NO_LINKS) from exc
            raise
    elif stat.S_ISDIR(st.st_mode):
        names = os.listdir(src)
        os.mkdir(dst)
        for name in names:
            s, d = os.path.join(src, name), os.path.join(dst, name)
            _go_on(stop)
            if os.path.lexists(d):               # our own new folder: only README and readme on FAT or exFAT
                missed.append(OSError(errno.EEXIST, TWIN_NAMES))
                continue
            try:
                _copy(s, d, True, done, missed, stop)
            except OSError as exc:
                if exc.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC), errno.EROFS, errno.ECANCELED):
                    raise                        # full: the rest won't fit either (or: told to stop)
                _discard(d)                      # no half file among the good ones
                missed.append(exc)
        try:
            shutil.copystat(src, dst)
        except OSError:
            pass                                 # date and rights of a folder: not every drive has them
    elif stat.S_ISREG(st.st_mode):
        try:
            shutil.copy2(src, dst)
        except OSError as exc:                   # all of it is there, only rights or date are not: not every drive has them
            if exc.errno not in (errno.EPERM, errno.EACCES, errno.ENOTSUP) or not os.path.exists(dst) or os.path.getsize(dst) != st.st_size:
                raise
    else:
        raise OSError(errno.EINVAL, "Not a normal file (a pipe or device)")     # reading it could wait forever
    done.append((src, dst, st))


def _go_on(stop):
    if stop.is_set():
        raise OSError(errno.ECANCELED, "The copy was stopped")


def _to_disk(done):
    """Before the original goes: is every copied file whole, and really on the drive (not only in memory)?"""
    if hasattr(os, "sync"):
        os.sync()                                # all at once is much faster than file by file ...
    for src, dst, st in done:
        if not stat.S_ISREG(st.st_mode):
            continue
        if os.path.getsize(dst) != st.st_size:
            raise OSError(errno.EIO, f"{os.path.basename(src)} did not arrive whole")
        if hasattr(os, "sync"):
            fd = os.open(dst, os.O_RDONLY)
            try:
                os.fsync(fd)                     # ... but only this one tells about write errors
            except OSError as exc:
                if exc.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS):
                    raise
            finally:
                os.close(fd)


def _remove_copied(done):
    """Delete exactly what was copied. What changed or was added meanwhile stays. Returns how many stayed."""
    left = 0
    for src, _, st in done:
        try:
            if stat.S_ISDIR(st.st_mode):
                os.rmdir(src)                    # (refuses when something new is in it)
                continue
            now = os.lstat(src)
            if (now.st_size, now.st_mtime_ns) == (st.st_size, st.st_mtime_ns):
                os.unlink(src)
            else:
                left += 1
        except FileNotFoundError:
            pass
        except OSError:
            left += 1
    return left


def _discard(path):
    """Remove our own unfinished copy."""
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            os.chmod(path, 0o700)                # a copied read-only folder could not be emptied
            for cur, dirs, _ in os.walk(path):
                for d in dirs:
                    if not os.path.islink(os.path.join(cur, d)):
                        os.chmod(os.path.join(cur, d), 0o700)
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.lexists(path):
            os.unlink(path)
    except OSError:
        pass                                     # the drive was pulled out: nothing we can do


def busy():
    """Is a copy running (or a move still removing its originals)? Ask before quitting or switching off."""
    return bool(_jobs)


def stop_copies(wait=1.0):
    """Tapdeck closes: give up every running copy and remove its unfinished files. The originals are all still
    there. A copy that has its real name already is complete and stays."""
    jobs = dict(_jobs)
    for stop in jobs.values():
        stop.set()
    end = time.monotonic() + wait
    while any(t in _jobs for t in jobs) and time.monotonic() < end:
        time.sleep(0.02)                         # it cleans up itself, unless it is in the middle of a big file
    for temp in jobs:
        if temp in _jobs:
            if not _names.acquire(timeout=1):    # it may be getting its real name right now: never in between
                return
            _names.release()
            _discard(temp)


atexit.register(stop_copies)


def _alive(pid):
    if os.name != "posix":
        return True                              # (os.kill would end the process on Windows)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass                                     # someone else's
    return True


def clean_leftovers(folder):
    """Remove the hidden unfinished copies in `folder` of a Tapdeck that was killed or lost its power.
    Returns how many are gone."""
    try:
        old = [m for m in map(_PART.fullmatch, os.listdir(folder)) if m]
    except OSError:
        return 0
    if not old:
        return 0
    real, fs, best = os.path.realpath(folder), None, -1
    for point, kind_ in _mounts():
        if len(point) >= best and (real == point or real.startswith(point.rstrip(os.sep) + os.sep)):
            fs, best = kind_, len(point)
    if fs not in LOCAL_FS:
        return 0                                 # a share: another device may be copying to it right now
    from .rescue import _is_tapdeck
    try:
        processes = os.listdir("/proc")          # (threads are not in this list, but os.kill knows them)
    except OSError:
        processes = None
    n = 0
    for m in old:
        running = [os.path.basename(t) for t in list(_jobs)]     # (the folder can have a second path)
        # after a restart another program can have the number
        if m[0] in running or (int(m[1]) != os.getpid() and _alive(int(m[1])) and (
                processes is None or m[1] in processes and _is_tapdeck(int(m[1])))):
            continue
        path = os.path.join(folder, m[0])
        _discard(path)
        n += not os.path.lexists(path)
    return n


def paste(mode, src, folder):
    """Copy or move `src` into `folder` (never overwrites). Returns (True, new path), (False, why not), or
    ("partly", message) when the copy is there but something about it has to be said."""
    src = os.path.abspath(src)
    folder = os.path.abspath(folder)
    if not os.path.lexists(src):
        return False, "The file is gone"
    move = mode == "move"
    real, inside = os.path.realpath(src), os.path.realpath(folder)      # a link can lead into the folder itself
    if os.path.isdir(src) and not (move and os.path.islink(src)) and \
            (inside == real or inside.startswith(real.rstrip(os.sep) + os.sep)):
        return False, "A folder can't go inside itself"
    if move and os.path.realpath(os.path.dirname(src)) == inside:
        return False, "It is already here"
    name = os.path.basename(src)
    if move:
        why = _cant_remove(src, inside=False)
        if why:
            return False, why
        try:
            return True, _into_place(src, folder, name)
        except OSError as exc:
            if exc.errno != errno.EXDEV:         # only another drive needs a copy
                return False, _why(exc)
        why = _cant_remove(src)
        if why:
            return False, why
    while True:
        temp = os.path.join(folder, f".tapdeck-{os.getpid()}-{next(_temp_no)}.part")
        if not os.path.lexists(temp):
            break
    try:
        with _names:                             # can this drive store the name? Not only after a long copy
            probe = os.path.join(folder, free_name(folder, name))
            os.mkdir(probe)
            os.rmdir(probe)
    except OSError as exc:
        return False, _why(exc)
    stop = _jobs[temp] = threading.Event()
    try:
        return _paste_copy(move, src, folder, name, temp, stop)
    finally:
        del _jobs[temp]


def _paste_copy(move, src, folder, name, temp, stop):
    """The part of paste() that copies: first to the hidden `temp`."""
    done, missed = [], []
    try:
        _copy(src, temp, move or not os.path.exists(src), done, missed, stop)
        if move and not missed:
            _to_disk(done)
        target = _into_place(temp, folder, name, stop)
    except Exception as exc:                     # whatever it was: no half copy stays
        _discard(temp)
        return False, _why(exc)
    if missed:
        n = len(missed)
        text = f"Copied, but {n} item{'s' if n > 1 else ''} could not be copied"
        reasons = {_why(e) for e in missed}
        if len(reasons) == 1:
            text += f" ({reasons.pop()})"
        return "partly", text + (". The original was kept." if move else "")
    if move:
        if hasattr(os, "sync"):
            os.sync()                            # the new name has to be on the drive as well
        if _remove_copied(done):
            return "partly", "Copied, but the original could not be removed completely"
    return True, target


def mkdir(parent, name):
    err = valid_name(name)
    if err:
        return False, err
    try:
        os.mkdir(os.path.join(parent, name.strip()))
        return True, ""
    except OSError as exc:
        return False, _why(exc)


def _trash_dir():
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(home(), ".local", "share")
    return os.path.join(base, "Trash")


def trash(path):
    """Move to the desktop Trash. Returns (ok, message); ok is None when this drive has no trash:
    then ask, and call delete(). Never copies anything to another drive."""
    path = os.path.abspath(path)
    if not os.path.lexists(path):
        return False, "The file is gone"
    why = _cant_remove(path, inside=False) or _drive_inside(path)      # (emptying the trash would empty the drive)
    if why:
        return False, why
    if shutil.which("gio"):
        rc, out = run_user(["gio", "trash", path], timeout=60)
        if rc == 0:
            return True, ""
        if rc == 124:
            return False, "The drive is busy: look again in a moment"
    tdir = _trash_dir()
    files, info = os.path.join(tdir, "files"), os.path.join(tdir, "info")
    note = None
    try:
        os.makedirs(files, exist_ok=True)
        os.makedirs(info, exist_ok=True)
        base = os.path.basename(path)
        text = "[Trash Info]\nPath=%s\nDeletionDate=%s\n" % (
            urllib.parse.quote(os.fsencode(path)),       # bytes: old names aren't always UTF-8
            datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
        with _names:
            name, n = base, 1
            while os.path.lexists(os.path.join(files, name)) or \
                    os.path.lexists(os.path.join(info, name + ".trashinfo")):
                n += 1
                name = f"{base}.{n}"
            with open(os.path.join(info, name + ".trashinfo"), "x", encoding="utf-8") as fh:
                note = fh.name
                fh.write(text)
            os.rename(path, os.path.join(files, name))
        return True, ""
    except OSError as exc:
        if note:
            _discard(note)                       # nothing was trashed: no entry for it
        if exc.errno == errno.EXDEV:
            return None, "This drive has no trash"
        return False, _why(exc)


def delete(path):
    """Delete for good (asked first, for drives without a trash). Returns (ok, message)."""
    path = os.path.abspath(path)
    if not os.path.lexists(path):
        return False, "The file is gone"
    why = _cant_remove(path)
    if why:
        return False, why
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.unlink(path)
        return True, ""
    except OSError as exc:
        return False, f"Not everything could be deleted: {_why(exc)}"


TEXT_EXT = {".txt", ".md", ".py", ".sh", ".conf", ".cfg", ".ini", ".json", ".yaml", ".yml", ".log", ".csv",
            ".xml", ".html", ".css", ".js", ".c", ".h", ".rules", ".service", ".desktop", ".toml"}


_PICTURES = {"note": ".mp3 .ogg .oga .opus .flac .wav .m4a .aac .wma .mid", "film": ".mp4 .mkv .webm .avi .mov .m4v .mpg .mpeg .ts .3gp",
             "box": ".zip .gz .xz .zst .bz2 .7z .rar .tar .tgz .deb .rpm .apk .jar .cab", "pdf": ".pdf .epub .docx .odt .ods .xlsx .pptx .odp",
             "code": ".py .sh .js .ts .c .h .cpp .rs .go .java .html .css .json .xml .yaml .yml .toml .php .rb .lua .pl",
             "disc": ".iso .img .qcow2 .vmdk .bin .hex .uf2", "key": ".pem .key .crt .cer .pub .gpg .asc .kdbx .p12 .ovpn"}
_PICTURE = {ext: icon for icon, exts in _PICTURES.items() for ext in exts.split()}


def picture(name):
    """The icon (ui.ICONS) that fits a file's ending, or None: then its kind decides."""
    return _PICTURE.get(os.path.splitext(name.lower())[1])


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
    """Unmount (and power off) a removable drive. Returns (ok, message). Can take minutes: what was copied
    to a slow stick may still be in memory and is written first."""
    busy = "Still writing to the drive: don't unplug it yet"
    out = ""
    if shutil.which("gio"):
        rc, out = run_user(["gio", "mount", "-e", mount_point], timeout=600)
        if rc == 0:
            return True, ""
        if rc == 124:
            return False, busy
    if shutil.which("udisksctl") and shutil.which("findmnt"):
        rc, dev = run_user(["findmnt", "-no", "SOURCE", mount_point])
        dev = dev.strip()
        if rc == 0 and dev.startswith("/dev/"):
            rc, out = run_user(["udisksctl", "unmount", "-b", dev], timeout=600)
            if rc == 124:
                return False, busy
            if rc != 0:
                if "busy" in out.lower():        # (the tool's own text is too long for the message)
                    return False, "Something on the drive is still open (a file, a terminal or a copy). Close it and try again"
                return False, out or "unmount failed (is a file still open?)"
            rc, out = run_user(["udisksctl", "power-off", "-b", dev], timeout=30)
            if rc != 0 and "busy" in out.lower():        # a stick with several partitions
                return False, "Another part of this drive is still in use: eject that one too"
            return True, ""
    return False, out or "no gio or udisksctl to eject with"
