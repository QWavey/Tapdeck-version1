"""Runs every test in parallel, the slow ones first, each group in its own process.
    python tests/run_all.py [-j N] [name-part ...]
Exit code 0 only when everything passed. How long each test takes is remembered between runs."""
import argparse
import ast
import concurrent.futures
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TIMES = os.path.join(tempfile.gettempdir(), "tapdeck-test-times.json")


def units(parts):
    """Test classes; the methods of the slow UI classes one by one."""
    out = []
    for path in sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py"))):
        mod = "tests." + os.path.basename(path)[:-3]
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        single = "ui_taps" in mod or "sound_keys" in mod
        for c in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
            tests = [f.name for f in c.body if isinstance(f, ast.FunctionDef) and f.name.startswith("test")]
            if tests:
                alone = single or c.name in ("CoverTests", "WindowTests", "GuideTests", "TogetherTests", "SheetTests", "WindowBugTests")
                out += [f"{mod}.{c.name}.{t}" for t in tests] if alone else [f"{mod}.{c.name}"]
    return [u for u in out if not parts or any(p in u for p in parts)]


def run(unit):
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable, "-m", "unittest", unit], cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=600)
        rc, out = r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:
        rc, out = 124, f"TIMEOUT after 600 s\n{e.stdout or ''}{e.stderr or ''}"
    return unit, rc, out, time.time() - t0


def main():
    sys.stdout.reconfigure(errors="replace")      # Windows: not every character of a report can be printed
    if os.name == "nt":                           # whoever works or plays on this PC goes first (children inherit it)
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), 0x40)
    ap = argparse.ArgumentParser()
    ap.add_argument("-j", type=int, default=max(2, min(10, (os.cpu_count() or 2) // 2)))
    ap.add_argument("-x", default="", help="leave out tests whose name contains one of these (a,b)")
    ap.add_argument("parts", nargs="*")
    a = ap.parse_args()
    try:
        with open(TIMES, encoding="utf-8") as fh:
            times = json.load(fh)
    except (OSError, ValueError):
        times = {}
    todo = sorted([u for u in units(a.parts) if not any(x in u for x in a.x.split(",") if x)], key=lambda u: -times.get(u, 5))
    t0, ran, skipped, bad = time.time(), 0, 0, []
    with concurrent.futures.ThreadPoolExecutor(a.j) as ex:
        # (as they end: a failure shows up at once, not after the slowest one)
        for job in concurrent.futures.as_completed([ex.submit(run, u) for u in todo]):
            unit, rc, out, took = job.result()
            times[unit] = round(took, 1)
            ran += sum(int(n) for n in re.findall(r"^Ran (\d+) test", out, re.M))
            skipped += sum(int(n) for n in re.findall(r"skipped=(\d+)", out))
            if rc not in (0, 5):                  # 5: everything in it was skipped
                bad.append(unit)
                print(f"\n===== {unit} (exit {rc})\n{out[-4000:]}", flush=True)
    with open(TIMES, "w", encoding="utf-8") as fh:
        json.dump(times, fh)
    slow = sorted(((times[u], u.split(".", 1)[1]) for u in todo), reverse=True)[:4]
    print(f"{ran} tests, {skipped} skipped, {len(bad)} failed parts, {time.time() - t0:.0f} s; slowest: "
          + ", ".join(f"{n} {t:.0f}s" for t, n in slow))
    return 1 if bad or not ran else 0


if __name__ == "__main__":
    sys.exit(main())
