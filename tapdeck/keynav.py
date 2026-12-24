"""Physical-keyboard navigation: arrows move a highlight between tiles and buttons,
Tab / Shift+Tab step in reading order, Enter or Space presses, Backspace goes back.
Text fields keep their own keys."""
import time
import tkinter as tk

from .ui import Pressable, ScrollArea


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
        self._held, self._up = (None, 0.0), None
        for key in self.PRESS:
            app.root.bind(f"<KeyRelease-{key}>", lambda e: setattr(self, "_up", e.time), add="+")
        r = app.root
        for key, fn in (("<Up>", lambda: self.move(0, -1)), ("<Down>", lambda: self.move(0, 1)),
                        ("<Left>", lambda: self.move(-1, 0)), ("<Right>", lambda: self.move(1, 0)),
                        ("<Tab>", lambda: self.step(1)), ("<ISO_Left_Tab>", lambda: self.step(-1)),
                        ("<Shift-Tab>", lambda: self.step(-1)), ("<Return>", self.press),
                        ("<KP_Enter>", self.press), ("<space>", self.press), ("<BackSpace>", app.back)):
            try:
                r.bind(key, self._guard(fn))
            except tk.TclError:
                pass   # keysym not known on this platform (ISO_Left_Tab is X11-only)

    def _guard(self, fn):
        def handler(e):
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
        root, res, self._at = self.app.root, [], {}
        rx, ry, rw, rh = root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height()
        # the closed quick panel is only 2 px high, but what is in it still counts as shown
        parked = getattr(self.app, "_quick", None)

        def walk(w, area):
            """area: None outside a scroll area, else whether that is shown."""
            for c in list(w.children.values()):
                if c is parked or c is self.app.nav and not c.winfo_ismapped():
                    continue
                if isinstance(c, Pressable) and c.command and area is not False and c.winfo_ismapped():
                    x, y, cw, ch = c.winfo_rootx(), c.winfo_rooty(), c.winfo_width(), c.winfo_height()
                    # (not beside the screen: pages sliding. Inside a scroll area every row counts: moving to
                    # one scrolls it into view)
                    if x + cw > rx and x < rx + rw and (area or 0 <= y - ry + ch // 2 <= rh):
                        res.append(c)
                        self._at[c] = x + cw / 2, y + ch / 2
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
        quick, valid = self._quick(), self._valid(cands)
        fx, fy = self._at[self.focus] if valid else (0, 0)
        # Down in the quick panel with nothing below (or nothing chosen yet) slides it back up
        if quick and dy > 0 and (not valid or self._best(cands, fx, fy, dx, dy) is None):
            quick["close"]()
            return
        # Up on the top row of a page slides the quick panel down, like swiping down
        if dy < 0 and self.app.overlay is None and self._prompt() is None and valid and \
                self._best(cands, fx, fy, dx, dy) is None:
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
            across = abs((cy - fy) if dx else (cx - fx))      # sideways offset
            score = along + 2.5 * across
            if best_score is None or score < best_score:
                best, best_score = c, score
        return best

    def _reading(self, c):
        """Reading order: line by line, from the left."""
        return round(self._at[c][1] / 20), self._at[c][0]

    def step(self, d):
        cands = sorted(self.candidates(), key=self._reading)
        if not cands:
            return
        i = cands.index(self.focus) if self._valid(cands) else (-1 if d > 0 else 0)
        self._set(cands[(i + d) % len(cands)])

    def press(self):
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
                                                  getattr(c, "label", None))]
            if len(same) == 1:
                self._set(same[0], sound=False)
                return
        rx, ry = self.app.root.winfo_rootx(), self.app.root.winfo_rooty()
        best = min(cands, key=lambda c: (self._at[c][0] - rx - x) ** 2 + (self._at[c][1] - ry - y) ** 2)
        cx, cy = self._at[best]
        if abs(cx - rx - x) < 60 and abs(cy - ry - y) < 60:
            self._set(best, sound=False)

    def reset(self):
        self._set(None)                         # also takes the ring off the nav bar and the quick panel
