"""Tap sounds: a short, soft synthesized click (not a pixelated beep), played without blocking."""
import math
import os
import shutil
import struct
import subprocess
import time
import wave

CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "tapdeck")
RATE = 44100
_last = [0.0]


def _wave(t, kind):
    if kind == "nav":       # arrow keys: lighter, shorter, higher tick
        return math.sin(2 * math.pi * 3400 * t) * math.exp(-t * 420) * 0.8
    if kind == "level":     # volume preview: a soft two-note chime (~160 ms)
        env = math.exp(-t * 18)
        return (math.sin(2 * math.pi * 880 * t) + 0.6 * math.sin(2 * math.pi * 1320 * t) * (t > 0.06)) * env * 0.55
    tick = math.sin(2 * math.pi * 2600 * t) * math.exp(-t * 260)
    body = math.sin(2 * math.pi * 420 * t) * math.exp(-t * 120) * 0.45
    return tick + body


LENGTH = {"tap": 0.028, "nav": 0.018, "level": 0.16}


def make_click(path, volume=0.35, kind="tap"):
    """Short synthesized sounds with a smooth start and end (no pops): tap ~28 ms, nav ~18 ms, level ~160 ms."""
    n = int(RATE * LENGTH.get(kind, 0.028))
    frames = bytearray()
    for i in range(n):
        t = i / RATE
        attack = min(1.0, i / 40.0)                       # ~1 ms fade-in
        release = min(1.0, (n - i) / 200.0)                # ~5 ms fade-out
        v = attack * release * _wave(t, kind) * volume
        frames += struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(frames))
    return path


def click_file(level, kind="tap"):
    path = os.path.join(CACHE, f"{kind}2-{level}.wav")
    if not os.path.exists(path):
        make_click(path, {"low": 0.18, "medium": 0.35, "high": 0.6}.get(level, 0.35), kind)
    return path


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
    import threading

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
    now = time.monotonic()
    if now - _last[0] < (0.2 if kind == "level" else 0.04):   # no machine-gun clicks while sliding
        return
    _last[0] = now
    try:
        path = click_file(level, kind)
    except OSError:
        return
    if os.name == "nt":
        import winsound
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        return
    if not _player["checked"]:
        if not _player["busy"] and time.monotonic() >= _player.get("retry_at", 0):
            _pick(path)                       # find a player that works (and play this sound with it)
        return
    if _player["argv"]:
        try:
            subprocess.Popen(_player["argv"] + [path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            _player["checked"] = False        # look again next time
