"""Presses, drags, types and turns the window at random, in preview mode, and tells every error with what led to it.

    python3 tests/monkey.py [SEED] [SECONDS] [640x480]        (a phone: XDG_CURRENT_DESKTOP=PTOS and 411x904)

Not part of the tests: what it does differs. Let it run as a user with nothing to lose (nobody), in a virtual screen: it presses Delete too."""
import argparse
import faulthandler
import os
import random
import re
import sys
import tempfile
import time
import tkinter as tk
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests  # noqa: E402,F401  (a hidden desktop on Windows)
from tapdeck import launchers, settings  # noqa: E402
from tapdeck.app import Tapdeck  # noqa: E402

KEYS = ["Up", "Down", "Left", "Right", "Return", "Escape", "BackSpace", "Tab", "space", "Prior", "Next", "a", "w", "1", "slash", "Delete", "Home", "End",
        "Shift-Return", "Control-Return", "Shift-Escape", "Control-Shift-M", "Control-Shift-F"]


again = os.execv
os.execv = lambda path, args: (print("(it wanted to start again)", flush=True), os._exit(0))      # "Restart Tapdeck": this process would be gone


faulthandler.enable()


class Monkey:
    def __init__(self, seed, size):
        self.rnd, self.size, self.did, self.seen, self.slow = random.Random(seed), size, [], {}, []
        self.root = tk.Tk()
        self.root.report_callback_exception = self.error
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.app.s.set("welcomed", True)
        if self.app.phone and os.name == "posix":      # (the preview leaves that out)
            from tapdeck import anim, smooth
            self.app.smooth = smooth.switch_on(self.root)
            anim.FRAME_MS = 6 if self.app.smooth else anim.FRAME_MS
            print("smooth:", self.app.smooth, flush=True)
        self.root.geometry(f"{size}+0+0")
        self.pump(1)
        self.app.close_overlay()
        self.log = open(os.path.join(tempfile.gettempdir(), f"monkey-{os.getpid()}.txt"), "w", encoding="utf-8")     # (what it did, also after a crash)

    def pump(self, secs):
        self.root.after(max(1, int(secs * 1000)), self.root.quit)
        self.root.mainloop()

    def error(self, kind, exc, tb):
        where = traceback.extract_tb(tb)[-1]
        key = f"{kind.__name__}: {re.sub(r'[0-9]+', 'N', str(exc))[:90]} in {where.name}"
        if key not in self.seen:
            self.seen[key] = 0
            print("\n===== " + key + "\n" + "".join(traceback.format_exception(kind, exc, tb)[-7:]) + "after: " + " | ".join(self.did[-9:]), flush=True)
        self.seen[key] += 1

    def widgets(self):
        out, todo = [], [self.root]
        while todo:
            w = todo.pop()
            for c in w.winfo_children():
                if c.winfo_ismapped():
                    todo.append(c)
                    x, y = c.winfo_rootx() + c.winfo_width() // 2, c.winfo_rooty() + c.winfo_height() // 2
                    if (callable(getattr(c, "command", None)) or isinstance(c, (tk.Entry, tk.Text))) and self.root.winfo_containing(x, y) is c:
                        out.append(c)
        return out

    def event(self, w, name, x, y, **kw):
        if w.winfo_exists():
            w.event_generate(name, x=x, y=y, rootx=w.winfo_rootx() + x, rooty=w.winfo_rooty() + y, **kw)

    def name(self, w):
        return f"{type(w).__name__} {str(getattr(w, 'title', '') or getattr(w, 'text', ''))[:24]!r}" if not isinstance(w, (tk.Tk, tk.Text)) else type(w).__name__

    def tap(self, hold=0.0):
        found = self.widgets()
        if not found:
            return self.key()
        w = self.rnd.choice(found)
        x, y = w.winfo_width() // 2, w.winfo_height() // 2
        self.did.append(("hold " if hold else "tap ") + self.name(w))
        self.event(w, "<ButtonPress-1>", x, y)
        self.pump(hold or 0.02)
        self.event(w, "<ButtonRelease-1>", x, y)

    def drag(self):
        r, rnd = self.root, self.rnd
        w, h = r.winfo_width(), r.winfo_height()
        x, y = rnd.choice([rnd.randrange(w), 2, w - 3]), rnd.choice([rnd.randrange(h), 5, h - 5])
        x2, y2 = rnd.choice([(x, rnd.randrange(h)), (rnd.randrange(w), y), (rnd.randrange(w), rnd.randrange(h))])
        at = r.winfo_containing(r.winfo_rootx() + x, r.winfo_rooty() + y)
        if at is None:
            return
        self.did.append(f"drag {x},{y} to {x2},{y2} on {self.name(at)}")
        dx, dy = r.winfo_rootx() - at.winfo_rootx(), r.winfo_rooty() - at.winfo_rooty()
        self.event(at, "<ButtonPress-1>", x + dx, y + dy)
        if rnd.random() < .25:
            self.pump(.55)
        for i in range(1, 6):
            self.pump(.012)
            self.event(at, "<B1-Motion>", x + (x2 - x) * i // 5 + dx, y + (y2 - y) * i // 5 + dy, state=0x100)
        self.event(at, "<ButtonRelease-1>", x2 + dx, y2 + dy, state=0x100)

    def key(self):
        k = self.rnd.choice(KEYS)
        self.did.append("key " + k)
        w = self.root.focus_get() or self.root
        w.event_generate(f"<{k[:k.rfind('-') + 1]}KeyPress-{k[k.rfind('-') + 1:]}>")
        if w.winfo_exists():
            w.event_generate(f"<KeyRelease-{k[k.rfind('-') + 1:]}>")

    def turn(self):
        a, b = sorted(map(int, self.size.split("x")))
        size = self.rnd.choice([self.size, f"{b}x{a}", f"{a}x{b}", "800x480"])
        self.did.append("size " + size)
        self.root.geometry(size + "+0+0")

    def look(self):
        a = self.app
        self.did.append("look " + a.s["launcher"])
        a.s.set("launcher", self.rnd.choice(["tiles", *launchers.WALLS]))
        a.s.set("theme", self.rnd.choice(list(settings.THEMES)))
        a.s.set("navigation", self.rnd.choice(["auto", "line", "buttons", "bar"]))
        a.build()
        a.go("home", reset=True, direction=0)

    def page(self):
        name = self.rnd.choice([n[5:] for n in dir(self.app) if n.startswith("page_") and n[5:] in ("home", "system", "search", "wifi", "bluetooth", "files", "terminal", "apps",
                                "display", "look", "sys_look", "update", "monitor", "startup", "about", "sound", "packages", "forms")] or ["home"])
        self.did.append("go " + name)
        self.app.go(name)

    def run(self, secs):
        end, n = time.monotonic() + secs, 0
        what = [(self.tap, 60), (lambda: self.tap(.7), 6), (self.drag, 18), (self.key, 18), (self.turn, 1), (self.look, 1), (self.page, 6)]
        while time.monotonic() < end:
            self.log.write("\n".join(self.did[-1:]) + "\n")
            self.log.flush()
            t = time.monotonic()
            faulthandler.dump_traceback_later(15, exit=True)       # it hangs: where?
            try:
                self.rnd.choices([f for f, _ in what], [k for _, k in what])[0]()
                self.pump(self.rnd.choice([.01, .03, .15]))
            except tk.TclError as exc:
                if "destroyed" in str(exc) and not self.alive():
                    print("(it was closed after: " + " | ".join(self.did[-3:]) + ")", flush=True)
                    break
                self.error(type(exc), exc, exc.__traceback__)
            except Exception as exc:
                self.error(type(exc), exc, exc.__traceback__)
            took, n = time.monotonic() - t, n + 1
            if took > 2.2:
                self.slow.append((round(took, 1), self.did[-1]))
        faulthandler.cancel_dump_traceback_later()
        print(f"\n{n} steps, {len(self.seen)} kinds of errors {dict(self.seen)}; slow: {sorted(self.slow, reverse=True)[:6]}", flush=True)
        return end - time.monotonic()

    def alive(self):
        try:
            return bool(self.root.winfo_exists())
        except tk.TclError:
            return False


if __name__ == "__main__":
    arg = sys.argv[1:] + ["1", "40", "640x480"][len(sys.argv) - 1:]
    os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="tapdeck-monkey-")
    left = Monkey(int(arg[0]), arg[2]).run(float(arg[1]))
    if left > 8:                                 # (Quit was pressed: go on with a new one)
        again(sys.executable, [sys.executable, "-W", "ignore", __file__, str(int(arg[0]) + 1000), str(int(left)), arg[2]])
    os._exit(0)
