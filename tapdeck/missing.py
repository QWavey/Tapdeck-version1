"""Notices when a program lacks other programs, and finds the packages that have them.

Two sources, no list of tools anywhere: what the package system knows (Recommends and Suggests of the
program's own package) and what the program itself prints ("Recommended app x was not found").
A wrong offer is worse than none: a name counts only when it is really absent here and a package of the
configured repositories really has it. The pages are in pages_missing.py.
"""
import os
import re
import shutil
import subprocess
from dataclasses import dataclass

from . import catalog
from .privileged import PARSE_ENV
from .updater import LEAVE_SESSION

# ---------------------------------------------------------------- what a program printed
HEAD_BYTES = 64 * 1024       # the start of the output, about the first few hundred lines
TAIL_BYTES = 8 * 1024        # and the end of it: many programs say last why they gave up
MAX_WANTS = 25


@dataclass
class Want:
    """Something a program asked for. kind: program | exact (a command, only if a package has exactly that) |
    typed (the same, at a prompt) | package | module (Python) | library"""
    name: str
    kind: str = "program"
    url: str = ""


_ESCAPES = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b[PX^_].*?(?:\x1b\\|$)|\x1b\[(?P<n>[0-?]*)[ -/]*(?P<c>[@-~])"
                      r"|\x1b[()*+#%][ -~]|\x1b.", re.S)


def plain(data):
    """The text without colours and cursor movements."""
    text = data.decode("utf-8", "replace") if isinstance(data, (bytes, bytearray)) else data

    def gone(m):
        c = m.group("c")
        return "\n" if c and c in "HfEFABd" else " " if c == "C" else ""
    text = _ESCAPES.sub(gone, text).replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text.expandtabs(4))


NAME = r"[A-Za-z0-9][A-Za-z0-9_.+-]*"
Q = r"[\"'`‘’“”]?"
NOUN = (r"(?:apps?|applications?|programs?|tools?|binary|binaries|commands?|executables?|utility|utilities|dependency|"
        r"dependencies|packages?|modules?|library|libraries|software|requirements?|prerequisites?)")
ADJ = (r"(?:(?:the|these|a|an|your|some|one|following|required|recommended|optional|needed|necessary|mandatory|external|"
       r"additional|extra|other|system|python3?|perl|ruby|unmet|missing|or|and|more|\d+)\s+)*")
# "[!] ", "(-) ", "* ", "12:30:01 ", "Error: "
START = (r"^\s*(?:\d\d:\d\d(?::\d\d)?\s+)?(?:(?:\[[^\]]{0,12}\]|\([^)]{0,3}\)|\{[^}]{0,3}\}|[*!+>=•·✗✘×-]{1,3}(?=\s))\s*)*"
         r"(?:(?:fatal|critical|error|err|warning|warn|info|note|notice|sorry|oops|failed)\b\s*[:!,-]*\s*)*")
PROG = r"(?:[\w./-]{1,40}:\s+)?"

# words that stand where a name could stand
STOP = set("""a an the it its this that these those them they is are was were be been has have had not no none nothing and or
but if to for from with of in on at by as you your we our all any some every each other others following above below latest
newer new current version file files directory folder path please install installed installing run using first correct
proper right system error warning found missing unknown ok yes support via then also one more again same user host device
interface network option argument value key password name data app apps application applications program programs tool
tools binary binaries command commands executable utility utilities dependency dependencies package packages module
modules library libraries software requirement requirements prerequisites script""".split())

