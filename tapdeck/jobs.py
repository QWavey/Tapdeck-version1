"""What works in the background, for the quick settings: "Installing Windows, 12 %". Whoever does something long writes a small file, over and over:
{"title": "Installing Windows", "say": "Unpacking", "done": 12, "app": "ptos-windows"}, at the end one with "end": "done" or "failed" (and "why").
On PocketTerm OS: /run/ptos-*.json (what root does) and $XDG_RUNTIME_DIR/ptos-*.json. By hand: ptos-progress"""
import glob
import json
import os
import time

SILENT = 90                                      # s without a word: it was cut off
PAGES = {"ptos-windows.json": "ptos-windows", "ptos-windows-file.json": "ptos-windows", "ptos-tools.json": "ptos-tools"}


def places():
    own = os.environ.get("XDG_RUNTIME_DIR")
    return ["/run"] + ([own] if own else [])


def read(now=None, where=None):
    """{file: {title, say, done: 0..100 or None, app, end, why}}, only what somebody has written to a moment ago"""
    now, out = time.time() if now is None else now, {}
    for place in where or places():
        for f in sorted(glob.glob(os.path.join(place, "ptos-*.json"))):
            try:
                if not -5 < now - os.stat(f).st_mtime < SILENT:
                    continue
                with open(f, encoding="utf-8") as fh:
                    d = json.loads(fh.read(20000))
            except (OSError, ValueError):
                continue
            if not isinstance(d, dict):
                continue
            word = lambda k, d=d: " ".join(str(d.get(k) or "").split())[:200]
            done = d.get("done")
            if not (word("title") or word("end")):
                continue
            app = word("app") or PAGES.get(os.path.basename(f), "")
            out[f] = {"title": word("title"), "say": word("say"), "done": min(100, max(0, done)) if isinstance(done, (int, float)) and not isinstance(done, bool) else None,
                      "app": app if app.startswith("ptos-") and app.replace("-", "").isalnum() else "", "end": word("end"), "why": word("why")}
    return out


def running(**how):
    return [j for j in read(**how).values() if not j["end"]]


class Watch:
    """Tells once when something has ended that was running before"""

    def __init__(self):
        self.titles = {}

    def look(self, jobs):
        """[(text, good)]"""
        said = []
        for f, j in jobs.items():
            if not j["end"]:
                self.titles[f] = j["title"]
            elif f in self.titles:
                title, good = self.titles.pop(f), j["end"] == "done"
                said.append((f"{title}: done" if good else f"{title}: " + (j["why"] or "it ended too early"), good))
        for f in [f for f in self.titles if f not in jobs]:
            del self.titles[f]
        return said
