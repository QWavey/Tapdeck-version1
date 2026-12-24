"""Runs of command forms (no Tk here): the command line of a request, the state of a run, what a failed
one says about the reason, and the results that are kept as text files.

A request is a dict: {"title", "tool", "sub", "saved", "plain", "spec", "values", "root", "cwd"}."""
import itertools
import json
import os
import re
import shlex
import signal
import threading
import time

from . import cliform, scripts

KEEP = 30                          # results on the disk
MAX_TEXT = 256 * 1024              # characters of one result; the end is what counts
_ids = itertools.count(1)


# ---------------------------------------------------------------- the command
def command_line(tool, spec, values, root=False, cwd="", hide=True, sub=()):
    """The line that runs. hide: passwords as dots. Raises ValueError when a quote is not closed."""
    if spec and spec.get("script"):
        cmd = scripts.command(spec, values, hide, root)
    else:
        cmd = ("sudo " if root else "") + cliform.shown_command(tool, spec, values, hide, sub)
    return f"cd {shlex.quote(cwd)} && {cmd}" if cwd else cmd


def secrets(spec, values):
    """The passwords among the values (as text), longest first."""
    if not spec:
        return []
    kept = cliform.without_secrets(spec, values)
    found = [str(x) for k, v in values.items() if k not in kept and v not in (None, "", False, [])
             for x in (v if isinstance(v, list) else [v]) if x is not True]
    found += cliform.typed_secrets(spec, values.get(cliform.EXTRA) or "")[1]
    found = [x for x in found if x]
    for x in list(found):                   # "name password" in one field: each word for itself, without quotes
        try:
            words = shlex.split(x)
        except ValueError:
            words = x.split()
        found += [w for w in words if w != x]
    found += [x.split(":", 1)[1] for x in found if ":" in x]        # name:password: often only the password is printed
    return sorted(found, key=len, reverse=True)


def redact(text, words):
    """Output without the passwords that were typed in. (Very short ones would hit half the text.)"""
    for w in words:
        if len(w) > 3 and w.strip():
            # a long line is broken at the edge of the terminal, also in the middle of a password
            text = re.sub("\n?".join(" ?" if c == " " else re.escape(c) for c in w), "•••", text)
    return text


# ---------------------------------------------------------------- one run
def output(sess):
    """(what a run has printed, has its beginning scrolled away for good?)"""
    text, lines = sess.full_text(), sess.screen.history
    return text, len(lines) == lines.maxlen


def clock(secs):
    """75 -> 1:15, 3725 -> 1:02:05"""
    secs = max(0, int(secs))
    h, m, s = secs // 3600, secs // 60 % 60, secs % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class Run:
    """state: running, done, failed, stopped."""

    def __init__(self, req):
        self.id, self.req, self.title = next(_ids), req, req["title"]
        self.sess, self.state, self.code = None, "running", None
        self.wall, self.t0, self.t1 = time.time(), time.monotonic(), None
        self.stopping = False              # Stop was pressed: however it ends now, it was stopped
        self.note = ""                     # what the script says it is doing (tapdeck-ui log)
        self.hint = None                   # (kind, text) for a failure with a plain reason
        self.offer = None                  # (text, request) when other programs are missing (pages_missing.py)
        self.result = None                 # its entry in the results

    def seconds(self):
        return (self.t1 or time.monotonic()) - self.t0

    def finish(self, code, text=""):
        self.t1, self.code = time.monotonic(), code
        # Ctrl+C typed by hand, or its terminal was closed (None): that is stopping too, not a failure
        by_hand = code is None or code in (130, -signal.SIGINT, -1)
        self.state = "stopped" if self.stopping or by_hand else "done" if code == 0 else "failed"
        if self.state == "failed":
            self.hint = why(text, code, root=bool(self.req.get("root")))
        self.stopping = False

    def headline(self):
        t = clock(self.seconds())
        if self.state == "running":
            return f"Stopping… {t}" if self.stopping else f"Running {t}"
        if self.state == "done":
            return f"Done in {t}"
        if self.state == "stopped":
            return f"Stopped after {t}"
        return f"Failed ({fail_text(self.code)})"


def fail_text(code):
    return f"signal {-code}" if code is not None and code < 0 else f"code {code}"


_WHY = (
    ("missing", r"command not found|no such command|not installed|cannot execute|exec format error",
     "A program it needs is not here, or can't be run."),
    ("net", r"network is unreachable|no route to host|temporary failure in name resolution|could not resolve|"
            r"name or service not known|unknown host",
     "No answer from the network: check the connection and the name."),
    ("busy", r"address already in use|resource busy|device or resource busy|resource temporarily unavailable",
     "Another program is using that already."),
    ("disk", r"no space left on device", "The storage is full."),
    ("file", r"no such file or directory|cannot (?:open|stat|access|find)|does not exist", "A file or folder was not found."),
    ("option", r"(?:unknown|unrecogni[sz]ed|invalid|illegal|bad) (?:option|argument|flag|switch|value)|usage:",
     "It did not understand one of the settings."),
)
# the other side said no: being root here would only take the wrong keys
_LOGIN = re.compile(r"permission denied,? (?:\((?:publickey|password|keyboard-interactive|gssapi|hostbased)|please try again)|"
                    r"access denied for user", re.I)
_ROOT = re.compile(r"permission denied|operation not permitted|are you root|not permitted|access denied|"
                   r"(?:must|need|needs|require|requires|required|only|should|have to)\b[^\n]{0,40}\b(?:root|superuser|sudo|privileges)\b|"
                   r"\b(?:root|superuser|administrator)\b[^\n]{0,20}\b(?:required|needed|privileges|permissions?|rights)", re.I)


