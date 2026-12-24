// Tapdeck kiosk: keeps GNOME Shell's own things (top bar, dock, overview, banners, touch swipes)
// away while Tapdeck is on the screen, and gives them all back the moment it is not.
//
// Everything follows from where Tapdeck's window is (see _look):
//   away   no Tapdeck, minimised, or a small window: a normal GNOME desktop
//   front  Tapdeck fills the screen: nothing of the shell shows over it
//   app    an app is in front of Tapdeck: a small gold pill at the bottom edge leads back
// A closed or crashed Tapdeck has no window, so it always ends in "away": nobody gets locked out.
//
// In front of Tapdeck nothing of the shell ever shows, and Alt+Tab does nothing. The rest is up to
// Tapdeck's own settings file: "on_top" (stay on top of everything) keeps the shell away while an app is
// in front too, and silences banners; "bars_in_apps" leaves the bars there in front of apps;
// "shift_enter" makes Shift+Enter in an app open Tapdeck's list of open windows; "osk_disabled" with GNOME's
// keyboard in it keeps that one from opening by itself over Tapdeck.
//
// That list (switcher.py) gets its windows from here, over D-Bus: Windows, Activate, Close.
//
// The shell's internals change with every GNOME release. Each one used here is reached through
// attempt(): if it is gone, that one thing stops working and the rest goes on.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const WM_CLASS = 'Tapdeck';
const GOLD = '#f2c200';
const DBUS_PATH = '/io/github/qwavey/Tapdeck/Kiosk';
const DBUS_XML = `<node><interface name="io.github.qwavey.Tapdeck.Kiosk">
  <method name="Status"><arg type="s" direction="out"/></method>
  <method name="Windows"><arg type="s" direction="out"/></method>
  <method name="Activate"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
  <method name="Close"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
  <method name="Dim"><arg type="d" direction="in"/><arg type="b" direction="out"/></method>
</interface></node>`;
const SETTINGS = {on_top: false, bars_in_apps: false, shift_enter: true};      // when the file doesn't say
const SWIPE = 40;           // px up from the pill: more than a tap

const problems = {};        // what did not work, for the Status method

function attempt(what, fn) {
    try {
        return fn();
    } catch (e) {
        if (!(what in problems))
            console.warn(`Tapdeck kiosk: ${what}: ${e}`);
        problems[what] = `${e}`;
        return undefined;
    }
}

// Replace obj[name]; returns the function that puts the original back.
function override(obj, name, make) {
    const original = obj[name];
    if (typeof original !== 'function')
        throw new Error(`${name} is not there`);
    const own = Object.hasOwn(obj, name);
    const mine = make(original);
    obj[name] = mine;
    return () => {
        if (obj[name] !== mine)
            return;             // another extension wrapped it later: cutting it out would break that one
        if (own)
            obj[name] = original;
        else
            delete obj[name];
    };
}

// Tapdeck keeps this file while its lock screen is on (cover.py).
function isLocked() {
    return GLib.file_test(GLib.build_filenamev([GLib.get_user_runtime_dir(), 'tapdeck-locked']), GLib.FileTest.EXISTS);
}

// ---------------------------------------------------------------- the parts, each with on() and off()

// Touch swipes from the screen edges. The shell keeps its gestures on the stage as Clutter actions
// and switches some back on by itself (the "leave full screen" one at every focus change).
class Swipes {
    on() {
        this._off ??= new Map();
        for (const action of global.stage.get_actions()) {
            if (this._off.has(action) || !action.enabled || action.name === 'close-popup-gesture')
                continue;
            this._off.set(action, action.connect('notify::enabled', () => {
                if (action.enabled)
                    action.enabled = false;
            }));
            action.enabled = false;
        }
    }

    off() {
        for (const [action, id] of this._off ?? []) {
            action.disconnect(id);
            action.enabled = true;
        }
        this._off = null;
    }
}

