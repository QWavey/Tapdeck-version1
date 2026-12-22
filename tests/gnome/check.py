"""Tapdeck in a real, headless GNOME Shell: do the shell's own things stay away while Tapdeck is on
the screen, and do they come back? Started by run.sh. Asks the shell through org.gnome.Shell.Eval,
which only answers because the shell was started with --unsafe-mode."""
import glob
import json
import os
import signal
import subprocess
import sys
import time

import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from tapdeck import startup  # noqa: E402
from tapdeck.settings import Settings  # noqa: E402

OUT = os.environ["OUT"]
# the real Tapdeck; SIGUSR1 = "an app was just opened from it"
DECK = """
import signal
from tapdeck import __main__, terminal
signal.signal(signal.SIGUSR1, lambda *_: [hook() for hook in terminal.LAUNCH_HOOKS])
import time
from tapdeck.app import Tapdeck
def trace(name):
    f = getattr(Tapdeck, name)
    def g(self, e=None):
        a = (getattr(self, "_aside", None), getattr(self, "_unfocused", None))
        out = f(self) if name == "step_aside" else f(self, e) if name in ("_regain_top", "_lost_focus") else f(self)
        print("%.2f" % time.time(), name, e, a, "->", getattr(self, "_aside", None), flush=True)
        return out
    setattr(Tapdeck, name, g)
for n in ("step_aside", "_regain_top", "_lost_focus", "_refocus", "_refull"): trace(n)
__main__.main()
"""
DOCK = ["gsettings", "set", "org.gnome.shell.extensions.dash-to-dock"]
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
failed = []


def call(path, iface, method, args=None):
    return bus.call_sync("org.gnome.Shell", path, iface, method, args, None, Gio.DBusCallFlags.NONE, 15000,
                         None).unpack()


def js(code):
    ok, out = call("/org/gnome/Shell", "org.gnome.Shell", "Eval", GLib.Variant("(s)", (code,)))
    if not ok:
        raise RuntimeError(f"{code}: {out}")
    return json.loads(out) if out else None


def status():
    return json.loads(call("/io/github/qwavey/Tapdeck/Kiosk", "io.github.qwavey.Tapdeck.Kiosk", "Status")[0])


def wait(what, test, seconds=20):
    end = time.monotonic() + seconds
    while True:
        try:
            if test():
                return True
        except (GLib.Error, RuntimeError) as exc:
            what_now = str(exc)
        else:
            what_now = ""
        if time.monotonic() > end:
            print("   gave up waiting:", what, what_now)
            return False
        time.sleep(0.2)


def check(what, ok, extra=""):
    print("ok  " if ok else "FAIL", what, extra, flush=True)
    if not ok:
        failed.append(what)


def picture(name):
    try:
        call("/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot", "Screenshot",
             GLib.Variant("(bbs)", (False, False, os.path.join(OUT, name + ".png"))))
    except GLib.Error as exc:
        print("   no picture:", exc.message)


def start_shell(log):
    proc = subprocess.Popen(["gnome-shell", "--headless", "--virtual-monitor", "640x480", "--wayland",
                             "--unsafe-mode"], stdout=open(os.path.join(OUT, log), "w"), stderr=subprocess.STDOUT)
    if not wait("the shell", lambda: js("!Main.layoutManager._startingUp"), 90):
        print(open(os.path.join(OUT, log)).read()[-6000:])
        sys.exit("GNOME Shell did not start")
    return proc


def x_env():
    """The shell starts XWayland on demand; its display and key file are in the shell's own words."""
    name = js("imports.gi.GLib.getenv('DISPLAY')")
    auth = glob.glob(os.path.join(os.environ["XDG_RUNTIME_DIR"], ".mutter-Xwaylandauth.*"))
    return dict(os.environ, DISPLAY=name or ":0", **({"XAUTHORITY": auth[0]} if auth else {}))


def bar():
    return js("Main.layoutManager.panelBox.visible && Main.layoutManager.panelBox.mapped")


def work_area():
    return js("(() => { const r = Main.layoutManager.getWorkAreaForMonitor(0); return [r.y, r.height]; })()")


def docks():
    return js("Main.layoutManager.uiGroup.get_children().filter(a => /dashtodock/.test(a.name ?? '') && a.visible).length")


def touch(x, y, to_y=None):
    """A finger on the screen, through the same path as the real touchscreen."""
    js("""(async () => {
        const {Clutter, GLib} = imports.gi;
        const seat = global.stage.context.get_backend().get_default_seat();
        globalThis._finger ??= seat.create_virtual_device(Clutter.InputDeviceType.TOUCHSCREEN_DEVICE);
        const pause = ms => new Promise(r => GLib.timeout_add(0, ms, () => { r(); return false; }));
        const now = () => GLib.get_monotonic_time();
        _finger.notify_touch_down(now(), 0, %d, %d);
        for (let i = 1; i <= 8; i++) {
            await pause(20);
            _finger.notify_touch_motion(now(), 0, %d, %d + (%d - %d) * i / 8);
        }
        await pause(20);
        _finger.notify_touch_up(now(), 0);
        await pause(100);
    })()""" % (x, y, x, y, y if to_y is None else to_y, y))


