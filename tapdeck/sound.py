"""Tap and typing sounds: short, soft synthesized sounds (not pixelated beeps), played without blocking.

While you tap or type, all sounds go through one open audio stream (pacat): starting a player program for
every single key would be late and would warm up the Pi. The stream closes a few seconds after the last sound."""
import math
import os
import queue
import random
import shutil
import struct
import subprocess
import threading
import time
import wave

CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "tapdeck")
RATE = 44100
VERSION = 3          # in the file names: new sounds replace cached old ones
_last = [0.0]


def _sin(f, t):
    return math.sin(2 * math.pi * f * t)


def _glide(f0, f1, t, length):
    """Sine that slides from f0 to f1 Hz (phase-correct, so it never clicks)."""
    return math.sin(2 * math.pi * (f0 * t + (f1 - f0) * t * t / (2 * length)))


def _note(f, t, start, decay):
    """A soft note that begins at `start` seconds."""
    if t < start:
        return 0.0
    t -= start
    return (_sin(f, t) + 0.25 * _sin(2 * f, t)) * min(1.0, t * 400) * math.exp(-t * decay)


def _wave(t, kind):
    if kind == "nav":       # arrow keys: lighter, shorter, higher tick
        return _sin(3400, t) * math.exp(-t * 420) * 0.8
    if kind == "level":     # volume preview: a soft two-note chime (~160 ms)
        env = math.exp(-t * 18)
        return (_sin(880, t) + 0.6 * _sin(1320, t) * (t > 0.06)) * env * 0.55
    if kind.startswith("key"):      # typing: a soft, low "tock"; five pitches so fast typing sounds alive
        k = (1.0, 1.05, 0.955, 1.09, 0.92)[int(kind[3:] or 0) % 5]
        return (_sin(1750 * k, t) * math.exp(-t * 340) * 0.5 + _sin(330 * k, t) * math.exp(-t * 105) * 0.62)
    if kind == "space":     # the wide key: deeper and rounder
        return _sin(1100, t) * math.exp(-t * 300) * 0.35 + _sin(205, t) * math.exp(-t * 75) * 0.85
    if kind == "back":      # backspace: slides down, "taking away"
        return _glide(780, 390, t, 0.055) * math.exp(-t * 62) * 0.62
    if kind == "enter":     # enter: a small step up, "done"
        return _note(392, t, 0.0, 60) * 0.55 + _note(587, t, 0.038, 45) * 0.6
    if kind == "caps_on":   # caps lock: two notes up ...
        return _note(523, t, 0.0, 42) * 0.5 + _note(784, t, 0.05, 34) * 0.55
    if kind == "caps_off":  # ... and two notes down
        return _note(784, t, 0.0, 42) * 0.5 + _note(523, t, 0.05, 34) * 0.55
    if kind == "mod":       # shift, ctrl, tab, esc, symbols: light
        return _sin(1300, t) * math.exp(-t * 300) * 0.4 + _sin(520, t) * math.exp(-t * 170) * 0.35
    if kind == "done":      # a run ended well: three soft notes up
        return (_note(523, t, 0.0, 14) + _note(659, t, 0.11, 13) + _note(784, t, 0.22, 9)) * 0.42
    if kind == "fail":      # it failed: two lower notes down, clearly another shape
        return (_note(330, t, 0.0, 12) + _note(233, t, 0.17, 9)) * 0.6
    tick = _sin(2600, t) * math.exp(-t * 260)
    return tick + _sin(420, t) * math.exp(-t * 120) * 0.45


KEYS = tuple(f"key{i}" for i in range(5))
LENGTH = {"tap": 0.028, "nav": 0.018, "level": 0.16, "space": 0.05, "back": 0.055, "enter": 0.105, "caps_on": 0.13,
          "caps_off": 0.13, "mod": 0.026, "done": 0.62, "fail": 0.55, **{k: 0.038 for k in KEYS}}
TYPING = set(KEYS) | {"space", "back", "enter", "caps_on", "caps_off", "mod"}
VOLUME = {"low": 0.18, "medium": 0.35, "high": 0.6}


def _pcm(volume=0.35, kind="tap"):
    """16-bit mono samples with a smooth start and end (no pops)."""
    n = int(RATE * LENGTH.get(kind, 0.028))
    if kind in TYPING:
        volume *= 0.85                                     # you hear these many times in a row
    frames = bytearray()
    for i in range(n):
        attack = min(1.0, i / 40.0)                        # ~1 ms fade-in
        release = min(1.0, (n - i) / 200.0)                # ~5 ms fade-out
        v = attack * release * _wave(i / RATE, kind) * volume
        frames += struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767))
    return bytes(frames)


