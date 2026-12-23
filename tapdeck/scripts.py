"""Your own scripts as forms (no Tk here). A script in ~/Tapdeck says at its top what Tapdeck shows and asks:

    #!/bin/bash
    # Title: Disk space report
    # Description: Shows how full the storage is and the biggest folders
    # Category: System
    # Needs: du, sort
    # Ask: FOLDER | Which folder? | folder | ~
    # Ask: COUNT | How many folders? | number | 10

Each answer is an environment variable with that name, and also an argument, in this order.
The script is only read here, never started."""
import os
import re
import shlex
import shutil

from . import cliform

HEAD_LINES = 80                    # the header has to be near the top
MAX_FILES = 200
_HEAD = re.compile(r"^\s*#+\s*(title|description|category|needs|ask)\s*:\s*(.*?)\s*$", re.I)
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# the shell needs these itself: an answer with such a name is only passed as an argument
NOT_AS_VARIABLE = {"PATH", "HOME", "USER", "SHELL", "PWD", "IFS", "TERM", "LANG", "TMPDIR", "BASH_ENV", "ENV", "LD_PRELOAD",
                   "LD_LIBRARY_PATH", "PYTHONPATH"}
ROOT_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
_TYPES = {"text": "text", "string": "text", "number": "number", "int": "number", "file": "file", "folder": "folder",
          "dir": "folder", "directory": "folder", "interface": "iface", "iface": "iface", "network": "iface", "yes/no": "switch",
          "yesno": "switch", "bool": "switch", "switch": "switch", "on/off": "switch", "password": "password", "secret": "password"}


def folders(home, data):
    return [os.path.join(home, "Tapdeck"), os.path.join(data, "scripts")]