RULES = [(re.compile(rx, re.I if ci else 0), kind) for rx, kind, ci in (
    # a script's own line number: the program needs it. Without one somebody typed it at a prompt.
    (rf":(?: line)? ?\d+: (?:exec: )?(?P<n>[\w./+-]+): (?:command )?not found\s*$", "program", 0),
    (rf"^\S+:\d+: command not found: (?P<n>[\w./+-]+)\s*$", "program", 0),
    (rf"^\s*(?:-?[\w./]+: )?(?P<n>[\w./+-]+): command not found\.?\s*$", "typed", 1),
    (rf"^\s*-?\w*sh: (?P<n>[\w./+-]+): not found\s*$", "typed", 0),
    (rf"^\s*-?\w+: command not found: (?P<n>[\w./+-]+)\s*$", "typed", 0),
    (rf"^\s*fish: Unknown command:? '?(?P<n>[\w./+-]+)", "typed", 0),
    (rf"^\s*Command '(?P<n>[\w./+-]+)' not found", "typed", 0),
    (rf"\benv: {Q}(?P<n>{NAME}){Q}: No such file or directory", "exact", 0),
    (rf"(?P<n>/\S*bin/{NAME}): bad interpreter", "exact", 0),
    (rf"bad interpreter: (?P<n>/\S*bin/{NAME}): no such file", "exact", 1),
    (rf": (?P<n>/\S*bin/{NAME}): No such file or directory", "exact", 0),
    (rf"FileNotFoundError: \[Errno 2\] No such file or directory: '(?P<n>[\w./+-]+)'", "exact", 0),
    (rf"exec: \"(?P<n>[\w./+-]+)\": executable file not found", "program", 0),
    (rf"Can't exec \"(?P<n>[\w./+-]+)\": No such file", "exact", 0),
    (rf"No such file or directory - (?P<n>{NAME})(?: \(Errno|\s*$)", "exact", 0),
    (rf"\bspawn (?P<n>{NAME}) ENOENT", "exact", 0),
    (rf"(?:ModuleNotFoundError|ImportError): No module named '(?P<n>[\w.]+)'", "module", 0),
    (rf"python3[\d.]*: No module named (?P<n>[\w.]+)\s*$", "module", 0),
    (rf"(?P<n>lib[\w.+-]+\.so[\d.]*): cannot open shared object file", "library", 0),
    (rf"possible package name\s*:?\s*(?P<n>{NAME})", "package", 1),
)]
PERL = re.compile(r"Can't locate (\w+(?:/\w+)*)\.pm in @INC")
# Node's own words for a module that npm brings: a Python package of the same name would not help
NODE = re.compile(r"Cannot find (?:module|package) '[^']+'")
RUBY = re.compile(r"cannot load such file -- ([\w-]+)(?:/\S*)? \(LoadError\)")

NOT_THERE = (r"(?P<v>(?:is |are |was |were |has |have |does )?not (?:been |currently |yet |properly )?"
             r"(?:installed|found|available|present|detected|exist)|(?:is|are|was|were) missing|"
             r"could not be (?:found|located)|can ?not be (?:found|located)|"
             r"(?:is|are) required,? but (?:(?:it|they) )?(?:(?:is|are|was|were) )?(?:not|missing)(?: installed| found)?)")
STATEMENT = re.compile(rf"{START}{PROG}(?P<a>{ADJ}{NOUN}\s*:?\s+)?(?P<q>{Q})(?P<n>{NAME}){Q}(?:\s+(?P<b>{NOUN}))?\s+{NOT_THERE}"
                       rf"(?P<r>.*)$", re.I)
SEVERAL = re.compile(rf"{START}{PROG}(?:{ADJ}{NOUN}\s*:?\s+)?(?P<l>[^:]*?(?:,|\sand\s|\sor\s)[^:]*?)\s+(?:are|were) "
                     rf"(?:not (?:installed|found|available)|missing|required,? but)(?P<r>.*)$", re.I)
COULD_NOT = re.compile(rf"{START}{PROG}(?:could not|can ?not|unable to|failed to) (?:find|locate|execute|run) "
                       rf"(?P<a>{ADJ}{NOUN}\s*:?\s+)?(?P<q>{Q})(?P<n>{NAME}){Q}(?:\s+(?P<b>{NOUN}))?(?P<r>(?:[\s.,;:!(].*)?)$", re.I)
TABLE = re.compile(rf"{START}(?P<n>{NAME})\s*(?::|\.{{2,}}|…|-+>?|=+>?|\s{{2,}}|[\[(])\s*[\[(]?"
                   rf"(?P<v>not (?:found|installed|available)|missing)\s*(?:[\])!.,(].*)?$", re.I)
NEEDS = re.compile(rf"\b(?:requires?|needs?) (?P<a>{ADJ}{NOUN}\s+)?{Q}(?P<n>{NAME}){Q}(?:\s+{NOUN})? (?:to be |being |but )?"
                   rf"(?:installed|it is not)\b", re.I)
