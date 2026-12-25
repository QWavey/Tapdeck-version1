"""What lies over everything else in Tapdeck: its screen saver, its lock screen and the power button window.

They are not `app.overlay` (pages and background work may close that at any time). While locked, only the
lock screen gets touches and keys. Like every lock screen that is an ordinary window it keeps other people
off the device in daily life; it is no protection against someone who restarts it.
"""
import json
import os
import time
import tkinter as tk

from . import anim, smooth
from .keynav import type_into
from .ui import Button, Keyboard, Pressable, draw_icon, round_rect

SAVER_OPTS = [(0, "Never"), (120, "2 min"), (300, "5 min"), (600, "10 min"), (1800, "30 min")]
CLOCK_SECONDS = 60          # the clock shows this long, then the screen turns off
GRACE = 5                   # touched again right away: no password


def awake_clock():
    """Seconds, also those while the device was asleep (monotonic() stands still then: no password after a night)."""
    try:
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    except (AttributeError, OSError):
        return time.monotonic()


def lock_file():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or os.path.expanduser("~/.cache/tapdeck"), "tapdeck-locked")


class BigChoice(Pressable):
    """Power button window: square button with an icon and a word."""

    def __init__(self, master, pal, icon, text, command, font, danger=False, on_long=None):
        self.pal, self.icon, self.text, self.font, self.danger = pal, icon, text, font, danger
        super().__init__(master, command=command, bg=pal["tile"], width=160, height=126, on_long=on_long)

    def draw(self, pressed):
        p, w, h = self.pal, self.winfo_width(), self.winfo_height()
        lit = "#d0433f" if self.danger else p["acc"]
        round_rect(self, 0, 0, w, h, 18, fill=anim.mix(p["tile2"], lit, self.press_t), outline="")
        over = self.press_t > .5
        fg = ("#ffffff" if self.danger else p["on_acc"]) if over else p["fg"]
        icon = fg if over else "#ef5d58" if self.danger else p["ink"]
        draw_icon(self, self.icon, (w - 48) / 2, h * 0.18, 48, icon)
        self.create_text(w / 2, h * 0.76, text=self.text, fill=fg, font=self.font)


class CheckRow(Pressable):
    def __init__(self, master, pal, text, font):
        self.pal, self.text, self.font, self.value = pal, text, font, False
        super().__init__(master, command=self.toggle, bg=pal["tile"], width=300, height=50)

    def toggle(self):
        self.value = not self.value
        self.redraw()

    def draw(self, pressed):
        p, h = self.pal, self.winfo_height()
        y = (h - 28) / 2
        round_rect(self, 4, y, 32, y + 28, 8, fill=p["acc"] if self.value else p["tile2"],
                   outline=p["acc"] if self.value else p["mut"], width=2)
        if self.value:
            self.create_line(11, h / 2, 16, h / 2 + 6, 26, h / 2 - 7, fill=p["on_acc"], width=3, capstyle="round", joinstyle="round")
        self.create_text(46, h / 2, text=self.text, anchor="w", fill=p["fg"], font=self.font)