// The top bar and docks (dash-to-dock, dash-to-panel): taken out of the layout manager, so neither
// their touch area nor the space they reserve is left, and kept invisible.
class Bars {
    on() {
        this._bars ??= new Map();
        const layout = Main.layoutManager;
        for (const {actor, ...params} of [...layout._trackedActors]) {
            const dock = /dashtodock|dashtopanel/i.test(actor.name ?? '');
            if (!params.affectsStruts && !params.trackFullscreen && !dock)
                continue;
            // a dock that rebuilt itself is tracked again: the old handlers are still good
            const known = this._bars.get(actor);
            this._bars.set(actor, known ?? {
                visible: actor.visible,
                ids: [
                    actor.connect('notify::visible', () => actor.visible && actor.hide()),
                    actor.connect('destroy', () => this._bars?.delete(actor)),
                ],
            });
            this._bars.get(actor).params = params;
            layout.untrackChrome(actor);
            actor.hide();
        }
    }

    off() {
        const layout = Main.layoutManager;
        const bars = this._bars ?? new Map();
        this._bars = null;
        for (const [actor, {visible, ids, params}] of bars) {
            attempt('bring a bar back', () => {
                ids.forEach(id => actor.disconnect(id));
                // one that follows full screen gets its real visibility from trackChrome
                actor.visible = visible || params.trackFullscreen;
                if (!layout._trackedActors.some(t => t.actor === actor))
                    layout.trackChrome(actor, params);
            });
        }
        if (bars.size)
            layout._updateVisibility();
    }
}

// The top bar over an app, when you want it: GNOME hides it as long as any full-screen window is there,
// and Tapdeck still is, behind the app. Here it stops following full screen.
class BarsOver {
    on() {
        this._bars ??= new Map();
        const layout = Main.layoutManager;
        for (const {actor, ...params} of [...layout._trackedActors]) {
            if (!params.trackFullscreen)
                continue;
            const bar = this._bars.get(actor) ?? {id: actor.connect('destroy', () => this._bars?.delete(actor))};
            layout.untrackChrome(actor);
            layout.trackChrome(actor, {...params, trackFullscreen: false});
            bar.params = params;
            bar.mine = layout._trackedActors.find(t => t.actor === actor);
            this._bars.set(actor, bar);
            actor.visible = true;
        }
    }

    off() {
        const layout = Main.layoutManager;
        const bars = this._bars ?? new Map();
        this._bars = null;
        for (const [actor, {params, id, mine}] of bars) {
            attempt('let a bar follow full screen', () => {
                actor.disconnect(id);
                if (!layout._trackedActors.includes(mine))
                    return;     // the dock was set up differently meanwhile: its own new entry counts
                layout.untrackChrome(actor);
                layout.trackChrome(actor, params);
            });
        }
        if (bars.size)
            layout._updateVisibility();
    }
}

// The overview: whatever asks for it (Super, hot corner, swipe, a dock) ends in show().
class Overview {
    on() {
        this._undo ??= override(Main.overview, 'show', () => () => {});
        if (Main.overview.visible)
            Main.overview.hide();
    }

    off() {
        this._undo?.();
        this._undo = null;
    }
}

// Notification banners: they go to the notification list without popping up.
class Banners {
    on() {
        // again every time: the calendar menu clears it when it closes
        this._active = true;
        Main.messageTray.bannerBlocked = true;
    }

    off() {
        if (!this._active)
            return;
        this._active = false;
        // what came in meanwhile is in the list; showing it all now, one by one, helps nobody
        if (Array.isArray(Main.messageTray._notificationQueue))
            Main.messageTray._notificationQueue = [];
        Main.messageTray.bannerBlocked = false;
    }
}

