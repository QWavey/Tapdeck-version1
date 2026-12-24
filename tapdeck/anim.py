"""Tiny animation helper for Tk: runs step(t) with eased t from 0 to 1 over `ms`."""
import time

ENABLED = True
FRAME_MS = 15


def ease_out(t):
    return 1 - (1 - t) ** 3


def ease_in_out(t):
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


class Animation:
    def __init__(self, widget, ms, step, done=None, ease=ease_out):
        self.widget, self.ms, self.step, self.done, self.ease = widget, ms, step, done, ease
        # timers live on the root window: `done` may destroy `widget` (toasts, old pages),
        # and a widget-owned Tk callback can't be freed once its widget is gone
        self.host = widget._root()
        self.job = None
        self.t0 = time.monotonic()
        if not ENABLED or ms <= 0:
            self._finish()
        else:
            self._tick()

    def _tick(self):
        try:
            if not self.widget.winfo_exists():
                return
        except Exception:
            return
        # finish painting the last step first: on a busy device drawing falls behind the timers otherwise,
        # and half painted pieces of several steps are on the screen at once
        # (not before the first step: a sheet would show at its final place and then jump down to slide up)
        if self.job is not None:
            self.host.tk.call("update", "idletasks")
            if self.job is None or not self.widget.winfo_exists():
                return                           # (that opened another page, which ended this)
        t = min(1.0, (time.monotonic() - self.t0) * 1000 / self.ms)
        self.step(self.ease(t))
        if t >= 1.0:
            self.job = None
            if self.done:
                self.done()
        else:
            self.job = self.host.after(FRAME_MS, self._tick)

    def _finish(self):
        self.step(1.0)
        if self.done:
            self.done()

    def cancel(self):
        if self.job:
            try:
                self.host.after_cancel(self.job)
            except Exception:
                pass
            self.job = None


def mix(c1, c2, t):
    """Blend two #rrggbb colours."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))
