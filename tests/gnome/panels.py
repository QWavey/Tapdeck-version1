"""bars.py with a real XFCE or Plasma panel (under Xvfb): hidden while Tapdeck's process lives, back
after it was killed. python3 tests/gnome/panels.py XFCE|KDE, inside dbus-run-session."""
import os
import signal
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DESKTOP = sys.argv[1]
os.environ.update(XDG_CURRENT_DESKTOP=DESKTOP, PYTHONPATH=ROOT)
sys.path.insert(0, ROOT)
from tapdeck import bars  # noqa: E402
from tapdeck.privileged import run_user  # noqa: E402


def setting():
    if DESKTOP == "XFCE":
        return run_user(["xfconf-query", "-c", "xfce4-panel", "-p", "/panels/panel-1/autohide-behavior"])[1]
    return run_user(bars._plasma() + ["panels().forEach(p => print(p.id + '=' + p.hiding + ';'))"])[1]


def wait(test, seconds):
    end = time.monotonic() + seconds
    while not test() and time.monotonic() < end:
        time.sleep(0.5)
    return test()


shell = subprocess.Popen(["xfce4-panel"] if DESKTOP == "XFCE" else ["plasmashell", "--no-respawn"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
if not wait(lambda: bars.plan()[0], 90):
    sys.exit(f"no {DESKTOP} panel came up: {setting()!r}")
before = setting()
print("before:", before, "\n  take over:", *bars.plan()[0], "\n  restore:", *bars.plan()[1])
deck = subprocess.Popen([sys.executable, "-c", "import time\nfrom tapdeck import bars\nprint(bars.take_over(), flush=True)\n"
                         "time.sleep(600)"], stdout=subprocess.PIPE, text=True)
assert deck.stdout.readline().strip() == "True"
time.sleep(2)
hidden = setting()
print("with Tapdeck:", hidden)
subprocess.run(["import", "-window", "root", os.path.join(os.environ["OUT"], DESKTOP + "-hidden.png")])
deck.send_signal(signal.SIGKILL)
deck.wait()
gone = wait(lambda: not os.path.exists(bars._paths()[0]), 20)
time.sleep(2)
after = setting()
print("killed:", after)
subprocess.run(["import", "-window", "root", os.path.join(os.environ["OUT"], DESKTOP + "-back.png")])
shell.kill()
if DESKTOP == "XFCE":           # "never set" and 0 are the same to the panel
    before = before if before.isdigit() else "0"
assert hidden in ("2",) or "autohide" in hidden, hidden
assert gone and after == before, (before, after)
print(DESKTOP, "fine")