PLEASE = re.compile(rf"\b(?:please|must|need to|have to|should|try to|try) (?:first )?(?:install|installing) "
                    rf"(?P<a>{ADJ}(?:{NOUN}\s+)?){Q}(?P<n>{NAME}){Q}(?:\s+{NOUN})?\s*"
                    rf"(?=$|[.,;:!(]|(?:and|first|before|to|from|using|with|via|on|manually|by|@)\b)", re.I)
APT = re.compile(r"\b(?:apt|apt-get|aptitude) (?:-\S+ )*install\s+(?P<l>[^\n\"'`;&|)<>]+)")
PIP = re.compile(r"\bpip3? install\s+(?P<l>[^\n\"'`;&|)]+)")
TROUBLE = re.compile(r"not found|not installed|missing|requir|need|please|fail|can ?not|can't|could not|unable|error|no module",
                     re.I)
# a heading: the names follow on the same line or below it
MISSING = r"(?:missing|not installed|not found|not available|not met|not satisfied|unmet)"
HEADING = re.compile(
    rf"{START}(?:(?:you are|you're|there are|we are|it seems|at least)\s+)?(?P<h>"
    rf"missing {ADJ}{NOUN}|{ADJ}{NOUN} (?:(?:is|are|was|were|have|has) )?(?:{MISSING}|required|needed)(?: [\w' ]{{1,40}})?|"
    rf"please install {ADJ}{NOUN}?(?: first)?)"
    rf"(?P<s>\s*(?::|\.{{2,}}|…|=|\s-)[\s.:]*|\s+(?=[\"'`‘“(])|\s+(?={NAME}\s*(?:[.,;:!(].*)?$)|\s*$)(?P<r>.*)$", re.I)
ITEM = re.compile(rf"^\s*(?:(?:\[[^\]]{{0,3}}\]|[*!+>=•·✗✘×-]{{1,3}}|\d+[.)])\s*)*{Q}(?P<n>{NAME}){Q}"
                  rf"(?P<r>\s*(?:[:(\[@].*|--?>?\s.*|[–—].*|=>.*|\.{{2,}}.*|\s{{2,}}.*|install\b.*)?)$", re.I)
HAVE = re.compile(r"^\W*(?:ok|yes|found|installed|present|available|done|already|✓|✔)\b", re.I)
# not about this machine or this moment
ASIDE = re.compile(r"so not |no information is available|by default|\bif\b|\bunless\b|\bremote|\btarget\b|\bon the server", re.I)
URL = re.compile(r"https?://[^\s\"'<>`]+")
ADDRESS = re.compile(r"\W*(?:\w+:?\s+){0,4}https?://")            # a line that only tells where to get it
OWN_PYTHON = re.compile(r"/(?:\.?venv|virtualenvs?|pipx)/")


def _name(text, kind):
    """The bare name, or "" when it can't be one."""
    text = text.strip().rstrip(".,;:!-")
    if "/" in text:
        folder, _, text = text.rpartition("/")
        if not folder.endswith("bin"):               # "./setup.sh": a file, no program somebody packaged
            return ""
    if kind == "module":
        text = text.split(".")[0]
    if len(text) < 2 or len(text) > 60 or not re.search("[A-Za-z]", text) or not re.fullmatch(NAME, text):
        return ""
    return "" if text.lower() in STOP else text


def _list(text, spaces=True):
    """Names from "a, b (for x) and c" or, when it is nothing else, "a b c"."""
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", URL.sub(" ", text)).strip().rstrip(".!;")
    quotes = "\"'`‘’“” "
    if re.search(r"[,;]|\s(?:and|or|&)\s", text):
        parts = [re.split(r"\s*(?:[<>=~!]=|[<>]|\s-\s)", x)[0].strip(quotes) for x in
                 re.split(r"\s*[,;]\s*(?:(?:and|or|&)\s+)?|\s+(?:and|or|&)\s+", text)]
        names = [_name(x, "") for x in parts if x]
        return [n for n in names if n] if sum(map(bool, names)) * 2 > len(names) else []
    parts = [x.strip(quotes) for x in text.split()]
    names = [_name(x, "") for x in parts if x]
    return names if names and all(names) and (spaces or len(names) == 1) else []


