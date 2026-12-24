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
from tapdeck import guard, startup, windows  # noqa: E402
from tapdeck.settings import Settings  # noqa: E402

OUT = os.environ["OUT"]
# the real Tapdeck; SIGUSR1 = "an app was just opened from it"; it notes when its list of windows opens or closes
DECK = """
import os, signal
from tapdeck import __main__, switcher, terminal
signal.signal(signal.SIGUSR1, lambda *_: [hook() for hook in terminal.LAUNCH_HOOKS])
toggle = switcher.toggle
def noted(app, keys=False):
    toggle(app, keys)
    with open(os.environ["OUT"] + "/list", "w") as fh:
        fh.write("open" if hasattr(app.overlay, "switcher") else "closed")
switcher.toggle = noted
__main__.main()
"""
DECK_WINDOW = "global.get_window_actors().map(a => a.meta_window).find(w => w.get_wm_class() === 'Tapdeck')"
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


def press_super():
    js("""(async () => {
        const {Clutter, GLib} = imports.gi;
        const seat = global.stage.context.get_backend().get_default_seat();
        globalThis._keys ??= seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        for (const state of [Clutter.KeyState.PRESSED, Clutter.KeyState.RELEASED]) {
            _keys.notify_keyval(GLib.get_monotonic_time(), Clutter.KEY_Super_L, state);
            await new Promise(r => GLib.timeout_add(0, 80, () => { r(); return false; }));
        }
    })()""")


def chord(keys, meanwhile="0"):
    """Several keys at once, e.g. "Alt_L", "Tab". Returns what `meanwhile` says while they are down."""
    return js("""(async () => {
        const {Clutter, GLib} = imports.gi;
        const seat = global.stage.context.get_backend().get_default_seat();
        globalThis._keys ??= seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        const pause = ms => new Promise(r => GLib.timeout_add(0, ms, () => { r(); return false; }));
        const keys = %s.map(k => Clutter['KEY_' + k]);
        for (const key of keys) {
            _keys.notify_keyval(GLib.get_monotonic_time(), key, Clutter.KeyState.PRESSED);
            await pause(60);
        }
        await pause(300);
        const seen = %s;
        for (const key of keys.reverse()) {
            _keys.notify_keyval(GLib.get_monotonic_time(), key, Clutter.KeyState.RELEASED);
            await pause(60);
        }
        return seen;
    })()""" % (json.dumps(keys), meanwhile))


POPUP = "Main.uiGroup.get_children().some(c => /(Switcher|Cycler)Popup/.test(c.constructor.name) && c.visible)"
IN_FRONT = "global.display.focus_window?.get_wm_class() ?? ''"


def the_list():
    """open or closed: Tapdeck's list of open windows."""
    try:
        with open(os.path.join(OUT, "list")) as fh:
            return fh.read()
    except OSError:
        return "closed"


