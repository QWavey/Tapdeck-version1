"""'What's new' after an update: short lines from CHANGELOG.md for every version since the last one seen."""
import os
import re

from .selfupdate import parse_version

CHANGELOG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "CHANGELOG.md")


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
    cuts = [m.start() for m in re.finditer(r": | \(|, and |; |, with ", t) if m.start() >= 14]
    if cuts and len(t) > 40:
        t = t[:cuts[0]]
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


def notes_since(last, current, path=CHANGELOG, limit=10):
    """Short lines for versions newer than `last` up to `current`, newest first."""
    try:
        with open(path, encoding="utf-8") as fh:
            secs = sections(fh.read())
    except OSError:
        return []
    lo, hi = parse_version(last), parse_version(current)
    items = []
    for v in sorted(secs, key=parse_version, reverse=True):
        if lo < parse_version(v) <= hi:
            items += [short(l) for l in secs[v]]
    if len(items) > limit:
        return items[:limit - 1] + [f"…and {len(items) - limit + 1} more small changes"]
    return items
