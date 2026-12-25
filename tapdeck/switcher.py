"""What is running: every open window and terminal tab as a big card. Tap one to go there, X closes it.

Opens with a swipe up from the bottom bar or with Shift+Enter, on GNOME from other apps as well (there the
shell extension brings Tapdeck to the front and leaves a file that says why). windows.py knows the windows."""
import os
import threading
import time
import tkinter as tk

from . import anim, windows
from .rescue import _runtime_dir
from .ui import Button, Pressable, ScrollArea, Spinner, draw_icon, round_rect

PICTURE = 44            # px, the app's picture on its card
CLOSE = 56              # px of the card's right end that belong to its X
STILL_OPEN = "Still open: maybe it asks you something"


def asked():
    """Did the GNOME extension just bring us to the front for this?"""
    path = os.path.join(_runtime_dir(), "tapdeck-windows")
    try:
        age = time.time() - os.stat(path).st_mtime
        os.remove(path)
    except OSError:
        return False
    return age < 5                  # an old one: nobody was there to see it


def running_for(seconds):
    minutes = int(seconds // 60)
    return "just started" if minutes < 1 else f"running for {minutes} min" if minutes < 60 else f"running for {minutes // 60} h"


def two_lines(widget, text, font, room):
    """The text in at most two lines of `room` px, broken between words where that works."""
    from .quick import clip_text
    measure = lambda t: widget.tk.call("font", "measure", font, t)  # noqa: E731
    if measure(text) <= room:
        return text
    cut = len(text)
    while cut > 1 and measure(text[:cut]) > room:
        cut -= 1
    space = text.rfind(" ", 0, cut + 1)
    if space > cut / 2 or (space > 0 and measure(text[space + 1:]) <= room):
        cut = space
    return text[:cut].rstrip() + "\n" + clip_text(widget, text[cut:].strip(), font, room)


class Card(Pressable):
    def __init__(self, master, pal, font, small, on_open, on_close):
        self.pal, self.font, self.small = pal, font, small
        self.on_open, self.on_close = on_open, on_close
        self.title = self.sub = ""
        self.icon, self.picture, self.closing, self._x = "windows", None, False, 0
        super().__init__(master, command=self._tap, width=200, height=104, bg=pal["bg"])

    def _down(self, e):
        self._x = e.x
        super()._down(e)

    def _tap(self):
        # where the finger was counts only for a real tap: Enter on the marked card always opens it (KeyNav.press)
        if Pressable.last_tap is self and self._x > self.winfo_width() - CLOSE:
            self.on_close()
        elif not self.closing:
            self.on_open()

    def show(self, title, sub, closing=False):
        if (title, sub, closing) != (self.title, self.sub, self.closing):
            self.title, self.sub, self.closing = title, sub, closing
            self.redraw()

    def set_picture(self, img):
        self.picture = img
        self.redraw()

    def draw(self, pressed):
        from .quick import clip_text
        p, w, h = self.pal, self.winfo_width(), self.winfo_height()
        on_x = self._x > w - CLOSE
        k = 0 if on_x else self.press_t
        fill = anim.mix(p["tile"], p["acc"], 0.35 * k)
        fg, mut = (p["mut"], p["mut"]) if self.closing else (p["fg"], anim.mix(p["mut"], p["fg"], k))
        round_rect(self, 0, 0, w, h, 18, fill=fill, outline="")
        if self.picture:
            self.create_image(16 + PICTURE / 2, h / 2, image=self.picture)
        else:
            draw_icon(self, self.icon, 18, (h - 40) / 2, 40, p["mut"] if self.closing else p["ink"])
        x, room = 28 + PICTURE, w - 28 - PICTURE - CLOSE
        self.create_text(x, h * 0.27, text=clip_text(self, self.title, self.font, room), anchor="w", fill=fg, font=self.font)
        self.create_text(x, h * 0.44, text=two_lines(self, self.sub, self.small, room), anchor="nw", fill=mut, font=self.small)
        if not self.closing:
            cx, cy = w - CLOSE / 2, h / 2
            k = self.press_t if on_x else 0
            self.create_oval(cx - 19, cy - 19, cx + 19, cy + 19, fill=anim.mix(p["tile2"], "#d0433f", k), outline="")
            draw_icon(self, "x", cx - 12, cy - 12, 24, anim.mix(p["fg"], "#ffffff", k), width=2)


class Switcher:
    def __init__(self, app, keys=False):
        self.app, self.born = app, time.monotonic()
        self.keys = keys                 # opened from the keyboard: mark the first card
        self.closing = {}                # card id -> when its X was tapped
        whole = getattr(app, "smooth", False)
        self.wins, self.note = getattr(app, "_last_wins", None) if whole else None, ""       # what was open the last time, until the desktop has answered
        self.asked = self._ask_soon() if whole else None
        self._open()

    def _ask_soon(self):
        """What is open is asked for while the sheet is still being made: so it comes up with its cards"""
        got = []
        t = threading.Thread(target=lambda: got.append(self.app.windows.listing()), daemon=True)
        t.start()
        return t, got

    def _answer(self, seconds):
        """The answer, when it comes in this time. True: there was one"""
        (t, got), self.asked = self.asked, None
        t.join(seconds)
        if got and len(got[0]) == 2 and got[0][0] is not None:
            self.wins, self.note = got[0]
            self.app._last_wins = self.wins
            return True
        return False

    # ------------------------------------------------------------ the sheet
    def _open(self):
        app, p = self.app, self.app.pal
        app.close_overlay(animate=False)          # (the quick panel: this takes its place)
        win = self.win = app.open_layer()
        win.switcher = self
        self.stack = list(app.stack)
        self.cards, self.order, self.empty, self.spin = {}, [], None, None
        grip = tk.Canvas(win, height=20, width=10, bg=p["bg"], highlightthickness=0)
        grip.pack(fill="x")
        grip.bind("<Configure>", lambda e: (grip.delete("all"), grip.create_line(0, 1, e.width, 1, fill=p["ink"], width=2), round_rect(
            grip, e.width / 2 - 28, 9, e.width / 2 + 28, 14, 3, fill=p["mut"], outline="")))
        # (the finger that just swiped the sheet up can be lifted here)
        grip.bind("<ButtonRelease-1>", lambda e: None if Pressable.gestures and Pressable.gestures.was_drag() else self.close())
        head = tk.Frame(win, bg=p["bg"])
        head.pack(fill="x", padx=14, pady=(2, 8))
        cv = tk.Canvas(head, width=34, height=34, bg=p["bg"], highlightthickness=0)
        draw_icon(cv, "windows", 1, 1, 32, p["ink"])
        cv.pack(side="left", padx=(0, 10))
        tk.Label(head, text="Running", bg=p["bg"], fg=p["fg"], font=app.f_title).pack(side="left")
        Button(head, p, "Done", kind="primary", font=app.f_bold, height=46, width=96, command=self.close).pack(side="right")
        self.all_btn = Button(head, p, "Close all", font=app.f_bold, height=46, width=126, command=self.ask_all)
        self.area = ScrollArea(win, p["bg"])
        self.area.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        self.grid = tk.Frame(self.area.inner, bg=p["bg"])
        self.grid.pack(fill="x")
        self.hint = tk.Label(self.area.inner, bg=p["bg"], fg=p["mut"], font=app.f_small, justify="left", anchor="w",
                             wraplength=app.wrap(590))
        there = self.asked is not None and self._answer(.12 if self.wins is None else .03)
        if self.wins is not None:
            self.render()                         # back from a question
        if app.layer_in(win, low=False, relx=0, rely=1.0, anchor="sw", relwidth=1, relheight=0.86):
            self._busy, self._read = False, time.monotonic()
            if not there:
                app.root.after(260, lambda: self.alive() and self.fetch())
        elif getattr(app, "smooth", False):         # the whole sheet from below the screen, in one piece; what is running is asked for when it stands still
            win.place(relx=0, rely=1.87, anchor="sw", relwidth=1, relheight=0.86)
            app.root.update()
            if not self.alive():
                return
            self._busy, self._read = False, time.monotonic()
            anim.Animation(win, 260, lambda t: win.winfo_exists() and win.place_configure(rely=1 + 0.87 * (1 - t)), done=lambda: self.alive() and self.fetch())
        else:
            win.place(relx=0, rely=1.0, anchor="sw", relwidth=1, relheight=0.86)
            anim.Animation(win, 190, lambda t: win.winfo_exists() and win.place_configure(rely=1 + 0.3 * (1 - t)))
            self.fetch()
        app.root.after(400, self._slow)
        app.root.after(1000, self._tick)

    def alive(self):
        try:
            return bool(self.win.winfo_exists()) and self.app.overlay is self.win
        except tk.TclError:
            return False

    def close(self):
        if self.alive():
            self.app.close_layer()

    def _slow(self):
        """The desktop takes its time: show the terminal tabs already."""
        if self.alive() and self.wins is None:
            self.wins = []
            self.spin = Spinner(self.area.inner, self.app.pal, 30, bg=self.app.pal["bg"])
            self.spin.pack(pady=10)
            self.render()

    def _tick(self):
        if self.alive():
            if self.wins is not None:
                self.render()                     # a tab ended, minutes passed
            if not self._busy and self.app._focused and time.monotonic() - self._read > (3 if time.monotonic() - self.born < 30 else 10):
                self.fetch()                      # a slow app is gone at last, or a new window is there
            self.app.root.after(1000, self._tick)

    # ------------------------------------------------------------ what is there
    def fetch(self):
        win = self.win
        self._busy, self._read = True, time.monotonic()

        def done(res):
            self._busy = False
            if self.win is not win or not self.alive():
                return
            found, note = res if len(res) == 2 else (None, windows.NOT_KNOWN)     # (3: it failed)
            if found is None and self.wins:
                return                            # one slow answer: what we know is better than nothing
            before = [w["id"] for w in self.wins or []], self.wins is None, self.spin is not None
            self.wins, self.note = self.app._last_wins, note = found or [], note

            def show():
                if self.spin is not None:
                    self.spin.destroy()
                    self.spin = None
                self.render()
            (show if before == ([w["id"] for w in self.wins], False, False) else lambda: self.app.replace(self.area, show))()
        self.app.bg(self.app.windows.listing, done)

    def items(self):
        """[(id, what)]: the windows, then the terminal tabs in which something runs."""
        return [(w["id"], w) for w in self.wins or []] + [(f"tab {id(s)}", s) for s in self.app.sessions if s.alive]

    def render(self):
        app, p = self.app, self.app.pal
        items = self.items()
        known = {i for i, _ in items}
        self.closing = {i: t for i, t in self.closing.items() if i in known}
        for i in [i for i in self.cards if i not in known]:
            self.cards.pop(i).destroy()
        for i, what in items:
            tab = not isinstance(what, dict)
            card = self.cards.get(i)
            if card is None:
                card = self.cards[i] = Card(self.grid, p, app.f_bold, app.f_small, lambda i=i: self.open(i),
                                            lambda i=i: self.ask_close(i))
                card.app, icon = (what.title, "") if tab else windows.describe(what, app.apps)
                card.icon = "term" if tab else "windows"
                app.icons.show(card, icon, PICTURE, card.set_picture)
            if tab:
                title, sub = what.title, "Terminal tab, " + running_for(time.time() - what.started)
            else:
                title = card.app
                sub = ("Minimised. " if what["minimized"] else "") + (what["title"] if what["title"] != title else "")
            since = time.monotonic() - self.closing[i] if i in self.closing else None
            if since is not None:
                sub = "Closing…" if since < 1.5 else STILL_OPEN
            card.show(title, sub, closing=since is not None and since < 1.5)
        order = [i for i, _ in items]
        if order != self.order:
            self.order = order
            columns = max(2, app.root.winfo_width() // 320)
            for n, i in enumerate(order):
                self.cards[i].grid(row=n // columns, column=n % columns, sticky="ew", padx=4, pady=4)
            for c in range(columns):
                self.grid.columnconfigure(c, weight=1, uniform="c")
        self._around(bool(order))
        if self.keys and order and self.spin is None:      # (complete: the first card is the app used last)
            self.keys = False
            if not app.keynav._valid():
                app.keynav._set(self.cards[order[0]], sound=False)

    def _around(self, some):
        """Everything that is not a card."""
        app, p = self.app, self.app.pal
        if some and not self.all_btn.winfo_manager():
            self.all_btn.pack(side="right", padx=(0, 8))
        elif not some:
            self.all_btn.pack_forget()
        looking = self.spin is not None
        if (some or looking) and self.empty is not None:
            self.empty.destroy()
            self.empty = None
        elif not some and not looking and self.empty is None:
            self.empty = f = tk.Frame(self.win, bg=p["bg"])
            cv = tk.Canvas(f, width=72, height=72, bg=p["bg"], highlightthickness=0)
            draw_icon(cv, "windows", 2, 2, 68, p["mut"], width=3)
            cv.pack(pady=(0, 10))
            tk.Label(f, text="Nothing else is open", bg=p["bg"], fg=p["fg"], font=app.f_title).pack()
            tk.Label(f, text=self.note or "Apps you open show up here.", bg=p["bg"], fg=p["mut"], font=app.f_body,
                     wraplength=app.wrap(520)).pack(pady=(6, 0))
            f.place(relx=0.5, rely=0.55, anchor="center")
        if some and self.note:
            self.hint.configure(text=self.note)
            self.hint.pack(fill="x", padx=6, pady=(8, 4))
        else:
            self.hint.pack_forget()

    # ------------------------------------------------------------ going there, closing
    def _what(self, i):
        return dict(self.items()).get(i)

    def open(self, i):
        app, what = self.app, self._what(i)
        if what is None:
            return
        self.close()
        if isinstance(what, dict):
            show_window(app, what)
            return
        run = next((r for r in app.runs if r.sess is what), None)
        if run is not None:                       # started from a form: it has a page of its own
            app.go("run", n=run.id)
            return
        app.term_cur = app.sessions.index(what)
        if app.stack and app.stack[-1][0] == "terminal":
            app.current_page._switch(app.term_cur)
        else:
            app.go("terminal")

    def ask_close(self, i):
        what = self._what(i)
        if what is None or i in self.closing and self.cards[i].closing:
            return
        if isinstance(what, dict):
            self._close([i])
        else:
            self._ask(f"Close {what.title}?", "What runs in this terminal tab is stopped (unsaved work in it is lost).",
                      "Close", [i])

    def ask_all(self):
        items = self.items()
        tabs = sum(not isinstance(what, dict) for _, what in items)
        wins = len(items) - tabs
        parts = [f"{n} {word}{'' if n == 1 else 's'}" for n, word in ((wins, "window"), (tabs, "terminal tab")) if n]
        self._ask("Close everything?", " and ".join(parts) + ". " + (
            "Apps ask you themselves about unsaved work. " if wins else "") + (
            "What runs in the terminal is stopped." if tabs else ""), "Close all", [i for i, _ in items])

    def _ask(self, title, text, yes, ids):
        """A question takes the sheet's place; afterwards the sheet is back."""
        app = self.app

        def do():
            self._close(ids, later=True)
            self.stack = list(app.stack)          # (closing the last tab leaves the Terminal page)
        app.confirm(title, text.strip(), yes, do, danger=True)
        ov = app.overlay

        def again():
            if app.overlay is None and not app.cover.open() and not getattr(app, "_closing", False) and \
                    app.stack == self.stack:      # (you didn't go somewhere else)
                self._open()
        ov.bind("<Destroy>", lambda e: app.root.after(1, again) if e.widget is ov else None)

    def _close(self, ids, later=False):
        app = self.app
        for i, what in self.items():
            if i not in ids:
                continue
            if isinstance(what, dict):
                self.closing[i] = time.monotonic()
                app.bg(lambda what=what: app.windows.close(what))
            else:
                app.term_close(what)
        if not later:
            self.render()
        for ms in (350, 1000, 1700, 4000):        # gone, or does it ask about something?
            app.root.after(ms, lambda: self.alive() and self.fetch())


# ---------------------------------------------------------------- used by the app
def show_window(app, win):
    """Another app's window to the front: Tapdeck goes behind it and stays there, like after opening an app."""
    if app.preview:
        app.toast("Preview: this window would come to the front")
        return
    app.step_aside()

    def done(ok):
        if ok is not True:
            app.come_front()
            app.toast("That window is gone")
    app.bg(lambda: app.windows.activate(win), done)


def toggle(app, keys=False):
    """Open the sheet, or close it when it is open. Never over the lock screen or the screen saver."""
    if app.cover.open() or getattr(app, "_closing", False):
        return
    now = getattr(app.overlay, "switcher", None)
    if now is not None:
        now.close()
    elif not (getattr(app, "recents", None) and app.recents.open(keys)):
        Switcher(app, keys)


def on_key(app, e):
    """Shift+Enter, anywhere in Tapdeck. True when the key was ours. Not in the text field of a question:
    what you typed would be lost."""
    if e.keysym not in ("Return", "KP_Enter") or not isinstance(e.state, int) or not e.state & 0x1:
        return False
    if not app.s["shift_enter"] or app.cover.open() or (app.overlay is not None and isinstance(e.widget, (tk.Entry, tk.Text))):
        return False
    now, nav = time.monotonic(), app.keynav
    (last, t), up = nav._held, nav._up
    nav._held, nav._up = (e.keysym, now), None    # Shift goes up first: Enter must not press a card
    if last != e.keysym or now - t >= 1.0 or (up is not None and not 0 <= e.time - up < 4):     # (held down it repeats)
        toggle(app, keys=True)
    return True


def on_delete(app):
    """The Delete key closes the marked card."""
    now, card = getattr(app.overlay, "switcher", None), app.keynav.focus
    if now is not None and card in now.cards.values() and not app.cover.open():
        card.on_close()