def close_the_list():
    """Shift+Enter in Tapdeck itself, which opens and closes it."""
    time.sleep(1)
    chord(["Shift_L", "Return"])
    return wait("list closed", lambda: the_list() == "closed", 5)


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
    found, note = windows.listing()
    check("no list of windows yet, and it says why", found is None and "log out" in note, repr((found, note)))
    if have_dock:
        first = docks()
        g = guard.Guard(os.path.join(OUT, "guard.json"))
        check("until then the dock itself is switched off", len(startup.hide_docks(g, False)) == 1)
        check("... and is gone at once", wait("no dock", lambda: docks() == 0, 8))
        g.release(wait=8)
        check("... and back when Tapdeck ends", wait("dock", lambda: docks() == first > 0, 8), f"{docks()} of {first}")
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
    from tapdeck import screen
    st = screen.status("own")
    check("the brightness slider finds the extension", (st["mode"], st["value"]) == ("own", 1.0), str(st))
    check("... and dims the screen", screen.set_level("own", 0.4)[0] and wait("dim", lambda: status()["dimmed"], 5), str(status()))
    layer = js("(() => { const a = Main.layoutManager.uiGroup.get_children().at(-1); return [a.name, a.opacity, a.width, a.height, global.stage.width, global.stage.height]; })()")
    check("... all of it, above everything", layer[:2] == ["tapdeckDim", 153] and layer[2:4] == layer[4:], str(layer))
    js("(() => { globalThis._late = new (Main.layoutManager.uiGroup.constructor)(); Main.layoutManager.uiGroup.add_child(_late); return 0; })()")
    check("... also what comes later", js("Main.layoutManager.uiGroup.get_children().at(-1).name") == "tapdeckDim")
    js("(() => { _late.destroy(); return 0; })()")
    picture("1-dimmed")
    check("... and lets it be bright again", screen.set_level("own", 1.0)[0] and wait("bright", lambda: not status()["dimmed"], 5))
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
    press_super()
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
    # GNOME's own keyboard after a touch (the finger was the device used last)
    keyboard = "[Main.keyboard._lastDeviceIsTouchscreen(), !!Main.keyboard._keyboard]"
    print("   touch mode:", js("global.stage.context.get_backend().get_default_seat().get_touch_mode()"), js(keyboard))
    check("the keyboard's switch is GNOME's own as long as nobody switched it off",
          not js("Object.hasOwn(Main.keyboard, '_lastDeviceIsTouchscreen')") and js(keyboard)[0])
    s = Settings()
    s.set("osk_disabled", ["gnome-touch"])
    check("switched off: no keyboard after a touch", wait("off", lambda: status()["no_keyboard"] and
          js(keyboard) == [False, False], 5), str(js(keyboard)))
    picture("2-tapdeck")

    print("== an app in front of Tapdeck")
    apps = []

    def open_app():
        """What opening an app from Tapdeck does: Tapdeck steps aside, then a new window comes up."""
        while apps:
            apps.pop().kill()
        time.sleep(1)
        deck.send_signal(signal.SIGUSR1)
        apps.append(subprocess.Popen(["xterm", "-geometry", "60x20+40+60"], env=env))
        return wait("app", lambda: status()["mode"] == "app", 8)

    open_app()
    check("the app is in front", wait("app", lambda: status()["mode"] == "app", 5), str(status()))
    check("still no bar", not bar())
    check("the pill is there", status()["pill"])
    check("in an app the keyboard is GNOME's again", js(keyboard)[0])
    picture("3-app")
    touch(320, 474)
    check("a tap on the pill leads back", wait("front", lambda: status()["mode"] == "front", 5), str(status()))

    time.sleep(3)
    check("Tapdeck knows it is back, and on top again", js(DECK_WINDOW + ".is_above()"))
    check("an app again", open_app())
    touch(320, 474, 380)
    check("a swipe up from the pill leads back", wait("front", lambda: status()["mode"] == "front", 5))
    check("... with the list of windows open", wait("list", lambda: the_list() == "open", 5))
    picture("3-list")
    check("Shift+Enter in Tapdeck closes it again", close_the_list())
    check("... and Tapdeck stays in front", status()["mode"] == "front")

    print("== the list of windows, Alt+Tab, Shift+Enter")
    found, note = windows.listing()
    check("the app's window is in the list, Tapdeck is not",
          found is not None and [w["wm_class"] for w in found] == ["XTerm"], repr((found, note)))
    check("no Alt+Tab over Tapdeck", chord(["Alt_L", "Tab"], POPUP) is False and js(IN_FRONT) == "Tapdeck", js(IN_FRONT))
    check("no Super+Tab either", chord(["Super_L", "Tab"], POPUP) is False and js(IN_FRONT) == "Tapdeck", js(IN_FRONT))
    deck.send_signal(signal.SIGUSR1)                    # Tapdeck steps aside, then asks for the window
    time.sleep(1)
    check("choosing a window brings it up", bool(found) and windows.activate(found[0]) and
          wait("app", lambda: status()["mode"] == "app" and js(IN_FRONT) == "XTerm", 5), str(status()))
    time.sleep(3)
    check("... and it stays there", status()["mode"] == "app")
    check("no Alt+Tab away from the app", chord(["Alt_L", "Tab"], POPUP) is False and js(IN_FRONT) == "XTerm", js(IN_FRONT))
    check("Shift+Enter is ours now", status()["key"], str(status()))
    chord(["Shift_L", "Return"])
    check("Shift+Enter in an app: Tapdeck with the list", wait(
        "list", lambda: status()["mode"] == "front" and the_list() == "open", 5), f"{status()} {the_list()}")
    check("in Tapdeck itself the key is not taken", not status()["key"])
    check("list closed again", close_the_list())
    s = Settings()
    s.set("shift_enter", False)
    check("an app again", open_app())
    check("switched off: the app gets Shift+Enter", wait("no key", lambda: not status()["key"], 5))
    s.set("shift_enter", True)
    check("switched on again", wait("key", lambda: status()["key"], 5))
    found, _ = windows.listing()
    check("closing a window from the list", bool(found) and windows.close(found[0]) and
          wait("closed", lambda: windows.listing()[0] == [], 8), repr(found))
    check("a window that is gone can't be shown", bool(found) and not windows.activate(found[0]))
    check("an app again", open_app())
    time.sleep(3)
    check("the app stays in front", status()["mode"] == "app")
    press_super()
    check("the Super key leads back", wait("front", lambda: status()["mode"] == "front", 5))
    s = Settings()
    s.set("bars_in_apps", True)
    check("an app again", open_app())
    check("with the option, the bar is back in front of apps",
          wait("bar", lambda: status()["mode"] == "app" and bar(), 5), str(status()))
    check("... and the pill too", status()["pill"])
    s.set("bars_in_apps", False)
    check("option off: gone again", wait("no bar", lambda: not bar(), 5))
    apps.pop().kill()
    check("app closed: Tapdeck in front", wait("front", lambda: status()["mode"] == "front", 5))

    print("== workspaces and the lock screen")
    here = js("global.workspace_manager.get_active_workspace_index()")
    move = "(ws => { Main.wm.actionMoveWorkspace(ws); return true; })(global.workspace_manager.get_workspace_by_index(%d))"
    js("(global.workspace_manager.append_new_workspace(false, global.get_current_time()), true)")
    # (newer versions of GNOME pass the event as well, before the key binding)
    js("""(() => {
        const key = {get_name: () => 'switch-to-workspace-right', is_reversed: () => false};
        try {
            Main.wm._showWorkspaceSwitcher(global.display, null, key);
        } catch {
            Main.wm._showWorkspaceSwitcher(global.display, null, null, key);
        }
        return true;
    })()""")
    time.sleep(1)
    check("a workspace key leaves no hidden popup behind", js("!Main.wm._workspaceSwitcherPopup"))
    js(move % here)
    js(f"(Main.activateWindow({DECK_WINDOW}), true)")
    wait("front", lambda: status()["mode"] == "front", 5)
    if js("global.workspace_manager.get_n_workspaces()") < 2:
        js("(global.workspace_manager.append_new_workspace(false, global.get_current_time()), true)")
    lock = os.path.join(os.environ["XDG_RUNTIME_DIR"], "tapdeck-locked")
    open(lock, "w").close()                              # what Tapdeck does when its lock screen comes on
    here = js("global.workspace_manager.get_active_workspace_index()")
    last = js("global.workspace_manager.get_n_workspaces()") - 1
    js(move % last)
    time.sleep(1)
    check("locked: no way to another workspace", last != here and status()["mode"] == "front" and
          js("global.workspace_manager.get_active_workspace_index()") == here, str(status()))
    js(f"({DECK_WINDOW}.minimize(), true)")
    check("locked: minimised, it comes back", wait("front", lambda: status()["mode"] == "front" and
          not js(DECK_WINDOW + ".minimized"), 5), str(status()))
    os.remove(lock)
    js(move % last)
    check("not locked: the key works", wait("moved", lambda: js(
        "global.workspace_manager.get_active_workspace_index()") == last, 5))
    js(f"(Main.activateWindow({DECK_WINDOW}), true)")
    check("... and Tapdeck is back", wait("front", lambda: status()["mode"] == "front", 5), str(status()))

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
    check("without Tapdeck nobody gets a list", windows.listing()[0] == [])
    term = subprocess.Popen(["xterm", "-geometry", "60x20+40+60"], env=env)
    wait("xterm", lambda: js(IN_FRONT) == "XTerm", 8)
    check("Alt+Tab works again", chord(["Alt_L", "Tab"], POPUP) is True)
    term.kill()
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
    wait("the new setting", lambda: not status()["on_top"], 5)
    time.sleep(2)
    check("on-top off: still nothing over Tapdeck in full screen", not bar() and docks() == 0 and work_area() == [0, 480],
          f"{bar()} {docks()} {work_area()}")
    js("Main.overview.show()")
    time.sleep(1)
    check("... no overview, no Alt+Tab", not js("Main.overview.visible") and chord(["Alt_L", "Tab"], POPUP) is False)
    check("... an app in front", open_app())
    check("... has the desktop's bar, and no pill", wait("bar", lambda: bar() and not status()["pill"], 5), str(status()))
    check("... and its space", work_area() == normal_area, str(work_area()))
    apps.pop().kill()
    check("... closed: the bar is gone again", wait("layout", lambda: not bar() and work_area() == [0, 480], 5))
    s.set("on_top", True)
    check("on again", wait("layout", lambda: status()["on_top"] and work_area() == [0, 480], 5))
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