// Popups for the keyboard's window and workspace switching, and the sliding between workspaces.
class Popups {
    constructor(switcher, workspaces) {
        this._targets = [];
        if (switcher) {     // false = "could not show": the shell then drops the popup
            // the keyboard layout (Super+Space) and the displays (Super+P) switch in the same kind of popup
            this._targets.push([switcher.SwitcherPopup.prototype, 'show', show => function (...args) {
                return /^(InputSource|SwitchMonitor)Popup$/.test(this.constructor.name) ? show.apply(this, args) : false;
            }]);
        }
        if (workspaces) {   // gone at once: the shell holds back its workspaces as long as the popup exists
            this._targets.push([workspaces.WorkspaceSwitcherPopup.prototype, 'display', () => function () {
                this.destroy();
            }]);
        }
        // Tapdeck's lock screen: no way round it to another workspace
        this._targets.push([Main.wm, 'actionMoveWorkspace', move => function (...args) {
            if (!isLocked())
                move.apply(this, args);
        }]);
        this._targets.push([Main.wm._workspaceAnimation, 'animateSwitch',
            () => (_from, _to, _direction, done) => done()]);
    }

    on() {
        this._undo ??= this._targets.map(([obj, name, make]) =>
            attempt(`replace ${name}`, () => override(obj, name, make)));
    }

    off() {
        this._undo?.forEach(undo => undo?.());
        this._undo = null;
    }
}

// GNOME's own on-screen keyboard. Switched off in its settings it still comes by itself after a touch: its manager
// asks _lastDeviceIsTouchscreen(), and _syncEnabled() makes or removes the keyboard. Here the answer is "no".
class TouchKeyboard {
    on() {
        if (this._undo)
            return;
        this._undo = override(Main.keyboard, '_lastDeviceIsTouchscreen', () => () => false);
        Main.keyboard._syncEnabled();
    }

    off() {
        const undo = this._undo;
        this._undo = null;
        if (undo) {
            undo();
            Main.keyboard._syncEnabled();
        }
    }
}

// Shift+Enter while an app is in front. Only then: in Tapdeck itself the key arrives without us.
class SwitcherKey {
    constructor(pressed) {
        this._pressed = pressed;
    }

    on() {
        if (this._actions)
            return;
        const {display} = global;
        this._actions = [];
        for (const key of ['<Shift>Return', '<Shift>KP_Enter']) {
            const action = display.grab_accelerator(key, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT);
            if (action === Meta.KeyBindingAction.NONE)
                continue;           // somebody else has it
            this._actions.push(action);
            Main.wm.allowKeybinding(Meta.external_binding_name_for_action(action), Shell.ActionMode.NORMAL);
        }
        this._id = display.connect('accelerator-activated', (_display, action) => {
            if (this._actions?.includes(action))
                this._pressed();
        });
    }

    off() {
        const actions = this._actions ?? [];
        this._actions = null;
        if (this._id)
            global.display.disconnect(this._id);
        this._id = 0;
        for (const action of actions) {
            Main.wm.allowKeybinding(Meta.external_binding_name_for_action(action), Shell.ActionMode.NONE);
            global.display.ungrab_accelerator(action);
        }
    }

    get active() {
        return !!this._actions?.length;
    }
}

// The way back from an app: a gold pill at the bottom edge. A tap leads to Tapdeck, a swipe up to its
// list of open windows.
class Pill {
    constructor(home, windows) {
        this._home = home;
        this._windows = windows;
    }

    _end(y) {
        if (this._from - y > SWIPE)
            this._windows();
        else
            this._home();
    }

    on() {
        if (!this._actor) {
            this._actor = new St.Widget({
                name: 'tapdeckPill', reactive: true, width: 150, height: 18,
                layout_manager: new Clutter.BinLayout(),
            });
            this._actor.add_child(new St.Widget({
                style: `background-color: ${GOLD}; border-radius: 3px;`, opacity: 190,
                width: 96, height: 5,
                x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.END, y_expand: true,
                margin_bottom: 3,
            }));
            // a finger or button that went down on the pill reports its release here too, wherever
            // it is by then: so this is the tap and the swipe up in one
            this._actor.connect('touch-event', (_actor, event) => {
                const y = event.get_coords()[1];
                if (event.type() === Clutter.EventType.TOUCH_BEGIN)
                    this._from = y;
                else if (event.type() === Clutter.EventType.TOUCH_END)
                    this._end(y);
                return Clutter.EVENT_STOP;
            });
            this._actor.connect('button-press-event', (_actor, event) => {
                this._from = event.get_coords()[1];
                return Clutter.EVENT_STOP;
            });
            this._actor.connect('button-release-event', (_actor, event) => {
                this._end(event.get_coords()[1]);
                return Clutter.EVENT_STOP;
            });
            Main.layoutManager.addTopChrome(this._actor);
        }
        const {x, y, width, height} = Main.layoutManager.primaryMonitor;
        this._actor.set_position(x + Math.floor((width - 150) / 2), y + height - 18);
    }

