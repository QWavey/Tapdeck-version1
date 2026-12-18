// Tapdeck kiosk: switch off GNOME Shell's touch gestures (edge swipes) while enabled.
// GNOME Shell attaches its gesture recognizers to the stage as Clutter actions; disabling them
// is the approach used by the "Disable Gestures" extensions. Re-checked every few seconds,
// because the shell can add gestures later (after unlock, after a monitor change).
import GLib from 'gi://GLib';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

export default class TapdeckKiosk extends Extension {
    enable() {
        this._off = new Set();
        this._apply();
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 5, () => {
            this._apply();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _apply() {
        for (const action of global.stage.get_actions()) {
            if (action.enabled) {
                action.enabled = false;
                this._off.add(action);
            }
        }
    }

    disable() {
        if (this._timer) {
            GLib.source_remove(this._timer);
            this._timer = 0;
        }
        for (const action of this._off ?? [])
            action.enabled = true;
        this._off = null;
    }
}
