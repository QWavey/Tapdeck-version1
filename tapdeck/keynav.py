"""Physical-keyboard navigation: arrows move a highlight between tiles and buttons,
Tab / Shift+Tab step in reading order, Enter or Space presses, Backspace goes back.
Text fields keep their own keys."""
import time
import tkinter as tk

from .ui import Pressable, ScrollArea, Slider, SwitchRow


def type_into(entry, k):
    """A key of the on-screen keyboard: like a real one, at the cursor and over a marked part."""
    if entry.selection_present():
        entry.delete("sel.first", "sel.last")
        if k == "\b":
            return
    if k == "\b":
        i = entry.index("insert")
        if i > 0:
            entry.delete(i - 1)
    else:
        entry.insert("insert", k)
    if entry.index("insert") == entry.index("end"):
        entry.xview_moveto(1.0)


class KeyNav:
    PRESS = ("Return", "KP_Enter", "space")

    def __init__(self, app):
        self.app = app
        self.focus = None
        self.last = None                         # where the mark was on this page: it may be drawn anew
        self._held, self._up = (None, 0.0), None
        app.root.bind_all("<ButtonPress>", lambda e: setattr(self, "used", False), add="+")
        for key in self.PRESS:
            app.root.bind(f"<KeyRelease-{key}>", lambda e: setattr(self, "_up", e.time), add="+")
        r = app.root
        for key, fn in (("<Up>", lambda: self.move(0, -1)), ("<Down>", lambda: self.move(0, 1)),
                        ("<Left>", lambda: self.move(-1, 0)), ("<Right>", lambda: self.move(1, 0)),
                        ("<Tab>", lambda: self.step(1)), ("<ISO_Left_Tab>", lambda: self.step(-1)),
                        ("<Shift-Tab>", lambda: self.step(-1)), ("<Return>", self.press),
                        ("<Menu>", self.hold), ("<Shift-F10>", self.hold), ("<Control-Return>", self.hold),
                        ("<Prior>", lambda: self.page(-1)), ("<Next>", lambda: self.page(1)),
                        ("<KP_Enter>", self.press), ("<space>", self.press), ("<BackSpace>", app.back)):
            try:
                r.bind(key, self._guard(fn))
            except tk.TclError:
                pass   # keysym not known on this platform (ISO_Left_Tab is X11-only)

    used = False                                 # one of these keys has been pressed since the last tap

    def wanted(self):
        """A mark that nobody asked for (after Back): on a phone it only helps somebody with a keyboard"""
        return self.used or not self.app.phone

    def _guard(self, fn):
        def handler(e):
            self.used = True
            if isinstance(e.widget, (tk.Entry, tk.Text)):
                return None          # let text fields handle their own keys
            if getattr(self.app, "terminal_key", None) and self.app.terminal_key(e):
                return "break"       # the Terminal page: arrows, Enter, Backspace go to the shell
            if getattr(self.app, "page_key", None) and self.app.page_key(e):
                return "break"       # e.g. Backspace edits the Files filter
            if e.keysym in self.PRESS:
                # a key held down repeats: it presses once, not also the first button of the next page
                # (X11 sends a release and a press at the same moment for that, Windows only presses)
                (last, t), up = self._held, self._up
                self._held, self._up = (e.keysym, time.monotonic()), None
                if last == e.keysym and time.monotonic() - t < 1.0 and (up is None or 0 <= e.time - up < 4):
                    return "break"
                self._kind = "space" if e.keysym == "space" else "enter"
            fn()
            return "break"
        return handler

    # ---------------- candidates
    def _prompt(self):
        """The power button window: then the keys belong to it alone."""
        return getattr(getattr(self.app, "cover", None), "prompt", None)

    def _scope(self):
        if self._prompt() is not None:
            return self._prompt()
        return self.app.overlay if self.app.overlay is not None else self.app.root

    def candidates(self):
        """What the arrow keys can go to. self._at says where the middle of each one is: with 300 rows, asking
        Tk about them again and again made a held arrow key run on after it was let go."""
        root, res, self._at, self._wide = self.app.root, [], {}, {}
        rx, ry, rw, rh = root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height()
        # the closed quick panel is only 2 px high, but what is in it still counts as shown
        parked = getattr(self.app, "_quick", None)
        below = [k.clip for k in getattr(self.app, "kept", ())]

        def walk(w, area):
            """area: None outside a scroll area, else whether that is shown."""
            for c in list(w.children.values()):
                if c is parked or c in below or c is self.app.nav and not c.winfo_ismapped():
                    continue
                if (isinstance(c, Pressable) and c.command or isinstance(c, Slider) and c.enabled) and area is not False and c.winfo_ismapped():
                    # (a switch stands at the right end of its row: the row counts, or Down jumps over it)
                    m = c.master if isinstance(c.master, SwitchRow) else c
                    x, y, cw, ch = m.winfo_rootx(), m.winfo_rooty(), m.winfo_width(), m.winfo_height()
                    # (not beside the screen: pages sliding. Inside a scroll area every row counts: moving to
                    # one scrolls it into view)
                    if x + cw > rx and x < rx + rw and (area or 0 <= y - ry + ch // 2 <= rh):
                        res.append(c)
                        self._at[c] = x + cw / 2, y + ch / 2
                        self._wide[c] = cw / 2
                walk(c, bool(c.winfo_ismapped()) if isinstance(c, ScrollArea) else area)
        scope = self._scope()
        area = self._area(scope)
        walk(scope, None if area is None else bool(area.winfo_ismapped()))
        return res

    @staticmethod
    def _area(w):
        while w is not None:
            if isinstance(w, ScrollArea):
                return w
            w = getattr(w, "master", None)
        return None

    # ---------------- moving
    def _set(self, w, sound=True):
        old = self.focus
        if sound and w is not None and w is not old and getattr(self.app, "click_sound", None):
            self.app.click_sound("nav")
        self.focus = w
        if old is not None and old is not w:
            try:
                old.kb_focus = False
                old.redraw()
            except tk.TclError:
                pass
        if w is not None:
            w.kb_focus = True
            self._reveal(w)
            w.redraw()
            if self.app.overlay is None and self._prompt() is None:
                r, m = self.app.root, w.master if isinstance(w.master, SwitchRow) else w
                self.last = (m.winfo_rootx() - r.winfo_rootx() + m.winfo_width() / 2, m.winfo_rooty() - r.winfo_rooty() + m.winfo_height() / 2, self._name(w))

    @staticmethod
    def _name(w):
        if isinstance(w.master, SwitchRow):
            return w.master.title.cget("text")
        return next((n for n in (getattr(w, a, None) for a in ("title", "text", "label")) if isinstance(n, str) and n), None)

    def _again(self):
        """A dialog had the mark, or the page was drawn anew: back to where it was."""
        if self.last and self.app.overlay is None and self._prompt() is None:
            self.focus_near(*self.last)
        return self._valid()

    def _valid(self, cands=None):
        """cands: what candidates() just said."""
        f = self.focus
        try:
            return f is not None and f.winfo_exists() and f.winfo_ismapped() and \
                f in (self.candidates() if cands is None else cands)
        except tk.TclError:
            return False

    def _quick(self):
        """The quick-settings panel, when it is the open overlay."""
        q = getattr(self.app, "quick_ctl", None)
        return q if q and self._prompt() is None and self.app.overlay is not None and q.get("ov") is self.app.overlay else None

    def move(self, dx, dy):
        cands = self.candidates()
        if not self._valid(cands) and self._again():
            cands = self.candidates()
        quick, valid = self._quick(), self._valid(cands)
        if valid and dx and isinstance(self.focus, Slider):
            s = self.focus
            s.set(s.value + dx / (s.steps or 20))
            s.on_change(s.value, True)
            return
        if valid and self.app.overlay is None and self._prompt() is None:
            arrow = getattr(getattr(self.app, "current_page", None), "arrow", None)
            if arrow and arrow(dx, dy, self.focus):
                return
        fx, fy = self._at[self.focus] if valid else (0, 0)
        # Down in the quick panel with nothing below (or nothing chosen yet) slides it back up
        if quick and dy > 0 and (not valid or self._best(cands, fx, fy, dx, dy) is None):
            quick["close"]()
            return
        # Up on the top row of a page slides the quick panel down, like swiping down
        if dy < 0 and self.app.overlay is None and self._prompt() is None and valid and \
                self._best(cands, fx, fy, dx, dy) is None:
            area = self._area(self.focus)
            if area is not None and area.canvas.yview()[0] > 0:      # (what stands above it may be only text)
                area.canvas.yview_moveto(0)
                return
            self.app.open_quick()
            return
        if not cands:
            return
        if not valid:
            self._set(min(cands, key=self._reading))
            return
        # stay inside the current scroll list while it has something in that direction;
        # only leave it (e.g. for the nav bar) at its end
        area = self._area(self.focus)
        if area is not None:
            same = [c for c in cands if self._area(c) is area]
            pick = self._best(same, fx, fy, dx, dy)
            if pick is not None:
                self._set(pick)
                return
        pick = self._best(cands, fx, fy, dx, dy)
        if pick is not None:
            self._set(pick)

    def _best(self, cands, fx, fy, dx, dy):
        best, best_score = None, None
        for c in cands:
            if c is self.focus:
                continue
            cx, cy = self._at[c]
            along = (cx - fx) * dx + (cy - fy) * dy          # distance in the arrow's direction
            if along <= 4:
                continue
            # sideways offset; up and down it counts from the edge: a row as wide as the page is right below everything
            across = abs(cy - fy) if dx else max(0, abs(cx - fx) - self._wide[c]) + min(4, abs(cx - fx) / 80)
            score = along + 2.5 * across
            if best_score is None or score < best_score:
                best, best_score = c, score
        return best

    def _reading(self, c):
        """Reading order: line by line, from the left."""
        return round(self._at[c][1] / 20), self._at[c][0]

    def step(self, d):
        if not self._valid():
            self._again()
        cands = sorted(self.candidates(), key=self._reading)
        if not cands:
            return
        i = cands.index(self.focus) if self._valid(cands) else (-1 if d > 0 else 0)
        self._set(cands[(i + d) % len(cands)])

    def page(self, d):
        """PgUp / PgDn: a screenful, also where there is nothing to press."""
        def areas(w):
            for c in w.winfo_children():
                if isinstance(c, ScrollArea) and c.winfo_ismapped():
                    yield c
                else:
                    yield from areas(c)
        area = self._area(self.focus) if self._valid() else None
        area = area or next(areas(self._scope() if self._scope() is not self.app.root else self.app.body), None)
        if area is not None:
            area.scroll_by(int(d * area.canvas.winfo_height() * .8))

    def for_entry(self, entry):
        """A field that keeps the keyboard while a list below it is marked (Search): these keys are for the list."""
        for seq, fn in (("<Control-Return>", self.hold), ("<Menu>", self.hold), ("<Prior>", lambda: self.page(-1)), ("<Next>", lambda: self.page(1))):
            try:
                entry.bind(seq, lambda e, fn=fn: (fn(), "break")[1])
            except tk.TclError:
                pass

    def hold(self):
        """The key for what holding a finger does: the menu of the marked one."""
        if not self._valid() and not self._again():
            return
        fn = getattr(self.focus, "held", None) or getattr(self.focus, "on_long", None)
        if fn:
            self._press_sound()
            self.app.root.after(15, fn)

    def press(self):
        if not self._valid() and self._again():
            return                               # (first show what is marked)
        if isinstance(self.focus, Slider) and self._valid():
            return
        if self._valid() and self.focus.command:
            w = self.focus
            w._x = 0                             # where a finger was before doesn't count (the X of a window card)
            self._press_sound()
            w.press_t = 1.0
            w.redraw()
            w._animate_press(0.0, 200)
            Pressable.last_tap = w              # Back marks it again, like after a tap
            self.app.root.after(15, w._fire)    # (painted pressed first)
        else:
            self._press_sound()
            self.step(1)

    def _press_sound(self):
        """Enter and Space sound like themselves on buttons too (without typing sounds: like a tap)."""
        kind, self._kind = getattr(self, "_kind", "tap"), "tap"
        if getattr(self.app, "click_sound", None):
            self.app.click_sound(kind if self.app.s["key_sounds"] else "tap")

    def _reveal(self, w):
        area = self._area(w)
        if area is None:
            return
        inner = area.inner
        y = w.winfo_rooty() - inner.winfo_rooty()
        h = w.winfo_height()
        view_h = area.canvas.winfo_height()
        total = max(1, inner.winfo_reqheight())
        top = area.canvas.yview()[0] * total
        if y < top:
            area.canvas.yview_moveto(max(0, y - 8) / total)
        elif y + h > top + view_h:
            area.canvas.yview_moveto((y + h - view_h + 8) / total)

    def focus_near(self, x, y, name=None):
        """After Back, mark the control you came from: the one with the same text if there is
        one (the list may have been scrolled), else the one at the same spot."""
        cands = self.candidates()
        if not cands:
            return
        if name:
            same = [c for c in cands if name in (getattr(c, "title", None), getattr(c, "text", None),
                                                  getattr(c, "label", None), self._name(c))]
            if len(same) == 1:
                self._set(same[0], sound=False)
                return
        rx, ry = self.app.root.winfo_rootx(), self.app.root.winfo_rooty()
        best = min(cands, key=lambda c: (self._at[c][0] - rx - x) ** 2 + (self._at[c][1] - ry - y) ** 2)
        cx, cy = self._at[best]
        if abs(cx - rx - x) < 60 and abs(cy - ry - y) < 60:
            self._set(best, sound=False)

    def reset(self, forget=True):
        if forget:
            self.last = None
        self._set(None)                         # also takes the ring off the nav bar and the quick panel
