"""'What's new' after an update: short lines from CHANGELOG.md for every version since the last one seen."""
import os
import re

from .selfupdate import parse_version

CHANGELOG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "CHANGELOG.md")


LOGIN = "log out and in once"


def _rank(line):
    """What you have to do comes first, then what is new, then what is better, then what was broken."""
    t = re.sub(r"^[-*]\s+", "", line.strip())
    return 0 if LOGIN in t else 3 if t.startswith("Fixed") else 2 if t.startswith(("Improved", "Changed")) else 1


def _for_here(line, phone):
    """Leave out what is only for the other kind of device: "Added: phones: …"."""
    m = re.match(r"[-*]\s+(?:\w+: )?(phones|PocketTerm OS|PCs): ", line.strip())
    return not m or (m[1] == "PCs") != phone


def short(line, limit=110):
    """One changelog bullet as a short line: the bold title if there is one, else the first sentence."""
    t = re.sub(r"^[-*]\s+", "", line.strip())
    m = re.match(r"\*\*(.+?)\*\*", t)
    if m:
        t = m.group(1)
    else:
        t = re.split(r"(?<=[a-z0-9)])[.;](\s|$)", t, maxsplit=1)[0]
    t = re.sub(r"[`*]", "", t).strip().rstrip(":")
    # keep the headline: stop at the first explanation (": ", " (", ", and ", "; ") after the opening words
    # ("Fixed: terminal: lines …": what it is about is no headline yet)
    about = re.match(r"(?:\w+: )?(?:[\w-]+ ?){1,3}: ", t)
    start = max(14, about.end() if about else 0)
    cuts = [m.start() for m in re.finditer(r": | \(|, and |; |, with ", t) if m.start() >= start]
    if cuts and len(t) > 40:
        t = t[:cuts[0]]
    if LOGIN in line and LOGIN not in t:
        room = limit - len(LOGIN) - 4
        t = (t if len(t) <= room else t[:room].rsplit(" ", 1)[0] + "…") + f" ({LOGIN})"          # (the one thing that you have to do yourself)
    if len(t) <= limit:
        return t
    cut = t[:limit - 1]
    return (cut[:cut.rfind(" ")] if " " in cut[20:] else cut).rstrip(" ,;") + "…"   # end on a whole word


def sections(text):
    """{version: [bullet lines]} from a changelog with '## x.y.z' headings."""
    out, cur = {}, None
    for line in text.splitlines():
        h = re.match(r"##\s+v?(\d+\.\d+(?:\.\d+)?)", line)
        if h:
            cur = h.group(1)
            out[cur] = []
        elif cur and line.lstrip().startswith(("- ", "* ")):
            out[cur].append(line)
    return out


def notes_since(last, current, path=CHANGELOG, limit=10, phone=False):
    """Short lines for versions newer than `last` up to `current`: the most important first, of those the newest."""
    try:
        with open(path, encoding="utf-8") as fh:
            secs = sections(fh.read())
    except OSError:
        return []
    lo, hi = parse_version(last), parse_version(current)
    items = []
    for v in sorted(secs, key=parse_version, reverse=True):
        if lo < parse_version(v) <= hi:
            items += [l for l in secs[v] if _for_here(l, phone)]
    items = list(dict.fromkeys(short(l) for l in sorted(items, key=_rank)))
    if len(items) > limit:
        return items[:limit - 1] + [f"…and {len(items) - limit + 1} more small changes"]
    return items
