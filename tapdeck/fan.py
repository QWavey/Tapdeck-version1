"""Cooling fan: read speed and level from /sys, and choose a fan profile.

The Raspberry Pi 5 fan (and most pwm-fan setups) is driven by the kernel from the CPU temperature.
A profile changes *when* it speeds up: Tapdeck writes the Pi 5 `fan_temp*` settings to config.txt
(lasting, after a restart) and, where the kernel allows it, also moves the live trip points so the
change is felt at once. "Automatic" removes Tapdeck's lines again: the firmware defaults return."""
import glob
import os
import shlex

# (key, label, [(temp °C, speed 0-255) for the 4 steps])
PROFILES = [
    ("auto", "Automatic", None),
    ("quiet", "Quiet", [(60, 75), (67.5, 128), (75, 192), (80, 255)]),
    ("cool", "Cool", [(40, 100), (50, 150), (60, 200), (67.5, 255)]),
    ("max", "Full speed", [(20, 255), (25, 255), (30, 255), (35, 255)]),
]
LABELS = [(k, l) for k, l, _ in PROFILES]
BEGIN, END = "# >>> tapdeck fan profile", "# <<< tapdeck fan profile"
CONFIGS = ("/boot/firmware/config.txt", "/boot/config.txt")


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def config_path():
    return next((p for p in CONFIGS if os.path.isfile(p)), None)


def find(sysfs="/sys"):
    """{"hwmon": dir or None, "cooling": dir or None} for the first fan found."""
    hw = None
    for d in sorted(glob.glob(os.path.join(sysfs, "class", "hwmon", "hwmon*"))):
        if os.path.exists(os.path.join(d, "fan1_input")) or _read(os.path.join(d, "name")) in ("pwmfan", "pwm_fan"):
            hw = d
            break
    cool = None
    for d in sorted(glob.glob(os.path.join(sysfs, "class", "thermal", "cooling_device*"))):
        if "fan" in _read(os.path.join(d, "type")).lower():
            cool = d
            break
    return {"hwmon": hw, "cooling": cool}


def current_profile(cfg=None):
    text = _read(cfg or config_path() or "")
    if BEGIN not in text:
        return "auto"
    block = text.split(BEGIN, 1)[1].split(END, 1)[0]
    for key, _label, steps in PROFILES:
        if steps and f"fan_temp0={int(steps[0][0] * 1000)}" in block:
            return key
    return "custom"


def status(sysfs="/sys", cfg=None):
    """{"present", "rpm", "level", "max", "percent", "profile"}; rpm/level are None when unknown."""
    f = find(sysfs)
    rpm = level = top = pwm = None
    if f["hwmon"]:
        v = _read(os.path.join(f["hwmon"], "fan1_input"))
        rpm = int(v) if v.isdigit() else None
        v = _read(os.path.join(f["hwmon"], "pwm1"))
        pwm = int(v) if v.isdigit() else None
    if f["cooling"]:
        a, b = _read(os.path.join(f["cooling"], "cur_state")), _read(os.path.join(f["cooling"], "max_state"))
        level = int(a) if a.isdigit() else None
        top = int(b) if b.isdigit() else None
    pct = round(pwm * 100 / 255) if pwm is not None else (round(level * 100 / top) if level is not None and top else None)
    return {"present": bool(f["hwmon"] or f["cooling"]), "rpm": rpm, "level": level, "max": top, "percent": pct,
            "profile": current_profile(cfg)}


def describe(st):
    if not st.get("present"):
        return "No fan found"
    bits = []
    if st.get("rpm") is not None:
        bits.append("stopped" if st["rpm"] == 0 else f"{st['rpm']} rpm")
    if st.get("percent") is not None and st.get("rpm") != 0:
        bits.append(f"{st['percent']} %")
    return "Fan " + (" · ".join(bits) if bits else "found")


def config_lines(profile):
    steps = dict((k, s) for k, _l, s in PROFILES).get(profile)
    if not steps:
        return []
    lines = [BEGIN, "[all]"]
    for i, (temp, speed) in enumerate(steps):
        lines += [f"dtparam=fan_temp{i}={int(temp * 1000)}", f"dtparam=fan_temp{i}_hyst=5000",
                  f"dtparam=fan_temp{i}_speed={speed}"]
    return lines + [END]


def live_trips(sysfs="/sys"):
    """Writable 'active' trip points of the CPU thermal zone, lowest first: [(path, temp_mC)]."""
    zone = os.path.join(sysfs, "class", "thermal", "thermal_zone0")
    trips = []
    for tp in sorted(glob.glob(os.path.join(zone, "trip_point_*_type"))):
        if _read(tp) == "active":
            tpath = tp[:-5] + "_temp"
            t = _read(tpath)
            if t.lstrip("-").isdigit():
                trips.append((tpath, int(t)))
    return sorted(trips, key=lambda x: x[1])


def profile_script(profile, cfg=None, sysfs="/sys"):
    """Root shell script: replace Tapdeck's fan lines in config.txt and, best effort, move the live trips."""
    cfg = cfg or config_path()
    if not cfg:
        return None
    q = shlex.quote
    parts = [f"{{ [ -e {q(cfg + '.tapdeck-backup')} ] || cp {q(cfg)} {q(cfg + '.tapdeck-backup')}; }}",
             # remove our old block only when both markers are there (a missing end marker would
             # otherwise delete everything to the end of the file)
             f"{{ ! grep -q '^{BEGIN}' {q(cfg)} || ! grep -q '^{END}' {q(cfg)} || sed -i '/^{BEGIN}/,/^{END}/d' {q(cfg)}; }}"]
    lines = config_lines(profile)
    if lines:
        parts.append(f"{{ [ -z \"$(tail -c1 {q(cfg)})\" ] || echo >> {q(cfg)}; }}")   # end the last line first
        parts.append("printf '%s\\n' " + " ".join(q(l) for l in lines) + f" >> {q(cfg)}")
    steps = dict((k, s) for k, _l, s in PROFILES).get(profile) or [(50, 0), (60, 0), (67.5, 0), (75, 0)]
    for (path, _old), (temp, _speed) in zip(live_trips(sysfs), steps):
        parts.append(f"echo {int(temp * 1000)} > {q(path)} 2>/dev/null || true")   # not all kernels allow it
    n = 4 if lines else 2                      # the config.txt steps must all work; trip points are best effort
    # (the trip lines always "work", so a config.txt that could not be written has to end the script before them)
    return "{ " + " && ".join(parts[:n]) + "; } || exit 1" + "".join("; " + p for p in parts[n:])
