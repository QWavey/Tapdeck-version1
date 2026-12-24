"""How many pictures a second the screen makes. Xorg desktops (xrandr); on PocketTerm OS its own ptos-hz, which also knows the power modes."""
import os
import re
import shutil

from .privileged import run_user


def parse(text):
    """{"output", "size", "now", "rates"} of the main screen (or the first one), None when there is nothing to choose"""
    found, out, main = [], None, False
    for line in text.splitlines():
        head = re.match(r"(\S+) connected( primary)?", line)
        if head or not line[:1].isspace():
            out, main = (head.group(1), bool(head.group(2))) if head else (None, False)
        elif out and "*" in line:
            size, rest = line.split(None, 1)
            rates = {}
            for m in re.finditer(r"(\d+\.\d+)([*+ ]*)", rest):
                rates[m.group(1)] = rates.get(m.group(1), False) or "*" in m.group(2)
            now = next((r for r, on in rates.items() if on), None)
            if now:
                found.append((main, {"output": out, "size": size, "now": now, "rates": sorted(rates, key=float)}))
    found.sort(key=lambda f: not f[0])
    # 59.94 beside 60.00 and the like are no choice for people: one of each whole number, the one in use first
    for _, f in found[:1]:
        seen = {}
        for r in sorted(f["rates"], key=lambda r: r != f["now"]):
            seen.setdefault(round(float(r)), r)
        f["rates"] = [seen[n] for n in sorted(seen)]
        return f if len(f["rates"]) > 1 else None
    return None


def status():
    if os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return None                      # (what xrandr shows there is not the real screen)
    rc, out = run_user(["xrandr", "--query"])
    return parse(out) if rc == 0 else None


def choose(d, rate):
    """(ok, message)"""
    if shutil.which("ptos-hz"):
        rc, out = run_user(["ptos-hz", str(round(float(rate)))])
    else:
        rc, out = run_user(["xrandr", "--output", d["output"], "--mode", d["size"], "--rate", str(rate)])
    return rc == 0, out