    off() {
        this._actor?.destroy();
        this._actor = null;
    }

    get visible() {
        return !!this._actor?.visible;
    }
}

// Tapdeck's brightness slider, for a screen whose backlight can't be changed: a black layer over everything,
// more or less see-through. Touches go through it.
class Dimmer {
    level = 1;                  // 1 = as bright as the screen is

    set(level) {
        this.level = Number.isFinite(level) ? Math.min(1, Math.max(0.08, level)) : 1;
        if (this.level > 0.995) {
            this.off();
            return;
        }
        if (!this._layer) {
            const {uiGroup} = Main.layoutManager;
            const layer = new St.Widget({name: 'tapdeckDim', reactive: false, style: 'background-color: black;'});
            layer.add_constraint(new Clutter.BindConstraint({source: global.stage, coordinate: Clutter.BindCoordinate.SIZE}));
            uiGroup.add_child(layer);
            this._layer = layer;
            attempt('let touches through', () => Shell.util_set_hidden_from_pick(layer, true));
            // menus and popups that come later lie above it otherwise
            const added = GObject.signal_lookup('child-added', Clutter.Actor.$gtype) ? 'child-added' : 'actor-added';
            this._id = uiGroup.connect(added, (_group, child) => {
                if (child !== layer)
                    uiGroup.set_child_above_sibling(layer, null);
            });
            // GNOME shows a full-screen window directly, without anything on top. Not now
            this._direct = attempt('draw over full-screen windows', () => {
                if (global.compositor?.disable_unredirect) {
                    global.compositor.disable_unredirect();
                    return () => global.compositor.enable_unredirect();
                }
                Meta.disable_unredirect_for_display(global.display);
                return () => Meta.enable_unredirect_for_display(global.display);
            });
        }
        this._layer.opacity = Math.round(255 * (1 - this.level));
    }

    off() {
        const layer = this._layer;
        this._layer = null;
        if (!layer)
            return;
        Main.layoutManager.uiGroup.disconnect(this._id);
        layer.destroy();
        const direct = this._direct;
        this._direct = null;
        if (direct)
            attempt('full-screen windows directly again', direct);
    }

    get shown() {
        return !!this._layer?.mapped;
    }
}

// ---------------------------------------------------------------- the extension