def _words(text):
    """Package names of an install command, up to the first thing that is none; None with an option that
    changes its meaning (pip install -r file, --upgrade pip)."""
    out = []
    for w in text.split():
        if w in ("-r", "-e", "-U", "--upgrade", "--requirement", "--editable"):
            return None
        if w.startswith("-"):
            continue
        n = re.split(r"[=<>\[~!]", w)[0]
        if not _name(n, "") or n.isupper():          # PACKAGE: a placeholder
            break
        out.append(_name(n, ""))
        if w[-1] in ".,:!":
            break
    return out


def find(text):
    """What the printed text says is missing: [Want]."""
    wants = {}
    lines = plain(text).split("\n")

    def add(name, kind, line, near=""):
        name = _name(name, kind)
        if not name:
            return
        m = URL.search(line) or URL.search(near)
        url = m.group().rstrip(".,;)") if m else ""
        old = wants.get(name)
        if old is None:
            if len(wants) < MAX_WANTS:
                wants[name] = Want(name, kind, url)
            return
        old.url = old.url or url
        if old.kind in ("exact", "typed") and kind == "program":     # said again in clearer words
            old.kind = kind

    skip = 0                                         # lines that belong to a list read already
    for i, raw in enumerate(lines):
        line = raw.rstrip()
        if i < skip or not line.strip() or len(line) > 600:
            continue
        line = re.sub(r"\b(is|are|was|were|could|does|has|have)n['’]t\b", r"\1 not", line)
        line = re.sub(r"\b(it)['’]s\b", r"\1 is", line)
        if NODE.search(line):
            continue
        if any(_rule(rx, kind, line, lines, i, add) for rx, kind in RULES):
            continue
        m = PERL.search(line)
        if m:                                        # Debian's naming rule: Foo::Bar is in libfoo-bar-perl
            add("lib" + m.group(1).replace("/", "-").lower() + "-perl", "package", "")
            continue
        m = RUBY.search(line)
        if m:
            add("ruby-" + m.group(1).replace("_", "-"), "package", "")
            continue
        near = next((x for x in lines[i + 1:i + 2] if ADDRESS.match(x)), "")
        m = HEADING.match(line)
        if m and not ASIDE.search(line):
            kind = "module" if re.search(r"python|modules?\b", m.group("h"), re.I) else "program"
            rest = m.group("r").strip()
            if rest:
                names = _list(rest)
            else:
                names, skip = _below(lines, i + 1)
            for n, own in ((n, "") if isinstance(n, str) else n for n in names):
                add(n, kind, own or (line if len(names) == 1 else ""))
            if names:
                continue
        m = SEVERAL.match(line)
        if m and not ASIDE.search(m.group("r")):
            names = _list(m.group("l"), spaces=False)
            for n in names:
                add(n, "program", "")
            if names:
                continue
        m = STATEMENT.match(line) or COULD_NOT.match(line)
        if m and not ASIDE.search(m.group("r")):
            g = m.groupdict()
            nouns = (g["a"] or "") + (g["b"] or "")
            # "x is not installed" is about a program; "x was not found" can be about anything, unless it says so
            clear = nouns or "install" in (g.get("v") or "") or re.search(r"\bPATH\b|\binstall", g["r"])
            add(g["n"], "module" if re.search(r"python|module", nouns, re.I) else "program" if clear else "exact", line, near)
            continue
        m = TABLE.match(line)
        if m:
            add(m.group("n"), "program" if "install" in m.group("v").lower() else "exact", line)
            continue
        m = NEEDS.search(line) or PLEASE.search(line)
        if m and not re.search(r"\bif\b", line[:m.start()], re.I):
            add(m.group("n"), "module" if re.search(r"python|module", m.group("a") or "", re.I) else "program", line, near)
        for rx, kind in ((APT, "package"), (PIP, "module")):
            m = rx.search(line)
            # only as advice after a problem: a help text or a manual also shows such commands
            if m and any(TROUBLE.search(x) and not ASIDE.search(x) for x in [*lines[max(0, i - 3):i], line[:m.start()]]):
                for n in _words(m.group("l")) or []:
                    add(n.replace("-", "_") if kind == "module" else n, kind, line)
    return list(wants.values())