class Cover:
    def __init__(self, app):
        self.app, self.root = app, app.root
        self.win = None              # the frame over everything (saver or lock)
        self.mode = None             # None | "saver" | "off" | "lock"
        self.locked = False
        self.was_aside = False       # another app was in front: go back behind it afterwards
        self.prompt = None           # the power button window
        self.jobs = {}
        self.since = 0.0
        self.before = None           # the text field or terminal that had the keyboard
        self.fails, self.blocked_until = self._load_fails()

    # ------------------------------------------------------------ helpers
    def _after(self, name, ms, fn):
        self._cancel(name)
        self.jobs[name] = self.root.after(ms, fn)

    def _cancel(self, *names):
        for n in names or list(self.jobs):
            job = self.jobs.pop(n, None)
            if job:
                self.root.after_cancel(job)

    def _load_fails(self):
        """Wrong tries so far: restarting Tapdeck must not start counting anew."""
        if self.app.preview:
            return 0, 0.0
        try:
            with open(lock_file()) as fh:
                d = json.load(fh)
            return int(d["fails"]), min(float(d["until"]), time.monotonic() + 60)
        except (OSError, ValueError, KeyError, TypeError):
            return 0, 0.0

    def open(self):
        return self.win is not None or self.prompt is not None

    def hold(self, focus=False):
        """Something opened in Tapdeck meanwhile: what covers it stays on top."""
        top = self.prompt or self.win
        for w in (self.win, self.prompt):
            if w is not None and w.winfo_exists():
                tk.Misc.tkraise(w)
        if focus and top is not None and top.winfo_exists():
            (self.entry if self.mode == "lock" and self.prompt is None else
             self.canvas if self.mode in ("saver", "off") and self.prompt is None else top).focus_force()

    def _come_front(self):
        """Over an app that is in front, too."""
        app = self.app
        if app.recents:
            app.recents.cover()                  # (first: no card of an app may be seen any more)
        ov = app.overlay
        if ov is not None and (hasattr(ov, "hide") or hasattr(ov, "under")):
            # quick panel and floating windows hold the touch screen. (First: a text field gets the keyboard back
            # from them, and that is remembered next.)
            app.close_overlay(animate=False)
        try:
            last = self.root.nametowidget(self.root.tk.call("focus", "-lastfor", "."))
        except (tk.TclError, KeyError):
            last = None
        if last is not None and last is not self.root and not any(
                w is not None and str(last).startswith(str(w)) for w in (self.win, self.prompt)):
            self.before = last
        # behind an app: one opened here, or one you went to with the desktop's own switching (without "on top"
        # a window that has lost the keyboard is behind another one)
        self.was_aside = self.was_aside or bool(getattr(app, "_aside", False)) or (
            self.win is None and self.prompt is None and not app.s["on_top"] and not getattr(app, "_focused", True))
        app._aside = app._aside_cover = False    # the keys are for this now (was_aside remembers the app)
        app.switch_keys()                        # (and no way past the lock screen with Alt+Tab)
        try:
            self.root.deiconify()
            self.root.attributes("-topmost", True)
            self.root.lift()
            self.root.focus_force()
        except tk.TclError:
            pass

    def _go_back(self):
        """Nothing of ours is open any more: the app that was in front comes back, and Tapdeck is above
        other windows only if you want it to be."""
        if self.app.recents:
            self.app.recents.soon()
        if self.open():
            return
        if self.was_aside:
            # only after Tapdeck's own focus events: they would count as "you came back". (Until then
            # was_aside stays: a cover that opens in between still goes back behind the app.)
            self._after("aside", 100, self._step_back)
            return
        try:
            self.root.attributes("-topmost", bool(self.app.s["on_top"]))
        except tk.TclError:
            pass

    def _step_back(self):
        if self.open():
            return
        self.was_aside = False
        self.app.step_aside()
        self.app._aside_cover = True             # the app is there, only the keyboard is still here
        try:
            self.root.attributes("-topmost", False)
            self.root.lower()
        except tk.TclError:
            pass
        if not self.app.preview:
            self.app.bg(self.app.windows.listing, self._hand_over)

    def _hand_over(self, res):
        """The app in front gets the keyboard too: lowering a window does not move it there."""
        app = self.app
        if self.open() or not (getattr(app, "_aside", False) and app._aside_cover) or len(res) != 2 or res[0] is None:
            return
        there = next((w for w in res[0] if not w["minimized"]), None)
        if there is None:
            app.come_front()                     # it was closed meanwhile
        elif there["id"].startswith("k:") and len(res[0]) > 1:
            return                               # KWin does not say which one was used last: a tap decides
        else:
            app.bg(lambda: app.windows.activate(there))

    def _frame(self, bg, dim=False, out=False):
        """out: above the screen first"""
        self.app.hands_free()
        f = tk.Frame(self.root, bg=bg)
        if dim:
            self.app.ground(f)
        f.place(relx=0, rely=0, y=-self.root.winfo_height() if out else 0, relwidth=1, relheight=1)
        tk.Misc.tkraise(f)
        if Pressable.gestures:
            Pressable.gestures.sheet = None
        self._grab(f)
        return f

    def _grab(self, f):
        def grab():
            try:
                if f.winfo_exists() and f in (self.win, self.prompt):
                    f.grab_set()
            except tk.TclError:
                self._after("grab", 200, grab)           # not visible yet
        self.root.after_idle(grab)
        self.root.after_idle(self.app.float_keys.update)     # (its keyboard over other programs is not for this)

    def allows(self, widget):
        """May this widget get a key? (Asked first for every key press.)"""
        top = self.prompt or self.win
        if top is None:
            return True
        return str(widget) == str(top) or str(widget).startswith(str(top) + ".")

    # ------------------------------------------------------------ screen saver
    def show_saver(self, off=False):
        if self.mode in ("saver", "off"):
            if off:
                self._screen_off()
            return
        self.close_prompt(back=False)
        self._cancel()
        self._come_front()
        self.app._saver_on = True
        if self.win is not None:
            self.win.destroy()
        self.mode, self.since = "saver", awake_clock()
        self.win = f = self._frame("#000000")
        cv = tk.Canvas(f, bg="#000000", highlightthickness=0, bd=0, takefocus=1)
        cv.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.canvas, self.place_n = cv, 0
        cv.bind("<Configure>", lambda e: self._draw_clock(move=False))
        for w in (cv, f):                        # (f gets the taps on anything that opened under it)
            w.bind("<ButtonRelease-1>", lambda e: self.wake() if not off or awake_clock() - self.since > 0.6 else None)
        if not self.locked and self.app.s["saver_lock"] and self.app.can_check_password():
            self._after("arm", GRACE * 1000, lambda: self._remember(True))     # a restart must not skip the password
        cv.bind("<KeyPress>", lambda e: (self.wake(), "break")[1])
        cv.focus_force()
        if off:
            self._after("off", 350, self._screen_off)
        else:
            self._after("off", CLOCK_SECONDS * 1000, self._screen_off)

    def _draw_clock(self, move=True):
        cv = getattr(self, "canvas", None)
        if self.mode not in ("saver", "off") or cv is None or not cv.winfo_exists():
            return
        if self.mode == "saver":
            app, p = self.app, self.app.pal
            w, h = max(cv.winfo_width(), 300), max(cv.winfo_height(), 200)
            # another place every minute: nothing burns in
            spots = ((0.5, 0.42), (0.44, 0.34), (0.56, 0.52), (0.42, 0.56), (0.57, 0.36))
            self.place_n += move
            fx, fy = spots[self.place_n % len(spots)]
            cv.delete("all")
            if h > w:                            # upright screen: the time is 4.14 times as wide as its size
                fx = 0.5 + (fx - 0.5) * 0.4
            x, y = w * fx, h * fy
            if h > w:
                h = w * 0.20 / 0.27              # (the date and the battery keep to the clock)
            size = -int(h * 0.27)
            cv.create_text(x, y, text=time.strftime("%H:%M"), fill=p["acc"], font=(app.f_title[0], size, "bold"))
            cv.create_text(x, y + h * 0.18, text=time.strftime("%A, %d %B").replace(" 0", " "), fill="#8f9399", font=app.f_body)
            st = app.status or {}
            bits = [f"{st['battery']} %" + (" charging" if st.get("charging") else "") if st.get("battery") is not None else "",
                    "locked" if self.will_lock() else ""]
            cv.create_text(x, y + h * 0.25, text="   ".join(b for b in bits if b), fill="#5c6066", font=app.f_small)
        self._after("clock", int((60.5 - time.time() % 60) * 1000), self._draw_clock)

    def _screen_off(self):
        if self.mode != "saver":
            return
        self.mode = "off"
        self.canvas.delete("all")
        if not self.app.preview:
            self.app.bg(lambda: self.app.screen.display_power(False))

    def will_lock(self):
        return self.locked or (self.app.s["saver_lock"] and awake_clock() - self.since > GRACE)

    def wake(self):
        """Touched (or the power button was pressed) while the saver was on."""
        if self.mode not in ("saver", "off"):
            return
        if self.mode == "off" and not self.app.preview:
            self.app.bg(lambda: self.app.screen.display_power(True))
        if self.will_lock() and self.app.can_check_password():
            self.show_lock()
        else:
            self.close()

    # ------------------------------------------------------------ lock screen
    def lock_now(self):
        """The "Lock screen" action: the password is needed from now on."""
        self.show_lock()

    def show_lock(self):
        if self.mode == "off" and not self.app.preview:       # (it came by itself, after the device slept: nobody would see it)
            self.app.bg(lambda: self.app.screen.display_power(True))
        self._cancel()
        self.close_prompt(back=False)
        self._come_front()
        self.app._saver_on = False
        self.locked, self.mode = True, "lock"
        self._remember(True)
        self.app.lock_keys()
        before = self.win
        app, p = self.app, self.app.pal
        whole = bool(app.smooth)
        if before is not None and not whole:
            before.destroy()
        self.win = f = self._frame(p["bar"], out=whole)
        # a phone that lies on its side has very little height: the keyboard comes first, then it was cut off below, and with it the button "Unlock"
        flat = self.root.winfo_height() < 470
        if app.free_top() and not flat:
            tk.Frame(f, bg=p["bar"], height=app.free_top()).pack()
        mid = tk.Frame(f, bg=p["bar"])
        mid.pack(fill="both", expand=True, padx=16)
        # upright screen: the clock in the free part above, the field right over the keyboard, where the thumbs are
        tall = app.tall()
        head = low = mid
        if tall:
            head, low = tk.Frame(mid, bg=p["bar"]), tk.Frame(f, bg=p["bar"])
            head.place(relx=0.5, rely=0.45, anchor="center")
        size = int(self.root.winfo_width() * 0.20) if tall else 34 if flat else 52
        self.clock = tk.Label(head, text=time.strftime("%H:%M"), bg=p["bar"], fg=p["ink"], font=(app.f_title[0], -size, "bold"))
        self.clock.pack(pady=(6, 0))
        if not flat:
            tk.Label(head, text=time.strftime("%A, %d %B").replace(" 0", " "), bg=p["bar"], fg=p["mut"],
                     font=app.f_title if tall else app.f_small).pack()
        Button(f, p, "Screen off", command=lambda: self.show_saver(off=True), font=app.f_small, height=42, width=104,
               bg=p["bar"]).place(relx=1.0, x=-max(12, app.edge()) - (30 if flat else 0), y=max(10, app.edge()) + (0 if flat else app.free_top()), anchor="ne")
        who = tk.Frame(low, bg=p["bar"])
        who.pack(pady=(0 if flat else 8, 2))
        ic = tk.Canvas(who, width=30, height=30, bg=p["bar"], highlightthickness=0)
        draw_icon(ic, "lock", 1, 0, 28, p["ink"])
        ic.pack(side="left", padx=(0, 8))
        tk.Label(who, text=app.user_name(), bg=p["bar"], fg=p["fg"], font=app.f_bold).pack(side="left")
        row = tk.Frame(low, bg=p["bar"])
        row.pack(fill="x", pady=(12 if tall else 4, 0))
        self.var = tk.StringVar()
        self.entry = tk.Entry(row, textvariable=self.var, show="•", font=app.f_title, bg=p["tile"], fg=p["fg"], justify="center",
                              insertbackground=p["acc"], relief="flat", highlightthickness=2, highlightcolor=p["acc"],
                              highlightbackground=p["line"])
        self.entry.pack(fill="x", ipady=6)
        self.msg = tk.Label(low, text="Your login password", bg=p["bar"], fg=p["mut"], font=app.f_small)
        self.msg.pack(pady=(10 if tall else 2, 0))
        kb = Keyboard(f, p, self._key, font=app.f_bold, small=app.f_small, key_h=42 if flat else app.key_h(42), enter_label="Unlock")
        kb.pack(side="bottom", fill="x", pady=(0, app.edge()))
        if flat:
            kb.pack(before=mid)
        elif tall:
            kb.pack(before=mid)
            low.pack(side="bottom", fill="x", padx=16, pady=(0, 24), after=kb)
        self.entry.bind("<KeyPress>", lambda e: self._after("idle", 60000, self.show_saver))
        self.entry.bind("<Return>", lambda e: (self._try(), "break")[1])
        self.entry.bind("<Escape>", lambda e: (self.show_saver(), "break")[1])
        self.entry.focus_force()
        if not app.preview:                      # a window that opens under the lock takes the keyboard: back at once
            self.entry.bind("<FocusOut>", lambda e: self.root.after(30, lambda: self.win is f and self.mode == "lock" and self.prompt is None and
                                                                    self.entry.winfo_exists() and self.entry.focus_force()))
        self.busy = False

        def other_shape(e):
            """Turned while locked, or drawn before the window had its size (restart)."""
            if e.widget is f and app.tall() != tall and not self.var.get():
                self.root.after(1, lambda: self.win is f and self.mode == "lock" and self.show_lock())      # (never while Tk lays it out)
        f.bind("<Configure>", other_shape)
        if whole:
            smooth.part(self.root)
            smooth.painted(self.root, f)
            f.place_configure(y=0)
            self.root.update_idletasks()
            if before is not None and before.winfo_exists():
                before.destroy()
        self._after("watch", 1000, self._watch)
        self._after("idle", 60000, self.show_saver)

    def _key(self, k):
        self._after("idle", 60000, self.show_saver)
        if k == "\n":
            self._try()
            return
        type_into(self.entry, k)

    def _try(self):
        self._after("idle", 60000, self.show_saver)
        wait = self.blocked_until - time.monotonic()
        pw = self.var.get()
        if wait > 0 and not self.busy:
            self.msg.configure(text=f"Too many wrong tries. Try again in {int(wait) + 1} s", fg="#f0524f")
            return
        if self.busy or not pw or wait > 0:
            return
        self.busy = True
        self.msg.configure(text="Checking…", fg=self.app.pal["mut"])
        win = self.win
        # counted before the answer: who leaves with Esc while it is checked has tried as well
        self.fails += 1
        pause = 0 if self.fails < 3 else min(60, 5 * 2 ** (self.fails - 3))
        self.blocked_until = time.monotonic() + pause
        self._remember(True)

        def done(ok):
            if self.win is not win or self.mode != "lock":
                return
            self.busy = False
            if ok is True:
                self.fails, self.blocked_until = 0, 0.0
                self.unlock()
                return
            self.var.set("")
            self.blocked_until = time.monotonic() + pause
            self.msg.configure(text="Wrong password" + (f". Try again in {pause} s" if pause else ""), fg="#f0524f")
        self.app.check_login(pw, done)

    def unlock(self):
        self.locked = False
        self._remember(False)
        self.app.lock_keys()
        self.close()

    def _watch(self):
        """Stays on top and keeps the keyboard, whatever else opens meanwhile."""
        if self.mode != "lock":
            return
        if self.win is None or not self.win.winfo_exists():        # the window was rebuilt under it
            self.win = None
            self.show_lock()
            return
        try:
            self.clock.configure(text=time.strftime("%H:%M"))
            if self.prompt is None:
                tk.Misc.tkraise(self.win)
                f = self.root.focus_get()
                if f is not self.entry:
                    self.entry.focus_force()
        except (tk.TclError, KeyError):
            pass
        self._after("watch", 1000, self._watch)

    def rebuilt(self):
        """The whole window was built anew (theme, text size): put back what lay over it."""
        mode, self.win, self.prompt = self.mode, None, None
        self._cancel()
        self.mode = None
        if self.locked:
            self.show_lock()
        elif mode in ("saver", "off"):
            self.show_saver(off=mode == "off")

    def _remember(self, on):
        """Restarting Tapdeck must not open the lock."""
        if self.app.preview:
            return
        try:
            if on:
                os.makedirs(os.path.dirname(lock_file()), exist_ok=True)
                with open(lock_file(), "w") as fh:
                    json.dump({"fails": self.fails, "until": self.blocked_until}, fh)
            elif os.path.exists(lock_file()):
                os.remove(lock_file())
        except OSError:
            pass

    def close(self):
        """Back to Tapdeck (or the app that was in front)."""
        if not self.locked:
            self._remember(False)
        self._cancel()
        self.mode = None
        self.app._saver_on = False
        win, self.win = self.win, None
        if win is not None and win.winfo_exists():
            self._leave(win)
        self.app.touched()
        self._refocus()
        self._go_back()

    def _leave(self, f):
        """The page over everything goes up and away. Its keyboard and its field take nothing any more"""
        try:
            f.grab_release()
            if self.app.smooth and anim.ENABLED and f.winfo_viewable():
                smooth.Glide(self.root, [(f, 0, 0, 0, -self.root.winfo_height())], 230, lambda: f.winfo_exists() and f.destroy(), smooth.away)
                return
        except (tk.TclError, OSError):
            pass
        f.destroy()

    def _refocus(self):
        try:
            last, self.before = self.before, None
            ov = self.app.overlay
            if last is None or not last.winfo_exists() or (ov is not None and not str(last).startswith(str(ov))):
                last = self.root                 # (with a question open the keys are for that, not for the page)
            last.focus_force()
        except tk.TclError:
            pass
        self.app._back_again()

    # ------------------------------------------------------------ power button
    def power_pressed(self):
        """The device's power button. Screen off or saver: it only wakes the device, like a phone."""
        if self.mode in ("saver", "off"):
            self.wake()
            return
        if self.prompt is not None:
            return
        if getattr(self.app, "paste_busy", False) and self.app.s["power_button"] in ("poweroff", "reboot"):
            self.show_prompt()                   # files are being copied: ask first
            return
        what = self.app.s["power_button"]
        if what in ("poweroff", "reboot", "sleep") and not (what != "sleep" and self.app.update_running()):
            self.do(what)
        else:
            self.show_prompt()

    def power_short(self):
        """A phone's power button: screen off and locked, pressed again it comes back."""
        if self.mode in ("saver", "off"):
            self.wake()
            return
        self.close_prompt(back=False)
        if self.app.can_check_password():
            self.locked = True
            self.app.lock_keys()
            self._remember(True)
        self.show_saver(off=True)

    def power_held(self):
        """A phone's power button, held: always the window, whatever the short press does."""
        if self.mode in ("saver", "off"):
            self.wake()
        if self.prompt is None:
            self.show_prompt()

    def show_prompt(self):
        app, p = self.app, self.app.pal
        self._come_front()
        self.prompt = f = self._frame(p["bar"], dim=True)
        f.bind("<Escape>", lambda e: (self.close_prompt(), "break")[1])
        box = tk.Frame(f, bg=p["tile"], padx=20, pady=16)
        head = tk.Frame(box, bg=p["tile"])
        head.pack(fill="x", pady=(0, 14))
        ic = tk.Canvas(head, width=38, height=38, bg=p["tile"], highlightthickness=0)
        draw_icon(ic, "power", 2, 2, 34, p["ink"])
        ic.pack(side="left", padx=(0, 10))
        tk.Label(head, text="Power" if app.phone else "Power button was pressed", bg=p["tile"], fg=p["fg"],
                 font=app.f_title, anchor="w").pack(side="left")
        row = tk.Frame(box, bg=p["tile"])
        row.pack(fill="x")
        remember = None
        for i, (what, icon, text) in enumerate((("poweroff", "power", "Shut down"), ("sleep", "moon", "Sleep"),
                                                ("reboot", "refresh", "Reboot"))):
            def pick(what=what):
                if remember is not None and remember.value:
                    app.s.set("power_button", what)
                self.close_prompt(back=what == "sleep")
                if what != "sleep" and self.win is None:
                    self.was_aside = False       # the password question may follow: Tapdeck stays in front
                    self._refocus()
                    self._go_back()
                    if what == "poweroff":
                        app.shut_down()          # (with a Pi 5's question, the first time)
                        return
                self.do(what)
            def by_force(what=what):             # held: whatever still runs. Never what "Remember" remembers
                self.ask_force(what)
            BigChoice(row, p, icon, text, pick, app.f_bold, danger=what == "poweroff", on_long=by_force if app.ptos and what != "sleep" else None).grid(
                row=0, column=i, sticky="ew", padx=(0 if i == 0 else 5, 0 if i == 2 else 5))
            row.columnconfigure(i, weight=1, uniform="c")
        if app.update_running() or getattr(app, "paste_busy", False):
            tk.Label(box, text="Programs are being installed or updated. Shutting down now can damage the system: wait until "
                               "it is done."
                     if app.update_running() else "Files are still being copied. Shutting down stops that.",
                     bg=p["tile"], fg="#f2a200", font=app.f_small, wraplength=app.wrap(540), justify="left", anchor="w").pack(
                         fill="x", pady=(10, 0))
        if not app.phone and not self.locked:    # (nobody sets that without the password; on a phone: there it asks every time: a short press does the usual thing)
            remember = CheckRow(box, p, "Remember my decision", app.f_body)
            remember.pack(fill="x", pady=(12, 0))
            tk.Label(box, text="The button then does this at once. Change it in System → Power.", bg=p["tile"], fg=p["mut"],
                     font=app.f_small, anchor="w", justify="left", wraplength=app.wrap(540)).pack(fill="x", pady=(0, 6))
        else:
            tk.Frame(box, bg=p["tile"], height=14).pack()
        if app.ptos:                             # (elsewhere no one asked for a way to lose everything with one long press)
            tk.Label(box, text="Hold Shut down or Reboot to do it by force, without waiting for programs.", bg=p["tile"], fg=p["mut"],
                     font=app.f_small, anchor="w", justify="left", wraplength=app.wrap(540)).pack(fill="x", pady=(0, 8))
        Button(box, p, "Cancel", command=self.close_prompt, font=app.f_bold, height=56, width=400, bg=p["tile"]).pack(fill="x")
        self.remember = remember
        app._slide_in(box, relx=0.5, rely=0.5, anchor="center", relwidth=0.92)
        f.focus_force()

    def ask_force(self, what):
        """By force everything ends in the middle of its work, so this is asked once more, in red"""
        app, p = self.app, self.app.pal
        self.close_prompt(back=False)
        self.prompt = f = self._frame(p["bar"], dim=True)
        f.bind("<Escape>", lambda e: (self.close_prompt(), "break")[1])
        box = tk.Frame(f, bg=p["tile"], padx=20, pady=18)
        off = what == "poweroff"
        wrap = dict(bg=p["tile"], justify="left", anchor="w", wraplength=app.wrap(540))
        tk.Label(box, text="Shut down by force?" if off else "Restart by force?", fg=p["fg"], font=app.f_title, **wrap).pack(fill="x", pady=(0, 10))
        tk.Label(box, text=f"This {'switches the device off' if off else 'restarts the device'} at once. No program is asked, and what is not saved is lost. "
                 "Do you want that?", fg=p["mut"], font=app.f_body, **wrap).pack(fill="x", pady=(0, 18))

        def yes():
            self.close_prompt(back=False)
            app._power(what, force=True)
        Button(box, p, "Yes, by force", command=yes, kind="danger", font=app.f_bold, height=64, width=400, bg=p["tile"]).pack(fill="x", pady=(0, 10))
        Button(box, p, "No", command=self.close_prompt, font=app.f_bold, height=64, width=400, bg=p["tile"]).pack(fill="x")
        app._slide_in(box, relx=0.5, rely=0.5, anchor="center", relwidth=0.92)
        f.focus_force()

    def close_prompt(self, back=True):
        f, self.prompt = self.prompt, None
        if f is None:
            return
        if f.winfo_exists() and not (back and self.app._sink(f)):
            f.destroy()
        if self.win is not None and self.win.winfo_exists():
            self._grab(self.win)
        elif back:
            self._refocus()
            self._go_back()

    def do(self, what):
        if what == "sleep":
            self.app.sleep_now()
        else:
            self.app._power(what)
