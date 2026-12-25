"""User settings (~/.config/tapdeck/settings.json) and colour themes."""
import json
import os

def config_file():
    """Resolved when settings are loaded (not at import), so XDG_CONFIG_HOME set later counts."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "tapdeck", "settings.json")

DEFAULTS = {
    "theme": "dark",          # dark | graphite | light | contrast
    "accent": "yellow",
    "accent_own": False,      # you have picked it. Else each launcher theme has its own one (LOOKS)
    "text_size": "M",          # S | M | L
    "launcher": "tiles",      # home page: tiles | cards | thumb | glass | dots (launchers.py)
    "wallpaper": "",          # a picture behind the launcher themes; "" = the theme's own
    "navigation": "auto",     # lower edge of an upright phone: bar (five buttons) | line | buttons (three); auto = line with a launcher theme
    "home_icons": [],         # icons of the launcher themes that you moved, in your order ("app:id", "own:page")
    "home_off": [],           # ... and those you took away
    "columns": 3,              # home tiles per row: 2 | 3 | 4
    "fullscreen": "auto",      # auto | on | off
    "terminal": "auto",
    "hold": "auto",            # auto | close | wait
    "show_clock": True,
    "show_status": True,
    "setup_script": "",
    "animations": True,
    "last_update": "",
    "favourites": [],          # app ids
    "recent": [],              # app ids, newest first
    "hidden_tiles": [],        # home tile keys the user turned off
    "upd_full": True,          # full-upgrade (else safe upgrade)
    "upd_autoremove": True,
    "upd_clean": True,
    "blank_secs": 600,
    "dim": 1.0,                # how bright Tapdeck's own dimming (GNOME) leaves the screen; the extension reads it at the login
    "rotation": "",            # X11: the rotation you kept, set again at every start ("" = never changed)
    "files_hidden": False,
    "files_sort": "name",     # name | date | size
    "welcomed": False,
    "updates_available": -1,   # from the last check; -1 = unknown
    "tile_order": [],          # home tile labels in the user's order (others follow in default order)
    "hide_cursor": True,
    "tap_sound": "medium",      # off | low | medium | high
    "key_sounds": True,         # typing sounds (physical and on-screen keyboard), as loud as the tap sound
    "osk_asked": False,
    "float_keys": "auto",       # Tapdeck's keyboard over other programs (floatkeys.py): auto (= PocketTerm OS) | on | off
    "upd_reboot": False,        # restart by itself (after 30 s) when an update needs it
    "update_seen": "",          # end of the last system update whose result was shown
    "saver_secs": 300,          # Tapdeck's own screen saver after this many quiet seconds (0 = never)
    "saver_lock": False,        # ask for the password when the screen saver ends
    "keep_cool": True,          # the desktop's invisible background work pauses while Tapdeck runs (cool.py)
    "power_button": "ask",      # ask | poweroff | sleep | reboot | system (= leave it to the desktop)
    "power_asked": False,       # the one-time offer to set up the power button was shown
    "real_off_asked": False,    # Pi 5: the one-time question whether Shut down shall cut the power was shown
    "auto_update": True,
    "auto_install": False,
    "viewer_font": 14,
    "tapdeck_latest": "",       # newest Tapdeck release the background check saw
    "term_logs": False,
    "offer_missing": True,      # offer to install what an app lacks (missing.py)
    "missing_off": [],          # names of the apps you don't want that for
    "snippets": [],             # your saved terminal commands (Terminal ⋯ → Saved commands)
    "awake_apps": False,        # keep the screen on while an app runs in a terminal tab         # save each terminal tab's output to ~/Documents/terminal-logs when it closes          # text viewer size (A- / A+)      # install new Tapdeck versions in the background (then offer Restart)
    "rescue_key": "",           # version that registered the Ctrl+Alt+R desktop shortcut
    "bright_method": "auto",    # Display → Advanced: which brightness control to use
    "seen_version": "",         # last version whose "What's new" was shown        # check for Tapdeck and system updates every 3 hours
    "osk_disabled": [],         # which system keyboards Tapdeck turned off (to turn exactly those back on)
    "apps_in": "tapdeck",      # tapdeck | desktop : where terminal apps open
    "term_font": 15,        # hidden while full screen
    "on_top": False,           # full screen above every other window (steps aside for launched apps)
    "bars_in_apps": False,     # GNOME: the desktop's bars are back while an app is in front of Tapdeck
    "shift_enter": True,       # Shift+Enter shows the open windows (switcher.py), on GNOME from every app
    "kiosk": "",               # who switched the GNOME extension on: "" | on_top | user | off (see startup.py)
    "github_token": "",        # only against GitHub's limit on requests
    "forms": [],               # saved command forms: {"name", "tool", "sub", "values", "root", "cwd"}
    "form_last": {},           # program -> the values its form had when it ran last (never passwords)
    "form_mode": {},           # program -> "all": its form opens with all options (else step by step)
    "form_favs": [],           # own scripts among the favourites (their paths)
    "app_opts": {},            # app id -> {"root": bool, "hold": "auto"|"wait", "args": str}
}

ACCENTS = {
    "yellow": "#f2c200",
    "orange": "#ff7a1a",
    "red": "#f0524f",
    "pink": "#e43d7d",
    "blue": "#3d7eff",
    "teal": "#1fb5a8",
    "green": "#2fbf71",
    "lime": "#b8e62a",
}

THEMES = {
    "dark":     {"bg": "#17181b", "bar": "#101113", "tile": "#25272b", "tile2": "#2e3035", "fg": "#ebe8e2", "mut": "#8f9399", "line": "#33363b"},
    "graphite": {"bg": "#0f1012", "bar": "#08090a", "tile": "#1b1c1f", "tile2": "#24262a", "fg": "#e4e2dd", "mut": "#868a90", "line": "#2a2c30"},
    "light":    {"bg": "#e9e7e2", "bar": "#dcd9d2", "tile": "#f7f6f3", "tile2": "#ffffff", "fg": "#1c1d1f", "mut": "#5b5e64", "line": "#c9c6be"},
    "contrast": {"bg": "#000000", "bar": "#000000", "tile": "#1a1a1a", "tile2": "#2a2a2a", "fg": "#ffffff", "mut": "#d0d0d0", "line": "#ffffff"},
}

# the pages of the launcher themes have colours that go with their wallpaper (as long as the theme is a dark one)
LOOKS = {
    "cards": {"bg": "#101113", "bar": "#0b0c0d", "tile": "#1e1f23", "tile2": "#2a2b30", "fg": "#f4f2ed", "mut": "#9a9da4", "line": "#33353b", "acc": "#f2c200"},
    "thumb": {"bg": "#081418", "bar": "#050e11", "tile": "#12262b", "tile2": "#1b363c", "fg": "#ffffff", "mut": "#9fb4b6", "line": "#234147", "acc": "#35d0ba"},
    "glass": {"bg": "#101228", "bar": "#0a0c1d", "tile": "#26244a", "tile2": "#343060", "fg": "#ffffff", "mut": "#b0aecb", "line": "#3d3a66", "acc": "#ffa45c"},
    "dots":  {"bg": "#000000", "bar": "#000000", "tile": "#17181b", "tile2": "#242529", "fg": "#ffffff", "mut": "#9a9a9e", "line": "#2c2d31", "acc": "#ff5247"},
}

TEXT_SCALE = {"S": 0.88, "M": 1.0, "L": 1.18}


def mix(a, b, part):
    a, b = (tuple(bytes.fromhex(c.lstrip("#"))) for c in (a, b))
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * part) for x, y in zip(a, b))


def text_on(color):
    """Black or white text, whichever reads better on `color`."""
    return "#141414" if contrast("#141414", color) >= contrast("#ffffff", color) else "#ffffff"


def brightness(color):
    """0 (black) to 1 (white), the way eyes see it (WCAG)."""
    c = color.lstrip("#")
    parts = [int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (v / 12.92 if v <= 0.04 else ((v + 0.055) / 1.055) ** 2.4 for v in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    """1 (the same) to 21 (black on white); text needs about 3 to 4.5."""
    lo, hi = sorted((brightness(a), brightness(b)))
    return (hi + 0.05) / (lo + 0.05)


def shade(color, factor):
    c = color.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    f = lambda v: max(0, min(255, int(v * factor)))
    return "#%02x%02x%02x" % (f(r), f(g), f(b))


class Settings:
    def __init__(self, path=None):
        self.path = path or config_file()
        self.data, self.newer = self.start_values(), {}
        # the main file, else the backup kept from the save before (power lost mid-write, broken file)
        for candidate in (self.path, self.path + ".bak"):
            try:
                with open(candidate, encoding="utf-8") as fh:
                    loaded = json.load(fh)
            except (OSError, ValueError):
                continue
            if isinstance(loaded, dict):
                for k, v in loaded.items():
                    if k in DEFAULTS and type(v) is type(DEFAULTS[k]):
                        self.data[k] = v
                # of a newer Tapdeck: this one does not know them, but it must not lose them either
                self.newer = {k: v for k, v in loaded.items() if k not in DEFAULTS}
                break
        if self.data["accent"] not in ACCENTS:
            self.data["accent"] = DEFAULTS["accent"]
        if self.data["theme"] not in THEMES:
            self.data["theme"] = DEFAULTS["theme"]
        if self.data["launcher"] != "tiles" and self.data["launcher"] not in LOOKS:
            self.data["launcher"] = "tiles"
        if self.data["text_size"] not in TEXT_SCALE:
            self.data["text_size"] = "M"
        if self.data["columns"] not in (2, 3, 4):
            self.data["columns"] = 3

    def __getitem__(self, k):
        return self.data[k]

    def set(self, k, v):
        self.data[k] = v
        self.save()

    # not preferences but notes about what Tapdeck changed or showed, and things you made yourself (forms,
    # saved commands): "Reset all settings" keeps them. The rotation too: the screen does not turn back now
    KEEP = ("rotation", "osk_disabled", "osk_asked", "real_off_asked", "kiosk", "rescue_key", "seen_version", "update_seen", "last_update",
            "forms", "form_last", "form_mode", "form_favs", "snippets", "github_token")

    @staticmethod
    def start_values():
        from .device import is_phone
        return dict(DEFAULTS, saver_secs=0) if is_phone() else dict(DEFAULTS)     # (a phone's screen just goes off)

    def reset(self):
        self.data = dict(self.start_values(), **{k: self.data[k] for k in self.KEEP})
        self.data["welcomed"] = True
        self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({**self.newer, **self.data}, fh, indent=2)
            try:
                os.chmod(tmp, 0o600)    # may hold a GitHub token: owner only
            except OSError:
                pass
            if os.path.exists(self.path):
                try:
                    os.replace(self.path, self.path + ".bak")     # the last good file, for the loader
                except OSError:
                    pass
            os.replace(tmp, self.path)
            self._told = False
        except OSError as exc:
            if not self._told and self.failed:   # said once: otherwise everything looks saved until the next start
                self._told = True
                self.failed(exc.strerror or str(exc))

    failed, _told = None, False                  # failed(why): the settings could not be saved

    def look_bg(self):
        """The page colour of the launcher theme, "" without one"""
        return LOOKS[self.data["launcher"]]["bg"] if self.data["launcher"] in LOOKS and self.data["theme"] in ("dark", "graphite") else ""

    def own_accent(self):
        """Has somebody picked the accent? (Before "accent_own" was there: another one than the first)"""
        return bool(self.data["accent_own"]) or self.data["accent"] != "yellow"

    def palette(self):
        p = dict(THEMES[self.data["theme"]])
        p["acc"] = ACCENTS[self.data["accent"]] if self.own_accent() or self.data["launcher"] not in LOOKS else LOOKS[self.data["launcher"]]["acc"]
        if self.look_bg():
            p.update({k: v for k, v in LOOKS[self.data["launcher"]].items() if k != "acc"})
        p["on_acc"] = text_on(p["acc"])
        # under the finger: darker, but only as far as what stands on it can still be read, else brighter
        p["acc_dn"] = next((c for c in (shade(p["acc"], k) for k in (0.8, 0.9)) if contrast(c, p["on_acc"]) >= 4.5), mix(p["acc"], "#ffffff", .22))
        # a row or a tile under the finger that keeps its colours: seen in every theme (tile2 alone is white on white in the light one)
        p["held"] = next((c for c in (mix(p["tile2"], p["acc"], k / 20) for k in range(4, 11)) if contrast(c, p["tile"]) > 1.12), mix(p["tile2"], p["acc"], .5))
        # the accent as the colour of text and thin icons: it can be read on the page and on what lies on it, in every theme
        p["ink"] = p["acc"]
        for part in range(1, 30):
            if min(contrast(p["ink"], p[k]) for k in ("bg", "tile")) >= 4.5:
                break
            p["ink"] = mix(p["acc"], "#000000" if brightness(p["bg"]) > .5 else "#ffffff", part / 30)
        return p