def _rule(rx, kind, line, lines, i, add):
    m = rx.search(line)
    if not m:
        return False
    if kind == "module" and OWN_PYTHON.search("\n".join(lines[max(0, i - 40):i + 1])):
        return True                                  # it runs in its own Python: a system package would not help
    if not ASIDE.search(line[m.end():]):
        add(m.group("n"), kind, "")
    return True


CLOSING = re.compile(r"\s*[A-Z][a-z]+(?: [a-z]+)*(?:\.+|!+|…)")             # "Aborting." right after a list


def _below(lines, i):
    """A list with one name per line: ([(name, its line)], where it ends)."""
    out, start, indented = [], i, False
    while i < len(lines) and i < start + 60:
        line = lines[i].rstrip()
        if not line.strip():
            if out or i > start:
                break
            i += 1
            continue
        if out and (indented and not line[0].isspace() or CLOSING.fullmatch(line)):
            break
        indented = indented or not out and line[0].isspace()
        m = ITEM.match(line)
        if m:
            if not HAVE.match(re.sub(r"^\s*(?:\.{2,}|[-:=>\[(]+)\s*", "", m.group("r"))) and _name(m.group("n"), ""):
                out.append((m.group("n"), line))
        else:
            more = _list(line)
            if not more:
                break
            out += [(n, "") for n in more]
        i += 1
    return out, i


# ---------------------------------------------------------------- what the package system knows
@dataclass
class Item:
    """A package that can be installed. level: recommended | optional | printed"""
    package: str
    level: str = "printed"
    text: str = ""
    size: int = 0
    wanted: str = ""         # the name the program asked for


PACKAGE = re.compile(r"[a-z0-9][a-z0-9+.-]+")
BINS = ("/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin", "/sbin", "/bin", "/usr/games")


def size_text(n):
    return f"{n / 1e6:.0f} MB" if n >= 9.5e6 else f"{n / 1e6:.1f} MB" if n >= 1e5 else f"{max(1, round(n / 1e3))} kB" if n else ""


def _run(argv, timeout=25):
    """(exit code, stdout, stderr) of a program that only reads."""
    env = dict(os.environ, **PARSE_ENV)
    env.pop("COMMAND_NOT_FOUND_INSTALL_PROMPT", None)        # it would wait for an answer
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, errors="replace", encoding="utf-8",
                           env=env, stdin=subprocess.DEVNULL, cwd="/")
        return r.returncode, r.stdout, r.stderr
    except (OSError, subprocess.TimeoutExpired):
        return 127, "", ""


THINGS = {"bluetooth", "wifi", "wi-fi", "network", "internet", "display", "screen", "camera", "webcam", "audio", "sound", "microphone", "battery", "gps", "server",
          "device", "printer", "keyboard", "mouse", "touchscreen", "monitor", "interface", "adapter", "host", "update", "service"}


