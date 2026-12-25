"""Tapdeck: touch launcher for the PocketTerm35 (640 x 480). Layout: BIG-6 concept.

This file is the frame: window, status bar, nav bar, page transitions, dialogs and
background work. The pages themselves live in pages_main.py and pages_conn.py.
"""
import glob
import importlib
import os
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

from . import ui as _ui
from . import launcher_pages
from . import anim, appicons, bt, catalog, device, monitor, net, privileged, screen, session, smooth, switcher, sysinfo, windows
from .pages_main import MainPages
from .keynav import type_into
from .settings import TEXT_SCALE, Settings
from .ui import Board, BoardPlace, Button, Gestures, Keyboard, NavButton, Pressable, ProgressBar, ScrollArea, draw_icon, round_rect

APP_NAME = "Tapdeck"
from . import __version__ as VERSION  # noqa: E402  (single source of the version)
SLIDE_MS = 230


class Asked:
    """What a page has asked its worker threads while it was built, and the answers that came until it is shown"""

    def __init__(self):
        self.lock, self.open, self.waiting, self.got = threading.Condition(), True, 0, []

    def asked(self):
        with self.lock:
            self.waiting += 1

    def said(self, done, res):
        """An answer (any thread). False: too late, the page is on its way"""
        with self.lock:
            self.waiting -= 1
            if self.open:
                self.got.append((done, res))
                self.lock.notify()
            return self.open

    def answers(self):
        with self.lock:
            got, self.got = self.got, []
        return got

    def wait(self, seconds):
        """Until there is another answer. False: there is none to come, or not in this time"""
        with self.lock:
            if not self.got and self.waiting and seconds > 0:
                self.lock.wait(seconds)
            return bool(self.got)

    def close(self):
        with self.lock:
            self.open = False
        return self.answers()


class Kept:
    """A page that stays when another one comes: its place in the history, its frames, its object, what it depends on, the picture behind the status bar, what was
    tapped on it"""

    def __init__(self, at, body, page, sign, bar, tap):
        self.at, self.body, self.clip, self.page, self.sign, self.bar, self.tap = at, body, body.master, page, sign, bar, tap


