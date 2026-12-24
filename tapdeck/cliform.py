"""Turns the help text of any command-line program into the description of a form (no Tk here).

    info = load("tar")                  # runs `tar --help` safely, parses it, remembers the result
    build(info["spec"], {"-c": True, "-f": "a.tar", "FILE": ["docs"]})   -> ["-c", "-f", "a.tar", "docs"]

Nothing in here knows a particular program: everything comes from what the program prints itself.
A form description ("spec") is a plain dict, so it can be kept as JSON:
    usages   ways to call it: {"line", "args", "opts" (named in that line), "set" (fixed by it), "words"}
    opts     options: {"id", "names", "neg", "meta", "sep", "maybe" (value can be left out), "many",
             "kind", "choices", "default", "help", "group", "repeat", "secret", "tail"}
    subs     subcommands: [name, help]
    args (inside usages): {"id", "name", "required", "repeat", "kind", "choices", "help", "default",
             "word" (typed before the value)}
kinds: switch, choice, number, file, folder, iface, words (several words), text
"""
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import threading
import time

PARSER = 3                    # raise it when the parser changes: old remembered results are dropped
TIMEOUT = 5.0
MAX_OUTPUT = 400 * 1024       # more than this is not a help text
EXTRA, USAGE = "@extra", "@usage"      # value keys: free text at the end; which way to call it

# These act on the short -h ("halt") or on a stray word instead of explaining themselves
NO_GUESSING = {"shutdown", "halt", "poweroff", "reboot", "init", "telinit"}


# ---------------------------------------------------------------- asking the program
def _help_env():
    env = dict(os.environ, TERM="dumb", COLUMNS="200", LINES="1000", MANWIDTH="160", LC_ALL="C.UTF-8",
               LANGUAGE="C", PAGER="cat", MANPAGER="cat", GIT_PAGER="cat", SYSTEMD_PAGER="cat", NO_COLOR="1")
    for k in ("DISPLAY", "WAYLAND_SOCKET", "LS_COLORS", "MAN_POSIXLY_CORRECT"):
        env.pop(k, None)      # a graphical program that ignores --help must not open its window
    env["WAYLAND_DISPLAY"] = "tapdeck-none"      # (without a name it would try the usual one, wayland-0)
    return env


def run_capped(argv, timeout=TIMEOUT, limit=MAX_OUTPUT):
    """Output of a command (stdout and stderr), or None when it can't start. It gets no input and no
    terminal, an empty folder to stand in, and is ended with everything it started after `timeout`
    seconds or `limit` bytes. Returns (text, finished)."""
    kw = {}
    if os.name == "posix":
        kw["start_new_session"] = True             # no terminal, and one group to kill
        if os.geteuid() == 0:                      # never look around in programs as root
            kw.update(user=65534, group=65534, extra_groups=[])
    with tempfile.TemporaryDirectory(prefix="tapdeck-help-", ignore_cleanup_errors=True) as empty:
        if os.name == "posix":
            os.chmod(empty, 0o755)
        try:
            proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, env=_help_env(), cwd=empty, **kw)
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
        got, size, full = [], 0, threading.Event()

        def read():
            nonlocal size
            try:
                while size < limit:
                    data = proc.stdout.read1(65536)
                    if not data:
                        break
                    got.append(data)
                    size += len(data)
            except (OSError, ValueError):
                pass
            full.set()
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        end = time.monotonic() + timeout
        full.wait(timeout)
        finished = full.is_set() and size < limit
        try:
            proc.wait(max(0.05, min(1.0, end - time.monotonic())) if finished else 0.01)
        except subprocess.TimeoutExpired:
            pass
        _kill(proc)
        reader.join(1.0)
        if not reader.is_alive():
            proc.stdout.close()
    return b"".join(got)[:limit].decode("utf-8", "replace"), finished


def _kill(proc):
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except OSError:
        pass
    try:
        proc.wait(2)
    except subprocess.TimeoutExpired:
        pass