def make_click(path, volume=0.35, kind="tap"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(_pcm(volume, kind))
    return path


def click_file(level, kind="tap"):
    path = os.path.join(CACHE, f"{kind}-v{VERSION}-{level}.wav")
    if not os.path.exists(path):
        make_click(path, VOLUME.get(level, 0.35), kind)
    return path


_mem = {}


def _samples(level, kind):
    """The sound's samples, computed once per level and kept in memory."""
    key = (level, kind)
    if key not in _mem:
        _mem[key] = _pcm(VOLUME.get(level, 0.35), kind)
    return _mem[key]


def warm(level):
    """Compute the typing sounds ahead (in the background), so the first key isn't late."""
    def work():
        for k in LENGTH:
            _samples(level, k)
            time.sleep(0.01)
    threading.Thread(target=work, daemon=True).start()


class Stream:
    """One running pacat that gets the samples through its stdin; ends IDLE seconds after the last sound."""
    IDLE = 4.0
    ARGV = ["pacat", "--playback", "--raw", f"--rate={RATE}", "--channels=1", "--format=s16le", "--latency-msec=30",
            "--client-name=Tapdeck", "--stream-name=Tapdeck sounds"]

    def __init__(self, argv=None):
        self.argv = argv or self.ARGV
        self.q = queue.Queue()
        self.lock = threading.Lock()
        self.thread = None
        self.failed = False

    def play(self, pcm):
        """False when streaming does not work here (then every sound starts its own player)."""
        if self.failed:
            return False
        if self.q.qsize() < 3:                # never build up a tail of late sounds
            self.q.put(pcm)
        with self.lock:
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, daemon=True)
                self.thread.start()
        return True

    def _run(self):
        proc, t0, sent = None, time.monotonic(), 0
        try:
            proc = subprocess.Popen(self.argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, start_new_session=True)
            while True:
                try:
                    pcm = self.q.get(timeout=self.IDLE)
                except queue.Empty:
                    with self.lock:
                        if self.q.empty():
                            self.thread = None      # the next sound starts a new stream
                            break
                    continue
                proc.stdin.write(pcm)
                proc.stdin.flush()
                sent += 1
        except (OSError, ValueError):
            with self.lock:
                self.thread = None
                # died right away: no sound server or an old pacat. Later: the server restarted, try again next time
                self.failed = proc is None or sent < 3 or time.monotonic() - t0 < 2
        if proc is not None:
            try:
                proc.stdin.close()
            except OSError:
                pass
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


_stream = Stream()

PLAYERS = (["paplay"], ["pw-play"], ["aplay", "-q"])
_player = {"argv": None, "checked": False, "busy": False}


def test(level="medium"):
    """Try every player once (blocking): [(name, ok, message)]. For the 'Check keys & sound' page."""
    try:
        path = click_file(level, "tap")
    except OSError as exc:
        return [("sound file", False, str(exc))]
    res = []
    for cand in PLAYERS:
        if not shutil.which(cand[0]):
            res.append((cand[0], False, "not installed"))
            continue
        try:
            r = subprocess.run(cand + [path], capture_output=True, timeout=6)
            msg = (r.stderr or r.stdout).decode("utf-8", "replace").strip()[-160:]
            res.append((cand[0], r.returncode == 0, msg or f"exit {r.returncode}"))
        except (OSError, subprocess.TimeoutExpired) as exc:
            res.append((cand[0], False, str(exc)[:160]))
    _player.update(checked=False, argv=None, retry_at=0)     # the next tap looks for a player again
    return res


def _pick(path):
    """Find the first player that really plays (exit 0); it also plays this first sound."""

    def run():
        for cand in PLAYERS:
            if shutil.which(cand[0]):
                try:
                    if subprocess.run(cand + [path], capture_output=True, timeout=6).returncode == 0:
                        _player["argv"] = cand
                        break
                except (OSError, subprocess.TimeoutExpired):
                    continue
        # nothing worked (e.g. the sound server isn't up yet right after login): try again in 30 s
        _player["checked"] = _player["argv"] is not None
        _player["retry_at"] = time.monotonic() + 30
        _player["busy"] = False
    _player["busy"] = True
    threading.Thread(target=run, daemon=True).start()


def play(level="medium", kind="tap"):
    """kind: tap, nav, level, or a typing sound (key, space, back, enter, caps_on, caps_off, mod)."""
    now = time.monotonic()
    if now - _last[0] < (0.2 if kind == "level" else 0.025 if kind in TYPING or kind == "key" else 0.04):
        return                                # no machine-gun clicks while sliding
    _last[0] = now
    if kind == "key":
        kind = random.choice([k for k in KEYS if k != _player.get("last_key")])
        _player["last_key"] = kind
    try:
        if os.name == "nt":
            import winsound
            winsound.PlaySound(click_file(level, kind), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return
        if not _player["checked"]:
            if not _player["busy"] and now >= _player.get("retry_at", 0):
                _pick(click_file(level, kind))        # find a player that works (and play this sound with it)
            return
        if not _player["argv"]:
            return
        if _player["argv"][0] == "paplay" and shutil.which("pacat") and _stream.play(_samples(level, kind)):
            return
        subprocess.Popen(_player["argv"] + [click_file(level, kind)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        _player["checked"] = False            # look again next time


# ---------------------------------------------------------------- which key makes which sound
_MODS = ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "ISO_Level3_Shift", "Super_L", "Super_R",
         "Tab", "ISO_Left_Tab", "Escape", "Insert", "Home", "End", "Prior", "Next")


def key_kind(keysym, char="", state=0):
    """The sound for a physical key (None: silent)."""
    if keysym == "Caps_Lock":
        return "caps_off" if state & 0x2 else "caps_on"       # state = before this key press
    if keysym in ("BackSpace", "Delete", "KP_Delete"):
        return "back"
    if keysym in ("Return", "KP_Enter"):
        return "enter"
    if keysym == "space":
        return "space"
    if keysym in ("Up", "Down", "Left", "Right", "KP_Up", "KP_Down", "KP_Left", "KP_Right"):
        return "nav"
    if keysym in _MODS or (keysym[:1] == "F" and keysym[1:].isdigit()):
        return "mod"
    if keysym.startswith("XF86"):
        return None                       # volume keys and the like have their own feedback
    return "key" if char or len(keysym) == 1 else None