def full_screen_lost():
    """Swipe down from the top edge: does GNOME end Tapdeck's full screen? (It takes it back at once.)"""
    js("globalThis._lost = 0; globalThis._lostId = global.display.connect('in-fullscreen-changed', () => _lost++); 0")
    touch(320, 1, 300)
    time.sleep(1)
    return js("global.display.disconnect(_lostId); _lost") > 0


def main():
    subprocess.run(["gsettings", "set", "org.gnome.shell", "welcome-dialog-last-shown-version", "999"])
    have_dock = subprocess.run(["gnome-extensions", "--version"], capture_output=True).returncode == 0 and \
        os.path.isdir("/usr/share/gnome-shell/extensions/dash-to-dock@micxgx.gmail.com")
    if have_dock:
        subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions",
                        "['dash-to-dock@micxgx.gmail.com']"])
        subprocess.run(DOCK + ["dock-fixed", "true"])

    print("== a plain GNOME first, then the extension the way Tapdeck installs it")
    shell = start_shell("shell-1.log")
    print("   GNOME Shell", subprocess.run(["gnome-shell", "--version"], capture_output=True, text=True).stdout.strip())
    check("before: the bar shows", bar())
    check("before: GNOME opened its overview at login", js("Main.overview.visible") or have_dock)
    s = Settings()
    s.set("on_top", True)
    s.set("welcomed", True)
    s.set("osk_asked", True)
    owner, message = startup.follow_on_top(True, "")
    s.set("kiosk", owner)
    check("installed, waits for the next login", owner == "on_top" and "next login" in message, repr(message))
    check("status in words says so", "log out" in startup.edge_block_status()["note"])
    shell.terminate()
    shell.wait(20)

    print("== after logging in again, no Tapdeck yet")
    shell = start_shell("shell-2.log")
    time.sleep(3)
    info = subprocess.run(["gnome-extensions", "info", startup.KIOSK_UUID], capture_output=True, text=True).stdout
    print(info)
    check("the extension is active", "State: ACTIVE" in info or "State: ENABLED" in info)
    check("status in words: works", startup.edge_block_status()["note"] == "works", startup.edge_block_status()["note"])
    check("no overview at login", not js("Main.overview.visible"))
    check("without Tapdeck the bar is there", bar() and status()["mode"] == "away", str(status()))
    normal_area = work_area()
    check("the bar has its space", normal_area[0] > 0, str(normal_area))
    normal_docks = docks()
    print("   docks:", normal_docks)
    js("Main.overview.show()")
    check("without Tapdeck the overview opens", wait("overview", lambda: js("Main.overview.visible"), 5))
    time.sleep(1)
    js("Main.overview.hide()")
    check("... and closes", wait("no overview", lambda: not js("Main.overview.visible"), 5))
    check("the overview can be opened again later", js("Main.sessionMode.hasOverview"))
    picture("1-desktop")

    print("== Tapdeck in front")
    env = x_env()
    deck_log = open(os.path.join(OUT, "tapdeck.log"), "w")

    def start_deck():
        return subprocess.Popen([sys.executable, "-c", DECK], cwd=ROOT, env=env, stdout=deck_log,
                                stderr=subprocess.STDOUT)
    deck = start_deck()
    check("Tapdeck's window is found", wait("front", lambda: status()["mode"] == "front", 40), str(status()))
    time.sleep(3)
    print("   windows:", js("global.get_window_actors().map(a => [a.meta_window.get_wm_class(), a.meta_window.get_title(),"
                            " a.meta_window.is_fullscreen(), a.meta_window.is_above()])"))
    check("no bar", not bar())
    check("the bar's space is free too", work_area() == [0, 480], str(work_area()))
    check("no dock", docks() == 0)
    check("no overview", not js("Main.overview.visible"))
    js("Main.overview.toggle()")
    js("global.display.emit('overlay-key')")
    js("Main.layoutManager.hotCorners.forEach(c => c?._toggleOverview())")
    time.sleep(1)
    check("the overview stays closed (toggle, Super key, hot corner)", not js("Main.overview.visible"))
    subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications", "--object-path",
                    "/org/freedesktop/Notifications", "--method", "org.freedesktop.Notifications.Notify", "test", "0",
                    "", "Hello", "over Tapdeck?", "[]", "{'urgency': <byte 2>}", "5000"], stdout=subprocess.DEVNULL)
    time.sleep(1.5)
    check("no banner, even an urgent one", not js("Main.messageTray.visible"))
    check("... but it is in the list", js("Main.messageTray.getSources().some(s => s.notifications.some(n => n.title === 'Hello'))"))
    check("no popup when switching windows", js(
        "(async () => { const m = await import('resource:///org/gnome/shell/ui/altTab.js');"
        " const p = new m.WindowSwitcherPopup(); const shown = p.show(false, 'switch-windows', 0); p.destroy(); return shown; })()") is False)
    check("a swipe from the top edge does not end full screen", not full_screen_lost())
    touch(320, 478, 150)
    time.sleep(0.5)
    check("a swipe from the bottom opens nothing", not js("Main.overview.visible"))
    check("no pill in front of Tapdeck itself", not status()["pill"])
    picture("2-tapdeck")

    print("== an app in front of Tapdeck")
    open_app = """for (const {meta_window: w} of global.get_window_actors())
        if (w.get_wm_class() === 'XTerm') Main.activateWindow(w); 0"""
    deck.send_signal(signal.SIGUSR1)
    app = subprocess.Popen(["xterm", "-geometry", "60x20+40+60"], env=env)
    check("the app is in front", wait("app", lambda: status()["mode"] == "app", 5), str(status()))
    check("still no bar", not bar())
    check("the pill is there", status()["pill"])
    picture("3-app")
    touch(320, 474)
    check("a tap on the pill leads back", wait("front", lambda: status()["mode"] == "front", 5), str(status()))

    def app_again():
        time.sleep(2.5)             # Tapdeck counts itself as back only a moment after it stepped aside
        deck.send_signal(signal.SIGUSR1)
        time.sleep(0.5)
        js(open_app)
        wait("app", lambda: status()["mode"] == "app", 5)

    app_again()
    touch(320, 474, 380)
    check("a swipe up from the pill leads back", wait("front", lambda: status()["mode"] == "front", 5))
    app_again()
    js("global.display.emit('overlay-key')")
    check("the Super key leads back", wait("front", lambda: status()["mode"] == "front", 5))
    s = Settings()
    s.set("bars_in_apps", True)
    app_again()
    for _ in range(25):
        print("   %.2f" % time.time(), status()["mode"], js("[global.display.focus_window?.get_wm_class() ?? null, "
              "global.display.sort_windows_by_stacking(global.get_window_actors().map(a => a.meta_window)).map(w => "
              "[w.get_wm_class(), w.is_above(), w.is_fullscreen()]), Main.layoutManager.primaryMonitor.inFullscreen]"), bar())
        time.sleep(0.25)
    check("with the option, the bar is back in front of apps",
          wait("bar", lambda: status()["mode"] == "app" and bar(), 5), str(status()))
    check("... and the pill too", status()["pill"])
    s.set("bars_in_apps", False)
    check("option off: gone again", wait("no bar", lambda: not bar(), 5))
    app.terminate()
    check("app closed: Tapdeck in front", wait("front", lambda: status()["mode"] == "front", 5))

    print("== Tapdeck gets killed")
    deck.send_signal(signal.SIGKILL)
    deck.wait()
    t0 = time.monotonic()
    check("the bar is back", wait("bar", bar, 5), f"{time.monotonic() - t0:.1f} s")
    check("its space too", wait("space", lambda: work_area() == normal_area, 5), str(work_area()))
    check("the dock too", docks() == normal_docks)
    check("no pill", not status()["pill"])
    js("Main.overview.show()")
    check("the overview works again", wait("overview", lambda: js("Main.overview.visible"), 5))
    js("Main.overview.hide()")
    check("touch gestures are on again", js("global.stage.get_actions().filter(a => a.enabled).length") > 0)
    check("no popups for what came in before", not js("Main.messageTray._notificationQueue.length"))
    picture("4-killed")

    if have_dock:
        subprocess.run(DOCK + ["dock-fixed", "false"])      # one that hides by itself, over the windows
        time.sleep(1)

    print("== on-top mode off, and the extension disabled while Tapdeck is in front")
    deck = start_deck()
    check("front again", wait("no bar", lambda: status()["mode"] == "front" and not bar(), 40))
    normal_area = [normal_area[0], 480 - normal_area[0]]     # only the bar takes space now
    check("no dock of the hiding kind either", docks() == 0)
    s = Settings()
    s.set("on_top", False)
    check("on-top off: the extension lets go", wait("layout", lambda: work_area() == normal_area, 5), str(work_area()))
    s.set("on_top", True)
    check("on again", wait("layout", lambda: work_area() == [0, 480], 5))
    print("   problems:", status()["problems"])
    check("nothing in the extension failed", not status()["problems"])
    owner, _ = startup.follow_on_top(False, "on_top")
    check("disabled with Tapdeck in front: everything is back",
          owner == "" and wait("layout", lambda: work_area() == normal_area, 5))
    check("(to compare: without it, the swipe from the top does end full screen)", full_screen_lost())
    deck.kill()
    deck.wait()
    check("the bar shows", wait("bar", bar, 5))
    shell.terminate()
    shell.wait(20)

    log = open(os.path.join(OUT, "shell-2.log"), errors="replace").read()
    ours = [line for line in log.splitlines() if "tapdeck" in line.lower() and "JS" in line]
    check("no error of ours in the shell's log", not ours, "\n".join(ours[:10]))
    print(f"\n{len(failed)} failed" if failed else "\nall fine")
    sys.exit(bool(failed))


main()