export default class TapdeckKiosk extends Extension {
    enable() {
        for (const key of Object.keys(problems))
            delete problems[key];
        this._mode = 'away';
        this._settings = {...SETTINGS};
        this._noKeyboard = false;
        this._windows = new Map();       // Tapdeck's windows -> their signal handlers
        this._gone = new WeakSet();      // closed ones: still listed while GNOME lets them fade out
        this._parts = {
            swipes: new Swipes(), bars: new Bars(), barsOver: new BarsOver(), overview: new Overview(), banners: new Banners(),
            pill: new Pill(() => this._home(), () => this._openWindows()),
            key: new SwitcherKey(() => this._openWindows()),
            touchKeyboard: new TouchKeyboard(),
        };
        this._dimmer = new Dimmer();
        attempt('read the settings', () => this._watchSettings());
        attempt('skip the overview at login', () => this._skipFirstOverview());
        attempt('silence "window is ready"', () => this._silenceReady());
        attempt('offer the status', () => {
            this._dbus = Gio.DBusExportedObject.wrapJSObject(DBUS_XML, this);
            this._dbus.export(Gio.DBus.session, DBUS_PATH);
        });
        this._loadPopups();

        const later = () => this._later();
        for (const [source, signals] of [
            [global.display, ['notify::focus-window', 'restacked', 'window-created', 'in-fullscreen-changed']],
            [global.workspace_manager, ['active-workspace-changed']],
            [Main.layoutManager, ['monitors-changed', 'startup-complete']],
        ]) {
            for (const signal of signals)
                attempt(`watch ${signal}`, () => source.connectObject(signal, later, this));
        }
        // a dock that builds itself anew (a changed setting, a new icon) is there again at that moment
        attempt('watch for new docks', () => {
            const group = Main.layoutManager.uiGroup;
            const added = GObject.signal_lookup('child-added', Clutter.Actor.$gtype) ? 'child-added' : 'actor-added';
            group.connectObject(added, later, this);
        });
        // with an app in front, the Super key is a home key (the overview is off then)
        attempt('watch the Super key', () => global.display.connectObject('overlay-key', () => {
            if (this._mode === 'app' && this._quiet)
                this._home();
        }, this));
        // a safety net: gestures and docks can be added at any time without a signal for it
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 5, () => {
            this._sync();
            return GLib.SOURCE_CONTINUE;
        });
        this._sync();
    }

    disable() {
        // also runs when the screen locks: the lock screen needs its top bar
        for (const source of [global.display, global.workspace_manager, Main.layoutManager, Main.layoutManager.uiGroup])
            attempt('stop watching', () => source.disconnectObject(this));
        for (const id of [this._timer, this._idle]) {
            if (id)
                GLib.source_remove(id);
        }
        this._timer = this._idle = 0;
        for (const [name, part] of Object.entries(this._parts))
            attempt(`end ${name}`, () => part.off());
        for (const window of [...this._windows.keys()])
            this._forget(window);
        this._undoReady?.();
        this._undoReady = null;
        attempt('bright again', () => this._dimmer.off());
        this._monitor?.cancel();
        this._monitor = null;
        attempt('end the status', () => this._dbus?.unexport());
        this._dbus = null;
        this._parts = null;
    }

    // ------------------------------------------------------------ where is Tapdeck?
    _later() {
        this._idle ||= GLib.idle_add(GLib.PRIORITY_HIGH, () => {
            this._idle = 0;
            this._sync();
            return GLib.SOURCE_REMOVE;
        });
    }

    _isTapdeck(window) {
        // the preview is an ordinary app that only looks like Tapdeck
        return window?.get_wm_class() === WM_CLASS && !window.get_title()?.endsWith('(preview)');
    }

    _look() {
        const types = [Meta.WindowType.NORMAL, Meta.WindowType.DIALOG, Meta.WindowType.MODAL_DIALOG,
            Meta.WindowType.UTILITY];
        const workspace = global.workspace_manager.get_active_workspace();
        const windows = global.get_window_actors().map(actor => actor.meta_window)
            .filter(w => w && !this._gone.has(w) && !w.is_override_redirect() && types.includes(w.window_type));
        for (const window of windows) {
            if (this._isTapdeck(window) && !this._windows.has(window))
                this._remember(window);
        }
        this._window = [...this._windows.keys()].find(w => !w.minimized && this._fills(w)) ?? null;
        if (!this._window)
            return 'away';
        const seen = windows.filter(w => !w.minimized && w.located_on_workspace(workspace));
        const top = global.display.sort_windows_by_stacking(seen).at(-1);
        this._topFull = !!top?.is_fullscreen();
        // nothing at all here: Tapdeck is on another workspace, and the pill leads back to it
        return top && this._isTapdeck(top) ? 'front' : 'app';
    }

    _fills(window) {
        if (window.is_fullscreen())
            return true;
        // full screen is lost for a moment now and then (Tapdeck takes it back): not a reason to flicker
        const frame = window.get_frame_rect();
        const screen = global.display.get_monitor_geometry(Math.max(window.get_monitor(), 0));
        return frame.width >= screen.width * 0.95 && frame.height >= screen.height * 0.9;
    }

    _remember(window) {
        const later = () => this._later();
        const ids = ['notify::minimized', 'notify::title', 'size-changed'].map(s => window.connect(s, later));
        ids.push(window.connect('unmanaged', () => {
            this._windows.delete(window);
            this._gone.add(window);
            this._sync();       // closed or crashed: the desktop comes back now, not a moment later
        }));
        this._windows.set(window, ids);
    }

    _forget(window) {
        attempt('forget a window', () => this._windows.get(window).forEach(id => window.disconnect(id)));
        this._windows.delete(window);
    }

    // ------------------------------------------------------------ what follows from it
    _sync() {
        // when in doubt: a normal desktop
        this._mode = attempt('find the window', () => this._look()) ?? 'away';
        // minimised or another app raised with a key (Super+H, Super+1): the lock screen comes back
        if (this._mode !== 'front' && this._windows.size && attempt('look for the lock', isLocked)) {
            attempt('keep the lock in front', () => Main.activateWindow(this._window ?? [...this._windows.keys()][0],
                global.display.get_current_time_roundtrip()));
        }
        const {on_top: onTop, bars_in_apps: barsInApps, shift_enter: shiftEnter} = this._settings;
        const front = this._mode === 'front';
        const app = this._mode === 'app' && onTop;
        this._quiet = front || (app && !barsInApps);
        const want = {
            swipes: this._quiet,
            bars: this._quiet,
            // also without "on top": Tapdeck behind the app still counts as full screen for GNOME, and without
            // the bar there would be no way back by touch. Not over an app that is full screen itself.
            barsOver: this._mode === 'app' && (!onTop || barsInApps) && !this._topFull,
            overview: this._quiet,
            banners: front && onTop,
            popups: front || app,
            pill: app,
            key: this._mode === 'app' && shiftEnter,
            touchKeyboard: front && this._noKeyboard,
        };
        // first what ends, then what begins: both kinds of "bars" work on the same bar
        for (const [name, part] of Object.entries(this._parts)) {
            if (!want[name])
                attempt(name, () => part.off());
        }
        for (const [name, part] of Object.entries(this._parts)) {
            if (want[name])
                attempt(name, () => part.on());
        }
    }

    _home() {
        if (!this._window)
            return;
        // with a fresh time: GNOME raises a window but keeps the focus from it when the time looks old
        attempt('go back to Tapdeck', () =>
            Main.activateWindow(this._window, global.display.get_current_time_roundtrip()));
    }

    // Tapdeck finds this file when its window gets the focus a moment later, and opens its list. (No signal
    // to its process: that would end a Tapdeck that doesn't know it.)
    _openWindows() {
        attempt('ask for the list of windows', () => GLib.file_set_contents(
            GLib.build_filenamev([GLib.get_user_runtime_dir(), 'tapdeck-windows']), new TextEncoder().encode('open')));
        this._home();
    }

    // ------------------------------------------------------------ set up once
    _watchSettings() {
        const file = Gio.File.new_for_path(
            GLib.build_filenamev([GLib.get_user_config_dir(), 'tapdeck', 'settings.json']));
        const read = () => {
            try {
                const [, bytes] = file.load_contents(null);
                const saved = JSON.parse(new TextDecoder().decode(bytes));
                for (const key of Object.keys(this._settings))
                    this._settings[key] = typeof saved[key] === 'boolean' ? saved[key] : SETTINGS[key];
                if (saved.dim !== this._savedDim) {         // (all settings were put back, for one)
                    this._savedDim = saved.dim;
                    attempt('dim the screen', () => this._dimmer.set(saved.dim));
                }
                const off = saved.osk_disabled;         // "gnome" or "gnome-touch" (osk.py)
                this._noKeyboard = Array.isArray(off) && off.some(name => `${name}`.startsWith('gnome'));
            } catch {
                // not there yet, or just being replaced: keep what we know
            }
        };
        read();
        this._monitor = file.monitor(Gio.FileMonitorFlags.WATCH_MOVES, null);
        this._monitor.connect('changed', () => {
            read();
            this._later();
        });
    }

    // GNOME opens the overview after login. Without one in the session mode it just shows the desktop.
    _skipFirstOverview() {
        const mode = Main.sessionMode;
        if (!Main.layoutManager._startingUp || !this._settings.on_top || !mode.hasOverview)
            return;
        mode.hasOverview = false;
        // not tied to this extension being enabled: the start must end with the overview allowed again
        const id = Main.layoutManager.connect('startup-complete', () => {
            Main.layoutManager.disconnect(id);
            // after the other handlers: dash-to-dock does the same trick and puts back what it found
            GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                mode.hasOverview = true;
                attempt('reset the overview', () => {
                    if (!Main.overview.visible)     // it would start half open the first time
                        Main.overview._overview.controls._stateAdjustment.value = 0;
                });
                return GLib.SOURCE_REMOVE;
            });
        });
    }

    // "<window> is ready": not over Tapdeck, and never about Tapdeck coming to the front.
    _silenceReady() {
        const quiet = source => source?.constructor?.name === 'WindowAttentionSource' &&
            ((this._mode === 'front' && this._settings.on_top) || this._isTapdeck(source._window));
        this._undoReady = override(Main.messageTray, 'add', add => function (source, ...rest) {
            if (!attempt('check a notification', () => quiet(source)))
                add.call(this, source, ...rest);
        });
    }

    // Loaded separately: a module that moved must not keep the whole extension from loading.
    async _loadPopups() {
        const parts = this._parts;
        const load = name => import(`resource:///org/gnome/shell/ui/${name}.js`).catch(e => {
            attempt(`load ${name}`, () => {
                throw e;
            });
        });
        const modules = [await load('switcherPopup'), await load('workspaceSwitcherPopup')];
        if (this._parts !== parts)
            return;             // disabled meanwhile
        parts.popups = attempt('set up the popups', () => new Popups(...modules)) ?? {on() {}, off() {}};
        this._sync();
    }

    // ------------------------------------------------------------ D-Bus, for Tapdeck's list of open windows
    // Only while Tapdeck runs. The window used last comes first.
    _appWindows() {
        if (!this._windows.size)
            return [];
        return global.display.get_tab_list(Meta.TabList.NORMAL_ALL, null)
            .filter(w => !this._isTapdeck(w) && !this._gone.has(w));
    }

    _withWindow(id, what, fn) {
        return attempt(what, () => {
            const window = this._appWindows().find(w => `${w.get_id()}` === id);
            if (window)
                fn(window, global.display.get_current_time_roundtrip());
            return !!window;
        }) ?? false;
    }

    Windows() {
        const windows = attempt('list the windows', () => this._appWindows()) ?? [];
        return JSON.stringify(windows.map(window => {
            const app = attempt('find the app of a window', () =>
                Shell.WindowTracker.get_default().get_window_app(window));
            return {
                id: `${window.get_id()}`,
                title: window.get_title() ?? '',
                wm_class: window.get_wm_class() ?? '',
                app_id: app?.get_id() ?? '',
                app: app?.get_name() ?? '',
                icon: attempt('find the icon of an app', () =>
                    app?.get_app_info()?.get_icon()?.to_string()) ?? '',
                minimized: window.minimized,
                workspace: window.get_workspace()?.index() ?? -1,
            };
        }));
    }

    Activate(id) {
        return this._withWindow(id, 'show a window', (window, time) => Main.activateWindow(window, time));
    }

    Close(id) {
        return this._withWindow(id, 'close a window', (window, time) => window.delete(time));
    }

    Dim(level) {
        return attempt('dim the screen', () => {
            this._dimmer.set(level);
            return true;
        }) ?? false;
    }

    // Information only, for Tapdeck's settings page and the tests.
    Status() {
        return JSON.stringify({
            version: this.metadata.version,
            mode: this._mode,
            ...this._settings,
            no_keyboard: this._noKeyboard,
            bar: Main.layoutManager.panelBox.visible,
            overview: Main.overview.visible,
            pill: this._parts.pill.visible,
            key: this._parts.key.active,
            dim: this._dimmer.level,
            dimmed: this._dimmer.shown,
            problems,
        });
    }
}