def read(path):
    """What a script says about itself, or None for something that is no script. Keys: path, title,
    description, category, needs, asks, header (has it any of these lines?), runnable."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(16384)
    except OSError:
        return None
    if b"\0" in raw:
        return None                # a compiled program: it has no header (search finds it by its name)
    lines = raw.decode("utf-8", "replace").splitlines()[:HEAD_LINES]
    out = {"path": path, "title": "", "description": "", "category": "", "needs": [], "asks": [], "header": False,
           "runnable": os.access(path, os.X_OK)}
    for line in lines:
        m = _HEAD.match(line)
        if not m:
            continue
        key, text = m[1].lower(), m[2]
        out["header"] = True
        if key == "ask":
            ask = parse_ask(text)
            if ask and all(a["name"] != ask["name"] for a in out["asks"]):
                out["asks"].append(ask)
        elif key == "needs":
            out["needs"] += [w for w in re.split(r"[,\s]+", text) if w]
        elif not out[key]:
            out[key] = text
    if not out["header"] and not (lines and lines[0].startswith("#!")):
        return None
    out["title"] = out["title"] or re.sub(r"[-_]+", " ", os.path.splitext(os.path.basename(path))[0]).strip().capitalize()
    return out


def parse_ask(text):
    """"NAME | question | type | default" as an argument of a form. A type that ends in "optional" (or ?)
    may stay empty; a list (a, b, c or a/b/c) is a choice."""
    parts = [x.strip() for x in text.split("|")] + ["", "", ""]
    name, question, kind, default = parts[0], parts[1], parts[2], parts[3]
    if not _NAME.fullmatch(name):
        return None
    low = kind.lower()
    optional = bool(re.search(r"(?:\?|\boptional)$", low))
    low = re.sub(r"\s*(?:\?|\boptional)$", "", low)
    choices = []
    if low in _TYPES or not low:
        got = _TYPES.get(low, "text")
    else:                          # "choice: a, b, c" or only the list; as it was written, not in small letters
        words = re.sub(r"\s*(?:\?|\boptional)$", "", re.sub(r"^(?:choice|pick|list|one of)\b\s*:?\s*", "", kind, flags=re.I), flags=re.I)
        choices = [w.strip() for w in re.split(r"," if "," in words else r"/", words) if w.strip()]
        got = "choice" if len(choices) > 1 else "text"
    secret = got == "password"
    return {"id": name, "name": name, "question": question, "required": not optional and not default and got != "switch",
            "repeat": False, "help": "", "default": "" if got == "switch" else default, "kind": "text" if secret else got,
            "choices": choices if got == "choice" else [], "secret": secret, "on": got == "switch" and is_yes(default)}


def is_yes(text):
    return str(text).strip().lower() in ("yes", "y", "on", "true", "1", "ja")


def info(path):
    """The same as cliform.load(), for a script: the pages of the command forms take it as any program."""
    s = read(path)
    if s is None:
        why = "This script can't be read as text." if os.path.exists(path) else "This script is gone."
        return cliform.make(path, (), {"text": "", "short": "", "why": why})
    spec = {"name": s["title"], "sub": [], "about": s["description"].rstrip("."), "opts": [], "subs": [], "single": False,
            "cluster": "", "shown": [], "last": False, "examples": [], "ok": True, "script": path, "needs": s["needs"],
            "runnable": s["runnable"], "usages": [{"line": "", "args": s["asks"], "set": {}, "opts": [], "words": []}]}
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read(100000)
    except OSError:
        text = ""
    return {"tool": path, "sub": [], "ok": True, "why": "", "text": text, "spec": spec, "short": []}


def answers(spec, values):
    """[(question, value as text)] in order; an empty answer takes the default."""
    out = []
    for a in spec["usages"][0]["args"]:
        v = values.get(a["id"])
        if a["kind"] == "switch":
            v = "yes" if v and v != "no" else "no"
        else:
            v = a["default"] if v in (None, "", [], False) else v
            v = str(v[0] if isinstance(v, list) else v)
            if a["kind"] in ("file", "folder"):
                v = os.path.expanduser(v) if v == "~" or v.startswith("~/") else v
        out.append((a, v))
    return out


def summary(spec, values):
    """The answers in one line, for lists (never a password)."""
    return ", ".join(v.replace(os.path.expanduser("~"), "~", 1) for a, v in answers(spec, values) if v and not a["secret"])


def command(spec, values, hide=True, root=False):
    """NAME=value … script value …  A password is never part of the line (every user can see those of
    running programs): it goes in secret_env(), and its place among the arguments stays empty."""
    env, args, names = [], [], []
    for a, v in answers(spec, values):
        if a["secret"]:
            names.append(a["id"])
            env += [f"{a['id']}=•••"] if hide and v else []
            args.append("''")
            continue
        if a["id"] not in NOT_AS_VARIABLE:
            env.append(f"{a['id']}={shlex.quote(v)}")
        args.append(shlex.quote(v))
    extra = cliform.typed_line(values.get(cliform.EXTRA) or "")
    args += [extra] if extra else []
    if root and not hide:           # sudo has a search path of its own, without the folder where tapdeck-ui is
        env += ["env", "PATH=" + shlex.quote(ROOT_PATH + ":" + os.path.expanduser("~/.local/bin"))]
    sudo = ["sudo"] + ([f"--preserve-env={','.join(names)}"] if names and not hide else []) if root else []
    return " ".join(sudo + env + [shlex.quote(spec["script"])] + args)


def secret_env(spec, values):
    """The passwords, as variables for the program that is started."""
    if not (spec and spec.get("script")):
        return {}
    return {a["id"]: v for a, v in answers(spec, values) if a["secret"] and a["id"] not in NOT_AS_VARIABLE}


def missing_programs(spec):
    return [w for w in spec.get("needs", []) if not shutil.which(w)]


def scan(where):
    """Every script in these folders, by category and title. One without the right to run is listed too
    when it has a header: a file copied from a USB stick often lost that right."""
    out, seen = [], set()
    for folder in where:
        try:
            names = sorted(os.listdir(folder))[:MAX_FILES]
        except OSError:
            continue
        for n in names:
            path = os.path.join(folder, n)
            if n.startswith(".") or n.endswith(("~", ".bak", ".txt", ".md")) or n in seen or not os.path.isfile(path):
                continue
            s = read(path)
            if s and (s["runnable"] or s["header"]):
                seen.add(n)
                out.append(s)
    return sorted(out, key=lambda s: (s["category"] == "", s["category"].lower(), s["title"].lower()))


def allow(path):
    """Give the owner the right to run it."""
    os.chmod(path, os.stat(path).st_mode | 0o100)


EXAMPLE_NAME = "disk-space-report.sh"
EXAMPLE = """#!/bin/bash
# Title: Disk space report
# Description: Shows how full the storage is and which folders take the most room
# Category: Examples
# Needs: df, du, sort
# Ask: FOLDER | Which folder should be measured? | folder | ~
# Ask: COUNT | How many folders should the list have? | number | 10
# Ask: HIDDEN | Count hidden folders too? | yes/no | no
#
# This is an example: change it, or copy it for your own ideas. The lines above are what Tapdeck shows
# and asks. The answers arrive as variables ($FOLDER) and as arguments ($1, $2, $3).
# tapdeck-ui can also ask while the script runs; run "tapdeck-ui --help" in the terminal to see how.

echo "Storage:"
df -h "$FOLDER"

tapdeck-ui log "measuring $FOLDER"
echo
echo "The $COUNT biggest folders in $FOLDER:"
if [ "$HIDDEN" = yes ]; then
  find "$FOLDER" -mindepth 1 -maxdepth 1 -type d -exec du -sh {} + 2>/dev/null | sort -rh | head -n "$COUNT"
else
  find "$FOLDER" -mindepth 1 -maxdepth 1 -type d ! -name '.*' -exec du -sh {} + 2>/dev/null | sort -rh | head -n "$COUNT"
fi
"""


def create_example(folder):
    """Writes the example (only when asked to); returns its path. An existing file is left as it is."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, EXAMPLE_NAME)
    if not os.path.exists(path):
        with open(path, "x", encoding="utf-8", newline="\n") as fh:
            fh.write(EXAMPLE)
        os.chmod(path, 0o755)
    return path