def why(text, code, root=False):
    """The plain reason in the last lines of a failed run: (kind, sentence), or None when there is none."""
    end = "\n".join(text.rstrip().split("\n")[-25:])
    if _LOGIN.search(end):
        return "login", "The login was refused: check the user name, the password or the key."
    if _ROOT.search(end):
        return ("denied", "Even root was not allowed to do that.") if root else ("root", "It needs root rights.")
    for kind, pattern, said in _WHY:
        if re.search(pattern, end, re.I):
            return kind, said
    return ("missing", _WHY[0][2]) if code in (126, 127) else None


_ASKS = re.compile(r"(?:password|passphrase|passwort|kennwort)[^\n]{0,60}:\s*$", re.I)


def asks_password(line):
    """Does the program wait for a password at the end of this line?"""
    return bool(_ASKS.search(line))


def end_group(pid):
    """After Stop: what the program left running behind itself goes too."""
    if os.name == "posix" and pid and pid > 1:
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass                           # nobody left (or it belongs to root: its terminal is closed)


# ---------------------------------------------------------------- results
def data_home(home):
    """~/.local/share/tapdeck. Preview and tests: inside their own sample home."""
    own = os.path.expanduser("~")
    base = os.environ.get("XDG_DATA_HOME") if os.path.abspath(home) == os.path.abspath(own) else None
    return os.path.join(base or os.path.join(home, ".local", "share"), "tapdeck")


class Results:
    """The last runs: a text file each, and index.json with what the list shows, newest first."""

    def __init__(self, folder, keep=KEEP):
        self.folder, self.keep = folder, keep
        self.lock = threading.Lock()       # saved from a worker thread, read by the page

    def _index(self):
        return os.path.join(self.folder, "index.json")

    def _load(self):
        try:
            with open(self._index(), encoding="utf-8") as fh:
                items = json.load(fh)
        except (OSError, ValueError):
            return []
        return [x for x in items if isinstance(x, dict) and isinstance(x.get("file"), str) and
                x["file"] == os.path.basename(x["file"])] if isinstance(items, list) else []

    def _store(self, items):
        tmp = self._index() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(items, fh)
        _private(tmp)
        os.replace(tmp, self._index())

    def path(self, item):
        return os.path.join(self.folder, item["file"])

    def items(self):
        with self.lock:
            return [x for x in self._load() if os.path.exists(self.path(x))]

    def add(self, run, text, cut=False):
        """Keep the output of a finished run. Never any password: they are left out of the values, the
        command and the text. cut: the terminal had lost its beginning already."""
        req = run.req
        spec, values = req.get("spec"), req["values"]
        hidden = secrets(spec, values)
        text = redact(text, hidden).rstrip() + "\n"
        if len(text) > MAX_TEXT:
            text, cut = text[-MAX_TEXT:].split("\n", 1)[-1], True
        if cut:
            text = "… the beginning is left out, it was too long …\n" + text
        shown = redact(command_line(req["tool"], spec, values, req.get("root"), req.get("cwd"), sub=req.get("sub") or ()), hidden)
        item = {"title": run.title, "command": shown, "time": run.wall, "secs": round(run.seconds()), "state": run.state,
                "code": run.code, "tool": req["tool"], "sub": list(req.get("sub") or []), "saved": req.get("saved"),
                "plain": bool(req.get("plain")), "root": bool(req.get("root")), "cwd": req.get("cwd") or "",
                "values": cliform.without_secrets(spec, values), "secret": bool(hidden)}
        if spec and spec.get("script"):
            item["line"] = redact(scripts.summary(spec, values), hidden)      # (its command is long and says little)
        head = f"{run.title}\n{shown}\n{time.strftime('%Y-%m-%d %H:%M', time.localtime(run.wall))} · {run.headline()}\n" + "-" * 40 + "\n"
        with self.lock:
            os.makedirs(self.folder, mode=0o700, exist_ok=True)
            safe = re.sub(r"[^\w-]+", "-", run.title)[:30].strip("-") or "run"
            name = f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(run.wall))}-{safe}-{run.id}.txt"
            item["file"] = name
            # (a file name from an old stick may not be valid text)
            with open(os.path.join(self.folder, name), "w", encoding="utf-8", errors="backslashreplace") as fh:
                fh.write(head + text)
            _private(os.path.join(self.folder, name))
            items = [item] + [x for x in self._load() if x["file"] != name]
            for old in items[self.keep:]:
                self._remove(old)
            self._store(items[:self.keep])
        return item

    def _remove(self, item):
        try:
            os.remove(self.path(item))
        except OSError:
            pass

    def delete(self, item):
        with self.lock:
            self._remove(item)
            try:
                self._store([x for x in self._load() if x["file"] != item["file"]])
            except OSError:
                pass

    def clear(self):
        for item in self.items():
            self.delete(item)


def _private(path):
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def when(t, now=None):
    """14:32, yesterday 14:32, 12 Mar 14:32"""
    now = now or time.time()
    a, b = time.localtime(t), time.localtime(now)
    day = lambda x: time.mktime((x.tm_year, x.tm_mon, x.tm_mday, 0, 0, 0, 0, 0, -1))  # noqa: E731
    days = round((day(b) - day(a)) / 86400)
    clock_ = time.strftime("%H:%M", a)
    return clock_ if days == 0 else f"yesterday {clock_}" if days == 1 else time.strftime("%d %b ", a) + clock_