class Packages:
    """Reads dpkg and apt. Everything here may take a second: call it in a worker thread only."""
    STATUS = "/var/lib/dpkg/status"
    LISTS = "/var/lib/apt/lists"
    HELPERS = ("/usr/lib/command-not-found", "/usr/share/command-not-found/command-not-found")

    def __init__(self, run=_run, which=None):
        self.run = run
        self.which = which or self._which
        self._stamp, self._memo = None, {}
        self.fresh = set()                           # installed from here since Tapdeck started

    @staticmethod
    def _which(name):
        path = os.environ.get("PATH", "").split(os.pathsep) + [os.path.expanduser("~/.local/bin"), *BINS]
        return shutil.which(name, path=os.pathsep.join(path))

    def _once(self, key, fn):
        """fn()'s answer, kept until something is installed or the package lists are refreshed."""
        stamp = []
        for p in (self.STATUS, self.LISTS):
            try:
                stamp.append(os.stat(p).st_mtime_ns)
            except OSError:
                stamp.append(0)
        if stamp != self._stamp:
            self._stamp, self._memo = stamp, {}
        memo = self._memo
        if key not in memo:
            memo[key] = fn()
        return memo[key]

    def forget(self):
        self._stamp = None

    # ---------------- dpkg
    def installed(self):
        """Names of the installed packages and of what they provide."""
        def read():
            names = set()
            for line in self.run(["dpkg-query", "-W", "-f", "${db:Status-Abbrev}|${Package}|${Provides}\n"])[1].splitlines():
                state, _, rest = line.partition("|")
                if state[1:2] == "i":
                    name, _, gives = rest.partition("|")
                    names.add(name)
                    names.update(x.split()[0].split(":")[0] for x in gives.split(",") if x.strip())
            return names
        return self._once("installed", read)

    def owner(self, path):
        """The package a file belongs to, or None."""
        def read():
            tries = []
            for p in (path, os.path.realpath(path)):        # behind /etc/alternatives lies the real one
                for q in (p, p[4:] if p.startswith("/usr/") else "/usr" + p):      # /bin is /usr/bin
                    if q not in tries:
                        tries.append(q)
            for p in tries:
                for line in self.run(["dpkg", "-S", p])[1].splitlines():
                    who, sep, what = line.partition(": ")
                    if sep and what.strip() == p and not line.startswith("diversion "):
                        return who.split(",")[0].split(":")[0].strip()
            return None
        return self._once(("owner", path), read)

    # ---------------- apt
    def details(self, names):
        """{package: Item} for those that are in the package lists."""
        names = sorted({n for n in names if PACKAGE.fullmatch(n)})
        new = [n for n in names if self._once(("has", n), lambda: "?") == "?"]
        if new:
            found = {}
            for part in self.run(["apt-cache", "show", "--no-all-versions", *new])[1].split("\n\n"):
                f = dict(re.findall(r"^([A-Za-z-]+): (.*)$", part, re.M))
                # no Filename: only known because it was installed once, nobody offers it
                if f.get("Package") and f.get("Filename") and f["Package"] not in found:
                    text = f.get("Description-en") or f.get("Description") or ""
                    found[f["Package"]] = Item(f["Package"], text=text.strip(), size=int(f.get("Size") or 0))
            for n in new:
                self._memo[("has", n)] = found.get(n)
        memo = self._memo
        return {n: memo[("has", n)] for n in names if isinstance(memo.get(("has", n)), Item)}

    def providers(self, name):
        """Packages that provide this virtual one."""
        def read():
            out = self.run(["apt-cache", "showpkg", name])[1].partition("Reverse Provides:")[2]
            return [line.split()[0] for line in out.splitlines() if line.strip()]
        return self._once(("virtual", name), read) if PACKAGE.fullmatch(name) else []

    def by_command(self, name):
        """The package that has exactly this command, or None."""
        return self._once(("command", name), lambda: self._by_command(name))

    def _by_command(self, name):
        helper = next((h for h in self.HELPERS if os.path.exists(h)), None) if self.run is _run else self.HELPERS[0]
        found = []
        if helper:
            _, out, err = self.run([helper, "--no-failure-msg", name])
            text = plain(out + "\n" + err)
            # "Command 'lss' not found, did you mean: …" is the other answer
            if re.search(rf"^Command '{re.escape(name)}' not found, but can be installed with", text, re.M):
                found = re.findall(r"\bapt(?:-get)? install ([a-z0-9][a-z0-9+.-]+)", text)
        if not found:
            found = self._by_file(rf"^/?(usr/)?(local/)?(s?bin|games)/{re.escape(name)}$")
        return name if name in found else found[0] if found else None

    def _by_file(self, pattern):
        if not self.which("apt-file"):
            return []
        out = self.run(["apt-file", "search", "--regexp", pattern], 60)[1]
        return list(dict.fromkeys(line.split(":")[0] for line in out.splitlines() if ": " in line))

    # ---------------- questions
    def present(self, want):
        """It is here already (what the program says is about something else then)."""
        n = want.name
        if want.kind == "module":
            code = "import importlib.util as u,sys; sys.exit(0 if u.find_spec(sys.argv[1]) else 1)"
            return self._once(("module", n), lambda: self.run(["/usr/bin/python3", "-c", code, n])[0] == 0)
        if want.kind == "library":
            return self._once(("library", n), lambda: f"\t{n} " in self.run(["/sbin/ldconfig", "-p"])[1])
        return bool(self.which(n) or self.which(n.lower())) or n.lower() in self.installed()

    def package_for(self, want, exact=False):
        """The package that brings it, or None."""
        n = want.name
        if want.kind == "module":
            low = n.lower().replace("_", "-")
            guess = [f"python3-{low}", *([low] if low.startswith("python3-") else [])]
            return next(iter(self.details(guess)), None) or next(iter(
                x for x in self._by_file(rf"^/?usr/lib/python3/dist-packages/{re.escape(n)}(/__init__)?\.py$")), None)
        if want.kind == "library":
            # Debian's naming rule: libfoo.so.1 is in libfoo1, libfoo2.so.1 in libfoo2-1
            m = re.fullmatch(r"(.+?)\.so\.?([\d.]*)", n)
            base, num = (m.group(1).lower().replace("_", "-"), m.group(2)) if m else (n, "")
            guess = base + ("-" if base[-1:].isdigit() and num else "") + num
            have = self.details([guess, guess + "t64"])
            return next(iter(have), None) or next(iter(self._by_file(rf"/{re.escape(n)}$")), None)
        if want.kind == "exact":                 # "Bluetooth is not available": hardly ever a program of that name
            return None if n.lower() in THINGS else self.by_command(n)
        same = [x for x in dict.fromkeys((n, n.lower())) if PACKAGE.fullmatch(x)]
        if want.kind == "package" and not exact:
            return next((x for x in same if x in self.details(same)), None) or self.by_command(n)
        for x in dict.fromkeys((n, n.lower())):
            pkg = self.by_command(x)
            if pkg:
                return pkg
        if exact or want.kind in ("typed", "exact"):
            return None
        return next((x for x in same if x in self.details(same)), None)

    def resolve(self, wants, shell=False):
        """([Item], [Want without a package]) of what is really missing. shell=True: read from a plain shell,
        where anything can be printed: only commands that a package has under exactly this name."""
        items, unknown = {}, []
        for w in wants:
            if (shell and w.kind not in ("typed", "program")) or self.present(w):
                continue
            pkg = self.package_for(w, exact=shell)
            info = self.details([pkg]).get(pkg) if pkg else None
            if info and pkg not in self.installed():
                items.setdefault(pkg, Item(pkg, "printed", info.text, info.size, w.name))
            elif not info and w.kind in ("program", "package"):
                unknown.append(w)
        return list(items.values()), unknown

    def extras(self, app):
        """[Item] for what the package of this app recommends and suggests and is not installed."""
        path = program_file(app, self.which)
        pkg = self.owner(path) if path else None
        return self._once(("extras", pkg), lambda: self._extras(pkg)) if pkg else []

    def _extras(self, pkg):
        out = self.run(["dpkg-query", "-W", "-f", "${Recommends}\n${Suggests}\n", pkg])[1].split("\n")
        have, groups = self.installed(), []
        for level, line in zip(("recommended", "optional"), out):
            for part in filter(None, (x.strip() for x in line.split(","))):
                names = [re.split(r"[\s(:\[<]", x.strip())[0] for x in part.split("|")]
                if not any(n in have for n in names):
                    groups.append((level, names))
        info = self.details([n for _, names in groups for n in names])
        items = {}
        for level, names in groups:
            # the first alternative that exists; a virtual package stands for the ones that provide it
            pick = next((n for n in names if n in info), None)
            if pick is None:
                offers = [x for n in names for x in self.providers(n)]
                info.update(self.details(offers))
                pick = next((x for x in offers if x in info), None)
            if pick and pick not in items and pick not in have:
                items[pick] = Item(pick, level, info[pick].text, info[pick].size)
        return list(items.values())


