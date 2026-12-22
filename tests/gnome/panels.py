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


def picture(name):
    path = os.path.join(os.environ["OUT"], f"{DESKTOP}-{name}.png")
    subprocess.run(["import", "-window", "root", path])
    return path


def differ(a, b):
    """Number of pixels that are clearly different."""
    out = subprocess.run(["compare", "-metric", "AE", "-fuzz", "10%", a, b, "null:"], capture_output=True, text=True)
    return int(float(out.stderr.split()[0]))


def spawn(argv, **env):
    log = open(os.path.join(os.environ["OUT"], f"{DESKTOP}-{argv[0]}.log"), "w")
    return subprocess.Popen(argv, stdout=log, stderr=log, env=dict(os.environ, **env))


if DESKTOP == "XFCE":
    spawn(["xfwm4", "--compositor=off"])
    time.sleep(2)
    empty = picture("0-empty")
    spawn(["xfce4-panel"])
else:
    # as in a real session: KWin on Wayland, here inside a window that fills the X server
    spawn(["kwin_wayland", "--x11-display", os.environ["DISPLAY"], "--width", "640", "--height", "480",
           "--socket", "wayland-kde"])
    time.sleep(4)
    empty = picture("0-empty")
    spawn(["plasmashell", "--no-respawn"], QT_QPA_PLATFORM="wayland", WAYLAND_DISPLAY="wayland-kde")
if not wait(lambda: bars.plan()[0], 90):
    sys.exit(f"no {DESKTOP} panel came up: {setting()!r}")
wait(lambda: differ(empty, picture("1-before")) > 5000, 60)
time.sleep(8)                   # start-up animations
before, shown = setting(), picture("1-before")
print("before:", before, "\n  take over:", *bars.plan()[0], "\n  restore:", *bars.plan()[1])
deck = subprocess.Popen([sys.executable, "-c", "import time\nfrom tapdeck import bars\nprint(bars.take_over(), flush=True)\n"
                         "time.sleep(600)"], stdout=subprocess.PIPE, text=True)
assert deck.stdout.readline().strip() == "True"
time.sleep(5)
hidden, gone = setting(), picture("2-hidden")
print("with Tapdeck:", hidden, "pixels changed:", differ(shown, gone))
deck.send_signal(signal.SIGKILL)
deck.wait()
script_done = wait(lambda: not os.path.exists(bars._paths()[0]), 20)
time.sleep(5)
after, back = setting(), picture("3-back")
print("killed:", after, "pixels different from before:", differ(shown, back))
if DESKTOP == "XFCE" and not before.isdigit():
    before = "0"                # "never set" and 0 are the same to the panel
assert hidden == "2" or "autohide" in hidden, hidden
assert script_done and after == before, (before, after)
assert differ(shown, gone) > 5000, "the panel is still on the screen"
assert differ(shown, back) < 2000, "the panel is not back"
print(DESKTOP, "fine")
os._exit(0)                     # (the desktop's processes end with xvfb-run)