class Tapdeck(MainPages):
    def __init__(self, root, args):
        self.root = root
        self.args = args
        self.preview = bool(getattr(args, "preview", False))
        if not self.preview and os.name == "posix":
            # first thing: only one Tapdeck at a time (an older one is ended); before the slow loading
            from . import rescue
            try:
                rescue.claim_single_instance()
            except Exception:
                pass
        self.s = Settings()
        self.s.failed = lambda why: root.after(60, lambda: self.toast(f"The settings could not be saved: {why}"))
        self.phone = device.is_phone()
        self.device = "PocketTerm" if self.preview and not device.ptos() else device.name()
        self.pi = self.preview and not device.ptos() or device.is_pi()
        self.pi5 = device.is_pi5()
        self.ptos = device.ptos()
        self.safe = device.safe_area()
        anim.ENABLED = self.s["animations"]
        ProgressBar.is_away = self.is_away        # what moves rests while nobody can see it
        self.stack = []          # navigation history: list of (page_name, kwargs)
        self._back_hint = {}     # stack index -> where the tile you tapped there was
        self.came_from = None    # its name, while Back builds the page
        self.status = {}
        self.toast_job = None
        self.overlay = None
        self.update_job = None
        self.pkg_installs = None  # Update → Packages (pages_pkgs.Installs)
        self._page_token = None
        self.apps, self.cats, self.kept = [], [], []
        self.sessions, self.term_cur = [], 0      # Tapdeck terminal sessions
        self.form_state = {}     # command forms being filled in (pages_form.py)
        self.runs = []           # what was started from forms, newest last (pages_run.py)
        self._setup_backends()
        root.title(APP_NAME + (" (preview)" if self.preview else ""))
        root.minsize(320, 320)
        self._geometry()
        # on a phone every part keeps its picture, so that panels and pages move in one piece (smooth.py). A Raspberry Pi has no memory to spare for that
        self.smooth = self.phone and not self.preview and smooth.switch_on(root)
        if self.smooth:
            anim.FRAME_MS = 6                    # (these screens show 90 to 120 pictures a second)
            if not device.has_keyboard():        # Tk asks X for help with accents for every single button, two questions each: a fifth of the time a page needs
                root.tk.call("tk", "useinputmethods", "0")
                root.bind_all("<KeyPress>", self._accents, add="+")
        Pressable.gestures = Gestures(root)
        Pressable.gestures.rise = (lambda w: self.nav_style() != "buttons" and (f"{w}.".startswith(f"{self.nav}.") or ".loweredge" in str(w)), self._rise)
        Pressable.gestures.edges = lambda: not self.three_keys()
        Pressable.gestures.flick = self.flick
        Pressable.gestures.lead = lambda *a: self.recents is not None and self.recents.lead(*a)
        Pressable.gestures.pull = self._pull_down, self._sb_release
        Pressable.gestures.turn = self.turn_page
        Pressable.gestures.middle = lambda: self.phone or self.tall()
        root.bind("<Delete>", lambda e: switcher.on_delete(self))
        root.bind("<FocusIn>", self._windows_asked, add="+")
        # Esc: a page may use it first (clear the Files filter / viewer search), otherwise Back
        root.bind("<Escape>", lambda e: "break" if self.terminal_key(e) or self.page_key(e) else self.back())
        root.bind("<Key>", self._key)
        root.bind_all("<FocusIn>", lambda e: setattr(self, "_last_focus", e.widget)
                      if isinstance(e.widget, tk.Widget) and e.widget is not self.root else None, add="+")
        root.bind_class("TapdeckKeys", "<KeyPress>", self._key_sound)
        self._hear_keys(root)
        root.bind_all("<FocusIn>", lambda e: isinstance(e.widget, tk.Widget) and self._hear_keys(e.widget), add="+")
        if self.s["tap_sound"] != "off" and os.name == "posix":
            from . import sound as _sound
            root.after(3000, lambda: _sound.warm(self.s["tap_sound"]))
        from .cover import Cover
        self.cover = Cover(self)          # screen saver, lock screen, power button window
        Keyboard.more = staticmethod(lambda: self.phone or (not self.preview and os.name == "posix" and not device.has_keyboard()))
        from .floatkeys import FloatKeys
        self.float_keys = FloatKeys(self)
        if self.ptos:                             # (it needs X11, and Composite)
            from .recents import Recents
            self.recents = Recents(self)
        from .volume import VolumeBar
        self.volume = VolumeBar(self)
        root.protocol("WM_DELETE_WINDOW", self._close_asked)
        self._focused = True
        self.touched()
        root.bind_all("<ButtonPress>", self.touched, add="+")
        root.bind_all("<KeyPress>", self.touched, add="+")
        root.bind_all("<B1-Motion>", self.touched, add="+")
        root.bind_all("<ButtonRelease>", self.touched, add="+")
        self.icons = appicons.Icons(self)
        self.reload_apps(getattr(args, "menu", None))
        self.build()
        from .keynav import KeyNav
        self.keynav = KeyNav(self)
        from . import sound
        Pressable.tap_hook = lambda kind: (device.buzz(), self.click_sound(kind))
        from . import terminal as _term
        _term.LAUNCH_HOOKS.append(lambda: self.call_soon(self.step_aside))
        root.bind("<FocusIn>", self._regain_top, add="+")
        root.bind("<FocusOut>", self._lost_focus, add="+")
        # a tap on Tapdeck = you're back (not on its keyboard over another program)
        root.bind_all("<ButtonPress-1>", lambda e: self.float_keys.owns(e.widget) or self._regain_top(), add="+")
        self.apply_on_top()
        self._start_hotplug()
        if self.ptos and not self.preview:
            self.root.after(5000, self._jobs_look)
        self._start_rescue()
        self._start_cover()
        self.start_ui_server()
        root.after(1500, self.restore_rotation)
        root.after(90 * 1000, self._auto_update_tick)    # first check shortly after start
        root.after(1800, self.ready_board)
        root.after(3200, lambda: launcher_pages.make_ready(self))
        self.go("home", reset=True)
        root.after(300, lambda: self.bg(self._read_the_rest))
        self._tick_status()
        root.after(1200, self._resume_update)
        self._prepare_quick(2500)
        from . import __version__
        last = self.s["seen_version"]
        if not last and self.s["welcomed"]:
            last = "1.9.0"          # updated from before "What's new" existed: show what came since
        if last != __version__:
            self.s.set("seen_version", __version__)
        if not self.s["welcomed"]:
            root.after(600, self.welcome)
        elif last and last != __version__:
            root.after(900, lambda: self.whats_new(last))
        elif not self.s["osk_asked"] and not self.preview and not self.phone:       # (there it may be the only one)
            root.after(1500, self.ask_osk)

    def _setup_backends(self):
        if self.preview:
            from . import preview
            self.screen = preview.PreviewScreen()
            self.monitor = preview.PreviewMonitor()
            self.session = preview.PreviewSession()
            self.files_backend = preview.PreviewFiles()
            self.audio = preview.PreviewAudio()
            self.selfupdate = preview.PreviewSelfUpdate()
            self.pkg_backend = preview.PreviewUpgrades()
            self.startup = preview.PreviewStartup()
            self.cli = preview.PreviewCli()
            self.windows = preview.PreviewWindows()
            self.net = preview.PreviewNet()
            self.bt = preview.PreviewBt()
            self.root_runner = preview.PreviewRoot(self.root, self.net)
            self.snapshot = preview.snapshot
            self.app_dirs = [preview.APPS_DIR]
            self.icon_loader = preview.PreviewIcons
        else:
            self.net, self.bt, self.screen = net, bt, screen
            self.monitor = monitor.Backend()
            self.session = session
            self.windows = windows
            from . import audio, files
            self.files_backend = files
            self.audio = audio
            self.root_runner = privileged.Root(self.root)
            self.snapshot = sysinfo.snapshot
            self.app_dirs = None
            self.icon_loader = appicons.Loader

    LATER = {"cli": "cliform", "selfupdate": "selfupdate", "startup": "startup"}

    def __getattr__(self, name):
        """Three parts that the first page doesn't wait for: imported when something asks for them."""
        if name not in self.LATER:
            raise AttributeError(name)
        setattr(self, name, importlib.import_module("." + self.LATER[name], __package__))
        return getattr(self, name)

    def _read_the_rest(self):
        """The pages, before the first tap on them needs them."""
        for name in ("pages_conn", "pages_extra", "pages_files", "pages_guide", "pages_formlists", "pages_viewer", "pages_pkgs",
                     "missing", "quick", "popup", "setupwrap", "selfupdate", "startup", "whatsnew"):
            importlib.import_module("." + name, __package__)

    # ------------------------------------------------------------ window and style
    # ------------------------------------------------------------ on-top (kiosk) mode
    def apply_on_top(self):
        on = self.s["on_top"]
        self._geometry()
        try:
            self.root.attributes("-topmost", bool(on))
            if on:
                self.root.lift()
        except tk.TclError:
            pass
        if not self.preview and not self.ptos:       # (PocketTerm OS has no bars)
            # a moment later: at start the window comes first, and quick switching counts once
            if getattr(self, "_bars_job", None):
                self.root.after_cancel(self._bars_job)
            self._bars_job = self.root.after(1500, self._desktop_bars)

    def _desktop_bars(self):
        """In full screen the desktop's own bars go away (and come back with a window). KDE and XFCE: in
        on-top mode."""
        self._bars_job = None
        if getattr(self, "_bars_busy", False):      # switched again meanwhile: once more afterwards
            self._bars_again = True
            return
        self._bars_busy, self._bars_again = True, False
        from . import startup
        on, owner, full = self.s["on_top"], self.s["kiosk"], self._want_full

        def work():
            res = startup.follow_on_top(on, owner, full)
            if getattr(self, "guard", None):
                with self._guard_lock:
                    startup.follow_guarded(self.guard, on or self.cover.locked, full, res[0], getattr(self, "_aside", False) and not self.cover.locked)
            return res

        def done(res):
            self._bars_busy = False
            if len(res) == 2:                       # (3 = it failed: nothing to remember)
                if res[0] != owner and self.s["kiosk"] == owner:
                    self.s.set("kiosk", res[0])
                if "next login" in res[1]:
                    self.notify("GNOME hides its bars and swipes from now on, but only after you log out and in "
                                "once.", "Log out", self._logout, seconds=20)
                elif res[1]:
                    self.toast(res[1][:100])
            if self._bars_again:
                self._desktop_bars()
        self.bg(work, done)

    def switch_keys(self, force=False):
        """XFCE with "Stay on top", or while locked: Alt+Tab is off while Tapdeck itself is in front, or you could be
        stuck in an app. Called at every change; the last one that runs sees how it is then."""
        from . import bars
        if self.preview or not (self.s["on_top"] or force) or not getattr(self, "guard", None) or not bars.on_xfce():
            return

        def work():
            with self._guard_lock:
                locked = self.cover.locked
                self.startup.follow_guarded(self.guard, self.s["on_top"] or locked, True, "", getattr(self, "_aside", False) and not locked)
        self.bg(work)

    def lock_keys(self):
        """While locked, the desktop's window for typing a command (Alt+F2) is off, or it could end Tapdeck."""
        if self.preview or not getattr(self, "guard", None):
            return
        from .guard import GSetting, XfSetting
        keys = {GSetting("org.gnome.desktop.lockdown", "disable-command-line"): "true"} if session.on("GNOME") else {
            XfSetting("xfce4-keyboard-shortcuts", f"/commands/custom/{k}", "string"): "true" for k in ("<Alt>F2", "<Alt>F3", "<Primary><Alt>t")} \
            if session.on("XFCE") else {}

        def work():
            with self._guard_lock:
                self.guard.take(keys) if self.cover.locked else self.guard.give_back([k.id for k in keys])
        if keys:
            self.bg(work)
        self.switch_keys(force=True)

    def step_aside(self):
        """An app was opened: let its window be seen (Tapdeck goes below until you come back)."""
        if self.cover.open():                       # locked or dark meanwhile: it waits behind that
            self.cover.was_aside = True
            return
        self._left = False                          # becomes True when the app takes the keyboard
        self._aside_cover = False
        self._aside_until = time.monotonic() + 2.0
        self._aside = True                          # keys now belong to that app, not to "type to search"
        self.root.after_idle(self.float_keys.update)
        if not self.s["on_top"]:
            try:
                self.root.attributes("-topmost", False)
            except tk.TclError:
                pass
            return
        self.switch_keys()
        try:
            self.root.attributes("-topmost", False)
            self.root.lower()
        except tk.TclError:
            pass

    def _regain_top(self, e=None, typed=False):
        lost = getattr(self, "_lost_at", None)
        if self._opening is not None and getattr(self, "_left", False) and isinstance(lost, float) and time.monotonic() - lost > .35:
            self.opened()                        # the app was there and is gone: its icon goes too, at once. (Not after the blip when it opens)
        if not self._focused:
            gone, self._focused = self.is_away(), True
            if gone and not self.is_away():
                self._back_again()
            self.touched()                       # you are back: the time until the screen saver starts anew
        wait = getattr(self, "_aside_until", 0) - time.monotonic()
        left, aside = getattr(self, "_left", False), getattr(self, "_aside", False)
        if wait > 0 and e is not None and aside and left:
            # a blip while the app opens, or you went straight back: whoever has the focus then, counts
            self.root.after(int(wait * 1000) + 50, lambda: self._has_focus() and self._regain_top())
        if self.s["on_top"] and aside and not left and -18 < wait <= 0 and not typed and \
                getattr(self, "_aside_cover", False) is not True:
            return              # the app's window is not there yet: a tap meanwhile must not cover it
        if time.monotonic() > getattr(self, "_aside_until", 0):
            was, self._aside = getattr(self, "_aside", False), False     # you came back to Tapdeck
            if was:
                self._back_again()
                self.switch_keys()
            self.float_keys.update()
        if self.s["on_top"] and time.monotonic() > getattr(self, "_aside_until", 0):
            try:
                self.root.attributes("-topmost", True)
            except tk.TclError:
                pass

    def come_front(self):
        """Back from an app at once, not only when its window had time to open."""
        self._aside_until, self._left = 0, True
        self._regain_top()
        try:
            self.root.lift()
        except tk.TclError:
            pass

    recents = _overlay = None

    @property
    def overlay(self):
        """What lies on top of the page: a dialog, the quick settings, a floating window."""
        return self._overlay

    @overlay.setter
    def overlay(self, what):
        self._overlay = what
        if self.recents:
            self.recents.soon()

    def open_windows(self):
        """Swipe up from the bottom bar: what is running (recents.py on PocketTerm OS, else switcher.py)."""
        if self.overlay is None:
            switcher.toggle(self)

    def _windows_asked(self, e=None):
        """The GNOME extension brought us to the front because you want to see what is running."""
        if not self.preview and switcher.asked():
            self.come_front()
            if getattr(self.overlay, "switcher", None) is None:
                switcher.toggle(self, keys=True)
            else:
                self.overlay.switcher.fetch()

    def _has_focus(self):
        try:
            return self.root.focus_get() is not None
        except (tk.TclError, KeyError):
            return False

    def _geometry(self):
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        fs = self.s["fullscreen"]
        if self.args.windowed:
            fs = "off"
        elif self.args.fullscreen or self.s["on_top"]:
            fs = "on"
        full = fs == "on" or (fs == "auto" and (max(sw, sh) <= 800 and min(sw, sh) <= 600     # also turned
                                                or self.phone or device.phone_shape(sw, sh)))
        self._want_full = full
        if full:
            self.root.geometry(f"{sw}x{sh}+0+0")
            self.root.attributes("-fullscreen", True)
        else:
            self.root.attributes("-fullscreen", False)
            self.root.geometry("640x480")
        self._apply_cursor()
        if not getattr(self, "_full_watch", False):
            self._full_watch = True
            self.root.bind("<Configure>", self._check_full, add="+")
            self.root.bind("<Configure>", self._rewrap, add="+")
            self.root.bind("<Configure>", self._nav_fit, add="+")
            self._full_tick()

    wide = 640                   # px; the window's width that the texts are wrapped for

    def _extra(self):
        # (a dialog is a bit narrower than the window: it gets less than the whole difference)
        return self.wide - 640 if self.wide < 640 else int((self.wide - 640) * 0.86)

    def wrap(self, px):
        """Width of a text that takes `px` in a window of 640: the space beside it stays the same."""
        return px + self._extra()

    def _rewrap(self, e):
        """The window got another width (full screen, turned): what is on the screen follows."""
        if e.widget is not self.root or e.width == self.wide or e.width < 100:
            return
        before = self._extra()
        self.wide = e.width
        more = self._extra() - before

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, tk.Label) and int(str(c.cget("wraplength"))) > 0:
                    c.configure(wraplength=max(60, int(str(c.cget("wraplength"))) + more))
                walk(c)
        walk(self.root)

    def has_fan(self):
        """(Looked for once: it is not plugged in later.)"""
        if not hasattr(self, "_fan_there"):
            from . import fan
            self._fan_there = self.pi or any(fan.find().values())
        return self._fan_there

    def tall(self):
        """An upright phone: far more height than the pages were made for."""
        return self.root.winfo_height() >= 1.5 * self.root.winfo_width()

    def _check_full(self, e=None):
        """A swipe or the window manager can drop full screen (the panel shows up). Put it back."""
        if e is not None and e.widget is not self.root:
            return
        if getattr(self, "_want_full", False) and not getattr(self, "_full_job", None):
            try:
                if not bool(self.root.attributes("-fullscreen")):
                    now = time.monotonic()           # (at once; slower when somebody keeps fighting for it)
                    quick = now - getattr(self, "_refull_at", 0) > 2
                    self._refull_at = now
                    self._full_job = self.root.after(40 if quick else 250, self._refull)
            except tk.TclError:
                pass

    def _refull(self):
        self._full_job = None
        if getattr(self, "_want_full", False):
            try:
                self.root.attributes("-fullscreen", True)
                if self.s["on_top"]:
                    self.root.attributes("-topmost", True)
            except tk.TclError:
                pass

    def _full_tick(self):
        if getattr(self, "_closing", False):
            return
        self._check_full()
        self._keep_front()
        self._tick_full_job = self.root.after(5000 if self.nobody_looks() else 1500, self._full_tick)

    def _lost_focus(self, e=None):
        """On-top mode: the desktop took the focus (a swipe from the screen edge, a notification),
        so its top bar shows. Check again in a moment and take the focus back at once."""
        self._lost_at = time.monotonic()
        if not self._has_focus():
            self._left = True

        def settled():
            self._focused = self._has_focus()
            self.float_keys.update()             # (also over a window that nobody announced)
        self.root.after(200, settled)
        if self.s["on_top"] and getattr(self, "_want_full", False) and not getattr(self, "_aside", False):
            if not getattr(self, "_refocus_job", None):
                self._refocus_job = self.root.after(200, self._refocus)

    def _refocus(self):
        self._refocus_job = None
        try:
            if self.root.focus_get() is not None or getattr(self, "_aside", False) or not self.s["on_top"]:
                return                           # focus only moved inside Tapdeck, or an app is in front
        except (tk.TclError, KeyError):
            return
        self._unfocused = 2                      # the watchdog's "lost it" path, right now
        self._keep_front()

    def _keep_front(self):
        """GNOME and KDE show their top bar over a full-screen window as soon as it loses focus.
        In on-top mode, take focus back (and re-assert full screen) when nothing of ours has it,
        unless an app you opened from Tapdeck is in front."""
        if not (self.s["on_top"] and getattr(self, "_want_full", False)) or getattr(self, "_aside", False):
            self._unfocused = 0
            return
        try:
            has_focus = self.root.focus_get() is not None
        except (tk.TclError, KeyError):
            has_focus = True                    # a focused popup Tk doesn't know: leave it alone
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w, h = self.root.winfo_width(), self.root.winfo_height()       # (Tk doesn't learn that the screen was turned)
        covered = self.root.winfo_rooty() <= 0 and min(w, h) >= min(sw, sh) and max(w, h) >= max(sw, sh)
        self._unfocused = 0 if (has_focus and covered) else max(getattr(self, "_unfocused", 0), 1) + 1
        if self._unfocused >= 3:                # ~3 s: not a passing blip
            self._unfocused = 0
            try:
                if not covered:
                    # only when full screen was really lost: toggling it makes some window
                    # managers move the keyboard focus away from Tapdeck
                    self.root.attributes("-fullscreen", False)
                    self.root.attributes("-fullscreen", True)
                self.root.attributes("-topmost", True)
                self.root.lift()
                # give the focus back to the widget that had it (the terminal, a text field), not
                # to the bare window: keys typed then would go to "type to search" instead
                last, ov = getattr(self, "_last_focus", None), self.overlay
                if last is not None and ov is not None and not self.cover.open() \
                        and not (str(last) + ".").startswith(str(ov) + "."):
                    last = None                     # the keys are for what is open over the page
                target = last if last is not None and last.winfo_exists() else self.root
                target.focus_force()
            except tk.TclError:
                pass

    def _apply_cursor(self):
        """No mouse pointer on the touchscreen (full screen); normal pointer in a window."""
        hide = self.s["hide_cursor"] and getattr(self, "_want_full", False)
        cur = "none" if hide else ""
        try:
            self.root.option_add("*Cursor", cur if cur else "left_ptr")
            self.root.configure(cursor=cur)
            for w in self.root.winfo_children():
                self._cursor_all(w, cur)
        except tk.TclError:
            pass

    def _cursor_all(self, w, cur):
        try:
            w.configure(cursor=cur)
        except tk.TclError:
            pass
        for c in w.winfo_children():
            self._cursor_all(c, cur)

    def _fonts(self):
        k = TEXT_SCALE[self.s["text_size"]]
        fam = "DejaVu Sans"
        if fam not in tkfont.families(self.root):
            fam = tkfont.nametofont("TkDefaultFont").actual("family")
        px = lambda n: -max(9, round(n * k))
        self.f_body = (fam, px(17))
        self.f_bold = (fam, px(17), "bold")
        self.f_title = (fam, px(22), "bold")
        self.f_tile = (fam, px(19), "bold")
        self.f_small = (fam, px(13))
        self.f_nav = (fam, px(12))
        self.f_status = (fam, px(13))
        self.f_key = (fam, px(19), "bold")

    def build(self):
        """(Re)build the whole window from the current settings."""
        for w in self.root.winfo_children():
            w.destroy()
        self.overlay, self.kept = None, []
        _ui.ROUND = 1.6 if self.phone or self.launcher() else 1.0
        self.pal = p = self.s.palette()
        self._fonts()
        self.root.configure(bg=p["bg"], highlightthickness=0, highlightcolor="black", highlightbackground="white")       # (never seen: every new picture asks the X server for these two by name, unless somebody has them)
        self.status_bar = tk.Canvas(self.root, height=self.bar_h(), bg=p["bar"], highlightthickness=0)
        if self.s["show_status"] or self.preview:
            self.status_bar.pack(side="top", fill="x")
            self.status_bar.bind("<Configure>", lambda e: self._draw_status())
            self.status_bar.bind("<ButtonPress-1>", self._sb_press)
            self.status_bar.bind("<B1-Motion>", self._sb_drag)
            self.status_bar.bind("<ButtonRelease-1>", self._sb_release)
        elif self.free_top():
            tk.Frame(self.root, bg=p["bar"], height=self.free_top()).pack(side="top", fill="x")      # the camera's place
        from .launchers import Grounds
        self.grounds, self.wall_cache = Grounds(self), {}
        from . import pages_run, pages_term
        pages_term.dress(p if self.s.look_bg() else None)
        pages_run.CHROME = pages_term.CHROME
        self._nav_btns = None
        self.nav = tk.Frame(self.root, bg=p["bar"], height=self.nav_h())
        self.nav.pack(side="bottom", fill="x")
        self.nav.pack_propagate(False)
        self.stage = tk.Frame(self.root, bg=p["bg"])
        self.stage.pack(side="top", fill="both", expand=True)
        self.body = None
        if self.cover.mode is not None or self.cover.prompt is not None:
            self.cover.rebuilt()
        self.float_keys.update()

    def bar_h(self):
        """The status bar goes down to where the screen is free of camera and corners."""
        hole = self.safe["hole"]
        return max(32, self.safe["top"], hole[1] + hole[3] if hole else 0)

    def free_top(self):
        """What opens over the whole screen starts this far down."""
        return self.bar_h() if self.safe["top"] or self.safe["hole"] else 0

    def key_h(self, px):
        """Keys of the on-screen keyboard: an upright phone has the room for keys as high as a finger."""
        return px + 14 if self.tall() else px

    board = board2 = None                        # the pages' keyboard, and the one of the dialogs

    def keyboard(self, master, on_key, enter_label):
        """The on-screen keyboard at the lower edge of a page. On a phone all pages share one that is ready (Board)"""
        if not self.smooth:
            return Keyboard(master, self.pal, on_key, font=self.f_bold, small=self.f_small, key_h=self.key_h(36), enter_label=enter_label)
        if not str(master).startswith(str(self.stage)):              # a dialog's: it lies above that one, and comes up with it
            if self.board2 is None or not self.board2.alive(self.pal, self.key_h(42)):
                if self.board2 is not None and self.board2.kb.winfo_exists():
                    self.board2.end()
                self.board2 = Board(self.root, self.pal, self.f_bold, self.f_small, self.key_h(42))
            return BoardPlace(master, self.board2, on_key, enter_label)
        if self.board is None or not self.board.alive(self.pal, self.key_h(36)):       # (new colours, or the phone was turned)
            if self.board is not None and self.board.kb.winfo_exists():
                self.board.end()
            self.keep_stage()
            self.board = Board(self.stage, self.pal, self.f_bold, self.f_small, self.key_h(36))
        place = BoardPlace(master, self.board, on_key, enter_label)
        place.edge = self._page_low              # the line or the buttons stay below it
        return place

    _page_low = 0

    def ready_board(self):
        """While nothing happens: so they are there for the first page and the first dialog that want them"""
        if not self.smooth or not self.stack:
            return
        there = [b is not None and b.alive(self.pal, self.key_h(h)) for b, h in ((self.board, 36), (self.board2, 42))]
        if all(there):
            return
        if getattr(self, "_slide", None) or self.overlay is not None:
            self.root.after(700, self.ready_board)
            return
        self.keyboard(self.root if there[0] else self.stage, lambda k: None, "Enter").destroy()
        self.root.after(500, self.ready_board)

    def keep_stage(self):
        """The parts of the stage (pages, keyboard) keep their pictures (smooth.py)"""
        if not getattr(self.stage, "_kept", False):
            smooth.part(self.stage)
            self.stage._kept = True

    NAV_ORDER = ("back", "home", "search", "term", "sys")

    def edge(self):
        """Free space along the lower edge of an upright phone: the glass is round there."""
        return min(48, max(16, self.safe["corner"] // 2)) if self.tall() else 0

    def nav_style(self):
        """What is at the lower edge: "bar" (five buttons with names), "line" or "buttons" (three). The last two only on an upright phone"""
        want = self.s["navigation"]
        if not self.phone or not self.tall():
            return "bar"
        return want if want in ("bar", "line", "buttons") else "line" if self.launcher() else "bar"

    def three_keys(self):
        """Somebody has chosen the three buttons: then nobody wants the swipes that do the same (as on Android). On its side a phone shows our own five, but other programs have the three
        there, too (PocketTerm OS: recents.py)"""
        return self.phone and self.s["navigation"] == "buttons"

    def nav_h(self):
        from .launcher_pages import KEYS_H, LINE_H
        return {"line": LINE_H, "buttons": KEYS_H + self.edge() // 4}.get(self.nav_style(), 96 + self.edge() if self.tall() else 74)

    def _rise(self):
        """A swipe up from the lower edge."""
        if self.nav_style() == "line" and self.stack and self.stack[-1][0] != "home" and self.overlay is None:
            self.home()                                      # (it goes up, with the finger)
        else:
            self.open_windows()

    def _nav_fit(self, e):
        """The window became upright, or wide again: the bottom bar has another height there, or is not there."""
        if e.widget is self.root and self.stack and self.launcher() and self.no_bar(self.stack[-1][0]) == bool(self.nav.winfo_manager()):
            self.root.after_idle(self._nav_again)
        if e.widget is self.root and getattr(self, "_nav_btns", None) and self.nav.winfo_exists() and \
                int(str(self.nav.cget("height"))) != self.nav_h():
            self.nav.configure(height=self.nav_h())
            self._nav_btns = None
            self._build_nav(self._nav_active)

    def _nav_again(self):
        if self.stack and self.nav.winfo_exists() and self.no_bar(self.stack[-1][0]) == bool(self.nav.winfo_manager()):
            if self.overlay is not None or self.cover.open():
                self.root.after(500, self._nav_again)      # (a question or the wizard is open: it must not close by itself)
                return
            self.show_nav(not self.no_bar(self.stack[-1][0]))
            self.refresh()

    def no_bar(self, page):
        """The bar with the five buttons is not there: a page of the launcher themes, or the line and the three buttons, which belong to
        each page. (So the pages all have the same size, and nothing has to be drawn anew when one follows the other)"""
        return self.nav_style() != "bar" or self.bare(page)

    def _nav_to(self, key, cmd):
        """Nav bar tap: the new page slides in from the side of the button (right of the current one:
        from the right; left of it: from the left)."""
        cur = getattr(self, "_nav_active", None)
        here = self.stack[-1][0] if self.stack else None
        if here == {"search": "search", "term": "terminal", "sys": "system"}.get(key) and self.overlay is None:
            return                            # already there
        if cur in self.NAV_ORDER and key in self.NAV_ORDER and cur != key:
            self._pending_dir = 1 if self.NAV_ORDER.index(key) > self.NAV_ORDER.index(cur) else -1
        try:
            cmd()
        finally:
            self._pending_dir = None          # e.g. the terminal opened outside Tapdeck: no page change

    def turn_page(self, way, rim):
        """A swipe sideways. From the edge: Back, as on other phones. In the middle: the page beside this one in the bottom bar
        (on a page further down, to the right is Back)."""
        if self.cover.open() or not self.stack:
            return
        here = {"home": "home", "search": "search", "terminal": "term", "system": "sys"}.get(self.stack[-1][0])
        if rim:
            if self.overlay is not None or here != "home" or getattr(self.current_page, "at", None):           # (the vibration comes from the system there, with its arrow)
                self.back()
            return
        if self.overlay is not None:
            return
        if here is None:
            if way > 0:
                device.buzz()
                self.back()
            return
        i = self.NAV_ORDER.index(here) - way
        if 1 <= i < len(self.NAV_ORDER):
            device.buzz()
            self._nav_btns[self.NAV_ORDER[i]].command()

    def _build_nav(self, active):
        """Built once; later calls only move the highlight (rebuilding it flickered on every tap)."""
        self._nav_active = active
        btns = getattr(self, "_nav_btns", None)
        if btns and all(b.winfo_exists() for b in btns.values()) and getattr(self, "_nav_pal", None) is self.pal:
            for key, b in btns.items():
                b.set_active(key == active)
            return
        for w in self.nav.winfo_children():
            w.destroy()
        items = [("back", "Back", self.back), ("home", "Home", self.home),
                 ("search", "Search", lambda: self.go("search")), ("term", "Terminal", self.open_terminal),
                 ("sys", "System", lambda: self.go("system"))]
        self._nav_btns, self._nav_pal = {}, self.pal
        style = self.nav_style()
        if style != "bar":
            from .launcher_pages import build_nav
            self._nav_btns = build_nav(self, {icon: cmd if icon == "back" else (lambda k=icon, c=cmd: self._nav_to(k, c)) for icon, _, cmd in items})
            return
        self.nav.configure(bg=self.pal["bar"])
        high = self.nav_h() - self.edge()
        font = self.f_nav if high == 74 else (self.f_nav[0], round(self.f_nav[1] * 1.3))
        for i, (icon, label, cmd) in enumerate(items):
            fn = cmd if icon == "back" else (lambda k=icon, c=cmd: self._nav_to(k, c))
            b = NavButton(self.nav, self.pal, icon, label, command=fn, font=font,
                          active=(icon == active), width=100, height=high, draw_as="sliders" if icon == "sys" else None)
            b.grid(row=0, column=i, sticky="nsew")
            self.nav.columnconfigure(i, weight=1, uniform="nav")
            self._nav_btns[icon] = b
        self.nav.rowconfigure(0, weight=1)
        self.nav.rowconfigure(1, minsize=self.edge())
        # a small handle: from here you can swipe up (switcher.py)
        tk.Frame(self.nav, bg=self.pal["line"]).place(relx=0.5, y=2, anchor="n", width=48, height=3)

    # ------------------------------------------------------------ status bar
    def _tick_status(self):
        if getattr(self, "_closing", False):
            return

        away = self.is_away()

        def work():
            if away and self.status and not self.preview:
                snap = dict(self.status, battery=sysinfo.battery(), charging=sysinfo.charging())
            else:
                snap = self.snapshot()
            self.call_soon(self._set_status, snap)
        threading.Thread(target=work, daemon=True).start()
        # behind an app nobody sees the status bar: only the battery warning still matters
        self._tick_job = self.root.after(60000 if away else 10000, self._tick_status)

    def nobody_looks(self):
        """The screen saver is on, or the screen itself is off, whoever has done that. The kernel is asked: that is a file, and wakes nobody"""
        if getattr(self, "_saver_on", False):
            return True
        if not hasattr(self, "_screens"):
            self._screens = glob.glob("/sys/class/drm/card*-DSI-*/dpms") if self.phone else []
        try:
            return bool(self._screens) and all(open(f, encoding="ascii").read().strip() != "On" for f in self._screens)
        except OSError:
            return False

    def is_away(self):
        """Another app is in front (or the screen saver is on): do as little as possible, so games
        and other apps get the processor and the Pi stays cooler."""
        return bool(getattr(self, "_aside", False) or getattr(self, "_saver_on", False) or
                    # an app you went to with the desktop's own switching (on top, Tapdeck stays above it)
                    getattr(self, "_want_full", False) and not self.s["on_top"] and not getattr(self, "_focused", True))

    def _back_again(self):
        """In front again after being away: show fresh values at once."""
        if time.monotonic() - getattr(self, "_lost_at", 0) > .35:
            self.opened()
        page = getattr(self, "current_page", None)
        if hasattr(page, "look_now"):
            page.look_now()
        if getattr(self, "_tick_job", None):
            self.root.after_cancel(self._tick_job)
            self._tick_job = None
        self._tick_status()

    def _set_status(self, snap):
        self.status = snap
        if snap.get("temp") is not None:
            self.temps = (list(self.temps) + [snap["temp"]])[-40:]
        page = getattr(self, "current_page", None)
        if hasattr(page, "tick"):
            page.tick()
        self._draw_status()
        self._battery_check(snap.get("battery"), snap.get("charging"))

    def _battery_check(self, pct, charging):
        """Warn once at 15 % and once at 5 % (with Shut down), again only after it was charged."""
        if pct is None:
            return
        warned = getattr(self, "_bat_warned", set())
        self._bat_warned = warned
        if charging or pct > 20:
            warned.clear()                         # plugged in / charged: warn again next time
            return
        if pct <= 5 and 5 not in warned:
            warned.update((5, 15))
            self.notify(f"Battery {pct} %: the {self.device} will switch off soon. Save your work or plug it in.",
                        "Shut down", lambda: self.go("sys_power"), seconds=15)
        elif pct <= 15 and 15 not in warned:
            warned.add(15)
            self.notify(f"Battery low: {pct} %. Plug in the charger soon.", seconds=8)

    @staticmethod
    def _ring_mode():
        """"silent" or "vibrate" on a phone with a switch for that (PocketTerm OS writes down where it is), else ""."""
        try:
            with open(os.path.join(os.environ["XDG_RUNTIME_DIR"], "ptos-ring"), encoding="ascii") as fh:
                word = fh.read(10).strip()
        except (KeyError, OSError, ValueError):
            return ""
        return word if word in ("silent", "vibrate") else ""

    def _draw_status(self):
        c = getattr(self, "status_bar", None)
        if c is None or not c.winfo_exists() or not (self.s["show_status"] or self.preview):
            return
        c.delete("all")
        w = c.winfo_width()
        p = self.pal
        if self.bar_pic:
            c.create_image(0, 0, image=self.bar_pic, anchor="nw")
            p = dict(p, fg="#ffffff", mut="#d5d8dd", bar="#000000")
        y = self.bar_h() / 2
        if hasattr(time, "tzset"):
            time.tzset()                     # (the time zone may have been changed meanwhile)
        name = time.strftime("%H:%M") if self.phone and self.s["show_clock"] else APP_NAME      # (a phone has the time there)
        tw = self.root.tk.call("font", "measure", self.f_bold, name)
        corner, hole = self.safe["corner"], self.safe["hole"]
        at = max(12, corner)
        need = tw + (106 if self.preview else 12)
        free = hole[0] + hole[2] + 8 if hole and hole[0] < w else 0      # right of the camera
        if free and at + need > hole[0]:
            at = max(at, free)                                           # no room left of it
        c.create_text(at, y, text=name, anchor="w", fill=p["fg"], font=self.f_bold)
        left = max(at + need, free)
        if self.preview:
            round_rect(c, at + 10 + tw, y - 10, at + 94 + tw, y + 10, 10, fill=p["acc"], outline="")
            c.create_text(at + 52 + tw, y, text="PREVIEW", fill=p["on_acc"], font=self.f_nav)
        parts, ssid = [], None
        st = self.status
        job = self.update_job
        if job and job.state == "running":
            parts.append(f"updating {int(job.progress * 100)}%")
        if self.runs_going():
            parts.append(f"{len(self.runs_going())} running")
        if st.get("ssid"):
            ssid = len(parts)
            parts.append(st["ssid"])
        if st.get("ip"):
            parts.append(st["ip"])
        if st.get("temp") is not None:
            parts.append(f"{st['temp']:.0f}°C")
        if self.s["show_clock"]:
            if name == APP_NAME:
                parts.append(time.strftime("%H:%M"))
        w -= max(0, corner - 10)
        right = w - 30
        bat = st.get("battery")
        if bat is not None:                     # battery in the right corner: icon + percent
            col = "#f0524f" if bat <= 15 else "#f2a200" if bat <= 35 else "#e8d44d" if bat <= 60 else "#4fd08a"
            on = st.get("charging")
            tw = self.root.tk.call("font", "measure", self.f_status, f"{bat}%")
            c.create_text(right, y, text=f"{bat}%", anchor="e", fill=col, font=self.f_status)
            bx = right - tw - 30
            c.create_rectangle(bx, y - 7, bx + 22, y + 7, outline=p["fg"], width=2)
            c.create_rectangle(bx + 22, y - 3, bx + 25, y + 3, fill=p["fg"], outline="")
            # charging: green, with a lighter green bolt that stands out from it
            c.create_rectangle(bx + 3, y - 4, bx + 3 + (16 if on else max(1, round(16 * bat / 100))), y + 4, fill="#1f8f49" if on else col, outline="")
            if on:
                bolt = (bx + 13, y - 9, bx + 6.5, y + 1.5, bx + 10.5, y + 1.5, bx + 9, y + 9, bx + 15.5, y - 1.5, bx + 11.5, y - 1.5)
                c.create_polygon(*bolt, fill="#63f59a", outline=p["bar"], width=1)
            right = bx - 12
        quiet = self._ring_mode()
        if quiet:                               # the slider at the side of the phone
            draw_icon(c, "bell_off" if quiet == "silent" else "vibrate", right - 20, y - 10, 20, p["fg"], width=2)
            right -= 32
        def wide():
            return self.root.tk.call("font", "measure", self.f_status, "   ".join(parts)) > right - left
        while ssid is not None and len(parts[ssid]) > 5 and wide():       # a long Wi-Fi name gives way
            parts[ssid] = parts[ssid].rstrip("…")[:-1] + "…"
        while len(parts) > 1 and wide():
            parts.pop(ssid if ssid is not None else 0)
            ssid = None
        c.create_text(right, y, text="   ".join(parts), anchor="e", fill=p["mut"], font=self.f_status)
        c.create_line(w - 20, y - 3, w - 15, y + 2, w - 10, y - 3, fill=p["ink"], width=2, capstyle="round", joinstyle="round")
        if self.s["show_clock"] and not getattr(self, "_clock_job", None):
            self._clock_job = self.root.after(15000, self._clock)

    def shutdown(self):
        """Stop the repeating timers and close the window (Quit, tests)."""
        page = getattr(self, "current_page", None)
        if page is not None and hasattr(page, "stop"):
            try:
                page.stop()                       # e.g. a song playing in the file viewer
            except Exception:
                pass
        if self.preview:
            self.files_backend.stop()
        else:
            from . import files
            if hasattr(files, "stop_copies"):
                files.stop_copies()                # a copy still running: its half file goes, the original stays
        for name in ("_dog", "_hp", "_idle_watch", "_power_btn"):
            part = getattr(self, name, None)       # background watchers (a freeze watchdog that goes on
            if part is not None:                   # would end the process 10 s later)
                part.stop()
        self.float_keys.stop()
        if getattr(self, "guard", None):
            self.guard.closed = True               # a change still on its way stops
            got = self._guard_lock.acquire(timeout=2)
            try:
                self.guard.release()               # the desktop gets its own settings back
            finally:
                if got:
                    self._guard_lock.release()
        if not self.preview and os.name == "posix":
            from . import rescue
            rescue.remove_pid()
        self.stop_runs()
        for s in list(getattr(self, "sessions", [])):
            try:
                if self.s["term_logs"] and hasattr(s, "full_text") and hasattr(self, "_save_term_log"):
                    self._save_term_log(s)           # Tapdeck closing (restart, power off): keep the output
                s.close()          # hang up programs running in Tapdeck terminals
            except Exception:
                pass
        for name in ("_tick_job", "_clock_job", "_full_job", "_tick_full_job"):
            job = getattr(self, name, None)
            if job:
                try:
                    self.root.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, name, None)
        self._closing = True
        try:
            for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(job)        # every pending timer (demo notices, first update check, ...)
        except tk.TclError:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def _clock(self):
        self._clock_job = None
        if not getattr(self, "_saver_on", False):          # (coming back draws it)
            self._draw_status()

    # ------------------------------------------------------------ navigation with slide transitions
    def go(self, page, reset=False, push=True, direction=1, **kw):
        if push and not reset and self.stack and self.stack[-1] == (page, kw):
            push, direction = False, 0        # already there (double tap): draw it again, not a second step for Back
        pend = getattr(self, "_pending_dir", None)
        if pend is not None:
            self._pending_dir = None
            if direction:
                direction = pend
        lift, self._lift, begun = self._lift, False, time.monotonic()
        if self._still:
            self._still.end()
            self._still = None
        # the control that was tapped stays lit while its page slides away, and Back finds it again
        tap, Pressable.last_tap = Pressable.last_tap, None
        old_body = self.body
        if tap is not None and old_body is not None and push and not reset:
            try:
                if str(tap).startswith(str(old_body)) and tap.winfo_exists():
                    tap.hold_pressed()
                    rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
                    name = getattr(tap, "title", None) or getattr(tap, "text", None) or getattr(tap, "label", None)
                    self._back_hint[len(self.stack) - 1] = (tap.winfo_rootx() - rx + tap.winfo_width() / 2,
                                                            tap.winfo_rooty() - ry + tap.winfo_height() / 2,
                                                            name if isinstance(name, str) else None)
            except tk.TclError:
                pass
        before = list(self.stack)
        if reset:
            self.stack = []
            self._back_hint = {}
        if push:
            self.stack.append((page, kw))
        self.close_overlay(animate=False)
        if self.recents:
            self.recents.soon()
        if self.board is not None:
            if self.smooth and self.body is not None and direction and anim.ENABLED:
                self.board.hold()
            self.board.down()
        if getattr(self, "keynav", None):
            self.keynav.reset(forget=push or reset or bool(direction))
        slide = getattr(self, "_slide", None)
        if slide:                       # a slide still running: end it now, drop its old page
            slide_anim, slide_old = slide
            slide_anim.cancel()
            Pressable.leaving = None
            slide_old()
            self._slide = None
        self.after_slide = []           # what in_batches puts off until the page stands still
        old, bar = self.body, self.bar_pic
        # every page lies in a frame of its own size, so that one can be cut off without the page noticing
        self.show_nav(not self.no_bar(page))
        early = self.smooth and old is not None and direction and anim.ENABLED
        self._bar_next = None
        if not self.launcher() or not (page in ("home", "folder") or self.bare(page)):
            from .launcher_pages import fade
            if early:
                self._bar_next = fade            # (not before the page moves: _set_off)
            else:
                self.bar_picture(fade(self))
        kept = self._take_kept(page, kw, bool(early))
        if kept:
            clip, new, self._page_low = kept.clip, kept.body, self.nav_h() if self.nav_style() != "bar" and not self.bare(page) else 0
        else:
            clip, new, self._page_low = self._frames(page)
        if old is not None:
            self._leaving = Kept(self._at, old, self.current_page, self._sign, bar, tap)
        was_there = getattr(self, "_shown", None)
        self.sliding_page = new
        if early:                       # it is built outside of the screen, then it comes in whole: smooth.py
            set_off = self._set_off(old, clip, direction, "up" if lift and page == "home" else "rise" if self.launcher() and {page, was_there} == {"home", "all"} else "")
        else:
            clip.place(x=0, y=0, relwidth=1, relheight=1)
            clip.lower(old.master if old is not None else None)          # not over the old page while it is built (a big photo takes a moment)
        self.body, self._sign, self._at = new, self._keep_sign(page, kw), (page, kw)
        self._page_token = None
        self.current_page = None        # pages with async work set this again
        self.sliding_in = bool(old is not None and direction and anim.ENABLED)   # heavy pages wait for it
        if self.smooth and (old is not None or self._anew):
            smooth.building(self.root)            # (painted() below ends this)
            self._asked = asked = Asked()
        try:
            if kept:
                self._bring_back(kept)
            else:
                getattr(self, "page_" + page)(**kw)
            if self._asked:
                self._first_look(asked, max(begun + .1, time.monotonic() + .03))
            self._asked = None
        except Exception:                # a page with a bug: the one before comes back
            self._asked = None
            for w in smooth.built(self.root):
                w.redraw()
            self.sliding_in = False
            if self.board is not None:
                self.board.go_on()
            if early and self._slide:
                self._slide[0].cancel()
                self._slide, Pressable.leaving = None, None
                old.master.place_configure(x=1, y=1)             # (Tk believes that it never moved)
                old.master.place_configure(x=0, y=0)
            if old is not None and old.winfo_exists() and self.body is new:
                clip.destroy()
                self.body, self.stack = old, before
                self.toast("That page could not be opened")
                if before and before[-1][0] != page:
                    self.root.after_idle(self.refresh)       # (drawn anew: its clocks and lists run again)
            raise                        # (into the log)
        was, self._shown = getattr(self, "_shown", None), page
        nav_active = {"home": "home", "search": "search", "system": "sys", "terminal": "term"}.get(
            page, "sys" if page.startswith("sys_") or page in ("setup", "diag", "display", "homes") else None)
        self._build_nav(nav_active)
        if early:
            if self.board is not None:
                self.board.top()
            set_off()
            return
        if old is None or not direction or not anim.ENABLED:
            if old is not None:
                if self.smooth:              # drawn below the old one: the page that is there changes, it doesn't go and come
                    self.keep_stage()
                    self.root.update_idletasks()
                    if before and before[-1] == (page, kw):
                        self.scroll_to([a.canvas.canvasy(0) for a in self.areas(old)])
                    if not self._anew:       # (else it is one of several things that are drawn below the picture: Still.melt)
                        smooth.painted(self.root, clip, rest=True)
                    if anim.ENABLED and not self._anew and self.overlay is None and not self.cover.open():
                        self._still = smooth.Still(self.root, self.stage)
                old.master.destroy()
                if self._still:
                    self._still.melt(150)
            return
        # The new page wipes over the old one, from the side of its button. Both stand still, only the edge
        # between them moves: moving pages have to paint every button anew in every step, and half painted
        # buttons were what you saw.
        w, h = self.stage.winfo_width(), self.stage.winfo_height()
        part, whole = (old, new) if direction > 0 else (new, old)       # the one whose right side is cut off
        part.place_configure(relwidth=0, relheight=0, width=w, height=h)
        tk.Misc.tkraise(part.master)
        if direction < 0:
            part.master.place_configure(relwidth=0, width=1)
        edge = tk.Frame(self.stage, bg=self.pal["acc"], width=3)
        self.stage.update_idletasks()         # the new page is laid out before the first step

        def step(t):
            x = round(w * ((1 - t) if direction > 0 else t))
            part.master.place_configure(relwidth=0, width=max(1, x))
            edge.place(x=x - (0 if direction > 0 else 3), y=0, relheight=1)

        def end():
            """The old page goes, the new one fills its frame again (also when the wipe was cut short)."""
            Pressable.leaving = None
            if edge.winfo_exists():
                edge.destroy()
            if old.winfo_exists():
                old.master.destroy()
            if new.winfo_exists():
                new.master.place_configure(relwidth=1, width=0)
                new.place_configure(relwidth=1, relheight=1, width=0, height=-self._page_low)

        def done():
            self._slide, self.sliding_in = None, False
            end()
            for fn in self.after_slide:
                fn()
        Pressable.leaving = str(old)          # its buttons don't act any more (a double tap)
        self._slide = (anim.Animation(new, SLIDE_MS, step, done=lambda: (done(), self.repaint()),
                                      ease=anim.ease_out), end)

    _still = None                                # what was seen before, while the new state comes through it (smooth.Still)
    _anew = False                                # the whole window is being made anew below such a picture

    def anew(self, change, ms=200):
        """change() makes the whole window anew (another theme, larger letters). One sees the old one until the new one is complete, then that comes through"""
        if not self.smooth or not anim.ENABLED or self.cover.open() or self._anew:
            change()
            return
        go_on = _ui.Segmented.lift()                 # (what was tapped answers at once: the accent slides to it, above the picture)
        still, self._anew = smooth.Still(self.root), True
        go_on()
        try:
            change()
        finally:
            self._anew = False
            still.melt(ms)
        if len(self.stack) > 1 and self.stack[-2][0] in self.KEPT and not self.stack[-2][1]:
            self.root.after(ms + 150, self.make_page_ready, self.stack[-2][0])          # (it has another look now, too)

    def replace(self, widget, change, ms=150, box=None, parts=None):
        """change() fills `widget`, a part of the page or of a sheet, with something else that has just been read. Not in the middle of a page change, and one
        sees no half of it. box: the part of it that changes. parts(): what is new in it, else all of it is drawn"""
        if self._asked and str(widget).startswith(str(self.body)):      # (it is not seen yet)
            change()
            return
        if self.sliding_in and str(widget).startswith(str(self.body)):
            self.after_slide.append(lambda: widget.winfo_exists() and self.replace(widget, change, ms, box, parts))
            return
        self.root.update_idletasks()                 # (a page that has just come to its place: Tk only knows that now)
        top = widget
        while top.master is not None and top.master is not self.root:
            top = top.master
        if not self.smooth or not anim.ENABLED or not widget.winfo_viewable() or self.cover.open() or top is self.stage and self.overlay is not None:
            change()
            return
        if self._still:
            self._still.end()
        x, y, w, h = box or (0, 0, widget.winfo_width(), widget.winfo_height())
        still = self._still = smooth.Still(self.root, top, (widget.winfo_rootx() - top.winfo_rootx() + x, widget.winfo_rooty() - top.winfo_rooty() + y, w, h))
        try:
            change()
            for part in parts() if parts else (widget,):
                smooth.painted(self.root, part)
        finally:
            still.melt(ms)

    def areas(self, page):
        """The parts of a page that can be scrolled"""
        for c in page.winfo_children():
            if isinstance(c, ScrollArea):
                yield c
            else:
                yield from self.areas(c)

    def scroll_to(self, tops):
        """A page that was drawn again is where it was before, not at its top"""
        if any(top > 0 for top in tops):
            self.root.update_idletasks()
            for a, top in zip(self.areas(self.body), tops):
                if top > 0 and a.canvas.canvasy(0) == 0:
                    a.canvas.yview_moveto(top / max(1, a.inner.winfo_reqheight()))

    # ---- the home page, System and all apps stay, finished, below the others: coming back to them needs no building
    KEPT = ("home", "system", "all")
    _leaving = _back = _sign = _at = None         # (_at: the page that is there. Back has already taken it from the stack when it leaves)

    def _keep_sign(self, page, kw):
        """What that page depends on. Something of it is different: it is built anew. None: a page that never stays"""
        if not self.smooth or page not in self.KEPT or kw or self.launcher() and self.nav_style() == "bar":        # (there the bar comes and goes, and with it the size)
            return None
        s, job = self.s, self.update_job
        same = ("favourites", "recent", "home_icons", "home_off", "hidden_tiles", "tile_order", "columns", "theme", "accent", "accent_own", "text_size", "launcher",
                "navigation", "show_status", "updates_available", "last_update")
        return (page, repr([s[k] for k in same]), id(self.pal), id(self.apps), len(self.apps), self.wallpaper(), self.stage.winfo_width(), self.stage.winfo_height(),
                self.nav_style(), None if self.launcher() or page == "all" else (self.status.get("ssid"), job and job.state == "running" and int(job.progress * 100), len(self.runs_going())))

    def _keep(self, old):
        """The page that has just left. True: it stays"""
        k, self._leaving, self._back = self._leaving, None, None
        if k is None or k.body is not old or k.sign is None or k.at is None or k.sign != self._keep_sign(*k.at) or getattr(old, "unfinished", False):
            return False
        for c in [c for c in self.kept if c.sign[0] == k.sign[0]]:
            self._drop(c)
        old.master.lower()                       # (below the page that is seen now, then to its place)
        self.root.update_idletasks()
        smooth.put(self.root, old.master, 0, 0)
        if k.tap is not None and k.tap.winfo_exists():
            k.tap.press_t = 0.0                  # (it stayed lit while the page left)
            k.tap.redraw()
        self.kept.append(k)
        return True

    def _drop(self, k):
        self.kept.remove(k)
        if k.clip.winfo_exists():
            k.clip.destroy()

    def _take_kept(self, page, kw, moves):
        """The page as it stays below the others, when nothing of it has changed. moves: else (drawn again) it is wanted anew"""
        found = None
        for k in list(self.kept):
            if not k.clip.winfo_exists() or not k.body.winfo_exists():
                self.kept.remove(k)
            elif k.sign[0] == page:
                if moves and k.sign == self._keep_sign(page, kw):
                    self.kept.remove(k)
                    found = k
                else:
                    self._drop(k)
        self._back = found
        return found

    def _frames(self, page):
        """The frames of a new page: (what moves, what the page is built in, how much of its lower edge belongs to the line or the buttons)"""
        clip, low = tk.Frame(self.stage, bg=self.pal["bg"]), self.nav_h() if self.nav_style() != "bar" and not self.bare(page) else 0
        new = tk.Frame(clip, bg=self.pal["bg"])
        new.place(x=0, y=0, relwidth=1, relheight=1, height=-low)
        if low:
            from .launcher_pages import build_edge
            strip = tk.Frame(clip, bg=self.pal["bg"], name="loweredge")
            strip.place(x=0, rely=1, y=-low, relwidth=1, height=low)
            build_edge(self, strip, self.nav_style())
        return clip, new, low

    def make_page_ready(self, page="all"):
        """While nothing happens: one of the pages that stay, finished, below the one that is there. All apps for the first swipe up, and after another theme what Back
        leads to"""
        if not self.smooth or not anim.ENABLED or not self.stack or page == "all" and not self.apps or getattr(self, "_closing", False):
            return
        if page == "all" and self.stack != [("home", {})]:
            self.root.after(4000, self.make_page_ready)
            return
        if self.stack[-1][0] == page:
            return
        if self.overlay is not None or self.cover.open() or getattr(self, "_slide", None) or self.sliding_in or \
                self._still and self._still.window is not None:
            self.root.after(1500, self.make_page_ready, page)
            return
        sign = self._keep_sign(page, {})
        if sign is None or any(k.sign == sign for k in self.kept):
            return
        from .launcher_pages import fade
        before = self.body, self.current_page, self.bar_pic
        clip, new, _ = self._frames(page)
        clip.place(x=self.stage.winfo_width() + 50, y=0, relwidth=1, relheight=1)
        clip.lower()
        self.body, self.current_page = new, None
        smooth.building(self.root)
        try:
            getattr(self, "page_" + page)()
            made, pic = self.current_page, self.bar_pic
        except Exception:                        # (when somebody asks for it, one sees why)
            smooth.built(self.root)
            clip.destroy()
            return
        finally:
            self.body, self.current_page = before[:2]
            self.bar_picture(before[2])
        rest = smooth.painted(self.root, clip, rest=True)
        for k in [k for k in self.kept if k.sign[0] == page]:
            self._drop(k)
        self.kept.append(Kept((page, {}), new, made, sign, pic if pic is not before[2] else fade(self), None))
        new.rest = rest                          # (asked for before all of it is drawn: _bring_back)
        clip.place_configure(x=0)
        if page == "system":                     # (from there it is one swipe up to the home page)
            self.root.after(500, self.make_page_ready, "home")

    def _bring_back(self, k):
        page = self.current_page = k.page
        if getattr(k.body, "rest", None):
            k.body.rest.finish()
            k.body.rest = None
        if k.sign[0] == "all" and not self.came_from:                       # (after Back it is where one has left it)
            for a in self.areas(k.body):
                a.scroll_top()
        if self.launcher():
            self.bar_picture(k.bar)
        if page is not None and getattr(page, "at", None) and not self.came_from:         # (the list of names at a letter: only Back finds that again)
            page.at = None
            page._names()
            page.show_rail()
        if hasattr(page, "tick"):
            page.tick()                          # the time, what is connected
        self.root.update_idletasks()

    _bar_next = None                             # (what makes it) the picture behind the status bar for the page that is being built
    bright = None                                # the Glide with which the page gets bright again when the quick settings go up to let another one in

    sliding_page = None                          # the page for _set_off

    def _set_off(self, old, clip, direction, how):
        """As on a phone: the new page comes in from the side of its button, over the old one, which gives way a little. Back is the same the other way round: the old one
        leaves, and the new one was below it. Now it only gets its place, outside of the screen or below the old page, there it is built. What comes back lets it begin.
        how: "rise": all apps on a launcher theme, they come up from below, and go down there again. "up": home, the old page goes up"""
        self.keep_stage()
        w, h = self.stage.winfo_width(), self.stage.winfo_height()
        back, aside = direction < 0, round(w * .25)
        x, y = (0, 0 if back else h) if how else (-aside if back else w, 0)
        new = self._back is None and self.sliding_page
        if new:                                   # one point large while it is built: else the server would paint every empty button already, and all of it again later
            clip.place(x=x, y=y, width=1, height=1)
            new.place_configure(relwidth=0, relheight=0, width=w, height=h - self._page_low)
        else:
            clip.place(x=x, y=y, relwidth=1, relheight=1)
        if self._back is not None and self._back.clip is clip:
            smooth.put(self.root, clip, x, y)     # (it lies in its place, below: not to be seen there for a moment)
        if back:
            clip.lower(old.master)                # (right below the old page: not below the ones that stay there, finished)
        else:
            tk.Misc.tkraise(clip)
        if self.board is not None:
            self.board.top()
        smooth.idle(self.root)
        if how:
            moves = [(old.master, 0, 0, 0, -h if how == "up" else h)] if back else [(clip, x, y, 0, 0)]
        else:
            moves = [(clip, x, 0, 0, 0), (old.master, 0, 0, w if back else -aside, 0)]

        rest = []

        def end():
            Pressable.leaving = None
            if rest and rest[0]:
                rest[0].finish()
            if clip.winfo_exists():
                clip.place_configure(x=0, y=0)
            if old.winfo_exists() and not self._keep(old):
                old.master.destroy()
            if left:
                left[0].rest()

        def done():
            self._slide, self.sliding_in = None, False
            end()
            for fn in self.after_slide:
                fn()
        left = []

        def begin():
            if clip is getattr(self._back, "clip", None):              # (that one has its picture already)
                smooth.built(self.root)
            else:
                if new and new.winfo_exists():
                    smooth.idle(self.root)
                    clip.place_configure(relwidth=1, relheight=1, width=0, height=0)
                    new.place_configure(relwidth=1, relheight=1, width=0, height=-self._page_low)
                rest.append(smooth.painted(self.root, clip, rest=True))
            board = self.board
            if back and board is not None and board.place is None and board.at and board.alive(self.pal, self.key_h(36)):       # the old page takes its keyboard along
                left.append(board)
                _, _, _, dx, dy = moves[-1]
                moves.append(board.along(0, dy, dx))
            Pressable.leaving = str(old)          # its buttons don't act any more (a double tap)
            if self.bright:
                self.bright.over.wait(.12)
                self.bright = None
            if self._bar_next:
                self.bar_picture(self._bar_next(self))
            self._slide = (smooth.Glide(self.root, moves, 240, done), end)
            if self.board is not None:
                self.board.go_on()
        return begin

    def home(self):
        """The page goes up and the home page is there below it: the way of the finger that swipes the line up. With the five buttons it is one of them"""
        self._lift = self.nav_style() != "bar"
        self.go("home", reset=True, direction=-1 if self.stack and self.stack[-1][0] != "home" else 0)

    _lift = False                                # the next page change: the old page goes up

    def back(self):
        if self.cover.open():
            self.cover.close_prompt()
            return
        if self.overlay:
            cancel = getattr(self, "overlay_cancel", None)
            if hasattr(self.overlay, "under"):
                self.close_layer()
            elif hasattr(self.overlay, "hide"):
                self.overlay.close()              # the quick panel slides away
            else:
                self.close_overlay()
            if cancel:
                cancel()
            return
        page = getattr(self, "current_page", None)
        if hasattr(page, "on_back") and page.on_back():
            return                               # a guided form went one question back
        if len(self.stack) > 1:
            self.stack.pop()
            page, kw = self.stack[-1]
            hint = self._back_hint.pop(len(self.stack) - 1, None)
            self.came_from = hint and hint[2]                    # (in_batches: this one is needed soon)
            self.go(page, push=False, direction=-1, **kw)
            self.came_from = None
            for k in [k for k in self._back_hint if k >= len(self.stack)]:
                self._back_hint.pop(k, None)
            if hint and getattr(self, "keynav", None) and self.keynav.wanted():
                # mark the tile you came from, once the page has slid in (unless you moved on meanwhile)
                depth = len(self.stack)

                def mark():
                    if self.overlay is None and len(self.stack) == depth:
                        self.root.update_idletasks()         # (a long list was only just built that far)
                        self.keynav.focus_near(*hint)
                if self.sliding_in:
                    self.after_slide.append(lambda: self.root.after(40, mark))
                else:
                    self.root.after(SLIDE_MS + 40, mark)
        elif self.stack and self.stack[-1][0] != "home":
            self.go("home", reset=True, direction=-1)

    def refresh(self):
        page, kw = self.stack[-1] if self.stack else ("home", {})
        last = self.keynav.last if getattr(self, "keynav", None) else None
        self.came_from = last and last[2]        # (in_batches: this one is needed soon)
        self.go(page, push=False, direction=0, **kw)
        self.came_from = None

    def terminal_key(self, e):
        """On the Terminal page every key belongs to the shell, even when the keyboard focus
        slipped to the window itself. Returns True when the key was sent there."""
        if self.overlay is not None or self.cover.open() or not self.stack or \
                self.stack[-1][0] not in ("terminal", "run"):
            return False
        page = getattr(self, "current_page", None)
        if page is None or not hasattr(page, "_key") or getattr(page, "over", False) or isinstance(e.widget, (tk.Entry, tk.Text)):
            return False
        try:
            if e.widget is getattr(page, "canvas", None):
                return False                     # the terminal got it itself already
            page._key(e)
            page.canvas.focus_set()              # and keep the focus there from now on
        except tk.TclError:
            return False
        return True

    def page_key(self, e):
        """A page that handles typing itself (Files filter) gets the key first."""
        page = getattr(self, "current_page", None)
        if self.overlay is None and not self.cover.open() and page is not None and hasattr(page, "handle_key") and \
                not isinstance(e.widget, (tk.Entry, tk.Text)):
            try:
                return bool(page.handle_key(e))
            except tk.TclError:
                return False
        return False

    def _key(self, e):
        # typing a letter anywhere outside a text field starts a search
        if self.terminal_key(e) or self.page_key(e):
            return "break"
        if isinstance(e.widget, (tk.Entry, tk.Text)) or self.overlay or self.cover.open():
            return
        if getattr(self, "_aside", False) or (self.stack and self.stack[-1][0] in ("terminal", "run", "viewer", "diag")):
            return        # keys meant for an app you opened (or the terminal page) never start a search
        if e.char and e.char.isprintable() and e.char.strip() and not (e.state & 0x4):
            if not self.stack or self.stack[-1][0] != "search":
                self.go("search", initial=e.char)

    # ------------------------------------------------------------ background work
    def call_soon(self, fn, *args):
        """Hand a result from a worker thread to the Tk thread. Quietly drops it when the
        window is already closed (a worker can outlive the app on quit)."""
        try:
            self.root.after(0, fn, *args)
        except (RuntimeError, tk.TclError):
            pass

    def bg(self, fn, done=None):
        """Run fn() in a worker thread, then done(result) on the Tk thread. What a page asks for while it is built: see _first_look"""
        first = self._asked if done else None

        def work():
            try:
                res = fn()
            except Exception as exc:  # report instead of dying silently
                res = (False, str(exc), False)
            if first is not None and first.said(done, res):
                return
            if done:
                self.call_soon(self._later_look if first is not None else done, *((done,) if first is not None else ()), res)
        if first is not None:
            first.asked()
        threading.Thread(target=work, daemon=True).start()

    _asked = None                                # the questions of the page that is being built (Asked)

    def no_wait(self):
        """A page that is being built has something to show already: it does not wait for what it asks for from now on"""
        self._asked = None

    def _first_look(self, asked, until):
        """The page is built, outside of the screen. Most answers are there within a moment: they are shown before it comes in, so that it comes in
        whole. until: so long the finger's owner is not made to wait"""
        while True:
            for done, res in asked.answers():
                try:
                    done(res)                    # (this may ask for something more)
                except Exception:
                    self.root.report_callback_exception(*sys.exc_info())
            if not asked.wait(until - time.monotonic()):
                break
        for done, res in asked.close():
            self.call_soon(self._later_look, done, res)

    def _later_look(self, done, res):
        """An answer that took longer: not in the middle of the page's way in"""
        if self.sliding_in:
            self.after_slide.append(lambda: done(res))
        else:
            done(res)

    def as_root(self, reason, script, on_done, stdin_text=None, on_cancel=None, then=None):
        """Make sure we may use sudo (asking for the password in-app if needed), then run
        `script` as root, or call then() when no script is given."""
        def go():
            if then:
                then()
            else:
                self.root_runner.run(script, on_done=on_done, stdin_text=stdin_text)

        def needs(res):
            if not res:
                go()
                return

            flags = {"busy": False, "cancelled": False}

            def cancel():
                if flags["cancelled"]:
                    return
                flags["cancelled"] = True
                if on_cancel:
                    on_cancel()

            def submit(pw, dlg):
                if flags["busy"] or flags["cancelled"]:
                    return          # a second tap on OK while the first check runs
                flags["busy"] = True
                dlg.busy(True)

                def checked(ok):
                    flags["busy"] = False
                    if flags["cancelled"]:
                        return      # Cancel was tapped while checking: do nothing
                    if ok:
                        dlg.close()
                        go()
                    elif dlg.alive():
                        dlg.busy(False)
                        dlg.error("Wrong password. Try again.")
                    else:
                        cancel()         # something else took the dialog's place meanwhile
                self.root_runner.check_password(pw, checked)
            self.ask_text("Password needed", f"Your sudo password, to {reason}", secret=True, ok_label="OK",
                          on_submit=submit, on_cancel=cancel, keep_open=True)
        self.bg(self.root_runner.needs_password, needs)

    # ------------------------------------------------------------ dialogs
    def keys_to_overlay(self):
        """Something opens over the page: from now on the keys are for that (arrows, Enter, Esc), not for the
        search field or terminal under it. Those get the keyboard back when it closes."""
        w = None
        try:
            w = self.root.nametowidget(self.root.tk.call("focus", "-lastfor", "."))
        except (tk.TclError, KeyError):
            pass
        if w is not None and w is not self.root and self.overlay is None and not self.cover.open():
            self._under_focus = w
            self.root.focus_set()

    def _keys_back(self):
        w, self._under_focus = getattr(self, "_under_focus", None), None
        try:
            if w is not None and w.winfo_exists() and not self.cover.open():
                w.focus_set()
        except tk.TclError:
            pass

    _swap = None                                 # the dialog before, while the next one comes in its place

    def _open_overlay(self):
        old = self.overlay
        veil = getattr(getattr(old, "shade", old), "veil", None) if old is not None and not hasattr(old, "hide") and anim.ENABLED and not self.cover.open() else None
        if veil is not None:                      # one dialog follows another: the page stays dark, the old one melts away while the new one comes
            if self._swap:
                self._swap.end()
            self._swap, veil.owner = smooth.Still(self.root, old, seen=True), None
            for frame in (getattr(old, "shade", old), old):
                if getattr(frame, "darker", None):
                    frame.darker.cancel()
        self.close_overlay(animate=False)
        self.keys_to_overlay()
        ov = tk.Frame(self.root, bg=self.pal["bar"])
        if veil is not None:
            veil.show_on(ov)
            ov.veil, dim = veil, True
        else:
            dim = self.ground(ov)
        ov.place(relx=0, rely=0, relwidth=1, relheight=1)
        if self._swap:
            tk.Misc.tkraise(ov, self.stage)       # (still below that picture)
        for side, high in (("top", self.free_top()), ("bottom", self.edge())):
            if high:
                room = tk.Frame(ov, bg=self.pal["bar"], height=high)
                room.pack(side=side, fill="x")
                if dim:
                    smooth.through(self.root, room)
        self.overlay = ov
        self.root.after(80, self.darken, ov)          # (unless something has come in on it by then)
        self.cover.hold()                 # it must not lie over the lock screen or the screen saver
        return ov

    def leaf(self, high=None, beside=False):
        """(overlay, frame, come): a dialog that needs room. Fill the frame, then call come(). On an upright phone it is a sheet that comes up over the page (high: how
        much of the window it takes, None: what it needs), elsewhere the whole window. beside: a tap next to it closes it"""
        ov = self._open_overlay()
        if not (self.smooth and anim.ENABLED and self.tall()):
            return ov, ov, lambda board=None: None
        box = tk.Frame(ov, bg=self.pal["bar"])
        tk.Frame(box, bg=self.pal["bar"], height=8).pack()
        tk.Frame(box, bg=self.pal["bar"], height=self.edge()).pack(side="bottom")
        if beside:
            ov.bind("<ButtonRelease-1>", lambda e: self.back() if e.widget is ov else None)
        return ov, box, lambda board=None: self._slide_in(box, board, relx=0, rely=1.0, relwidth=1, anchor="sw", **({"relheight": high} if high else {}))

    def _slide_in(self, widget, board=None, **place):
        """Place `widget` and let it rise from below. board: a keyboard that comes with it"""
        glides = self.smooth and anim.ENABLED
        if isinstance(widget, tk.Frame) and not glides:
            _ui.card(widget, 18)
        out = self.root.winfo_height() if glides else 0       # (never seen at its place before it comes there)
        widget.place(**place, **({"y": out} if out else {}))
        rely = place.get("rely", 0)
        if glides:
            widget.bind("<Configure>", lambda e: e.widget is widget and smooth.rounded(self.root, widget, 28), add="+")
            smooth.part(widget.master)
            self.root.update_idletasks()
            x, y, far = widget.winfo_x(), widget.winfo_y() - out, out * (.9 if place.get("anchor") == "sw" else .5)
            smooth.painted(self.root, widget)

            def there():
                if widget.winfo_exists():
                    widget.place_configure(y=0)
                if board:
                    board.rest()
            widget.sheet_far, widget.sheet_board = (x, y, widget.master.winfo_height()), board
            moves = [(widget, x, y + far, x, y)] + ([board.along(far, 0)] if board else [])
            widget.master.darker = smooth.Glide(self.root, moves, 230, there, veil=self.darker(widget.master))
            return

        def step(t):
            widget.place_configure(rely=rely + 0.25 * (1 - t))
        anim.Animation(widget, 200, step)

    def close_overlay(self, animate=True):
        """Close what is on top of the page: a dialog, the quick panel, or a floating window and the
        panel under it."""
        ov = self.overlay
        if ov is None:
            return
        self.overlay = None
        self.overlay_cancel = None
        while ov is not None:
            under = getattr(ov, "under", None)
            if hasattr(ov, "hide"):
                ov.hide()                 # the quick panel is kept for the next pull
            elif not (animate and (self.layer_out(ov) or self._sink(ov))):
                ov.destroy()
            ov = under
        self._keys_back()
        self.repaint()

    def _sink(self, ov):
        """A dialog goes down again, then the page below it is bright again. False: it can't"""
        box = next((c for c in ov.winfo_children() if hasattr(c, "sheet_far")), None) if self.smooth and anim.ENABLED else None
        if box is None or not ov.winfo_ismapped():
            return False
        x, y, h = box.sheet_far
        try:
            ov.grab_release()
        except tk.TclError:
            pass
        veil, board = self.brighter(ov), box.sheet_board
        moves = [(box, x, y, x, h)] + ([board.along(0, h - y)] if board and board.place else [])

        def gone():
            if ov.winfo_exists():
                ov.destroy()
            if board:
                board.rest()
        smooth.Glide(self.root, moves, 170, gone, smooth.away, veil)
        return True

    def ground(self, frame, y=0):
        """What one sees around a dialog: the page, darker. frame: not placed yet. (With animations it begins as bright as the page: darker())"""
        return bool(self.smooth and smooth.dimmed(self.root, frame, 0 if anim.ENABLED else smooth.DARK, y))

    def darker(self, frame):
        """For the Glide with which a dialog comes: the page around it gets darker meanwhile"""
        veil, swap, self._swap = getattr(frame, "veil", None), self._swap, None
        if swap:
            if frame.winfo_exists():
                swap.over = frame
            swap.melt(170, lambda: frame.winfo_exists() and self.overlay is frame and (tk.Misc.tkraise(frame), self._above(frame)))
        return (veil, veil.part, smooth.DARK) if veil is not None and anim.ENABLED else None

    def _above(self, frame):
        """What lies above a dialog: its keyboard, and the lock or the power window"""
        if self.board2 is not None:
            self.board2.top()
        self.cover.hold()

    def darken(self, frame):
        """The same for one on which nothing comes in"""
        if frame.winfo_exists() and getattr(frame, "veil", None) and not hasattr(frame, "darker"):
            frame.darker = smooth.Glide(self.root, [], 200, veil=self.darker(frame))

    def brighter(self, frame):
        """The other way, for the Glide with which the dialog leaves"""
        veil = getattr(frame, "veil", None)
        if veil is None:
            return None
        if getattr(frame, "darker", None):
            frame.darker.cancel()
        return veil, veil.part, 0.0

    def hands_free(self):
        """Something opens over the page: an icon that is being carried goes back to its place."""
        page = getattr(self, "current_page", None)
        if hasattr(page, "let_go"):
            page.let_go()
        if Pressable.gestures:
            Pressable.gestures.start = None      # nor does a swipe go on that began before

    def open_layer(self):
        """A floating window over the open quick panel (which stays visible) or over the page.
        A tap next to it closes it. Returns the empty frame; the caller fills and places it."""
        self.hands_free()
        under = self.overlay if hasattr(self.overlay, "hide") else None
        if under is None:
            self.close_overlay(animate=False)
            self.keys_to_overlay()
        win = tk.Frame(self.root, bg=self.pal["bg"])
        win.under = under
        if Pressable.gestures:
            Pressable.gestures.sheet = None
        self.overlay = win
        self.overlay_cancel = None
        win.bind("<ButtonPress-1>", lambda e: self.close_layer() if e.widget is win and not (
            0 <= e.x < win.winfo_width() and 0 <= e.y < win.winfo_height()) and not self.on_banner(e) else None)
        win.bind("<ButtonRelease-1>", lambda e: self.banner_tap(e) if e.widget is win else None)

        def grab():
            try:
                if not win.winfo_exists() or self.overlay is not win or self.cover.open():
                    return
            except tk.TclError:
                return                           # Tapdeck is closing
            try:
                win.grab_set()
            except tk.TclError:
                self.root.after(100, grab)       # not visible yet, and the finger that opened it is still down
        win.after_idle(grab)
        self.cover.hold()
        return win

    def layer_in(self, win, low=True, **place):
        """What the caller has filled comes up from below, round, over the rest that gets darker. False: not here (no Composite), then the caller does it"""
        if not self.smooth or not anim.ENABLED:
            return False
        shade = win.shade = tk.Frame(self.root, bg=self.pal["bg"])
        if self.ground(shade):
            shade.place(x=0, y=0, relwidth=1, relheight=1)
            tk.Misc.tkraise(shade)
        else:
            shade.destroy()
        win.bind("<Destroy>", lambda e: e.widget is win and shade.winfo_exists() and shade.destroy(), add="+")
        win.bind("<Configure>", lambda e: e.widget is win and smooth.rounded(self.root, win, 28, low), add="+")
        out = self.root.winfo_height()
        win.configure(highlightthickness=0)
        win.place(**place, y=out)
        tk.Misc.tkraise(win)
        self.root.update_idletasks()
        x, y = win.winfo_x(), win.winfo_y() - out
        smooth.painted(self.root, win)
        win.sheet_far = x, y, out
        shade.darker = smooth.Glide(self.root, [(win, x, y + out * .5, x, y)], 230, lambda: win.winfo_exists() and win.place_configure(y=0), veil=self.darker(shade))
        return True

    def layer_out(self, win):
        """It goes down again and is gone then. False: the caller destroys it"""
        if not hasattr(win, "sheet_far") or not self.smooth or not anim.ENABLED or not win.winfo_ismapped():
            return False
        x, y, out = win.sheet_far
        try:
            win.grab_release()
        except tk.TclError:
            pass
        smooth.Glide(self.root, [(win, x, y, x, out)], 170, lambda: win.winfo_exists() and win.destroy(), smooth.away, self.brighter(win.shade))
        return True

    def close_layer(self):
        """Close only the floating window; the quick panel under it takes over again."""
        win = self.overlay
        under = getattr(win, "under", None)
        if win is None or under is None or not under.winfo_exists():
            self.close_overlay()
            return
        if not self.layer_out(win):
            win.destroy()
        self.overlay = under
        self.overlay_cancel = None
        self.keynav.reset(forget=False)
        under.resume()
        self.repaint()

    def repaint(self):
        """Some X11 setups leave the area under a closed dialog unpainted until it is touched;
        process pending drawing right away."""
        if getattr(self, "_closing", False):
            return
        try:
            self.root.after_idle(self.root.update_idletasks)
        except tk.TclError:
            pass

    def toast(self, text):
        if not text:
            return
        if self.toast_job:
            self.root.after_cancel(self.toast_job)
        old = getattr(self, "_toast_w", None)
        if old and old.winfo_exists():
            old.destroy()
        p = self.pal
        t = tk.Label(self.root, text=text, bg=p["fg"], fg=p["bg"], font=self.f_bold, padx=16, pady=10,
                     wraplength=self.wrap(560))
        self._toast_w = t
        if self.smooth and anim.ENABLED:
            t.bind("<Configure>", lambda e: smooth.rounded(self.root, t, min(20, t.winfo_height() // 2 - 1)))
            self.cover.hold()
            x, y, out = self._fly_in(t, self.root.winfo_height(), relx=0.5, anchor="s", rely=1.0, y=-16 - self.nav_h())
            self.toast_job = self.root.after(2600, lambda: t.winfo_exists() and smooth.Glide(
                self.root, [(t, x, y, x, out)], 200, lambda: t.winfo_exists() and t.destroy(), smooth.away))
            return
        way = 56 + self.nav_h()                  # from below the screen to right above the bottom bar
        t.place(relx=0.5, rely=1.0, anchor="s", y=40)

        def rise(k):
            if t.winfo_exists():
                t.place_configure(y=40 - way * k)
        self.cover.hold()                        # (under the lock or the dark screen, if there is one)
        anim.Animation(t, 220, rise)

        def leave():
            if t.winfo_exists():
                anim.Animation(t, 200, lambda k: t.winfo_exists() and t.place_configure(y=40 - way + way * k),
                               done=t.destroy)
        self.toast_job = self.root.after(2600, leave)

    def confirm(self, title, text, yes_label, on_yes, danger=False):
        p = self.pal
        ov = self._open_overlay()
        box = tk.Frame(ov, bg=p["tile"], padx=20, pady=18)
        tk.Label(box, text=title, bg=p["tile"], fg=p["fg"], font=self.f_title, anchor="w", justify="left",
                 wraplength=self.wrap(500)).pack(fill="x")
        tk.Label(box, text=text, bg=p["tile"], fg=p["mut"], font=self.f_body, anchor="w", justify="left",
                 wraplength=self.wrap(480)).pack(fill="x", pady=(6, 16))
        row = tk.Frame(box, bg=p["tile"])
        row.pack(fill="x")
        Button(row, p, "Cancel", command=self.close_overlay, font=self.f_bold, height=64, width=200, bg=p["tile"]).pack(
            side="left", expand=True, fill="x", padx=(0, 8))
        yes = Button(row, p, yes_label, command=lambda: (self.close_overlay(), on_yes()), kind="danger" if danger else "primary",
                     font=self.f_bold, height=64, width=200, bg=p["tile"])
        yes.pack(side="left", expand=True, fill="x")
        yes.armed_at = time.monotonic() + 0.4
        self._slide_in(box, relx=0.5, rely=0.5, anchor="center", relwidth=0.86)

    def sheet(self, title, sub, actions, close_label="Cancel", icon=None, picture=None):
        """Action sheet from the bottom: actions = [(label, kind, fn)]. A close button is added.
        icon: optional icon key drawn left of the title (e.g. "wifi_off" for connection problems).
        picture: optional Tk image shown there instead (an app's own icon)."""
        p = self.pal
        ov = self._open_overlay()
        ov.bind("<ButtonRelease-1>", lambda e: self.close_overlay() if e.widget is ov else None)
        box = tk.Frame(ov, bg=p["tile"], padx=16, pady=14)
        head = tk.Frame(box, bg=p["tile"])
        head.pack(fill="x")
        if icon:
            from .ui import draw_icon
            cv = tk.Canvas(head, width=40, height=40, bg=p["tile"], highlightthickness=0)
            draw_icon(cv, icon, 2, 2, 36, p["fg"])
            cv.pack(side="left", padx=(0, 10))
        if picture:
            tk.Label(head, image=picture, bg=p["tile"]).pack(side="left", padx=(0, 10))
        tk.Label(head, text=title, bg=p["tile"], fg=p["fg"], font=self.f_title, anchor="w").pack(side="left", fill="x")
        if isinstance(sub, list):                # pairs, as two columns
            grid = tk.Frame(box, bg=p["tile"])
            grid.pack(fill="x", pady=(0, 8))
            grid.columnconfigure(1, weight=1)
            left = max(tkfont.Font(root=self.root, font=self.f_body).measure(a) for a, _ in sub) + 16
            for i, (a, b) in enumerate(sub):
                tk.Label(grid, text=a, bg=p["tile"], fg=p["fg"], font=self.f_body, anchor="w").grid(row=i, column=0, sticky="nw")
                tk.Label(grid, text=b, bg=p["tile"], fg=p["mut"], font=self.f_body, anchor="w", justify="left",
                         wraplength=self.wrap(600) - left).grid(row=i, column=1, sticky="ew", padx=(16, 0))
        elif sub:
            tk.Label(box, text=sub, bg=p["tile"], fg=p["mut"], font=self.f_small if (actions and "\n" not in sub) else self.f_body, anchor="w",
                     justify="left", wraplength=self.wrap(600)).pack(fill="x", pady=(0, 8))
        if len(actions) > (8 if self.tall() else 4):
            # many actions (e.g. the file menu): two columns so the sheet fits the 480 px screen
            grid = tk.Frame(box, bg=p["tile"])
            grid.pack(fill="x")
            for i, (label, kind, fn) in enumerate(actions):
                Button(grid, p, label, command=lambda fn=fn: (self.close_overlay(), fn()), kind=kind, font=self.f_bold,
                       height=52, width=200, bg=p["tile"]).grid(row=i // 2, column=i % 2, sticky="ew", padx=3, pady=3)
            grid.columnconfigure(0, weight=1, uniform="a")
            grid.columnconfigure(1, weight=1, uniform="a")
        else:
            for label, kind, fn in actions:
                Button(box, p, label, command=lambda fn=fn: (self.close_overlay(), fn()), kind=kind, font=self.f_bold,
                       height=60, width=400, bg=p["tile"]).pack(fill="x", pady=3)
        Button(box, p, close_label, command=self.close_overlay, font=self.f_bold, height=56, width=400,
               bg=p["tile"]).pack(fill="x", pady=(8, self.edge()))
        box.update_idletasks()
        self._slide_in(box, relx=0, rely=1.0, relwidth=1, anchor="sw")

    def show_qr(self, title, payload, lines=()):
        """Full-screen QR code (white card so phones can read it on any theme)."""
        from .qr import encode
        p = self.pal
        try:
            m = encode(payload)
        except ValueError as exc:
            self.toast(str(exc))
            return
        ov = self._open_overlay()
        ov.bind("<ButtonRelease-1>", lambda e: self.close_overlay() if e.widget is ov else None)
        box = tk.Frame(ov, bg="#ffffff", padx=14, pady=10)
        n = len(m) + 8                      # 4-module quiet zone each side
        tall = self.tall()                  # the text goes below it then
        avail = max(160, min(self.root.winfo_width() - 60, 560) if tall else min(self.root.winfo_height() - 150, 330))
        cell = max(3, avail // n)
        cv = tk.Canvas(box, width=n * cell, height=n * cell, bg="#ffffff", highlightthickness=0)
        cv.pack(side="top" if tall else "left")
        for y, row in enumerate(m):
            for x, dark in enumerate(row):
                if dark:
                    cv.create_rectangle((x + 4) * cell, (y + 4) * cell, (x + 5) * cell, (y + 5) * cell,
                                        fill="#000000", outline="")
        side = tk.Frame(box, bg="#ffffff")
        side.pack(side="top" if tall else "left", fill="both", expand=True, padx=(12, 12 if tall else 0))
        width = n * cell - 24 if tall else 200
        tk.Label(side, text=title, bg="#ffffff", fg="#141414", font=self.f_title, anchor="w", justify="left",
                 wraplength=width).pack(fill="x")
        for line in lines:
            tk.Label(side, text=line, bg="#ffffff", fg="#333333", font=self.f_small, anchor="w", justify="left",
                     wraplength=width).pack(fill="x", pady=(4, 0))
        if tall:
            tk.Frame(side, bg="#ffffff", height=16).pack()
        Button(side, p, "Close", command=self.close_overlay, font=self.f_bold, height=56, width=180,
               bg="#ffffff").pack(side="bottom", fill="x")
        self._slide_in(box, relx=0.5, rely=0.5, anchor="center")

    def ask_text(self, title, prompt, on_submit, secret=False, ok_label="OK", initial="", on_cancel=None,
                 validate=None, keep_open=False):
        """Full-screen text input with the on-screen keyboard. on_submit(text, dialog)."""
        return TextDialog(self, title, prompt, on_submit, secret, ok_label, initial, on_cancel, validate)

    def ask_osk(self):
        """Once: the desktop's own on-screen keyboard pops up over Tapdeck; offer to turn it off."""
        from . import osk

        def found(which):
            if not isinstance(which, list) or (which and (self.overlay is not None or self.cover.open())):
                return                              # something is open: ask at the next start
            self.s.set("osk_asked", True)
            if not which:
                return
            self.confirm("Turn off the system keyboard?",
                         "The desktop's on-screen keyboard can pop up over Tapdeck. Tapdeck has its own keyboard. "
                         "Turn the system one off?", "Yes, turn it off",
                         lambda: self.set_system_osk(False, which))
        self.bg(osk.detect, found)

    def set_system_osk(self, on, which=None, switch=None):
        """Turn the desktop's own on-screen keyboard off or back on (Look & feel switch, first-start question)."""
        from . import osk
        if self.preview:
            self.toast("Preview: system keyboard " + ("on" if on else "off"))
            self.s.set("osk_disabled", [] if on else ["gnome"])
            return
        if getattr(self, "_osk_busy", False):
            self._osk_next = (on, switch)            # switched again before it was done: the last choice counts
            return
        def revert():
            try:
                if switch is not None and switch.winfo_exists():
                    switch.set(not on)
            except tk.TclError:
                pass
        if on and not self.s["osk_disabled"]:
            # Tapdeck turned nothing off: turning "on" must not start a keyboard that was never on
            self.toast("The system keyboard was not turned off by Tapdeck")
            revert()
            return

        def off():
            found = which if which is not None else osk.found(self.s["osk_disabled"])
            if not found:
                return False, "no system keyboard is on"
            ok, msg = osk.disable(found)
            return ok, msg, found

        def done(r):
            self._osk_busy = False
            finish(r)
            nxt, self._osk_next = self._osk_next, None
            if nxt and nxt[0] != on:
                self.set_system_osk(nxt[0], switch=nxt[1])

        def finish(r):
            if on:
                ok, msg = r[0], r[1]
                if ok:
                    self.s.set("osk_disabled", [])
                else:
                    revert()
                self.toast("System keyboard on" if ok else "Could not: " + msg[:80])
            else:
                ok, msg = r[0], r[1]
                if ok and len(r) > 2:
                    self.s.set("osk_disabled", list(r[2]))
                if not ok:
                    revert()
                self.toast("System keyboard off" if ok else msg[:80])
        self._osk_busy, self._osk_next = True, None
        self.bg((lambda: osk.enable(self.s["osk_disabled"])) if on else off, done)

    # ------------------------------------------------------------ screen saver, lock, power button
    def _accents(self, e):
        """The first accent on a keyboard that was plugged in later: from now on they work"""
        if e.keysym.startswith("dead_") or e.keysym == "Multi_key":
            self.root.tk.call("tk", "useinputmethods", "1")

    def touched(self, e=None):
        self._last_touch = time.monotonic()

    def user_name(self):
        if self.preview:
            return "kali"
        from .startup import current_user
        return current_user()

    def _start_cover(self):
        from . import cover, guard, idle
        self._idle_watch = idle.IdleWatch(
            # (on KDE with Wayland the desktop's own lock stays, see session.saver_settings: not both)
            lambda: 0 if session.on("KDE") and os.environ.get("XDG_SESSION_TYPE") == "wayland" else self.s["saver_secs"],
            lambda: self.call_soon(self._idle_now),
            # what Tapdeck saw itself; behind another app it can't know
            own=lambda: None if getattr(self, "_aside", False) or not self._focused else time.monotonic() - self._last_touch,
            blocked=lambda: self.cover.mode is not None
            or getattr(self, "_awake_on", False) or getattr(getattr(self, "current_page", None), "proc", None) is not None)
        self._idle_watch.start()
        if self.preview or os.name != "posix":
            return
        self.guard = guard.Guard()
        if os.path.exists(cover.lock_file()):               # restarted while it was locked
            self.root.after(50, lambda: self.can_check_password() and self.cover.show_lock())
        self.root.after(1500, self.apply_saver)
        self.root.after(9000, self.apply_cool)
        self.root.after(1800, self.start_power_button)

    def _close_asked(self):
        """Alt+F4 or the desktop's "close": never a way past the lock screen."""
        c = self.cover
        if c.locked or (c.mode in ("saver", "off") and c.will_lock() and self.can_check_password()):
            return
        self.shutdown()

    def _idle_now(self):
        if self.cover.mode is None and self.s["saver_secs"]:
            self.cover.show_saver()

    def apply_saver(self, done=None):
        """The desktop's screen saver and lock are off while Tapdeck's own is on (put back on quit)."""
        if self.preview or not getattr(self, "guard", None):
            if done:
                self.root.after(250, done, None)
            return
        on = self.s["saver_secs"] > 0

        def work():
            from .privileged import run_user
            want = self.session.saver_settings()
            tell = self.session.saver_reload()
            with self._guard_lock:
                if on:
                    wake = self.screen.display_power_command(True)
                    self.guard.take(want, after=([wake] if wake and "gdbus" in wake else []) + tell)
                else:
                    self.guard.give_back([st.id for st in want])
                for cmd in tell:
                    run_user(cmd, timeout=6)
        self.bg(work, done)

    def apply_settings(self):
        """Everything that runs follows the settings again (after "Reset all settings")."""
        self.apply_on_top()
        self.apply_saver()
        self.apply_cool()
        if self.s["power_button"] == "system":
            self.stop_power_button()
        else:
            self.start_power_button()

    def apply_cool(self):
        if self.preview or not getattr(self, "guard", None):
            return
        on = self.s["keep_cool"]

        def work():
            from . import cool
            want = cool.settings()
            with self._guard_lock:
                if on:
                    self.guard.take(want)
                else:
                    self.guard.give_back([st.id for st in want])
        self.bg(work)

    _guard_lock = threading.Lock()

    def can_check_password(self):
        """Never lock what could not be opened again."""
        if self.preview:
            return True
        from . import pam
        import shutil
        return (pam.available() or shutil.which("sudo") is not None) and pam.has_password()

    def check_login(self, pw, done):
        """done(True/False) on the Tk thread."""
        if self.preview:
            self.root.after(400, done, pw != "wrong")
            return
        from . import pam

        def checked(ok):
            if ok is None or isinstance(ok, tuple):       # PAM can't be asked here: sudo knows the password too
                self.root_runner.check_password(pw, done)
            else:
                done(ok)
        self.bg(lambda: pam.check(self.user_name(), pw), checked)

    def sleep_now(self):
        """Screen off, everything quiet; a touch, a key or the power button wakes it."""
        self.cover.show_saver(off=True)
        if not self.preview:
            from .privileged import run_user
            self.bg(lambda: self.session.can_suspend() and run_user(["systemctl", "suspend"], timeout=30))

    def start_power_button(self, asked=False):
        """Hear the power button before the desktop does (see powerbutton.py)."""
        if self.preview or not getattr(self, "guard", None):
            return
        from . import powerbutton as pb
        if self.s["power_button"] == "system":
            if asked:
                self.toast("Set up. Switch off “Leave the power button to the desktop” to use it.")
            return

        def found(devs):
            if not isinstance(devs, list) or not devs or getattr(self, "_closing", False):
                return
            if any(d["readable"] for d in devs):
                if getattr(self, "_power_btn", None) is None:
                    self._power_btn = pb.Listener(
                        lambda: self.call_soon(self.cover.power_short), on_long=lambda: self.call_soon(self.cover.power_held),
                        beside=(lambda: pb.devices(key=pb.KEY_VOLUMEDOWN)) if self.ptos else None
                    ) if self.phone else pb.Listener(lambda: self.call_soon(self.cover.power_pressed))
                    self._power_btn.start()

                def take():
                    from .privileged import run_user
                    with self._guard_lock:
                        want = pb.desktop_settings()
                        if self.guard.take(want, inhibit="handle-power-key", after=pb.desktop_reload()):
                            for cmd in pb.desktop_reload():
                                run_user(cmd, timeout=6)
                self.bg(take)
                if asked:
                    self.toast("Ready. Press the power button: screen off. Hold it: the power window." if self.phone else
                               "Ready: press the power button to try it")
            elif asked:
                self.toast(f"The power button can't be read yet. Restart the {self.device} once.")
            elif any(d["only_power"] for d in devs) and not self.s["power_asked"]:
                self.s.set("power_asked", True)
                self.notify("Let Tapdeck use the power button? Press: screen off and locked. Hold: shut down, sleep, "
                            "reboot." if self.phone else
                            "Tapdeck can ask what to do when you press the power button.", "Set up",
                            self.setup_power_button, seconds=12)
        self.bg(pb.devices, found)

    def stop_power_button(self):
        """Leave the button to the desktop again."""
        from . import powerbutton as pb
        b, self._power_btn = getattr(self, "_power_btn", None), None
        if b is not None:
            b.stop()

        def give():
            from .privileged import run_user
            with self._guard_lock:
                self.guard.inhibit = None
                self.guard.give_back([st.id for st in pb.desktop_settings()])
                for cmd in pb.desktop_reload():
                    run_user(cmd, timeout=6)
        if getattr(self, "guard", None):
            self.bg(give)

    def setup_power_button(self):
        from . import powerbutton as pb
        self.as_root("let Tapdeck hear the power button", pb.rule_script(pb.devices()),
                     lambda rc, out: self.root.after(700, lambda: self.start_power_button(asked=True)) if rc == 0
                     else self.toast(out.strip()[-100:]))

    # ------------------------------------------------------------ plugged-in devices
    def _jobs_look(self):
        """PocketTerm OS: something long has ended (Windows is installed, a tool, a file from the PC): a notice, wherever you are"""
        from . import jobs
        self._jobs = getattr(self, "_jobs", None) or jobs.Watch()
        for text, _good in self._jobs.look(jobs.read()):
            self.notify(text)
        self.root.after(3000, self._jobs_look)

    def _start_hotplug(self):
        if self.preview:
            demo = [(6000, {"kind": "drive", "name": "SanDisk Ultra Fit", "detail": "64 GB"}),
                    (13000, {"kind": "sdr", "name": "RTL-SDR", "detail": ""})]
            for ms, info in demo:
                self.root.after(ms, lambda i=info: self._hotplug({"demo": i}, {}))
            return
        if os.name != "posix" or not os.path.isdir("/sys/bus/usb"):
            return
        from . import hotplug
        self._hp = hotplug.Watcher(lambda a, r: self.call_soon(self._hotplug, a, r))
        self._hp.start()

    def _hotplug(self, added, removed):
        """Several devices at once (a hub, a dock) become one banner instead of each replacing the last."""
        from . import hotplug
        wifi = [i["name"] for i in added.values() if i["kind"] == "wifi"]
        if wifi and not self.preview:
            # monitor-mode support needs `iw`: ask in the background, never on the UI thread
            self.bg(lambda: {n: self._monitor_hint(n) for n in wifi},
                    lambda hints: self._hotplug_show(added, removed, hints if isinstance(hints, dict) else {}))
        else:
            self._hotplug_show(added, removed, {})

    def _hotplug_show(self, added, removed, hints):
        from . import hotplug
        lines, action = [], None
        for info in added.values():
            lines.append(hotplug.describe(info, True) + hints.get(info["name"], ""))
            if action is None:
                action = {"wifi": ("Open", lambda: self.go("wifi")), "bluetooth": ("Open", lambda: self.go("bluetooth")),
                          "drive": ("Open", lambda dev=info.get("dev"): self._open_drive(dev))}.get(info["kind"])
            fit = [] if action else hotplug.apps_for(info["kind"], self.apps)
            if fit:
                action = ("Open", lambda name=info["name"], fit=fit: self._open_fitting(name, fit))
        lines += [hotplug.describe(info, False) for info in removed.values()]
        # the page on screen shows that kind of device: refresh it so the new adapter/drive appears
        kinds = {i["kind"] for i in list(added.values()) + list(removed.values())}
        page = self.stack[-1][0] if self.stack else None
        if (page == "wifi" and "wifi" in kinds) or (page == "bluetooth" and "bluetooth" in kinds) \
                or (page == "files" and "drive" in kinds):
            depth = len(self.stack)

            def later():
                # only if nothing changed meanwhile: same page, no dialog the user just opened
                if self.overlay is None and len(self.stack) == depth and self.stack and self.stack[-1][0] == page:
                    self.refresh()
            self.root.after(1500 if page == "files" else 300, later)
        if not lines:
            return
        if len(lines) > 3:
            lines = lines[:2] + [f"and {len(lines) - 2} more"]
        kb_gone = any(i["kind"] == "keyboard" for i in removed.values())
        if kb_gone:
            action = ("Check", lambda: self.go("diag"))
        self.notify("\n".join(lines), *(action or (None, None)), seconds=12 if kb_gone else 5.5)

    def _open_fitting(self, device, apps):
        """The app for a device that was plugged in; with several you choose."""
        if len(apps) == 1:
            self.launch(apps[0])
        else:
            self.sheet(device, "These apps fit it:", [(a.name, "normal", lambda a=a: self.launch(a)) for a in apps[:8]])

    # ------------------------------------------------------------ hang rescue
    def _start_rescue(self):
        """Ctrl+Alt+R restarts Tapdeck: inside the app, and as a desktop shortcut that also works
        when the window is frozen. A watchdog restarts a window that stopped responding."""
        for seq in ("<Control-Alt-r>", "<Control-Alt-R>"):
            try:
                self.root.bind_all(seq, lambda e: None if self.cover.locked else self._restart(), add="+")
            except tk.TclError:
                pass
        if self.preview or os.name != "posix":
            return
        from . import __version__, rescue
        import signal as _signal
        # SIGTERM (Ctrl+Alt+R, a second Tapdeck, logout): close properly, so shells and a playing song stop
        def on_term(*_a):
            # a clean quit through Tk when it is running, and a hard exit in 3 s no matter what
            # (Tk may be busy or already gone: SIGTERM must always end Tapdeck)
            threading.Timer(3.0, lambda: os._exit(0)).start()
            try:
                self.root.after(0, self._term_quit)
            except Exception:
                os._exit(0)
        try:
            _signal.signal(_signal.SIGTERM, on_term)
        except (ValueError, OSError):
            pass
        # the shortcut names this folder and belongs to this desktop: set it up again when either changes
        key = "|".join((__version__, os.environ.get("XDG_CURRENT_DESKTOP", ""), str(rescue._cmd())))
        if self.s["rescue_key"] != key:
            def done(res):
                if isinstance(res, tuple) and res[0]:
                    self.s.set("rescue_key", key)
            self.bg(rescue.install_shortcut, done)
        self._dog = rescue.Watchdog(self._hung)
        self._dog.start()
        self._beat()

    def _term_quit(self):
        self.shutdown()
        os._exit(0)

    def _beat(self):
        from . import cover
        if getattr(self, "_closing", False):
            return
        dog = getattr(self, "_dog", None)
        if dog:
            dog.beat()
        self._windows_asked()                # (in case the focus was here already)
        gap = cover.awake_clock() - time.monotonic()
        if gap - getattr(self, "_gap", gap) > 20 and self.s["saver_lock"] and not self.cover.locked and self.can_check_password() and \
                (self.s["saver_secs"] or self.phone) and not session.on("KDE"):
            # the device slept (lid, the desktop's menu): the password question comes now, where the desktop has none of its own
            self.cover.lock_now()
        self._gap = gap
        self.root.after(5000 if self.nobody_looks() else 1000, self._beat)      # (the watchdog waits 30 s)

    def _hung(self):
        """Runs in the watchdog thread when the window has been frozen for a while."""
        import traceback
        from . import rescue
        try:
            path = os.path.join(os.path.expanduser("~"), ".cache", "tapdeck", "hang.log")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            frames = sys._current_frames()
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(time.strftime("\n=== %Y-%m-%d %H:%M:%S: window frozen, restarting ===\n"))
                for tid, fr in frames.items():
                    fh.write(f"--- thread {tid}\n" + "".join(traceback.format_stack(fr)))
        except Exception:
            pass
        rescue.restart_running([a for a in sys.argv[1:] if a in ("--windowed", "--fullscreen")])
        os._exit(1)

    def _open_drive(self, dev, tries=8, wait=None):
        """Open a just-plugged-in drive in Files once it is mounted (up to ~8 s). Desktops that don't do
        that by themselves (KDE): Tapdeck asks for it. Stops waiting if you went somewhere else meanwhile."""
        from . import files
        here = self.stack[-1] if self.stack else None        # stays the same when the page only refreshes
        if wait is None:
            wait = self._drive_wait = [here]                 # a second tap replaces the first wait
        elif here is not wait[0] or getattr(self, "_drive_wait", None) is not wait:
            return
        if tries == 5 and dev and not self.preview:
            from .privileged import run_user
            self.bg(lambda: files.mount_of(dev) or run_user(
                ["udisksctl", "mount", "--no-user-interaction", "-b", "/dev/" + biggest_partition(dev)], timeout=20),
                    wait.append)                             # wait[1] = its answer
        mount = files.mount_of(dev) if dev and not self.preview else None
        if mount:
            self.go("files", path=mount)
        elif dev and not self.preview and (tries > 0 or len(wait) == 1):       # (until udisksctl has answered)
            self.root.after(1000, lambda: self._open_drive(dev, max(tries - 1, 0), wait))
        else:
            self.go("files")
            if dev and not self.preview:
                rc, out = wait[1][:2] if isinstance(wait[1], tuple) else (1, "")
                last = (str(out).strip().splitlines() or [""])[-1]
                self.notify("The drive is still being opened. Don't unplug it yet." if rc == 124 else
                            "This drive is encrypted or has no file system that can be opened here."
                            if "not a mountable" in last.lower() else
                            f"The drive could not be opened: {last[-120:]}" if last else
                            "The drive could not be opened. Unplug it and plug it in again.", seconds=9)

    def portal_check(self, state):
        if state == "portal":
            self.notify("This Wi-Fi wants you to log in first (hotel, café, guest network).", "Log in",
                        self.open_portal, seconds=15)

    def open_portal(self):
        """Open a plain http page: the network redirects it to its login page."""
        if self.preview:
            self.toast("Preview: the Wi-Fi login page would open in the browser")
            return
        from . import terminal
        try:
            import subprocess
            subprocess.Popen(["xdg-open", "http://neverssl.com"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            for hook in terminal.LAUNCH_HOOKS:
                hook()                               # let the browser window come to the front
        except OSError as exc:
            self.toast(f"Could not open the browser: {exc}")

    def _monitor_hint(self, iface):
        """' · monitor mode: yes/no' for a Wi-Fi adapter (runs iw/nmcli: call from a worker thread)."""
        try:
            st = self.net.status()
            w = next((x for x in st["wifi"] if x["name"] == iface), None)
            if w and w.get("monitor_ok") is not None:
                return " · monitor mode: " + ("yes" if w["monitor_ok"] else "no")
        except Exception:
            pass
        return ""

    def notify(self, text, action_label=None, action=None, seconds=5.5):
        """Banner under the status bar for a few seconds, with an optional button.
        Also kept in System → Recent notices (banners are easy to miss)."""
        log = getattr(self, "notice_log", None)
        if log is None:
            log = self.notice_log = []
        log.insert(0, (time.strftime("%H:%M"), text))
        del log[30:]
        p = self.pal
        old, glides = getattr(self, "_banner", None), self.smooth and anim.ENABLED
        if old is not None and old.winfo_exists() and not glides:
            old.destroy()
        b = tk.Frame(self.root, bg=p["tile2"], padx=12, pady=8, highlightthickness=2, highlightbackground=p["acc"])
        lab = tk.Label(b, text=text, bg=p["tile2"], fg=p["fg"], font=self.f_bold, anchor="w", justify="left",
                       wraplength=self.wrap(440))
        lab.pack(side="left", fill="x", expand=True)
        for w in (b, lab) if not glides else ():                       # tap the text to dismiss it early
            w.bind("<ButtonRelease-1>", lambda e: b.winfo_exists() and b.destroy())
        if action_label and action:
            Button(b, p, action_label, kind="primary", font=self.f_small, height=40, width=90, bg=p["tile2"],
                   command=lambda: (b.destroy(), action())).pack(side="right", padx=(8, 0))
        self._banner = b
        top = self.bar_h() + 4 if (self.s["show_status"] or self.preview) else 4 + self.free_top()
        if glides:
            b.configure(highlightthickness=0, padx=16, pady=12)
            b.bind("<Configure>", lambda e: e.widget is b and smooth.rounded(self.root, b, min(24, b.winfo_height() // 2 - 1)))
            self.cover.hold()
            b.old = old                          # (the new one comes down over it, then it is gone)
            x, y, _ = self._fly_in(b, -200, relx=0.5, anchor="n", relwidth=0.94, y=top)
            b.at = b.now = x, y
            for w in (b, lab):
                w.captures_drag = True
                for seq, do in (("<ButtonPress-1>", self._banner_down), ("<B1-Motion>", self._banner_drag), ("<ButtonRelease-1>", self._banner_drop)):
                    w.bind(seq, lambda e, do=do: do(b, e))
            self.root.after(int(seconds * 1000), self._banner_away, b)
            return
        b.place(relx=0.5, y=-80, anchor="n", relwidth=0.94)
        anim.Animation(b, 220, lambda t: b.winfo_exists() and b.place_configure(y=-80 + (80 + top) * t))
        self.root.after(int(seconds * 1000), lambda: b.winfo_exists() and anim.Animation(
            b, 200, lambda t: b.winfo_exists() and b.place_configure(y=top - (80 + top) * t), done=b.destroy))
        self.cover.hold()

    def _fly_in(self, w, out, **place):
        """A notice comes in from `out` (y, outside of the window) to its place. (x, y, out)"""
        far = self.root.winfo_height() * 2
        w.place(**{**place, "y": place["y"] + far})
        tk.Misc.tkraise(w)
        self.root.update_idletasks()
        x, y = w.winfo_x(), w.winfo_y() - far
        smooth.painted(self.root, w)
        def there():
            if w.winfo_exists():
                w.place_configure(y=place["y"])
            old, w.old = getattr(w, "old", None), None
            if old is not None and old.winfo_exists():
                old.destroy()
        w.coming = smooth.Glide(self.root, [(w, x, out, x, y)], 230, there)
        return x, y, out

    # ---- a finger on a notice: it goes along, up or to the side it leaves, else it comes back. A tap: it goes, too
    def _banner_down(self, b, e):
        b.finger = e.x_root, e.y_root

    def _banner_drag(self, b, e):
        if getattr(b, "finger", None) and not b.coming.job:
            dx, dy = e.x_root - b.finger[0], e.y_root - b.finger[1]
            dx, dy = (dx, 0) if abs(dx) > abs(dy) else (0, min(dy, 0))
            b.now = b.at[0] + dx, b.at[1] + dy
            smooth.put(self.root, b, *b.now)

    def _banner_drop(self, b, e):
        finger, b.finger = getattr(b, "finger", None), None
        if finger is None:
            return
        dx, dy = b.now[0] - b.at[0], b.now[1] - b.at[1]
        if abs(dx) > 60 or dy < -14 or max(abs(e.x_root - finger[0]), abs(e.y_root - finger[1])) < 10:
            self._banner_away(b, (dx > 0) - (dx < 0))
        else:
            b.coming = smooth.Glide(self.root, [(b, *b.now, *b.at)], 160)
            b.now = b.at
            self.root.after(2500, self._banner_away, b)             # (its time may have been over while it was held)

    def _banner_away(self, b, side=0):
        """side: -1 to the left, 1 to the right, 0 up"""
        if not b.winfo_exists() or getattr(b, "finger", None) or getattr(b, "gone", False):
            return                               # (somebody holds it: that decides)
        b.gone, x, y = True, *b.now
        to = (x + side * self.root.winfo_width(), y) if side else (x, -b.winfo_height() - 8)
        smooth.Glide(self.root, [(b, x, y, *to)], 200, lambda: b.winfo_exists() and b.destroy(), smooth.away)

    def on_banner(self, e):
        b = getattr(self, "_banner", None)
        return b is not None and bool(b.winfo_exists()) and (
            0 <= e.x_root - b.winfo_rootx() < b.winfo_width() and 0 <= e.y_root - b.winfo_rooty() < b.winfo_height())

    def banner_tap(self, e):
        """The quick panel and the floating windows get every tap, also one on a banner above them: pass it on."""
        if not self.on_banner(e) or Pressable.gestures and Pressable.gestures.was_drag():
            return                               # (a swipe that only ends there presses nothing)
        w = self.root.winfo_containing(e.x_root, e.y_root)
        if isinstance(w, Pressable) and str(w).startswith(str(self._banner)) and w.command:
            w.command()
        elif getattr(self._banner, "at", None):
            self._banner_away(self._banner)
        else:
            self._banner.destroy()

    def whats_new(self, since, title=None):
        """After an update: a short list of what changed. Tap anywhere or Got it to close."""
        from . import __version__, whatsnew
        if self.overlay is not None:
            return
        f = tkfont.Font(root=self.root, font=self.f_body)
        for n in range(10, 2, -1):               # as many as fit: the sheet does not scroll
            items = whatsnew.notes_since(since, __version__, limit=n, phone=self.phone)
            lines = sum(-(-f.measure("• " + i) // 560) for i in items)
            if lines * f.metrics("linespace") <= self.root.winfo_height() - 160:
                break
        if not items:
            return
        self.sheet(title or f"Updated to Tapdeck {__version__}", "\n".join("• " + i for i in items), [], close_label="Got it")
        ov = self.overlay
        if ov is not None:
            for w in ov.winfo_children():                 # a tap on the text closes it too
                for c in [w] + list(w.winfo_children()):
                    if isinstance(c, (tk.Label, tk.Frame)):
                        c.bind("<ButtonRelease-1>", lambda e: self.close_overlay(), add="+")

    def click_sound(self, kind="tap"):
        """Tap / key sound at the chosen level (Look & feel → Tap sound)."""
        if self.s["tap_sound"] == "off":
            return
        from . import sound
        if not self.s["key_sounds"] and (kind == "key" or kind in sound.TYPING):
            return
        sound.play(self.s["tap_sound"], kind)

    def _hear_keys(self, widget):
        """Typing sounds: called first for every key press in `widget` (text fields and the terminal stop
        a key event, so a normal window-wide binding would miss it)."""
        try:
            tags = widget.bindtags()
            if "TapdeckKeys" not in tags:
                widget.bindtags(("TapdeckKeys",) + tuple(tags))
        except (tk.TclError, AttributeError):
            pass

    def _key_sound(self, e):
        """The first to see every key: typing sounds, and nothing gets past the lock screen."""
        self.touched()
        if self.volume.key(e.keysym):
            return "break"
        if not self.cover.allows(e.widget):
            self.cover.hold(focus=True)          # something that opened under it took the keyboard
            return "break"
        if switcher.on_key(self, e):
            return "break"
        if e.keysym in ("r", "R") and e.state & 0x4 and e.state & (0x20000 if os.name == "nt" else 0x8):
            if not self.cover.locked:            # (here, not only as a binding: the terminal takes every key)
                self._restart()
            return "break"
        if getattr(self, "_aside", False) and getattr(self, "_aside_cover", False):
            return "break"                       # meant for the app in front, not for the shell hidden behind it
        from . import sound
        now = time.monotonic()
        last, t = getattr(self, "_key_heard", (None, 0.0))
        self._key_heard = (e.keysym, now)
        if e.keysym == last and now - t < 0.065:
            # a key held down repeats: one sound is enough, only Backspace and Delete rattle along
            if e.keysym not in ("BackSpace", "Delete") or now - getattr(self, "_back_heard", 0.0) < 0.045:
                return
        if e.keysym in ("BackSpace", "Delete"):
            self._back_heard = now
        if getattr(self, "_aside", False):
            if now > getattr(self, "_aside_until", 0) + 4 and not getattr(self, "_aside_cover", False):
                self._regain_top(typed=True)     # the app never took the keyboard (or is gone): you are here
            if self._aside:
                return
        kind = sound.key_kind(e.keysym, e.char, e.state if isinstance(e.state, int) else 0)
        page = getattr(self, "current_page", None)
        typing = isinstance(e.widget, (tk.Entry, tk.Text)) or (
            self.overlay is None and page is not None and (hasattr(page, "_key") or hasattr(page, "handle_key")))
        if not typing and kind in ("nav", "enter", "space"):
            return                               # moving around with the keys has its own sounds (keynav.py)
        if kind:
            self.click_sound(kind)

    def online(self):
        """True when the internet is reachable (TCP to a Debian mirror), False otherwise."""
        if self.preview:
            return True
        import socket
        try:
            with socket.create_connection(("deb.debian.org", 443), timeout=4):
                return True
        except OSError:
            return False

    def _auto_update_tick(self):
        """Every 3 hours: new Tapdeck release? system packages upgradable? -> a notice."""
        self.root.after(3 * 3600 * 1000, self._auto_update_tick)
        if self.preview or not (self.s["auto_update"] or self.s["auto_install"]):
            return

        def work():
            res = {}
            if not self.online():
                return res
            try:
                from . import __version__, selfupdate
                rel = selfupdate.latest_release(self.s["github_token"] or None)
                if selfupdate.is_newer(rel["tag"], __version__):
                    res["tapdeck"] = rel["tag"]
            except Exception:
                pass
            if not self.s["auto_update"]:
                return res
            from .privileged import run_user
            rc, out = run_user(["apt", "list", "--upgradable"], timeout=60)
            if rc == 0:
                from .updater import parse_upgradable
                res["apt"] = len(parse_upgradable(out.splitlines()))
            return res

        def done(res):
            if not isinstance(res, dict):
                return
            if "apt" in res:                      # 0 too: clears an old count on the home tile
                self.s.set("updates_available", res["apt"])
            if res.get("tapdeck"):
                self.s.set("tapdeck_latest", res["tapdeck"])      # the Update page offers it directly
            if res.get("tapdeck") and res["tapdeck"] == getattr(self, "_auto_installed", None):
                pass                                   # installed already, waiting for a restart
            elif res.get("tapdeck") and self.s["auto_install"] and not getattr(self, "_auto_installing", False):
                self._auto_install(res["tapdeck"])
            elif not self.s["auto_update"]:
                pass                                   # no notices wanted
            elif res.get("tapdeck"):
                self.notify(f"Tapdeck {res['tapdeck']} is available", "Update", lambda: self.go("update"))
            elif res.get("apt"):
                self.notify(f"{res['apt']} system updates available", "Update", lambda: self.go("update"))
        self.bg(work, done)

    def _auto_install(self, tag):
        """Install a new Tapdeck release quietly; the running one keeps working until you restart."""
        self._auto_installing = True
        from .selfupdate import load_all_parts
        load_all_parts()                     # old code must not mix with the new files until the restart

        def done(res):
            self._auto_installing = False
            missing = getattr(res, "problems", ())
            if isinstance(res, str) and missing:
                self._auto_installed = tag

                def finish():                    # the same install where you can see it, with your password
                    self.go("update")
                    self.current_page._tapdeck_install(tag)
                self.notify(f"Tapdeck {tag} is installed, but not everything worked: {'; '.join(missing)[:130]}",
                            "Install", finish, seconds=20)
            elif isinstance(res, str):
                self._auto_installed = tag
                self.notify(f"Tapdeck {tag} is installed. Restart to use it.", "Restart",
                            lambda: self._unless_copying("Restart Tapdeck", "Restart", self._restart), seconds=20)
            else:
                self.notify(f"Tapdeck {tag} could not be installed automatically", "Update",
                            lambda: self.go("update"))
        self.bg(lambda: self.selfupdate.install_release(tag, self.s["github_token"] or None, lambda t: None), done)

    def update_finished(self, job, rc, when=None):
        """An update, check or repair ended (started here, or picked up after a restart). when: it ended
        while Tapdeck was closed."""
        job.finish(rc, when) if when else job.finish(rc)
        if rc == 0 and job.kind == "update":
            self.s.set("last_update", time.strftime("%d %b %Y, %H:%M", time.localtime(when or time.time())))
            self.s.set("updates_available", getattr(job, "held", 0) or 0)
        elif rc == 0 and job.kind == "check":
            self.s.set("updates_available", len(job.upgradable or []))
        if not self.preview:
            self.s.set("update_seen", self._update_stamp())
        if rc == 0 and job.kind == "update" and not when:
            self.bg(self.reboot_required, lambda need: need is True and self._needs_reboot())
        self.toast(job.summary())
        self._draw_status()

    def _needs_reboot(self):
        """After an update that only works after a restart: ask, or (Advanced) do it by itself."""
        def ask():
            self._confirm_power("Reboot", "reboot")
        if not self.s["upd_reboot"]:
            self.notify("The update is done. A reboot is needed to finish it.", "Reboot", ask, seconds=20)
            return
        left = {"n": 30}

        def waits_for():
            return "copy" if getattr(self, "paste_busy", False) else "install" if self.update_running() else ""
        self.confirm("Rebooting in 30 s", "The update needs a reboot. Unsaved work in other apps is lost.", "Reboot now",
                     lambda: ask() if waits_for() else self._power("reboot"))
        ov = self.overlay
        title = next(w for w in ov.winfo_children()[-1].winfo_children() if isinstance(w, tk.Label))

        def tick():
            if self.overlay is not ov:                    # Cancel, or something else came up: not now
                return
            wait = waits_for()
            # behind another app nobody sees this: the 30 seconds to say no begin when you are back. (Not is_away():
            # that is also the screen saver with nothing behind it, and an update at night does restart.)
            # Nor while locked: with automatic login the desktop would be open afterwards.
            if wait or getattr(self, "_aside", False) or self.cover.was_aside or self.cover.locked or not self._focused:
                left["n"] = 30
                title.configure(text=f"Rebooting when the {wait} is done" if wait else "Rebooting in 30 s")
                self.root.after(1000, tick)
                return
            left["n"] -= 1
            if left["n"] <= 0:
                self.close_overlay()
                self._power("reboot")
                return
            title.configure(text=f"Rebooting in {left['n']} s")
            self.root.after(1000, tick)
        self.root.after(1000, tick)

    @staticmethod
    def _update_stamp():
        """When the last update ended, as text ("" = none since the start of the device)."""
        from .updater import RUN_DIR
        try:
            return str(os.stat(os.path.join(RUN_DIR, "rc")).st_mtime_ns)
        except OSError:
            return ""

    def _resume_update(self):
        """A system update keeps running when Tapdeck is closed or restarted: show it again. One that
        ended meanwhile still tells how it went."""
        if self.preview or os.name != "posix" or self.update_job is not None:
            return
        from . import updater
        kind = updater.running()
        ended = not kind and self._update_stamp() not in ("", self.s["update_seen"])
        if ended:
            try:
                with open(os.path.join(updater.RUN_DIR, "kind"), encoding="utf-8") as fh:
                    kind = fh.read().strip() or "update"
            except OSError:
                pass
        if not kind:
            return
        job = updater.UpdateJob()
        job.kind = kind
        when = None
        try:                                   # the real times are in the files the update wrote
            job.started = os.stat(os.path.join(updater.RUN_DIR, "kind")).st_mtime
            when = os.stat(os.path.join(updater.RUN_DIR, "rc")).st_mtime if ended else None
        except OSError:
            pass
        self.update_job = job
        updater.follow(lambda line: self.call_soon(job.feed, line),
                       lambda rc: self.call_soon(self.update_finished, job, rc, when),
                       stop=lambda: getattr(self, "_closing", False))
        if not ended:
            self.notify("The system update is still running", "Show", lambda: self.go("update"))

    def reboot_required(self):
        if self.preview:
            return bool(getattr(self.root_runner, "updated", False))
        from .updater import reboot_required
        return reboot_required()

    # swipe down from the status bar: the quick panel follows the finger
    def _sb_press(self, e):
        self._sb = {"y0": e.y_root, "t0": e.time, "ctl": None, "dy": 0}

    def _sb_drag(self, e):
        sb = getattr(self, "_sb", None)
        if not sb:
            return
        sb["dy"] = e.y_root - sb["y0"]
        if sb["ctl"] is None and sb["dy"] > 8 and self.overlay is None and not self.cover.open():
            from .quick import open_quick
            sb["ctl"] = open_quick(self, drag=True)
        if sb["ctl"]:
            sb["ctl"]["follow"](sb["dy"])

    def _pull_down(self, e, y0=None, t0=0):
        """The quick settings under a finger that moves down on a home page, as from the status bar."""
        if y0 is not None:
            self._sb = {"y0": y0, "t0": t0, "ctl": None, "dy": 0}
        self._sb_drag(e)

    def _sb_release(self, e):
        sb, self._sb = getattr(self, "_sb", None), None
        if not sb:
            return
        if sb["ctl"]:
            dt = max(1, e.time - sb["t0"])
            sb["ctl"]["settle"](sb["dy"], velocity=sb["dy"] / dt)
        elif abs(sb["dy"]) < 8:
            self.open_quick()                 # a plain tap opens it too

    def _prepare_quick(self, ms):
        from .quick import prepare
        self.root.after(ms, lambda: prepare(self))

    def open_quick(self):
        if self.overlay is None:
            from .quick import open_quick
            open_quick(self)

    # ------------------------------------------------------------ apps and terminals
    def reload_apps(self, ahead=None):
        """ahead: what main() began to read before the window was there (catalog.read_ahead)."""
        ready = ahead and ahead()
        if ready:
            self.apps, self.cats = ready
        else:
            self.apps = catalog.load_apps(self.app_dirs)
            self.cats = catalog.build_categories(self.apps)
        if self.phone and any(a.link for a in self.apps):      # links to web pages are no apps there
            self.apps = [a for a in self.apps if not a.link]
            self.cats = catalog.build_categories(self.apps)
        self.icons.reset([a.icon for a in self.apps])


def biggest_partition(dev, sysfs="/sys/block"):
    """sda -> "sda1" (the largest one: the first may be a small boot partition), or the disk itself."""
    best, size = dev, -1
    try:
        for name in sorted(os.listdir(os.path.join(sysfs, dev))):
            if name.startswith(dev):
                with open(os.path.join(sysfs, dev, name, "size")) as fh:
                    n = int(fh.read())
                if n > size:
                    best, size = name, n
    except (OSError, ValueError):
        pass
    return best


class TextDialog:
    """on_cancel runs once when the dialog goes away without an answer: Cancel, Esc, Back, or because
    something else took its place (a banner's button, another dialog)."""

    def __init__(self, app, title, prompt, on_submit, secret, ok_label, initial, on_cancel, validate):
        self.app, self.on_submit, self.validate = app, on_submit, validate
        self.finished = self.submitted = False

        def once():
            if not self.finished:
                self.finished = True
                on_cancel()
        self.on_cancel = once if on_cancel else None
        p = app.pal
        self.ov, ov, come = app.leaf()
        self.ov.bind("<Destroy>", self._gone)
        top = tk.Frame(ov, bg=p["bar"])
        top.pack(fill="x", padx=10, pady=(8, 0))
        Button(top, p, "Cancel", command=self.cancel, font=app.f_bold, height=46, width=110, bg=p["bar"]).pack(side="left")
        Button(top, p, "Paste", command=self.paste, font=app.f_small, height=46, width=80, bg=p["bar"]).pack(side="right")
        tk.Label(top, text=title, bg=p["bar"], fg=p["fg"], font=app.f_bold).pack(side="left", padx=12)
        tk.Label(ov, text=prompt, bg=p["bar"], fg=p["mut"], font=app.f_small, anchor="w").pack(fill="x", padx=14, pady=(8, 2))
        row = tk.Frame(ov, bg=p["bar"])
        row.pack(fill="x", padx=12)
        self.var = tk.StringVar(value=initial)
        self.secret = secret
        self.entry = tk.Entry(row, textvariable=self.var, font=app.f_title, bg=p["tile"], fg=p["fg"],
                              insertbackground=p["acc"], relief="flat", bd=8, highlightthickness=2,
                              highlightcolor=p["acc"], highlightbackground=p["line"], show="•" if secret else "")
        self.entry.pack(side="left", fill="x", expand=True)
        if secret:
            self.eye = Button(row, p, "Show", command=self.toggle_show, font=app.f_small, height=48, width=80, bg=p["bar"])
            self.eye.pack(side="left", padx=(6, 0))
        self.msg = tk.Label(ov, text="", bg=p["bar"], fg="#f0524f", font=app.f_small, anchor="w")
        self.msg.pack(fill="x", padx=14, pady=(2, 0))
        self.kb = app.keyboard(ov, self.key, ok_label) if app.smooth else Keyboard(
            ov, p, self.key, font=app.f_bold, small=app.f_small, key_h=app.key_h(42), enter_label=ok_label)
        self.board = getattr(self.kb, "board", None)
        if self.board is not None:
            self.kb.edge = app.edge() if app.tall() else 0          # (what the sheet leaves free below it)
            self.board.hold()                                       # it comes with the sheet
        self.kb.pack(side="bottom", fill="x")
        for seq in ("<Return>", "<KP_Enter>"):       # ("break": the same key must not press a button behind it too)
            self.entry.bind(seq, lambda e: (self.submit(), "break")[1])
        self.entry.bind("<Escape>", lambda e: (self.cancel(), "break")[1])
        self.entry.focus_set()
        self.entry.icursor("end")
        app.overlay_cancel = self.on_cancel
        come(self.board)
        if self.board is not None:
            self.board.go_on()                                      # (it did not take it along: by itself)

    def _gone(self, e):
        if e.widget is self.ov and self.on_cancel and not self.finished and not self.submitted:
            def late():
                try:
                    self.on_cancel()
                except tk.TclError:                  # it wanted to change something that is gone too
                    pass
            try:
                self.app.root.after_idle(late)
            except tk.TclError:
                pass

    def key(self, k):
        if k == "\n":
            self.submit()
            return
        type_into(self.entry, k)
        self.msg.configure(text="")

    def paste(self):
        """What was copied, as one line (a copied token or command often ends with a line break)."""
        try:
            text = " ".join(self.app.root.clipboard_get().split("\n")).replace("\r", "").strip()
        except tk.TclError:
            text = ""
        if text:
            type_into(self.entry, text)
        self.msg.configure(text="" if text else "Nothing is copied yet")
        self.entry.focus_set()

    def toggle_show(self):
        shown = self.entry.cget("show") == ""
        self.entry.configure(show="•" if shown else "")
        self.eye.text = "Show" if shown else "Hide"
        self.eye.redraw()

    def submit(self):
        text = self.var.get()
        try:                                     # Tk gives back three odd bytes for each one in the name of a file from an old stick
            text = text.encode("utf-8", "surrogateescape").decode("utf-8", "surrogatepass")
        except UnicodeError:
            pass
        if self.validate:
            err = self.validate(text)
            if err:
                self.error(err)
                return
        self.submitted = True
        self.on_submit(text, self)

    def error(self, text):
        self.submitted = False
        if not self.alive():
            return
        self.msg.configure(text=text)
        self.var.set("") if self.secret else None
        # small shake so the error is noticed
        x0 = 12

        def step(t):
            if self.entry.winfo_exists():
                self.entry.master.pack_configure(padx=(x0 + int(10 * (1 - t) * ((-1) ** int(t * 8))), 12))
        anim.Animation(self.entry, 320, step, ease=lambda t: t)

    def alive(self):
        return self.entry.winfo_exists()

    def busy(self, on):
        if not self.alive():
            return
        if on:
            self.msg.configure(text="Checking…", fg=self.app.pal["mut"])
        else:
            self.msg.configure(fg="#f0524f")

    def close(self):
        self.finished = True
        if self.app.overlay is self.ov:
            self.app.close_overlay()

    def cancel(self):
        # (the floating Wi-Fi window puts its own "come back" into overlay_cancel)
        cancel = self.on_cancel or (self.app.overlay_cancel if self.app.overlay is self.ov else None)
        self.app.overlay_cancel = None
        if self.app.overlay is self.ov:
            self.app.close_overlay()
        if cancel:
            cancel()
