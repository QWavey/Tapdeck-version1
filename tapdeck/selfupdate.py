"""Update Tapdeck itself from the GitHub Releases of its repository.

Access: the `gh` CLI when it is logged in, otherwise the
GitHub API with an optional token (against its limit on requests). The release
tarball is unpacked into a temp folder (paths checked) and its install.sh is run as the
user, which replaces ~/.local/share/tapdeck. All functions block.
"""
import http.client
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.error
import urllib.request

from . import __version__

REPO = "QWavey/Tapdeck-version1"
API = f"https://api.github.com/repos/{REPO}"
USER_AGENT = "tapdeck-updater"


class UpdateError(Exception):
    """kind: "offline", "dns", "timeout", ... (see NET_KINDS), "auth", "notfound" or "other"."""

    def __init__(self, msg, kind="other"):
        super().__init__(msg)
        self.kind = kind


def parse_version(tag):
    nums = re.findall(r"\d+", tag or "")
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - len(nums[:3]))


def is_newer(tag, current=__version__):
    return parse_version(tag) > parse_version(current)


NET_KINDS = ("offline", "dns", "timeout", "refused", "unreachable", "ssl", "proxy")


def explain_network_error(exc):
    """(kind, plain-language text) for a failed connection. kind is one of NET_KINDS or "other".
    Accepts an exception or the stderr text of `gh`/`curl`."""
    import errno as _e
    import socket
    import ssl
    reason = getattr(exc, "reason", exc)
    text = str(reason).lower()
    num = getattr(reason, "errno", None)
    if isinstance(reason, socket.gaierror) or "name resolution" in text or "name or service not known" in text \
            or "could not resolve" in text or "nodename nor servname" in text or "getaddrinfo" in text:
        if num == socket.EAI_AGAIN or "temporary failure" in text:
            return "offline", ("No internet connection. Tapdeck could not look up github.com, which almost always "
                               "means Wi-Fi is off or not connected. Connect to a network and try again.")
        return "dns", ("The name github.com could not be found. The network is up but its DNS isn't answering: "
                       "reconnect Wi-Fi, or log in to the network first if it has a login page (hotel, café).")
    if isinstance(reason, (socket.timeout, TimeoutError)) or num == _e.ETIMEDOUT or "timed out" in text or "timeout" in text:
        return "timeout", ("GitHub didn't answer in time. The connection is very slow or a firewall is blocking it. "
                           "Try again, or move closer to the Wi-Fi router.")
    if num == _e.ENETUNREACH or "network is unreachable" in text or "check your internet connection" in text \
            or "error connecting to" in text:
        return "offline", "No network. Wi-Fi isn't connected (or has no internet route). Connect and try again."
    if num == _e.EHOSTUNREACH or "no route to host" in text:
        return "unreachable", "The network has no route to GitHub. Check the Wi-Fi network or router."
    if num == _e.ECONNREFUSED or "connection refused" in text:
        return "refused", "The connection to GitHub was refused. A firewall or proxy on this network may block it."
    if num == _e.ECONNRESET or "connection reset" in text:
        return "refused", "The connection to GitHub was cut off. The network may block it; try again or use another network."
    if isinstance(reason, ssl.SSLError) or "certificate" in text or "ssl" in text:
        if "certificate" in text and ("expired" in text or "not yet valid" in text):
            return "ssl", ("The secure connection failed because the clock is wrong. Connect to the internet so "
                           "the time can sync (or set the date), then try again.")
        return "ssl", ("The secure connection to GitHub failed. The network may intercept HTTPS (login page or proxy), "
                       "or the system clock is wrong.")
    if "proxy" in text or "tunnel" in text:
        return "proxy", "A proxy on this network blocked the connection to GitHub."
    return "other", f"No connection to GitHub ({reason})"