def program_file(app, which=shutil.which):
    """The file that a menu entry really starts, or None. `python3 /usr/share/x/x.py` is x.py, not Python."""
    first, prog = app.start()
    if not prog:
        return None
    words = catalog.split_command(re.sub(r"[;&|]+", " ", app.command()))
    if len(words) >= 3 and words[1] == "-c":
        words = catalog.split_command(re.sub(r"[;&|]+", " ", words[2]))
    if prog in words:
        for w in words[words.index(prog) + 1:]:
            if w.startswith("/") and os.path.isfile(w):
                return w
    if "/" in prog and not os.path.isabs(prog):
        cd = re.search(r"cd\s+(\S+)", first)
        prog = os.path.normpath(os.path.join(cd.group(1).strip("\"'"), prog)) if cd else prog
    return which(prog)


# ---------------------------------------------------------------- installing
# The install itself runs in the background, outside of the desktop's session, and writes to a file; what Tapdeck
# shows is only a look at that file. So nothing stops dpkg halfway when Tapdeck is closed or you log out meanwhile.
# install.pid is for the Tapdeck that starts next (updater.installing).
SCRIPT = r"""
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l APT_LISTCHANGES_FRONTEND=none UCF_FORCE_CONFFOLD=1
export LC_ALL=C.UTF-8 LANG=C.UTF-8
O="-o APT::Status-Fd=1 -o DPkg::Lock::Timeout=300 -o Acquire::Retries=3 -o Dpkg::Use-Pty=0 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"
HOW="@HOW@"
D=${TAPDECK_RUN_DIR:-/run/tapdeck}
mkdir -p "$D" && chmod 755 "$D" && L=$(mktemp "$D/install.XXXXXX") || exit 1
export O HOW D L
trap '' HUP
@LEAVE_SESSION@
steps() {
    echo $$ > "$D/install.pid"; chmod 644 "$D/install.pid"
    trap '[ "$(cat "$D/install.pid" 2>/dev/null)" != $$ ] || rm -f "$D/install.pid"' EXIT
    apt-get $O $HOW -y install "$@" && return 0
    rc=$?
    # the package lists are older than what the servers have now: fetch them once, then try again
    grep -qiE 'unable to locate package|no installation candidate|404 +not found' "$L" || return $rc
    echo "@@REFRESH"
    # (one broken extra source is an error here, although all the others were refreshed: try again in any case)
    apt-get $O update && echo "@@TRY 2"
    apt-get $O $HOW -y install "$@"
}
# all of these become the next one: it stays the process that this script waits for
work() { exec setsid $SCOPE bash -c "$(declare -f steps)"'; steps "$@"' tapdeck-install "$@"; }
work @PACKAGES@ </dev/null >"$L" 2>&1 &
tail -n +1 -f --pid=$! "$L"
wait $!; rc=$?
rm -f "$L"
exit $rc
""".replace("@LEAVE_SESSION@", LEAVE_SESSION)


