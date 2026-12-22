"""Output volume through PipeWire (wpctl), PulseAudio (pactl) or ALSA (amixer). Functions block."""
import re
import shutil
import threading

from .privileged import run_user


class Latest:
    """One write at a time for a slider, in order; a step that a newer one has overtaken is left out.
    (Each step runs in its own thread: without this an older value could be set last.)"""

    def __init__(self):
        self.lock, self.count, self.newest = threading.Lock(), threading.Lock(), 0

    def run(self, fn, skipped):
        with self.count:
            self.newest += 1
            mine = self.newest
        with self.lock:
            return fn() if mine == self.newest else skipped


_volume = Latest()


def _tool():
    for t in ("wpctl", "pactl", "amixer"):
        if shutil.which(t):
            return t
    return None


def status():
    """{"tool": str|None, "volume": 0..1, "muted": bool}"""
    t = _tool()
    if t == "wpctl":
        rc, out = run_user(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
        m = re.search(r"Volume:\s*([\d.]+)", out) if rc == 0 else None
        if m:
            return {"tool": t, "volume": min(1.0, float(m.group(1))), "muted": "MUTED" in out}
    if t in ("wpctl", "pactl") and shutil.which("pactl"):
        rc, out = run_user(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
        m = re.search(r"(\d+)%", out) if rc == 0 else None
        rc2, out2 = run_user(["pactl", "get-sink-mute", "@DEFAULT_SINK@"])
        if m:
            return {"tool": "pactl", "volume": min(1.0, int(m.group(1)) / 100), "muted": "yes" in out2}
    if shutil.which("amixer"):
        rc, out = run_user(["amixer", "get", "Master"])
        m = re.search(r"\[(\d+)%\](?:.*\[(on|off)\])?", out) if rc == 0 else None
        if m:
            return {"tool": "amixer", "volume": int(m.group(1)) / 100, "muted": m.group(2) == "off"}
    return {"tool": None, "volume": 0.0, "muted": False}


def set_volume(tool, v):
    return _volume.run(lambda: _set_volume(tool, v), (False, "overtaken"))     # (False: no chime for it)


def _set_volume(tool, v):
    pct = max(0, min(100, round(v * 100)))
    argv = {"wpctl": ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{pct / 100:.2f}"],
            "pactl": ["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{pct}%"],
            "amixer": ["amixer", "-q", "set", "Master", f"{pct}%"]}.get(tool)
    if not argv:
        return False, "no audio control"
    rc, out = run_user(argv)
    return rc == 0, out


def set_muted(tool, muted):
    argv = {"wpctl": ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if muted else "0"],
            "pactl": ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if muted else "0"],
            "amixer": ["amixer", "-q", "set", "Master", "mute" if muted else "unmute"]}.get(tool)
    if not argv:
        return False, "no audio control"
    rc, out = run_user(argv)
    return rc == 0, out