def _gh_ready():
    if not shutil.which("gh"):
        return False
    try:
        return subprocess.run(["gh", "auth", "status"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _gh(path, timeout):
    """`gh api PATH`; a connection that stalls is a network problem like any other."""
    try:
        return subprocess.run(["gh", "api", path], capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        kind, text = explain_network_error(TimeoutError("timed out"))
        raise UpdateError(text, kind) from None


def _get(url, token, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "application/vnd.github+json"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("Not found: GitHub shows no release right now. "
                              "Log in with `gh auth login` or add a GitHub token in Advanced.", "notfound") from None
        if exc.code == 401:
            raise UpdateError("GitHub refused the token (wrong or expired). Remove or replace it in Advanced.",
                              "auth") from None
        if exc.code in (403, 429):
            raise UpdateError("GitHub's limit for checks without login was reached (60 per hour). Wait an hour, "
                              "or log in with gh / add a token in Advanced.", "rate") from None
        if exc.code >= 500:
            raise UpdateError(f"GitHub has a problem right now (error {exc.code}). Try again in a few minutes.",
                              "server") from None
        raise UpdateError(f"GitHub answered {exc.code}") from None
    except http.client.HTTPException:             # e.g. IncompleteRead
        raise UpdateError("The connection to GitHub was cut off halfway. Try again.", "timeout") from None
    except (urllib.error.URLError, OSError) as exc:
        kind, text = explain_network_error(exc)
        raise UpdateError(text, kind) from None
    return data if binary else json.loads(data.decode("utf-8"))


def latest_release(token=None):
    """{"tag", "name", "notes", "published", "via"} of the newest release."""
    if _gh_ready():
        r = _gh(f"repos/{REPO}/releases/latest", 30)
        if r.returncode == 0:
            data, via = json.loads(r.stdout.decode("utf-8")), "gh"
        else:
            msg = r.stderr.decode("utf-8", "replace").strip()
            if "404" in msg or "Not Found" in msg:
                raise UpdateError("no releases found on GitHub yet", "notfound")
            kind, text = explain_network_error(msg)
            if kind == "other":
                raise UpdateError(msg.splitlines()[-1] if msg else "gh api failed")
            raise UpdateError(text, kind)
    else:
        data, via = _get(f"{API}/releases/latest", token), "api"
    return {"tag": data.get("tag_name", ""), "name": data.get("name") or data.get("tag_name", ""),
            "notes": data.get("body") or "", "published": (data.get("published_at") or "")[:10], "via": via}


def _download_tarball(tag, token, dest):
    if _gh_ready():
        r = _gh(f"repos/{REPO}/tarball/{tag}", 180)
        if r.returncode != 0:
            err = r.stderr.decode("utf-8", "replace").strip()
            kind, text = explain_network_error(err)
            raise UpdateError(text if kind != "other" else (err[-200:] or "download failed"), kind)
        data = r.stdout
    else:
        data = _get(f"{API}/tarball/{tag}", token, binary=True)
    with open(dest, "wb") as fh:
        fh.write(data)


def _safe_extract(tar_path, into):
    """Extract, refusing absolute paths, '..' and links that point outside `into`."""
    base = os.path.realpath(into)
    with tarfile.open(tar_path, "r:gz") as tf:
        for m in tf.getmembers():
            target = os.path.realpath(os.path.join(into, m.name))
            if not (target == base or target.startswith(base + os.sep)):
                raise UpdateError(f"unsafe path in the release archive: {m.name}")
            if m.issym() or m.islnk():
                # symlinks resolve from their own folder, hard links from the archive root
                start = os.path.dirname(target) if m.issym() else base
                link = os.path.realpath(os.path.join(start, m.linkname))
                if not link.startswith(base + os.sep):
                    raise UpdateError(f"unsafe link in the release archive: {m.name}")
            if m.isdev():
                raise UpdateError("device file in the release archive")
        try:
            tf.extractall(into, filter="data")      # Python 3.12+ (and patched 3.8+): the stdlib check too
        except TypeError:
            tf.extractall(into)


def prepare_release(tag, token=None, log=print):
    """Download and unpack `tag`; returns the folder with install.sh (kept for the installer run)."""
    if os.name != "posix":
        raise UpdateError("updating works on the PocketTerm (Linux) only")
    work = tempfile.mkdtemp(prefix="tapdeck-update-")
    try:
        tar = os.path.join(work, "release.tar.gz")
        log(f"Downloading {tag}…")
        _download_tarball(tag, token, tar)
        out = os.path.join(work, "src")
        os.makedirs(out)
        _safe_extract(tar, out)
        for d in os.listdir(out):
            t = os.path.join(out, d)
            if os.path.isfile(os.path.join(t, "install.sh")) and os.path.isdir(os.path.join(t, "tapdeck")):
                return t
        raise UpdateError("the release has no install.sh / tapdeck folder")
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)     # nothing usable: don't leave the download behind
        raise


def cleanup(src):
    """Delete the download folder prepare_release made (src = <tmp>/tapdeck-update-*/src/<top>)."""
    work = os.path.dirname(os.path.dirname(src or ""))
    if os.path.basename(work).startswith("tapdeck-update-"):
        shutil.rmtree(work, ignore_errors=True)


class Installed(str):
    """The install folder. problems: what the installer could not do."""
    problems = ()


def problems(out):
    """What went wrong according to the installer, though it went through: its [FAIL] lines, and the programs that
    this version needs (it can't install them where nobody can type the password)."""
    lines = re.sub(r"\x1b\[[\d;]*m", "", out).splitlines()
    found = [line.split("]", 1)[1].strip() for line in lines if re.match(r"\[\s*FAIL\s*\]", line)]
    for line in lines:
        m = re.search(r"not installed because of --no-deps:\s*(\S.*)", line)
        if m:
            found.append("needs " + ", ".join(m.group(1).split()))
    return found


def install_release(tag, token=None, log=print):
    """Download `tag`, run its install.sh as the user. Returns the install folder (Installed)."""
    if os.name != "posix":
        raise UpdateError("installing works on the PocketTerm (Linux) only")
    work = tempfile.mkdtemp(prefix="tapdeck-update-")
    try:
        tar = os.path.join(work, "release.tar.gz")
        log(f"Downloading {tag}…")
        _download_tarball(tag, token, tar)
        log("Unpacking…")
        out = os.path.join(work, "src")
        os.makedirs(out)
        _safe_extract(tar, out)
        tops = [os.path.join(out, d) for d in os.listdir(out)]
        src = next((t for t in tops if os.path.isfile(os.path.join(t, "install.sh"))
                    and os.path.isdir(os.path.join(t, "tapdeck"))), None)
        if not src:
            raise UpdateError("the release has no install.sh / tapdeck folder")
        log("Installing…")
        try:
            r = subprocess.run(["bash", os.path.join(src, "install.sh"), "--no-deps"], capture_output=True,
                               text=True, timeout=180, cwd=src, stdin=subprocess.DEVNULL)    # nobody could answer there
        except subprocess.TimeoutExpired:
            raise UpdateError("The installer took too long and was stopped.") from None
        if r.returncode != 0:
            raise UpdateError((r.stdout + r.stderr).strip()[-300:] or "install.sh failed")
        done = Installed(os.path.expanduser("~/.local/share/tapdeck"))
        done.problems = problems(r.stdout)
        return done
    finally:
        shutil.rmtree(work, ignore_errors=True)


def installed_version():
    """Version of the files on the disk (not of the running program), or None."""
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    try:
        with open(os.path.join(base, "tapdeck", "tapdeck", "__init__.py"), encoding="utf-8") as fh:
            return re.search(r'__version__\s*=\s*"([^"]+)"', fh.read()).group(1)
    except (OSError, AttributeError):
        return None


def load_all_parts():
    """Import every part of Tapdeck. Call it before an install: that replaces the files this process would
    import later (viewer, wizard, …), and old code must not mix with new files until the restart."""
    import importlib
    import pkgutil
    from . import __path__ as pkg_path
    for mod in pkgutil.iter_modules(pkg_path):
        if not mod.name.startswith("_"):
            try:
                importlib.import_module(f"{__package__}.{mod.name}")
            except Exception:
                pass


def restart_command():
    """argv that starts the installed Tapdeck after an update."""
    launcher = os.path.expanduser("~/.local/bin/tapdeck")
    return [launcher] if os.path.exists(launcher) else None