def clean(text):
    """Plain text: no colours, no man-page overstrikes, tabs as spaces."""
    text = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][0-9A-B]", "", text)
    while "\b" in text:
        new = re.sub(r"[^\n\b]\x08", "", text)
        text = new if new != text else text.replace("\b", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n").replace("\xa0", " ")
    text = text.translate({0x2010: "-", 0x2011: "-", 0x2212: "-", 0xad: None})
    text = "\n".join(line.expandtabs(8).rstrip() for line in text.split("\n"))
    return "".join(c for c in text if c == "\n" or c.isprintable())


def is_man(text):
    return bool(re.match(r"\s*[\w.+:-]+\(\d\w*\)\s{2,}", text)) or \
        bool(re.search(r"^NAME\n", text, re.M) and re.search(r"^SYNOPSIS\n", text, re.M))


def looks(text):
    """How much this looks like a help text (0 = not at all, 6 and more: surely)."""
    if not text or not text.strip():
        return 0
    n = min(8, len(re.findall(r"^\s{0,12}-{1,2}[\w?][^\n]*", text, re.M)))
    usage = bool(re.search(r"^\s*(usage|synopsis)\b", text, re.M | re.I))
    n += 3 if usage else 0
    n += 2 if re.search(r"^\s*[\w ]*(options|commands|flags|arguments)\b[^\n]{0,30}:?\s*$", text, re.M | re.I) else 0
    n += min(3, len(re.findall(r"^ {1,8}[a-z][\w-]+ {2,}\S", text, re.M)))
    if not usage and re.search(r"(unknown|unrecogni[sz]ed|invalid|illegal|bad)\s+(option|flag|argument|command)|not found|no manual entry",
                               text[:300], re.I):
        n -= 3
    return max(0, n)


def _h_is_help(said):
    """Is -h safe to try? For some programs it is an action (`ssh-keygen -h` starts to make a key), so
    after a usage line only when the program itself calls -h its help."""
    return not re.search(r"^\s*(?:[\w./-]+: *)?usage\b", said, re.M | re.I) or bool(
        re.search(r"(?<![\w-])-h\b[^\n]{0,40}\bhelp\b|\b(?:try|use|see|run)\b[^\n]{0,40}\s['\"`]?-h\b", said, re.I))


def read_help(path, sub=(), name=None, run=run_capped):
    """The help text of a program: asks with --help, -h, help and `man`, and takes what looks most like
    help. A program is never started without arguments. Returns {"text", "short", "why"}; "short" is the
    brief help when the program also has a complete one (`--help all`)."""
    name, sub = name or os.path.basename(path), list(sub)
    best = {"text": "", "score": 0, "flag": None}
    seen, hung = [], False

    def attempt(args):
        nonlocal hung
        res = run([path] + args)
        if res is None:
            return
        text = clean(res[0])
        hung = hung or (not res[1] and looks(text) < 5)
        seen.append(text)
        score = looks(text) - (2 if is_man(text) else 0)     # a page to read: the short form is easier to use
        if score > best["score"]:
            best.update(text=text, score=score, flag=args)

    attempt(sub + ["--help"])
    guess = os.path.basename(name) not in NO_GUESSING and not set(sub) & NO_GUESSING
    if best["score"] < 6 or is_man(best["text"]):
        if not hung and guess and _h_is_help("\n".join(seen)):
            attempt(sub + ["-h"])
        # the word "help" could be taken for a file name: only when the program itself speaks of it
        said = "\n".join(seen)
        if best["score"] < 6 and not hung and guess and re.search(r"(?<![-\w])help(?![-\w])[ \"'`<\]}|]*", said) and \
                re.search(rf"\b{re.escape(name)}\b[^\n]*\s\"?'?help\b|\{{[^}}]*\bhelp\b|\|\s*help\b", said):
            attempt(sub + ["help"])
            if sub and best["score"] < 6:
                attempt(["help"] + sub)
        if best["score"] < 5 and shutil.which("man"):
            res = run([shutil.which("man"), "-P", "cat", "-".join([name] + sub)])
            text = clean(res[0]) if res else ""
            if looks(text) - 2 > best["score"]:
                best.update(text=text, score=looks(text), flag=None)
    out = {"text": best["text"], "short": "", "why": ""}
    if best["score"] < 3:
        out["why"] = ("It did not answer when asked for help." if hung else
                      "It has no help text that Tapdeck can read.")
        out["text"] = best["text"] or next((t for t in seen if t.strip()), "")
        return out
    more = _more_help(best["text"], best["flag"])
    if more:
        res = run([path] + sub + more)
        text = clean(res[0]) if res else ""
        if text.count("\n") > best["text"].count("\n") and looks(text) >= 6:
            brief = best["text"].split("\n")
            _, a, b = _usage_lines(brief, name)
            if b and not _usage_lines(text.split("\n"), name)[0]:
                text = "\n".join(brief[a:b]) + "\n\n" + text       # curl: only the brief help has the usage
            out.update(text=text, short=best["text"])
    return out


def _more_help(text, flag):
    """Arguments for the complete help, when the brief one names them (`--help all`, `-h long`)."""
    if not flag:
        return None
    for word in ("all", "long", "full"):
        m = re.search(rf"(?<![\w-])(--?h(?:elp)?)( |=)(?:<[^>\n]*\|)?{word}\b", text)
        if m:
            return [m[1], word] if m[2] == " " else [m[1] + "=" + word]
    m = re.search(r"(?<![\w-])--(?:help-(?:all|full|long)|(?:full|long)-?help)\b", text)
    return [m[0]] if m else None


# ---------------------------------------------------------------- one option: "-o, --output=FILE"
_NAME = r"-{1,2}(?:\[no-?\])?[A-Za-z0-9?@#%][\w?.+]*(?:-[\w.+]+)*"
_UPPER = r"[A-Z][A-Z0-9_/:.,|+*-]*(?:\[[^\]\s]*\])?(?=[\s,;|]|$|\.\.\.)"
_META = re.compile(
    rf"(?:\[?<[^>\n]{{1,60}}>(?:[^\s,\[\]]*)(?:\[[^\]\s]*\])*\]?|\{{[^}}\n]+\}}|(?:\[[-/+]+\])?{_UPPER}|"
    rf"\[[^\[\]\n]{{1,60}}\]|\S*[:=/]<[^>\n]+>\S*)(?:\.\.\.)?")
_TYPES = r"(?:string|strings|int|uint|float|float64|int64|duration|file|path|value|stringArray|stringSlice|ints|bytes)"
_NAME_RE = re.compile(_NAME)
_IGNORED_WORDS = {"option", "options", "opts", "flags", "flag", "switches", "-", "--", "command_options",
                  "command-options", "global-options", "global_options", "arguments..."}


def _opt(names, **kw):
    o = {"id": "", "names": list(names), "neg": "", "meta": "", "sep": " ", "maybe": False, "many": False,
         "kind": "switch", "choices": [], "default": "", "help": "", "group": "", "repeat": False,
         "secret": False, "tail": []}
    o.update(kw)
    return o


def _read_head(s, endings=False, one=False):
    """Reads one option with all its names from the start of `s`: (option, rest) or (None, s).
    endings: "-V[ersion]" means -V or -Version here (ip), not an optional value. one: only its first name."""
    o, pos, last = _opt([]), 0, ""
    while True:
        m = _NAME_RE.match(s, pos)
        if not m or m[0] in ("-NUM", "-NUMBER"):
            break
        name = m[0].rstrip(".")
        pos = m.start() + len(name)
        if "[no" in name:
            base = re.sub(r"\[no-?\]", "", name)
            o["neg"], name = name.replace("[", "").replace("]", ""), base
        if s.startswith("...", pos) and s[pos - 1:pos] == "=":
            pos += 3
        # what is glued to the name: [=VALUE] =VALUE [VALUE] [:<x>] V[ersion]
        g = re.compile(r"\[:[^\]]*\]").match(s, pos)       # an addition to the name, not its value
        if g:
            pos = g.end()
        if (g := re.compile(r"\[=?([^\]\[]*(?:\[[^\]]*\][^\]\[]*)*)\]").match(s, pos)):
            if endings and re.fullmatch(r"[a-z-]+", g[1]):
                o["names"].append(name)                    # -s[tatistics]: both -s and -statistics
                name = name + g[1]
            else:
                o.update(meta=g[1], maybe=True, sep="=" if g[0].startswith("[=") else "")
            pos = g.end()
        elif (g := re.compile(r"=(\{[^}]*\}|<[^>\n]*>(?:[=:.]<[^>\n]*>)*|\"[^\"\n]*\"|[^\s,\[]*(?:\[[^\]\n]*\]+[^\s,\[]*)*(?:,\.\.\.)?)").match(s, pos)) and g[1]:
            o.update(meta=g[1], sep="=")
            pos = g.end()
        elif (g := re.compile(r"<[^>\n]*>").match(s, pos)):
            o.update(meta=g[0], sep="")
            pos = g.end()
        if (g := re.fullmatch(r"(--?[a-z-]*-)([A-Z]{3,})", name)):   # rsync's --no-OPTION
            name = g[1]
            o.update(meta=g[2], sep="")
        o["names"].append(name)
        last = name
        # a value after one space: placeholders at once, a plain word only when it is clearly not the text
        while s.startswith(" ", pos) and not s.startswith("  ", pos):
            g = _META.match(s, pos + 1) or re.compile(
                rf"{_TYPES}(?=\s|$)|[a-z][\w.:/+-]*(?:\s?\.\.\.)?(?=\s{{2,}}|\s?$|,|\s:\s|\s?\|)").match(s, pos + 1)
            if not g or (g[0].startswith("[-") and not g[0].startswith("[-/")):
                break
            if o["meta"] and s[pos + 1] == "[" and not o["many"]:
                o["many"] = "..." in g[0]
            elif not o["meta"]:
                o["meta"] = g[0]
                o["sep"] = " " if not name.startswith("--") or o["sep"] != "=" else "="
            elif last == name and o["sep"] == " " and not o.get("_done"):
                o["meta"] += " " + g[0]
            pos = g.end()
        o["_done"] = bool(o["meta"])
        m = re.compile(r"\s*(?:,\s*(?:or\s+)?|\|\s*|/\s*|\s+or\s+)(?:[A-Za-z], )?(?=-{1,2}[\w?\[])").match(s, pos) or \
            (len(o["names"]) == 1 and len(name) == 2 and re.compile(r" (?=--\w)").match(s, pos))      # htop: "-C --no-color"
        if not m or one:
            break
        if o["meta"] and re.search(r"\bor\b", m[0]):       # hydra: "-p PASS or -P FILE" are two options
            other = _read_head(s[m.end():], one=True)[0]
            if other and other["meta"] and _bare(other["meta"]) != _bare(o["meta"]) and \
                    other["names"][0].startswith("--") == name.startswith("--"):
                break
        pos = m.end()
        if not s.startswith("-", pos):
            break
    o.pop("_done", None)
    return (o, s[pos:]) if o["names"] else (None, s)


def _description(rest):
    return re.sub(r"^\s*(?::\s|--?\s|;\s|,$)?\s*", "", rest).strip()


# ---------------------------------------------------------------- what kind of value
_FOLDER = {"dir", "directory", "folder", "dirname", "workdir", "destdir", "gitdir"}
_FILE = {"file", "filename", "path", "infile", "outfile", "archive", "pathname", "files", "keyfile", "paths",
         "pathspec", "image"}
_NUMBER = {"n", "num", "number", "int", "integer", "count", "uint", "float", "float64", "int64", "seconds", "secs",
           "sec", "port", "level", "levels", "lines", "cols", "columns", "width", "height", "bytes", "bits", "limit",
           "retries", "ttl", "timeout", "depth", "rounds", "blocks", "percent", "ms", "interval", "deadline",
           "jobs", "threads", "preload"}
_IFACE = {"interface", "iface", "ifname", "netdev", "nic", "dev"}
_SECRET = re.compile(r"pass(?:word|wd|phrase)|(?:^|[-_:\s])pass(?:in|out)?(?![a-z])|secret|(?:^|[-_:\s])tokens?(?![a-z])|"
                     r"bearer|api[-_]?key", re.I)


def _bare(meta):
    s = re.sub(r"[<>{}\"']|\.\.\.", "", meta).strip(" =,")
    return s[1:-1].strip(" =,") if re.fullmatch(r"\[[^\[\]]*\]", s) else s


def _split_choices(meta):
    """{a,b,c}, <a|b>, a|b|c -> the words; else []."""
    s = re.sub(r"\.\.\.$", "", meta.strip())
    inner = re.fullmatch(r"\[?[<{\[(]?\s*([^<>{}\[\]()]+?)\s*[>}\])]?\]?", s)
    if not inner:
        return []
    sep = "|" if "|" in inner[1] else "," if s.startswith("{") else \
        "/" if re.fullmatch(r"[a-z]+(?:/[a-z]+)+", inner[1]) else None
    if not sep:
        letters = inner[1]
        # find's -type [bcdpfls]: one of these letters
        if s.startswith("[") and letters.isalpha() and len(letters) > 3 and len(set(letters)) == len(letters) \
                and not set(letters.lower()) & set("aeiouy"):
            return list(letters)
        return []
    words = [w.strip().strip("'\"") for w in inner[1].split(sep)]
    words = [w for w in words if w and w not in ("...", "…")]
    # <data|filename> names two kinds of value, not two words to choose from
    types = _FILE | _FOLDER | _NUMBER | {"data", "name", "url", "string", "host", "user", "value", "address"}
    ok = len(words) > 1 and all(re.fullmatch(r"[\w.+:-]{1,30}", w) for w in words) and \
        not (len(words) < 4 and types & {w.lower() for w in words})
    return words if ok and not all(w.isupper() and len(w) > 1 for w in words) else []


_ITEM = r"(?:'[^'\n]{1,24}'|\"[^\"\n]{1,24}\"|`[^`\n]{1,24}['`]|[\w+][\w.+:-]{0,23})"
_NOTE = r"(?:\s*\([^)]*\)|\s+-\w)?"
_LIST = re.compile(rf"({_ITEM}{_NOTE}(?:\s*(?:,|\|)\s*(?:or\s+|and\s+)?{_ITEM}{_NOTE})*"
                   rf"(?:\s+(?:or|and)\s+{_ITEM}{_NOTE})?)\s*(?=[.;)\]]|$|,?\s*\()")


def _read_list(text, quoted=False, least=2):
    """The words of a list at the start of `text` ("'a', 'b', or 'c'"), or []."""
    m = _LIST.match(text)
    if not m:
        return []
    words = [w.rstrip(".") for w in re.findall(rf"({_ITEM}){_NOTE}", re.sub(r"\([^)]*\)|\s-\w\b", "", m[1]))]
    words = [w for w in words if w not in ("or", "and")]
    if quoted and not all(w[0] in "'\"`" for w in words):
        return []
    words = [w.strip("'\"`") for w in words]
    return words if len(words) >= least and len(set(words)) == len(words) else []


def _told_choices(meta, text):
    """Choices named in the description: "one of: a, b", "WHEN is 'x' or 'y'", "[possible values: …]"."""
    m = re.search(r"one of:? ([<{][^<>{}\s]*[|,][^<>{}\s]*[>}])", text, re.I)
    if m and (got := _split_choices(m[1])):
        return got
    m = re.search(r"(?:one of|choices?(?: are)?|(?:possible|valid|supported|allowed|available|permitted) "
                  r"\w+(?: are)?|must be|either)\s*[:=]?\s+[\[({]?", text, re.I)
    if m and (got := _read_list(text[m.end():], quoted="one of" not in m[0].lower() and ":" not in m[0])):
        return got
    word = re.escape(_bare(meta))
    if word:
        m = re.search(rf"(?:\b{word}\b(?: argument)?|^|[;,.]) *(?:is|are|can be|may be)(?: either)? ", text)
        if m and (got := _read_list(text[m.end():], quoted=True)):
            return got
        if word.isupper() and (m := re.search(rf"\b{word}\b argument (?:is|can be|defaults to) ", text)):
            if got := _read_list(text[m.end():], least=3):
                return got
        if word.isupper() and (got := _read_list(text, least=4)):
            return got
        # "sort by WORD: none (-U), size (-S), time"
        m = re.search(r"(?<!e\.g)[a-z]\)?:\s+", text)
        if m and (got := _read_list(text[m.end():], least=3)):
            return got
    m = re.search(r"\[([\w.+-]+(?:, [\w.+-]+)+)\]", text)
    return m[1].split(", ") if m and len(m[1].split(", ")) > 2 else []


def _default(text):
    m = re.search(r"[(\[]\s*defaults?(?:\s+(?:is|to|value|value is)|:|=)?\s*[\"'`]?([^)\]\"'`]{1,60})", text, re.I) or \
        re.search(r"\bdefaults? (?:is|to|value is):? [\"'`]?([\w./:+-]+)", text, re.I)
    word = m[1].strip().rstrip(".,;") if m else ""
    if word.lower() in ("if omitted", "for", "a", "an", "the", "at", "to", "that", "current", "random") or word.startswith("for "):
        return ""
    return re.sub(r"^(\d+) (?:times|seconds|bytes)$", r"\1", word)


def _kind(name, meta, help_, choices):
    """switch / choice / number / file / folder / iface / words / text for a value."""
    if choices:
        return "choice"
    words = [w for w in re.split(r"[^a-z0-9]+", _bare(meta).lower()) if w]
    last = words[-1] if words else ""
    low = help_.lower()
    # the placeholder says it best; "string" and "value" say nothing, there the description decides
    if "@" in meta and "/" in meta:
        return "text"
    if set(words) & _IFACE or re.search(r"\b(?:network|ethernet|wireless) (?:interface|device)|\binterface name", low):
        return "iface"
    either = [w for w in re.split(r"\s+or\s+|[,|]", _bare(meta).lower()) if re.search(r"[a-z]", w)]
    if any(w in _FOLDER for w in either) and not all(w in _FOLDER for w in either):
        return "file"                               # dictionary|mask|directory: that picker takes folders too
    if last == "path" and re.search(r"(?:dir|tree|root|prefix)$", name):
        return "folder"
    if last in _FOLDER or any(w.endswith(("directory", "folder")) for w in words):
        return "folder"
    if last in _FILE or last.endswith(("file", "path", "_key")):
        return "file"
    if "file" in words[-2:]:
        return "file"
    if " or " in meta:
        return "text"
    if re.fullmatch(r"[\w-]+\.[a-z]{1,4}", meta):
        return "file"
    if "host" in words or re.search(r"\w:\w", meta):
        return "text"                            # host:port
    if last in _NUMBER or words[:1] in (["max"], ["integer"], ["float"]) or (len(words) == 1 and re.fullmatch(r"n\d?", last)):
        return "number"
    if last in ("string", "value", "arg", ""):
        long = name.lstrip("-").lower()
        if re.search(r"(^|[-_])(dir|directory|folder)$", long):
            return "folder"
        if re.search(r"(^|[-_])(file|path|output|input)$", long):
            return "file"
    return "text"


def _finish_option(o, terms):
    names = list(dict.fromkeys(o["names"]))
    if (no := next((n for n in names if n.startswith("--no-") and "--" + n[5:] in names), None)):
        o["neg"] = no                               # click: --color / --no-color
        names.remove(no)
    # -a before --all, whatever order the help uses
    names.sort(key=lambda n: (n.startswith("--"), len(n) > 2 and not n.startswith("--")))
    o["names"], text = names, o["help"]
    long = next((n for n in names if n.startswith("--")), names[-1])
    o["id"] = names[0]
    if (m := re.fullmatch(r"\[?=?(?:true|false)\|(?:true|false)\]?", o["meta"])):
        o.update(meta="", maybe=False)               # --flag[=true|false]: a plain switch
    if o["meta"] == "...":                          # node: --name=...
        o["meta"] = "value"
    if re.search(r"\.\.\.\]?$", o["meta"]):         # -L <package>...: several values after one option
        o["many"] = True
    o["choices"] = _split_choices(o["meta"]) if o["meta"] else []
    o["meta"] = _bare(o["meta"]) or o["meta"].strip()
    if o["meta"] and not o["choices"]:
        o["choices"] = _told_choices(o["meta"], text) or list(terms.get(o["meta"], []))
    if o["meta"]:
        o["kind"] = _kind(long, o["meta"], text, o["choices"])
        if (o["kind"] == "text" and o["many"]) or re.fullmatch(r"(?!INTEGER|FLOAT)[A-Z_]+( [A-Z_]+)+", o["meta"]):
            o["kind"], o["many"] = "words", False
        o["default"] = _default(text)
        secret = bool(_SECRET.search(long + " " + o["meta"]))
        if secret and o["kind"] == "iface":         # "the password of the wireless device"
            o["kind"] = "text"
        o["secret"] = secret and o["kind"] in ("text", "words")
    if o["tail"]:
        o["kind"] = "words"
    if re.search(r"(?:multiple|several) times|up to \d times|more than once|(?:can|may) be repeated|additive|"
                 r"-(\w)\1+\b|given twice|specified twice", text, re.I):
        o["repeat"] = True
    return o


# ---------------------------------------------------------------- the usage line
def _tokens(s):
    return re.findall(r"<[^<>\n]*>(?:[=:/.]?<[^<>\n]*>)*|\{[^\s{}|]+,[^\s{}|]+\}|\.\.\.|…|\[=[^\[\]]*(?:\[[^\]]*\])?[^\[\]]*\]|[\[\]{}()|]|[^\s\[\]{}()|]+?(?=\.\.\.|[\s\[\]{}()|]|$)", s)


def _tree(tokens):
    """[ ] and { } as nested lists: ("opt"/"grp", children), words as text."""
    root = ("grp", [])
    stack = [root]
    for t in tokens:
        if t in "[{(" and len(t) == 1:
            node = ("opt" if t == "[" else "grp", [])
            stack[-1][1].append(node)
            stack.append(node)
        elif t in "]})" and len(t) == 1:
            if len(stack) > 1:
                stack.pop()
        else:
            stack[-1][1].append("..." if t == "…" else t)
    return root[1]


def _flat(node):
    return node if isinstance(node, str) else " ".join(_flat(n) for n in node[1])


_RUNS = re.compile(r"python[\d.]*|perl|ruby|node|bash|sh|java")


class _Usage:
    """Reads one usage line. `known` maps option names to the options of the list below it."""

    def __init__(self, line, skip, known, terms, literal, cluster, name=""):
        self.known, self.terms, self.cluster = known, terms, cluster
        self.again = False
        self.opts, self.args, self.fixed, self.words, self.new = [], [], {}, [], []
        # one word written in pieces: [USER@]HOST[:PORT]/DIR
        line = re.sub(r"(?<=\w)\[(:\w+)\](?=/)", r"\1", re.sub(r"\[(\w+[@:])\](?=\w)", r"\1", line))
        line = re.sub(r"(?<=[a-z])\[(:[a-z]\w*)\](?=\])", r"\1", line)              # [-w local_tun[:remote_tun]]
        line = re.sub(r"\[(\w+)\]\[:\[(\w+)\]\]", r"\1:\2", line)                  # chown [OWNER][:[GROUP]]
        line = re.sub(r"(?<=\w)\((?:s|es)\)", "...", line)          # file(s): one or more
        tree = _tree(_tokens(line))
        if tree and isinstance(tree[0], str) and not tree[0].startswith("-"):
            first, tree = os.path.basename(tree[0]), tree[1:]           # the program's own name
            # "python3 tool …", "python3 -m tool …": the name comes after what runs it
            if _RUNS.fullmatch(first) and not _RUNS.fullmatch(name) and tree and isinstance(tree[0], str):
                if tree[0] in ("-m", "-jar"):
                    tree = tree[2:]
                elif re.match(r"[\w./~]", tree[0]) and tree[0] != "..." and not tree[0].isupper():
                    tree = tree[1:]
        for word in skip:                           # git [options] clone …: options may stand in between
            if word in tree:
                tree.remove(word)
        if literal:                                 # `ip link add …`: "add" is typed as it is
            while tree and isinstance(tree[0], str) and re.fullmatch(r"[a-z][a-z-]*", tree[0]) and tree[1:2] != ["|"]:
                self.words.append(tree.pop(0))
        self.literal = literal
        self.walk(tree, False, True)

    def option(self, word, following, optional, top):
        """An option in the usage line; returns how many of the following words belong to it."""
        head, rest = _read_head(word)
        if head is None:
            return 0
        name, used = head["names"][-1], 0
        known = self.known.get(name)
        m = re.fullmatch(r"(-[A-Z])([a-z]{3,})", name)
        if known is None and m and len(set(m[2])) < len(m[2]) and not head["meta"]:      # -Olevel: -O with its value
            head.update(names=[m[1]], meta=m[2], sep="")
            name = m[1]
        elif known is None and self.cluster and re.fullmatch(r"-[A-Za-z0-9]{2,}", name) and not head["meta"]:
            for c in name[1:]:                       # [-1246AaCf]: many switches in one
                self.add("-" + c, _opt(["-" + c]), optional, True)
            return 0
        if following and following[0].startswith("[=") and not head["meta"]:
            head.update(meta=following[0][2:-1], maybe=True, sep="=")
            used = 1
        elif following and not following[0].startswith("-") and following[0] not in ("|", "...") and not head["meta"] \
                and (known is None or known["meta"]) and not re.fullmatch(r"\[.*\]", following[0]):
            head["meta"], used = following[0], 1
        if head["meta"] and known is not None and not known["meta"] and known["group"] == "":
            known["meta"] = head["meta"]
        value = head["meta"] if head["meta"] and not optional and top else True
        self.add(name, head, optional, value)
        return used

    def add(self, name, head, optional, value):
        o = self.known.get(name)
        if o is None:
            o = head
            self.known.update({n: o for n in o["names"]})
            self.new.append(o)
        if o not in self.opts:
            self.opts.append(o)
        o["repeat"] = o["repeat"] or self.again
        if not optional:
            self.fixed[name] = value

    def more_values(self, nodes, word, taken, top):
        """How many of `nodes` are further values of the option before them, and no arguments:
        -p PASSWORD [PASSWORD ...], --size WIDTH HEIGHT. taken: the value it has already."""
        head = _read_head(word)[0]
        o = self.known.get(head["names"][-1]) if head else None
        if o is None:
            return 0
        words, used = [_bare(w) for w in o["meta"].split()], 0
        if taken and words[:1] == [_bare(taken)]:
            while used < len(nodes) and isinstance(nodes[used], str) and words[used + 1:used + 2] == [_bare(nodes[used])]:
                used += 1
        node = nodes[used] if used < len(nodes) else ""
        if node and node[0] == "opt" and (not top or o["many"] or o["meta"].startswith("[")):
            inside = [n for n in node[1] if n != "..."]
            if inside and all(isinstance(n, str) and _bare(n) in words + [_bare(o["meta"]), _bare(taken)] for n in inside):
                o["many"] = o["many"] or "..." in node[1]
                used += 1
        return used

    def either(self, words, optional, repeat):
        """a|b|c without brackets: one of them is needed, so it is a single field."""
        if self.literal and all(re.fullmatch(r"[a-z][\w.-]*", w) for w in words):
            self.arg("{" + ",".join(words) + "}", optional, repeat)
            return
        had = len(self.args)
        self.arg(words[0], optional, repeat)
        if len(self.args) > had:
            self.args[-1]["name"] = " or ".join(map(_bare, words))[:40]

    @staticmethod
    def join_bars(nodes):
        """Words joined by bars as one node ("alt", words); bars next to options and brackets stay."""
        def plain(n):
            return isinstance(n, str) and n not in ("|", "...") and not n.startswith("-")
        out, i = [], 0
        while i < len(nodes):
            j = i
            while plain(nodes[j]) and nodes[j + 1:j + 2] == ["|"] and j + 2 < len(nodes) and plain(nodes[j + 2]):
                j += 2
            before = out[-1] if out and isinstance(out[-1], str) else ""
            if j > i and nodes[j + 1:j + 2] != ["|"] and before != "|" and not before.startswith("-"):
                out.append(("alt", nodes[i:j + 1:2]))
            else:
                out += nodes[i:j + 1]
            i = j + 1
        return out

    def arg(self, word, optional, repeat, kind="text"):
        choices = self.terms.get(_bare(word), []) or _split_choices(word)
        name = _bare(word).strip(",;")
        if not name or name.lower() in _IGNORED_WORDS or re.search(r"(?:^|[ _-])(?:options?|flags?)$", name, re.I):
            return
        if not re.search(r"\w", name) or name in self.words:
            return
        stem = re.sub(r"\d$", "", name)
        if self.args and stem != name and re.sub(r"\d$", "", self.args[-1]["name"]) == stem:
            self.args[-1].update(id=stem, name=stem, repeat=True)       # pkg1 [pkg2 ...]
            return
        old = next((a for a in self.args if a["name"] == name), None)
        if old:
            old["repeat"] = True                    # FILE [FILE ...]
            return
        self.args.append({"id": name, "name": name, "required": not optional, "repeat": repeat, "help": "",
                          "default": "", "choices": choices, "kind": kind})

    def walk(self, nodes, optional, top=False, repeat=False):
        parts, cur = [], []
        for n in nodes:
            if n == "|":
                parts.append(cur)
                cur = []
            else:
                cur.append(n)
        parts.append(cur)
        if len(parts) > 1 and not top:
            flat = [_flat(("grp", p)) for p in parts]
            if all(re.fullmatch(r"[a-z][\w.-]*", f) for f in flat) and len(flat) > 1:
                self.arg("{" + ",".join(flat) + "}", optional, repeat)
                return
            first = parts[0]
            # [-t rsa | dsa | ed25519]: one option and its choices
            if len(first) == 2 and all(isinstance(x, str) for x in first) and first[0].startswith("-") and \
                    all(re.fullmatch(r"[a-z0-9][\w.@-]*", f) for f in flat[1:]):
                self.option(first[0], ["<" + "|".join([first[1]] + flat[1:]) + ">"], optional, False)
                return
            if len(flat) == 2 and re.fullmatch(r"-\w", flat[0]) and re.fullmatch(r"--[\w-]+", flat[1]) and \
                    flat[0] not in self.known and flat[1] not in self.known:
                self.add(flat[0], _opt(flat), optional, True)           # [-v | --version]: the same thing
                return
            had = len(self.args)
            for p in parts:
                self.walk(p, True, repeat=repeat)
            extra = self.args[had:]
            if len(extra) > 1:                      # one of them: a single field
                extra[0]["name"] = " or ".join(a["name"] for a in extra)[:40]
                extra[0]["required"] = not optional
                del self.args[had + 1:]
            return
        # {target specification}: one placeholder of several words
        words = nodes[:-1] if nodes[-1:] == ["..."] else nodes
        if not top and not self.literal and len(words) > 1 and all(
                isinstance(n, str) and re.fullmatch(r"[A-Za-z][\w-]*", n) and not n.isupper() and not _SUBWORD.fullmatch(n)
                and n.lower() not in ("args", "arguments") for n in words):
            self.arg(" ".join(words), optional, repeat or len(words) < len(nodes), "words")
            return
        nodes, i = [n for n in (self.join_bars(nodes) if top else nodes) if n != "|"], 0
        # [ mtu MTU ]: a setting without a dash (ip, nmcli, dd style)
        if not top and self.literal and len(nodes) == 2 and all(isinstance(n, str) for n in nodes) and \
                re.fullmatch(r"[a-z][a-z0-9_-]*", nodes[0]) and re.match(r"<|[A-Z]", nodes[1]):
            self.add(nodes[0], _opt([nodes[0]], meta=nodes[1]), optional, nodes[1])
            return
        while i < len(nodes):
            n = nodes[i]
            again = repeat or (i + 1 < len(nodes) and nodes[i + 1] == "...")
            if n == "...":
                i += 1
                continue
            if n[0] == "alt":
                self.either(n[1], optional, again)
                i += 1
            elif not isinstance(n, str):
                if not re.search(r"(?:^|[ _-])(?:options?|flags?)(?: \.\.\.)?$", _flat(n), re.I):
                    self.walk(n[1], optional or n[0] == "opt", repeat=again or _flat(n).endswith("..."))
                i += 1
            elif n.startswith("-") and len(n) > 1 and n != "--":
                follow = [x for x in nodes[i + 1:i + 2] if isinstance(x, str)]
                self.again = repeat                 # [-i infile]...
                used = self.option(n, follow, optional, top)
                self.again = False
                i += 1 + used
                i += self.more_values(nodes[i:], n, follow[0] if used else "", top)
            elif self.literal and self.args and re.fullmatch(r"[a-z][a-z-]*", n) and i + 1 < len(nodes) and \
                    isinstance(nodes[i + 1], str) and re.match(r"<|[A-Z]", nodes[i + 1]):
                had = len(self.args)
                self.arg(nodes[i + 1], optional, False)     # … type TYPE: the word belongs to the value
                if len(self.args) > had:                    # (not to one of the same name that was there before)
                    self.args[-1]["word"] = n
                i += 2
            else:
                self.arg(n, optional, again)
                i += 1


# ---------------------------------------------------------------- the whole text
def _usage_lines(lines, name):
    """The ways to call it (each one a joined line), and where that block ends in `lines`."""
    for i, line in enumerate(lines):
        m = re.match(r"\s*(?:usage|synopsis)(?: of [^:\n]+)?\s*(?::|$|(?=\s+\S+ [\[<-]))\s*(.*)", line, re.I)
        if not m:
            continue
        ways, base, j = [], None, i + 1
        if m[1]:
            ways.append(m[1])
            base = len(line) - len(m[1])
        while j < len(lines):
            raw = lines[j]
            s = raw.strip()
            ind = len(raw) - len(raw.lstrip())
            if not s:
                # man pages and cobra: a blank line, then the usage or the next way to call it
                nxt = next((x for x in lines[j + 1:j + 3] if x.strip()), "")
                if (not ways or _starts(nxt, name)) and nxt.startswith(" "):
                    j += 1
                    continue
                break
            if not ways and s.startswith("-"):
                break                               # Go: "Usage of tool:" and then only the options
            alt = re.match(r"(?:or|usage):?\s+(.*)", s, re.I)
            if alt and ways:
                ways.append(alt[1])
            elif ind == 0:
                break
            elif not ways or _starts(raw, name) or (m[1] == "" and base == ind and not s.startswith(("[", "-", "<"))):
                ways.append(s)
                base = ind if base is None else base
            elif re.match(r"-{1,2}\w[^\[\]|]*\s{2,}\S", s) or re.match(r"-\w(?:\[[^\]\s]*\])? [a-z]+ [a-z]+ [a-z]+ ", s) or re.match(r"(?:where\s+)?[A-Z][A-Z-]*\s*:=", s) or \
                    (re.fullmatch(r"[A-Z][\w /()-]*:", s)):
                break                               # the options start without a blank line
            elif base is not None and ind < min(base, 4) and not s.startswith(("[", "<", "-", "{")):
                break
            else:
                ways[-1] += " " + s
            j += 1
        # what is said about a line stands far to the right of it: vim [arguments] [file ..]       edit specified file(s)
        ways = [re.sub(r"(?<=[\]>.\w-])\s{3,}[a-z]+ [a-z].*$", "", re.sub(r"\s+#.*$", "", w)).strip() for w in ways if w.strip()]
        if ways:
            return ways, i, j
    return [], 0, 0


def _starts(line, name):
    word = line.strip().split(" ")[0]
    return bool(word) and os.path.basename(word).split(".exe")[0] == name


def _definitions(text):
    """`WHERE := { a | b }` in ip-style usages: {"WHERE": "{ a | b }"}."""
    return {m[1]: " ".join(m[2].split()) for m in
            re.finditer(r"\b([A-Z][A-Z_-]*)\s*:=\s*(\{[^{}]*\}|\[[^\[\]]*\])", text)}


_ROW = re.compile(r"^(\s+)(\[?<?[\w{][\w.+:,|/@-]*>?\]?(?:\.\.\.)?(?:,\s[\w-]+)*):?(?:\s{2,}|\s+-\s+)(\S.*)$")
_PLACE = r"(?:\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\](?:\.\.\.)?|<[^<>\n]*>(?:\.\.\.)?|[A-Z][\w=|:.-]*)"
# systemctl: "start UNIT...   Start (activate) one or more units"
_ROW_ARGS = re.compile(rf"^\s+([a-z\d][\w.+:-]*)(?: {_PLACE})+(?:\s{{2,}}|\s+-\s+|(?<=\.\.\.) (?=[A-Z][a-z])|$)(\S.*)?$")
_SUBWORD = re.compile(r"(?:sub-?)?commands?|cmd|action|verb|operation|object", re.I)


def parse_help(text, name="", sub=()):
    """A form description from a help text; see the top of this file. Never fails: what isn't understood
    is left out. `ok` says whether there is enough for a form."""
    text = clean(text)
    lines, man = text.split("\n"), is_man(text)
    ways, u0, u1 = _usage_lines(lines, os.path.basename(name))
    if not name and ways:
        name = os.path.basename(ways[0].split()[0])
    general = False
    if sub and ways:                                # the ways that concern this subcommand, without its name
        word = re.compile(rf"(?<!\S)(?:[\w-]+\|)*{re.escape(sub[-1])}(?:\|[\w-]+)*(?!\S)")
        mine = [re.sub(r"\s+", " ", word.sub(sub[-1], w, count=1)) for w in ways if word.search(w)]
        general, ways = not mine, mine or ways
    defs = _definitions(text)
    terms = {k: _split_choices(re.sub(r"\s", "", v)) for k, v in defs.items()}
    terms.update(_listed_terms(lines))
    opts, subs, arghelp, examples = [], [], {}, []
    group, cur, col, blank, mode = "", None, None, False, ""

    def close():
        nonlocal cur, col
        cur = col = None

    grammar = set()                                 # the lines of "OBJECT := { … }"
    for m in re.finditer(r"\b[A-Z][A-Z_-]*\s*:=\s*(?:\{(?:[^{}]|\{[^{}]*\})*\}|[^\n]*)", text):
        grammar.update(range(text.count("\n", 0, m.start()), text.count("\n", 0, m.end()) + 1))
    pending = None                                  # "--color[=WHEN]," : its other names follow
    for i, raw in enumerate(lines):
        s = raw.strip()
        ind = len(raw) - len(raw.lstrip())
        if not s:
            blank = True
            if not man:
                close()
            continue
        was_blank, blank = blank, False
        if u0 <= i < u1 or i in grammar:
            close()
            continue
        if (m := re.match(r"([A-Za-z])(?:,\s*(--[\w-]+))?\s{3,}(\S.*)", s)) and opts and (col is None or ind < col) \
                and re.search(r"option|format|list", group, re.I):          # ps: options without a dash
            cur = _opt([m[1]] + ([m[2]] if m[2] else []), help=m[3], group=group, _ind=ind)
            if m[2] and (v := re.search(r"\bas: (\S+)$", m[3])):              # "k,--sort  specify sort order as: KEY"
                cur.update(names=[m[2]], meta=v[1], sep="=")
            col = ind + m.start(3)
            opts.append(cur)
            continue
        is_opt = bool(re.match(r"-{1,2}(?:\[no-?\])?[\w?]", s)) and not re.match(r"-+\s|-\d\d", s + " ")
        if is_opt and cur is not None and (ind >= col if col is not None else ind >= cur["_ind"] + 10):
            is_opt = False                          # a wrapped description that starts with an option's name
        if is_opt and mode != "examples":
            found = _option_line(s)
            if found:
                if pending is not None:
                    found[0]["names"] = pending["names"] + found[0]["names"]
                    found[0]["meta"] = found[0]["meta"] or pending["meta"]
                    pending = None
                if s.endswith(",") and not found[-1]["help"]:
                    pending = found[-1]
                    continue
                for o in found:
                    o.update(group=group, _ind=ind)
                opts += found
                cur = found[-1] if len(found) == 1 else None
                col = ind + s.rindex(cur["help"]) if cur is not None and cur["help"] else None
                continue
        if cur is not None and ind > cur["_ind"] and (not was_blank or (man and ind >= (col or 0))):
            if len(cur["help"]) < 700:
                cur["help"] = (cur["help"] + " " + s).strip()
            col = min(col, ind) if col is not None else ind
            continue
        close()
        head = _heading(raw, lines[i + 1] if i + 1 < len(lines) else "", man)
        if head:
            group = head
            mode = "examples" if re.search(r"\bexamples?\b", head, re.I) else \
                "subs" if re.search(r"\bcommands?\b|subcommands", head, re.I) and not re.search(r"option|flag", head, re.I) \
                else "args" if re.search(r"positional|^arguments?\b", head, re.I) else \
                "options" if re.search(r"options?|flags?", head, re.I) else ""
        ex = re.match(r"(?:e\.g\.|examples?):?\s+(.*)", s, re.I)
        line = re.sub(r"^[$#%>]\s+", "", ex[1] if ex else s)
        if (ex or mode == "examples" or line != s) and _starts(line, os.path.basename(name)):
            examples.append(line)
            continue
        row = _ROW.match(raw)
        if row and row[2].startswith("<"):
            arghelp[_bare(row[2]).lower()] = row[3]
        if mode == "args":
            r = row or re.match(r"^(\s+)(\S+)()$", raw)
            if r and not s.startswith("-"):
                nxt = lines[i + 1].strip() if i + 1 < len(lines) and not r[3] else ""
                arghelp[_bare(r[2]).lower()] = r[3] or nxt
                m = re.fullmatch(r"\{([\w,.-]+)\}", r[2])
                if m and re.search(rf"\{{{re.escape(m[1])}\}}\s*\.\.\.", " ".join(ways)):
                    mode, subs = "subs", [[w, ""] for w in m[1].split(",")]
        elif row and mode in ("subs", "") and re.fullmatch(r"[a-z\d][\w.+:-]*(?:, [\w-]+)*", row[2]):
            word = row[2].split(",")[0].rstrip(":")
            cols = re.split(r"\s{2,}", s)
            many = len(cols) > 2 and all(re.fullmatch(r"[\w.+-]+", c) for c in cols)
            for w, h in ([(c, "") for c in cols] if many and mode == "subs" else [(word, row[3])]):
                old = next((x for x in subs if x[0] == w), None)
                if old is None:
                    subs.append([w, h])
                elif not old[1]:
                    old[1] = h
        elif not row and mode == "subs" and (r := _ROW_ARGS.match(raw)) and all(x[0] != r[1] for x in subs):
            nxt = lines[i + 1] if i + 1 < len(lines) and not r[2] else ""       # its text is on the next line
            if r[2] or len(nxt) - len(nxt.lstrip()) > ind + 4:
                subs.append([r[1], r[2] or nxt.strip()])

    # `OPTIONS := { -V[ersion] | -s[tatistics] | -f[amily] { inet | inet6 } }`
    m = re.search(r"\bOPTIONS\s*:=\s*\{(.*?)\n?\s*\}\s*(?:\n\s*\n|\Z|\n[^\n]*:=)", text + "\n\n", re.S)
    if m:
        body = " ".join(m[1].split())
        for part in re.split(r"\|\s*(?=-)", body):
            o, _ = _read_head(re.sub(r"\{\s*([^{}]*?)\s*\}", lambda g: "{" + ",".join(
                w.strip() for w in g[1].split("|")) + "}", part.strip()), endings=True)
            if o:
                opts.append(o)
    if (general or (sub and not ways)) and any(s[0] == sub[-1] for s in subs):
        # `apt-get update --help` prints the general help: nothing is known about this one's arguments
        ways, subs = [" ".join([name or "x"] + list(sub) + ["[arguments...]"])], []
    spec = _assemble(name, sub, ways, opts, subs if not general else [], arghelp, examples, terms)
    spec["about"] = _about(lines, u0, u1, man)
    if sub:
        _phrases(spec, text)
    return spec


def _phrases(spec, text):
    """ip and tc: settings are words without a dash, and a placeholder can stand for a whole phrase (`ROUTE := NODE_SPEC [ INFO_SPEC ]`)."""
    plain = {o["id"] for o in spec["opts"] if not o["names"][0].startswith("-")}
    for u in spec["usages"]:
        for a in u["args"]:
            m = re.search(rf"^{re.escape(a['name'])}\s*:=\s*(\S)", text, re.M) if a["name"].isupper() else None
            if m and not a["choices"]:
                a["kind"] = "words"                  # default via 192.168.1.1
                a["required"] = a["required"] and m[1] != "["
        first = u["args"][0] if u["args"] else None
        if first and plain.intersection(u["opts"]):  # what to do stands before the settings: ip address show dev wlan0
            if first["choices"] and first["required"]:
                first["lead"] = True
            elif re.fullmatch(r"[a-z]+", first["name"]) and re.search(rf"\[ ?{first['name']} \[", u["line"]):
                u["words"].append(first["name"])
                del u["args"][0]
        for a in u["args"]:
            if ":=" in text and a["kind"] == "text" and not a["required"] and not a.get("word") and re.fullmatch(r"[a-z][a-z_]+", a["name"]):
                a["kind"], a["choices"] = "choice", [a["name"]]          # [ nomaster ]: the word itself, or not


def _slashed(row):
    """nmap: "-sS/sT/sA: …", "-oN/-oX <file>: …" and "-f; --mtu <val>: …" are several options in one row. Each gets a row of its own, [] when
    it is not like that. (-g/--source-port is one with two names.)"""
    m = re.match(r"(\s*)(-\w); (--[\w-]+ <[^>\n]+>)(: .*)$", row, re.S)
    if m:
        return [m[1] + m[2] + m[4], m[1] + m[3] + m[4]]
    m = re.match(r"(\s*)(--?)([\w-]{2,})((?:/-{0,2}[\w-]{2,})+)(\s+<[^>\n]+>)?(: .*)$", row, re.S)
    if not m:
        return []
    more = [re.match(r"(-*)(.*)", x).groups() for x in m[4][1:].split("/")]
    if any(d not in ("", m[2]) for d, _ in more):
        return []
    return [m[1] + m[2] + n + (m[5] or "") + m[6] for n in (m[3], *(n for _, n in more))]


def _option_line(s):
    """Options on one line of the list: normally one, on find-style lines ("-depth -maxdepth N") several."""
    rows = _slashed(s)
    if rows:
        return [o for row in rows for o in _option_line(row)]
    out, rest = [], s
    while True:
        o, after = _read_head(rest)
        if o is None:
            break
        m = re.match(r"\s+or\s+(?=-)", after)
        if m and not out and (more := _option_line(after[m.end():])):       # "-p PASS or -P FILE  the password"
            o["help"] = more[-1]["help"]
            return [o] + more
        m = re.match(r"\s(?:\{\} \+|;)(?=\s|$)", after)
        if m:                                       # find's -exec COMMAND ;
            o["tail"] = m[0].split()
            after = after[m.end():]
        out.append(o)
        rest = after.lstrip()
        if not rest.startswith("-") or not re.match(r"-{1,2}[A-Za-z]", rest) or len(after) - len(rest) > 1:
            break
    if not out:
        return []
    if rest and len(out) > 1:                       # not such a line after all: the rest is its description
        o, after = _read_head(s)
        out, rest = [o], after
    # hashcat: a table, "-m, --hash-type | Num | Hash-type, … | -m 1000"
    m = re.match(r"\s*\|\s*([\w-]*)\s*\|\s*(.*?)\s*(?:\|.*)?$", rest) if len(out) == 1 and not out[0]["meta"] else None
    if m:
        out[0]["meta"], rest = m[1], m[2]
    help_ = _description(rest)
    if len(out) == 1 and help_:
        o = out[0]
        m = re.match(r"(\[?<[^>]+>(?:\.\.\.)?\]?(?:\.\.\.)?)(?:\s{2,}|\s*\|.*$|$)", help_)
        if m and not o["meta"]:                     # dpkg: "-i|--install    <.deb file name>..."
            o["meta"], help_ = m[1], help_[m.end():].strip()
        o["help"] = help_
    return out


def _heading(raw, nxt, man):
    s = raw.strip()
    if len(s) > 90 or s.startswith("-"):
        return ""
    if re.match(r"usage\b", s, re.I):
        return ""
    if s.endswith(":") and not re.search(r"\w\.\s", s):
        return s[:-1].strip()
    if re.fullmatch(r"[A-Z][A-Z0-9 /&,()-]{2,}", s) and not raw.startswith("    "):
        return s.capitalize()
    # git: "start a working area (see also: …)" above its rows; "Standard commands" above columns
    if not raw.startswith(" ") and not man and (_ROW.match(nxt) or re.search(r"\bcommands\b", s)):
        return re.sub(r"\s*\(see also.*", "", s)
    return ""


def _listed_terms(lines):
    """Explanations below the option list: "FORMAT is one of the following:" with a row for each,
    "The WHEN argument can be 'always' or 'never'"."""
    out = {}
    for i, line in enumerate(lines):
        m = re.match(r"\s*(?:The )?([A-Z][A-Z_-]+)\s+(?:argument )?(?:is|are|can be|may be|defaults to)\b(.*)", line)
        if m and m[1] not in out:
            if re.search(r"one of the following:?$", line):
                rows = []
                for r in lines[i + 1:i + 30]:
                    k = re.match(r"\s+([\w.+-]+)(?:\s{2,}|\s*$)", r)
                    if not k:
                        break
                    rows.append(k[1])
                if len(rows) > 1:
                    out[m[1]] = rows
                continue
            rest = " ".join([line] + [x.strip() for x in lines[i + 1:i + 3]])
            if got := _told_choices(m[1], rest):
                out[m[1]] = got
        m = re.match(r"\s*Valid (?:arguments|values) for (-[\w-]+):\s*(.*)", line)
        if m:
            words = (m[2] or (lines[i + 1] if i + 1 < len(lines) else "")).strip()
            if got := _read_list(words):
                out[m[1]] = got
    return out


def _about(lines, u0, u1, man):
    """One sentence on what the program does: the first prose near the usage."""
    if man:
        m = re.search(r"^NAME\n+\s+\S.*? - (.*)$", "\n".join(lines), re.M)
        return m[1].strip()[:160] if m else ""
    before = [x for x in lines[:u0][:12] if not re.search(r"\d\.\d|copyright|\(c\)|https?:|licen|\bGNU\b.*\bGPL", x, re.I)]
    after = [x for x in lines[u1:u1 + 9] if not re.search(r"\(see also|:=", x)]
    for part in (before, after) if u1 else (before,):
        for k, line in enumerate(part):
            s = line.strip()
            if len(s) > 14 and " " in s and not line.startswith("   ") and not s.endswith(":") and s[0].isalpha() and \
                    not re.match(r"(?:usage|examples?|mandatory|unknown|error|try|see|or)\b", s, re.I) and "  " not in s and \
                    not _ROW.match(part[k + 1] if k + 1 < len(part) else "") \
                    and not re.search(r"\b(?:unknown|unrecognized|invalid|illegal) option|:=|These are common", s):
                more = part[k + 1].strip() if k + 1 < len(part) and not s.endswith(".") else ""
                return re.split(r"(?<=[a-z)])\.\s", (s + " " + more).strip() + " ")[0].strip().rstrip(".")[:160]
    return ""


def _assemble(name, sub, ways, opts, subs, arghelp, examples, terms):
    known, out = {}, []
    for o in opts:
        old = next((known[n] for n in o["names"] if n in known), None)
        if old is not None:                         # told twice: keep the first, fill in what it lacks
            for k in ("help", "meta"):
                old[k] = old[k] or o[k]
            continue
        out.append(o)
        known.update({n: o for n in o["names"]})
    listed = [n for n in known if n.startswith("-")]
    ulist = re.findall(r"(?<![\w-])-[A-Za-z0-9][\w-]*", " ".join(ways))
    one = lambda names: sum(1 for n in names if not n.startswith("--") and len(n) == 2)
    longer = lambda names: sum(1 for n in names if not n.startswith("--") and len(n) > 2)
    single = longer(listed) > max(1, one(listed) // 4) if listed else longer(ulist) > one(ulist)
    # placeholders in capitals or <…>: then a plain lower-case word is typed as it is
    bare = re.sub(r"<[^>]*>", "<>", " ".join(ways))
    literal = "<>" in bare or bool(re.search(r"(?<![\w-])[A-Z]{2,}\b", re.sub(r"\bOPTIONS?\b", "", bare)))
    usages = []
    for line in ways[:40]:
        u = _Usage(line, sub, known, terms, literal, not single, name)
        out += u.new
        usages.append(u)
    # -Y sign / -Y verify: the same first option with another word each time is a fixed choice
    first = {}
    for u in usages:
        k = next(iter(u.fixed), None)
        if k and isinstance(u.fixed[k], str):
            first.setdefault(k, []).append(u.fixed[k])
    modes = {k for k, v in first.items() if len(v) > 1 and len(set(v)) == len(v)}
    dropped = set()
    for o in out:
        joined = (o["help"] + " " + o["group"]).lower()
        if "--help" in o["names"] or "-help" in o["names"] or ("-h" in o["names"] and "help" in joined) or "-?" in o["names"]:
            dropped.add(id(o))
    out = [o for o in out if id(o) not in dropped]
    for o in out:
        if modes & set(o["names"]):
            o["meta"] = "{" + ",".join(dict.fromkeys(first[next(iter(modes & set(o["names"])))])) + "}"
        for n in o["names"]:
            if n in terms and o["meta"]:
                terms.setdefault(_bare(o["meta"]), terms[n])
        o.pop("_ind", None)
        _finish_option(o, terms)
    rows = []
    for u in usages:
        fixed = {}
        for k, v in u.fixed.items():
            o = known[k]
            if id(o) in dropped:
                continue
            fixed[o["id"]] = v if k in modes else (True if o["kind"] == "switch" else None)   # None: must be filled in
        for a in u.args:
            h = arghelp.get(a["name"].lower(), "")
            a["help"], a["default"] = h, _default(h)
            a["choices"] = a["choices"] or _told_choices("", h)
            kind = _kind("", a["name"], h, a["choices"])
            a["kind"] = a["kind"] if kind == "text" else kind       # (text, or several words)
            from_ = any(re.match(r"source|src|file|path|target|link|dir", b["name"], re.I) for b in u.args if b is not a)        # (ssh's destination is a computer)
            two = from_ and re.fullmatch(r"(?:dest|destination|target|dst|link_name)s?", a["name"], re.I)
            if a["kind"] == "text" and (two or re.fullmatch(r"(?:source|src)s?", a["name"], re.I)):
                a["kind"] = "file"
            if re.fullmatch(r"command|cmd|expression|remote.command", a["name"], re.I) and not a["choices"]:
                a["kind"] = "words"
            a["secret"] = bool(_SECRET.search(a["name"])) and a["kind"] in ("text", "words")
        rows.append({"line": re.sub(r"\s+", " ", u_line(ways, usages, u)), "args": u.args, "set": fixed, "words": u.words,
                     "opts": [o["id"] for o in u.opts if id(o) not in dropped]})
    if not rows:
        rows = [{"line": "", "args": [], "set": {}, "words": [], "opts": []}]
    if 2 * sum(len(n) == 1 for n, _ in subs) > len(subs):
        subs = []                                   # single letters are keys to press (less), no subcommands
    subs = _pick_subs(rows, subs, out)
    out = [o for o in out if o["names"][0] not in ("-", "--")]
    spec = {"name": name, "sub": list(sub), "about": "", "usages": rows, "opts": out, "subs": subs,
            "single": single, "examples": examples[:12]}
    spec["cluster"], shown = _from_examples(spec)
    if re.search(r"\[-[A-Za-z0-9]{3,}\]", " ".join(ways)) and not single:
        spec["cluster"] = spec["cluster"] or "switches"
    spec["shown"] = shown
    # options after the arguments belong to an "expression" (find): they go where it stands
    spec["last"] = any(re.fullmatch(r"expression", a["name"], re.I) for r in rows for a in r["args"])
    if spec["last"]:
        for r in rows:
            r["args"] = [a for a in r["args"] if a["name"].lower() != "expression"]
    spec["ok"] = bool(out or subs or any(r["args"] or r["words"] for r in rows))
    return spec


def u_line(ways, usages, u):
    return ways[usages.index(u)]


def _pick_subs(rows, subs, opts):
    """Rows "word  text" are subcommands only when the usage asks for a command (or a heading said so)."""
    asks = None
    for r in rows:
        for a in r["args"]:
            if asks and (asks["choices"] or not a["choices"]):
                break
            if _SUBWORD.fullmatch(a["name"].split(" or ")[0]) or (a["choices"] and {x[0] for x in subs} >= set(a["choices"])):
                asks = a
    if asks is None:
        return subs if subs and not any(r["args"] for r in rows) else []
    if any(r["args"][0]["required"] and asks in r["args"][1:] for r in rows if r["args"]):
        return []                                   # `tool FOLDER {sort,rename}`: it isn't the first word
    if not subs and asks["choices"]:
        subs = [[w, ""] for w in asks["choices"]]
    if not subs:
        if any(re.fullmatch(r"commands?", o["group"], re.I) for o in opts):      # dpkg: its commands are options
            for r in rows:
                r["args"] = [a for a in r["args"] if a is not asks]
        return []
    for r in rows:                                  # chosen from the list, not typed
        r["args"] = [a for a in r["args"] if a["name"] != asks["name"] and not _SUBWORD.fullmatch(a["name"].split(" or ")[0])
                     and a["name"].lower() not in ("args", "arg", "help")]
    return [s for s in subs if s[0] != "help"]


def _from_examples(spec):
    """(can short options be written together?, options in the order the examples show them)."""
    by, order, cluster = {n: o for o in spec["opts"] for n in o["names"]}, [], ""
    for line in spec["examples"]:
        try:
            words = shlex.split(line, comments=True)[1:]
        except ValueError:
            words = line.split()[1:]
        for w in words:
            o = by.get(w.split("=")[0])
            if o is None and re.fullmatch(r"-[A-Za-z0-9]{2,}", w) and all("-" + c in by for c in w[1:]):
                found = [by["-" + c] for c in w[1:]]
                if all(x["kind"] == "switch" for x in found[:-1]):
                    order += [x["id"] for x in found]
                    cluster = "values" if found[-1]["kind"] != "switch" else cluster or "switches"
            elif o is not None:
                order.append(o["id"])
    return cluster, list(dict.fromkeys(order))


# ---------------------------------------------------------------- the smart order
def arrange(spec, usage=0, values=None, short=(), most=12):
    """What to show first: (arguments, options, the rest). First what must be filled in, then what the
    chosen usage line and the examples show, and what is set already; everything else is "Advanced"."""
    u = spec["usages"][min(usage, len(spec["usages"]) - 1)]
    args = sorted(u["args"], key=lambda a: not a["required"])
    ids = list(u["set"]) + u["opts"] + spec["shown"] + list(short)
    ids += [o["id"] for o in spec["opts"] if re.fullmatch(r"commands?", o["group"], re.I)]
    by = {o["id"]: o for o in spec["opts"]}
    main = [by[k] for k in dict.fromkeys(ids) if k in by][:most]
    main += [by[k] for k in (values or {}) if k in by and by[k] not in main]
    rest = [o for o in spec["opts"] if o not in main]
    rest.sort(key=lambda o: "--version" in o["names"])
    return args, main, rest


def label(o):
    """A readable name: "--ignore-case" -> "Ignore case"; without a long name the option itself."""
    long = max(o["names"], key=len) if "names" in o else o["name"]
    word = re.sub(r"[-_]+", " ", long.lstrip("-")).strip()
    return long if len(word) < 2 else word[:1].upper() + word[1:].lower() if word.isupper() else word[:1].upper() + word[1:]


# ---------------------------------------------------------------- from the form to the command
def _filled(v):
    return v not in (None, "", False, [], 0)


def _home(path):
    """~ as a shell reads it: the finished command quotes it, so the shell would leave it alone."""
    return os.path.expanduser(path) if path == "~" or path.startswith("~/") else path


def _split(text, home=True):
    """The words of what was typed as in a terminal (a list, from an older version, is split already)."""
    try:
        words = [str(x) for x in text] if isinstance(text, list) else shlex.split(str(text))
    except ValueError as exc:
        raise ValueError(f"A quote is not closed in: {text}") from exc
    return [_home(w) for w in words] if home else words


_WILD = {"*": "\ue000", "?": "\ue001", "[": "\ue002", "]": "\ue003"}
_INSIDE = {"!": "\ue004", "^": "\ue005", "-": "\ue006"}      # these mean something only between [ and ]


def typed_line(text):
    """Extra arguments as a piece of the command line. As in a terminal * ? [ ] stand for file names unless they
    are quoted; everything else is quoted, so that nothing in it is run."""
    if isinstance(text, list):
        return shlex.join(_split(text))
    _split(text)                                    # (says when a quote is not closed)
    out, quote, skip, inside = "", "", False, False
    for c in text:
        if skip:
            skip = False
        elif c == "\\" and quote != "'":
            skip = True
        elif c in "'\"" and quote in ("", c):
            quote = "" if quote else c
        elif not quote:
            if c == "-" and inside or c in "!^" and out.endswith(_WILD["["]):
                c = _INSIDE[c]
            elif c in "[]" or c.isspace():
                inside = c == "["
            c = _WILD.get(c, c)
        out += c
    back = {v: k for k, v in {**_WILD, **_INSIDE}.items()}
    return " ".join("".join(back.get(part) or shlex.quote(part) for part in re.split("([\ue000-\ue006])", w) if part) or "''"
                    for w in _split(out))


def _option_argv(o, v):
    names = o["names"]
    if o["kind"] == "switch":
        if v == "no":
            return [o["neg"]] if o["neg"] else []
        return [names[0]] * (int(v) if o["repeat"] and not isinstance(v, bool) else 1)
    path = _home if o["kind"] in ("file", "folder") else str
    if o["many"] and isinstance(v, list):
        return [names[0]] + [path(str(x)) for x in v if _filled(x)] if any(map(_filled, v)) else []
    out = []
    for one in v if isinstance(v, list) and o["kind"] != "words" else [v]:
        if not _filled(one) and one != 0:
            continue
        long = next((n for n in names if n.startswith("--")), None)
        if o["kind"] != "words" and one is not True:
            one = path(str(one))
        if one is True:                             # the value can be left out, and it is
            out.append(long or names[0])
        elif o["kind"] == "words":
            out += [names[0]] + _split(one, home=not o["secret"]) + o["tail"]
        elif o["maybe"] or (one.startswith("-") and one != "-" and long):
            # only glued on is it surely the value and not the next argument
            name = long or names[0]
            out.append(name + ("=" if name.startswith("--") or o["sep"] == "=" else "") + one)
        elif o["sep"] == "=" and len(names[0]) > 2:
            out.append(f"{names[0]}={one}")
        elif o["sep"] == "":
            out.append(f"{names[0]}{one}")
        else:
            out += [names[0], one]
    return out


def build(spec, values):
    """The arguments for the program as a list. `values`: option or argument id -> value."""
    u = spec["usages"][min(int(values.get(USAGE) or 0), len(spec["usages"]) - 1)]
    vals = dict({k: v for k, v in u["set"].items() if v is not None}, **{k: v for k, v in values.items() if v is not None})
    first = {k: i for i, k in enumerate(list(u["set"]) + u["opts"])}
    # options of the usage line first and in its order (ffmpeg: -i before the output settings), then as listed
    order = sorted((o for o in spec["opts"] if _filled(vals.get(o["id"]))), key=lambda o: first.get(o["id"], 999))
    parts = [(o, _option_argv(o, vals[o["id"]])) for o in order]
    if spec["cluster"]:
        parts = _together(parts, spec["cluster"])
    before = [a for o, argv in parts if not spec["last"] or o is None or o["id"] in u["opts"] for a in argv]
    after = [a for o, argv in parts if spec["last"] and o is not None and o["id"] not in u["opts"] for a in argv]
    args, lead, guard = [], [], False
    dashes = not spec["single"] and not spec["last"] and any(n.startswith("--") for o in spec["opts"] for n in o["names"])
    for a in u["args"]:
        v = values.get(a["id"])
        items = v if isinstance(v, list) and a["kind"] != "words" else [v]
        for one in [x for x in items if _filled(x) or x == 0]:
            args += [a["word"]] if a.get("word") else []
            if a["kind"] == "words":
                args += _split(one, home=not a.get("secret"))
                continue
            one = _home(str(one)) if a["kind"] in ("file", "folder") else str(one)
            if one.startswith("-") and one != "-":
                if dashes:
                    guard = True
                elif a["kind"] in ("file", "folder"):
                    one = "./" + one                # the same file, but no program takes it for an option
            (lead if a.get("lead") else args).append(one)
    if args and any(o["many"] and _filled(vals.get(o["id"])) for o in spec["opts"]) and dashes:
        guard = True                                # --files a b -- c : where the list ends
    return u["words"] + lead + before + (["--"] if guard else []) + args + after + _split(values.get(EXTRA) or "")


def _together(parts, how):
    """-c -z -f x  ->  -czf x, for programs whose own help writes it that way."""
    letters, rest, tail = "", [], None
    for o, argv in parts:
        if o["kind"] == "switch" and all(re.fullmatch(r"-\w", a) for a in argv):
            letters += "".join(a[1] for a in argv)
        elif how == "values" and tail is None and len(argv) == 2 and re.fullmatch(r"-\w", argv[0]):
            tail = (o, argv)
        else:
            rest.append((o, argv))
    out = []
    if tail:
        out.append((tail[0], ["-" + letters + tail[1][0][1], tail[1][1]]))
    elif letters:
        out.append((None, ["-" + letters]))
    return out + rest


def missing(spec, values, ids=False):
    """Names (or ids) of what the chosen usage needs and is still empty."""
    u = spec["usages"][min(int(values.get(USAGE) or 0), len(spec["usages"]) - 1)]
    by = {o["id"]: o for o in spec["opts"]}
    out = [k if ids else label(by[k]) for k, v in u["set"].items() if v is None and k in by and not _filled(values.get(k))]
    return out + [a["id" if ids else "name"] for a in u["args"] if a["required"] and not _filled(values.get(a["id"]))]


def shown_command(tool, spec, values, hide=True, sub=()):
    """The command as you would type it. Passwords appear as dots. sub: the subcommand, for when there is no spec."""
    vals = dict(values)
    if hide and spec:
        secret = [o["id"] for o in spec["opts"] if o["secret"]] + \
            [a["id"] for u in spec["usages"] for a in u["args"] if a.get("secret")]
        vals.update({k: "•••" for k in secret if _filled(vals.get(k)) and vals[k] is not True})
    extra = vals.pop(EXTRA, None) or ""                  # (always the last words)
    extra = typed_line(typed_secrets(spec, extra, "•••")[0] if hide else extra)
    # bash has its own kill, time, printf …: the form was made from the program
    line = shlex.join([shutil.which(tool) or tool if tool in _BASH_TOO else tool] + list(spec["sub"] if spec else sub) + (build(spec, vals) if spec else [])).replace("'•••'", "•••")
    return f"{line} {extra}" if extra else line


_BASH_TOO = {"kill", "time", "printf", "echo", "test", "pwd", "true", "false", "["}


def typed_secrets(spec, text, instead=None):
    """(the line typed under "More arguments" without its passwords, the passwords). instead: what stands in their place; None: the option goes, too."""
    names = {n for o in spec["opts"] if o["secret"] for n in o["names"]} if spec else set()
    out, found, words = [], [], re.findall(r"""(?:[^\s"']|"[^"]*"|'[^']*'|["'])+""", str(text))
    bare = lambda w: w.strip("\"'")  # noqa: E731
    while words:
        w = words.pop(0)
        name, eq, value = w.partition("=")
        if name not in names or not (eq or words and not words[0].startswith("-")):
            out.append(w)
            continue
        found.append(bare(value if eq else words.pop(0)))
        if instead is not None:
            out.append(name + (eq or " ") + instead)
    return (" ".join(out), found) if found else (text, [])


def without_secrets(spec, values):
    """What may be written to the settings file: everything but passwords and tokens."""
    secret = {o["id"] for o in spec["opts"] if o["secret"]} | \
        {a["id"] for u in spec["usages"] for a in u["args"] if a.get("secret")} if spec else set()
    kept = {k: v for k, v in values.items() if k not in secret and _filled(v)}
    if kept.get(EXTRA):
        kept[EXTRA] = typed_secrets(spec, kept[EXTRA])[0]
        if not _filled(kept[EXTRA]):
            del kept[EXTRA]
    return kept


# ---------------------------------------------------------------- programs, and remembering the result
def programs(path=None):
    """Names of everything that can be started from PATH, A to Z."""
    found = set()
    for d in (path if path is not None else os.environ.get("PATH", "")).split(os.pathsep):
        try:
            with os.scandir(d or ".") as it:
                found.update(e.name for e in it if os.access(e.path, os.X_OK) and not e.is_dir())
        except OSError:
            continue
    return sorted(found, key=str.lower)


def find_programs(names, text, n=30):
    """Names that start with `text` first (short ones before long ones), then those that contain it."""
    t = text.strip().lower()
    if not t:
        return []
    hits = [x for x in names if t in x.lower()]
    return sorted(hits, key=lambda x: (not x.lower().startswith(t), len(x), x))[:n]


def interfaces():
    try:
        return sorted(os.listdir("/sys/class/net"), key=lambda n: (n == "lo", n))
    except OSError:
        return []


def interface_note(name):
    """What a network interface is, in plain words: "wlan1" says little."""
    base = f"/sys/class/net/{name}"
    kind = "only this device" if name == "lo" else "Wi-Fi" if os.path.isdir(base + "/wireless") or name.startswith(("wl", "mon")) \
        else "cable" if name.startswith(("e", "usb")) else "tunnel (VPN)" if name.startswith(("tun", "tap", "wg", "ppp")) else ""
    try:
        with open(base + "/operstate", encoding="ascii") as fh:
            state = {"up": "connected", "down": "not connected"}.get(fh.read().strip(), "")
    except (OSError, ValueError):
        state = ""
    return " · ".join(x for x in (kind, state if name != "lo" else "") if x)


def _cache_file(path, sub):
    st = os.stat(path)
    key = hashlib.sha1("\0".join([os.path.realpath(path), os.path.basename(path), str(st.st_mtime_ns), str(PARSER)]
                                 + list(sub)).encode("utf-8", "replace")).hexdigest()[:20]
    return os.path.join(os.path.expanduser("~"), ".cache", "tapdeck", "forms", key + ".json")


def make(name, sub, got):
    """The result of load() from a help text: {"tool", "sub", "ok", "why", "text", "spec", "short"}."""
    info = {"tool": name, "sub": list(sub), "ok": False, "why": got["why"], "text": got["text"], "spec": None, "short": []}
    if not got["why"]:
        try:
            spec = parse_help(got["text"], os.path.basename(name), sub)
            info.update(ok=spec["ok"], spec=spec if spec["ok"] else None)
            if got["short"]:                        # the brief help lists what most people need
                brief = {n for o in parse_help(got["short"], os.path.basename(name), sub)["opts"] for n in o["names"]}
                info["short"] = [o["id"] for o in spec["opts"] if brief & set(o["names"])]
        except Exception as exc:                    # an odd text must end in the simple form, not in an error
            info.update(ok=False, spec=None, why=f"Its help text could not be read ({type(exc).__name__}).")
        if not info["ok"] and not info["why"]:
            info["why"] = "Its help text names no options or arguments that Tapdeck understands."
    return info


def load(name, sub=(), fresh=False):
    """The form for a program (runs its help the first time: call it from a worker thread)."""
    path = shutil.which(name)
    if not path:
        return dict(make(name, sub, {"text": "", "short": "", "why": f"There is no program called {name} on this device."}),
                    gone=True)
    try:
        cache = _cache_file(path, sub)
        if not fresh:
            with open(cache, encoding="utf-8") as fh:
                info = json.load(fh)
            if isinstance(info, dict) and "spec" in info:
                return info
    except (OSError, ValueError):
        pass
    info = make(name, sub, read_help(path, sub, os.path.basename(name)))
    if info["ok"]:
        try:
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            tmp = f"{cache}.{os.getpid()}.tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(info, fh)
            os.replace(tmp, cache)
        except (OSError, UnboundLocalError):
            pass
    return info
