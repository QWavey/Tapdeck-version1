"""Update Tapdeck itself from the GitHub Releases of its repository.

Access: the `gh` CLI when it is logged in (works for private repositories), otherwise the
GitHub API with an optional token (needed while the repository is private). The release
tarball is unpacked into a temp folder (paths checked) and its install.sh is run as the
user, which replaces ~/.local/share/tapdeck. All functions block.
"""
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
    pass


def parse_version(tag):
    nums = re.findall(r"\d+", tag or "")
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - len(nums[:3]))


def is_newer(tag, current=__version__):
    return parse_version(tag) > parse_version(current)


def _gh_ready():
    if not shutil.which("gh"):
        return False
    try:
        return subprocess.run(["gh", "auth", "status"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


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
            raise UpdateError("not found: the repository is private or has no releases yet. "
                              "Log in with `gh auth login` or add a GitHub token in Advanced.") from None
        if exc.code in (401, 403):
            raise UpdateError("GitHub refused access (token wrong or expired, or rate limit).") from None
        raise UpdateError(f"GitHub answered {exc.code}") from None
    except (urllib.error.URLError, OSError) as exc:
        raise UpdateError(f"no connection to GitHub ({getattr(exc, 'reason', exc)})") from None
    return data if binary else json.loads(data.decode("utf-8"))


def latest_release(token=None):
    """{"tag", "name", "notes", "published", "via"} of the newest release."""
    if _gh_ready():
        r = subprocess.run(["gh", "api", f"repos/{REPO}/releases/latest"], capture_output=True, timeout=30)
        if r.returncode == 0:
            data, via = json.loads(r.stdout.decode("utf-8")), "gh"
        else:
            msg = r.stderr.decode("utf-8", "replace").strip()
            if "404" in msg or "Not Found" in msg:
                raise UpdateError("no releases found on GitHub yet")
            raise UpdateError(msg.splitlines()[-1] if msg else "gh api failed")
    else:
        data, via = _get(f"{API}/releases/latest", token), "api"
    return {"tag": data.get("tag_name", ""), "name": data.get("name") or data.get("tag_name", ""),
            "notes": data.get("body") or "", "published": (data.get("published_at") or "")[:10], "via": via}


def _download_tarball(tag, token, dest):
    if _gh_ready():
        r = subprocess.run(["gh", "api", f"repos/{REPO}/tarball/{tag}"], capture_output=True, timeout=180)
        if r.returncode != 0:
            raise UpdateError(r.stderr.decode("utf-8", "replace").strip()[-200:] or "download failed")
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
                link = os.path.realpath(os.path.join(os.path.dirname(target), m.linkname))
                if not link.startswith(base + os.sep):
                    raise UpdateError(f"unsafe link in the release archive: {m.name}")
            if m.isdev():
                raise UpdateError("device file in the release archive")
        tf.extractall(into)


def prepare_release(tag, token=None, log=print):
    """Download and unpack `tag`; returns the folder with install.sh (kept for the installer run)."""
    if os.name != "posix":
        raise UpdateError("updating works on the PocketTerm (Linux) only")
    work = tempfile.mkdtemp(prefix="tapdeck-update-")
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


def install_release(tag, token=None, log=print):
    """Download `tag`, run its install.sh as the user. Returns the install folder."""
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
        r = subprocess.run(["bash", os.path.join(src, "install.sh"), "--no-deps"], capture_output=True,
                           text=True, timeout=180, cwd=src)
        if r.returncode != 0:
            raise UpdateError((r.stdout + r.stderr).strip()[-300:] or "install.sh failed")
        return os.path.expanduser("~/.local/share/tapdeck")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def restart_command():
    """argv that starts the installed Tapdeck after an update."""
    launcher = os.path.expanduser("~/.local/bin/tapdeck")
    return [launcher] if os.path.exists(launcher) else None