def install_script(packages, how="--no-remove"):
    """how: one more option for apt-get. --no-remove: adding a program must never take another one away."""
    bad = [p for p in packages if not re.fullmatch(PACKAGE.pattern + "(:[a-z0-9]+)?", p)]        # name or name:arm64
    if bad or not packages:
        raise ValueError(f"not a package name: {bad}")
    return SCRIPT.replace("@HOW@", how).replace("@PACKAGES@", " ".join(packages))


class InstallJob:
    """One install: feed(line) reads what the script prints, the page shows the fields."""

    def __init__(self, packages):
        self.packages, self.state = list(packages), "running"        # running | done | failed
        self.part, self.text, self.log = 0.0, "Starting…", []
        self.why, self.gone = "", []                                  # failed: what to tell; names nobody offers

    def feed(self, line):
        m = re.match(r"(dl|pm)status:[^:]*:([\d.]+):(.*)", line)
        if m:                                        # downloading is the first half, installing the second
            self.part = float(m.group(2)) / 200 + (0.5 if m.group(1) == "pm" else 0)
            self.text = m.group(3)
        elif line == "@@REFRESH":
            self.part, self.text = 0.0, "Refreshing the package lists…"
        self.log.append(line)

    def end(self, rc):
        from .updater import explain
        self.state = "done" if rc == 0 else "failed"
        if rc == 0:
            return
        start = max((i for i, x in enumerate(self.log) if x.startswith("@@TRY")), default=0)
        last = "\n".join(self.log[start:])
        self.gone = re.findall(r"Unable to locate package (\S+)|Package '?([\w.+-]+)'? has no installation candidate", last)
        self.gone = sorted({a or b for a, b in self.gone} & set(self.packages))
        if self.gone:
            self.why = f"{', '.join(self.gone)}: not in the package lists of this system. Take the tick away and try again."
        elif "remove is disabled" in last:
            self.why = "This would remove other programs, so nothing was changed. Update the system first, then try again."
        else:
            errors = [x for x in self.log if x.startswith(("E:", "sudo:"))]
            self.why = explain(self.log)[1] or (errors[-1] if errors else (self.log or ["It did not work."])[-1])
