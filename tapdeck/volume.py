"""Volume keys: Tapdeck changes the volume itself and shows a small bar. Only where the keys arrive here:
GNOME, KDE and XFCE catch them first and show their own."""
import time
import tkinter as tk

from .ui import draw_icon, round_rect

STEP = 0.05
KEYS = {"XF86AudioRaiseVolume": STEP, "XF86AudioLowerVolume": -STEP, "XF86AudioMute": 0}


class VolumeBar:
    def __init__(self, app):
        self.app = app
        self.state = None            # what audio.status() said, and what was changed since
        self.at = 0.0                # when a key was pressed last
        self.todo, self.busy = [], False
        self.box, self.job = None, None

    def key(self, keysym):
        """True when it was a volume key. (PocketTerm OS listens to them itself, in every program.)"""
        if keysym not in KEYS or self.app.ptos:
            return False
        now = time.monotonic()
        # (while it is being read the state is from last time: the press waits in todo)
        fresh, self.at = not self.busy and self.state is not None and now - self.at < 5, now
        self.todo.append(KEYS[keysym])
        if fresh:
            self._change()
        elif not self.busy:          # (something else may have changed it meanwhile)
            self.busy = True
            self.app.bg(self.app.audio.status, self._known)
        return True

    def _known(self, st):
        self.busy = False
        self.state = st if isinstance(st, dict) and st.get("tool") else None
        if self.state is None:
            self.todo.clear()
            self.app.toast("No sound output found")
            return
        self._change()

    def _change(self):
        st, audio = self.state, self.app.audio
        todo, self.todo = self.todo, []
        was = st["muted"]
        for step in todo:
            if step:
                st["volume"] = max(0.0, min(1.0, round((st["volume"] + step) / STEP) * STEP))
            st["muted"] = not st["muted"] if not step else st["muted"] and step < 0      # louder: you want to hear it
        volume, muted, tool = st["volume"], st["muted"], st["tool"]

        def work():
            if any(todo):
                audio.set_volume(tool, volume)
            if muted != was:
                audio.set_muted(tool, muted)
        self.app.bg(work)
        self._show(volume, muted)

    def _show(self, volume, muted):
        app, p = self.app, self.app.pal
        if self.box is None or not self.box.winfo_exists():
            self.box = tk.Canvas(app.root, width=300, height=52, bg=p["bar"], highlightthickness=1,
                                 highlightbackground=p["line"])
        c = self.box
        c.delete("all")
        draw_icon(c, "mute" if muted else "speaker", 12, 12, 30, p["mut"] if muted else p["ink"])
        round_rect(c, 54, 22, 236, 32, 5, fill=p["tile2"], outline="")
        if volume > 0:
            round_rect(c, 54, 22, 54 + max(10, 182 * volume), 32, 5, fill=p["mut"] if muted else p["acc"], outline="")
        c.create_text(290, 27, text="off" if muted else f"{round(volume * 100)}%", anchor="e", fill=p["fg"], font=app.f_small)
        c.place(relx=0.5, y=app.bar_h() + 10, anchor="n")
        tk.Misc.tkraise(c)
        if self.job:
            app.root.after_cancel(self.job)
        self.job = app.root.after(1500, self._hide)

    def _hide(self):
        self.job = None
        if self.box is not None and self.box.winfo_exists():
            self.box.destroy()
