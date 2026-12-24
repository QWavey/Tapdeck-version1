"""Performance modes: power-profiles-daemon when it really controls the processor, otherwise the CPU
frequency governor."""
import re
import shutil

from .privileged import run_user

MODES = [("power-saver", "Power saver"), ("balanced", "Balanced"), ("performance", "Performance")]
GOVERNOR = {"power-saver": "powersave", "balanced": "schedutil", "performance": "performance"}


def _governor():
    try:
        with open("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor") as fh:
            return fh.read().strip()
    except OSError:
        return None


def _available():
    try:
        with open("/sys/devices/system/cpu/cpu0/cpufreq/scaling_available_governors") as fh:
            return fh.read()
    except OSError:
        return "schedutil"


UNIT = "/etc/systemd/system/tapdeck-power.service"      # sets the chosen mode again after a reboot


def ppd_works(listing):
    """power-profiles-daemon has no driver for the Raspberry Pi: it accepts every mode ("placeholder")
    and changes nothing, so "Power saver" stayed as warm as before. True when a real driver is behind it."""
    drivers = re.findall(r"^\s*(?:Cpu|Platform)?Driver:\s*(\S+)", listing, re.M)
    return any(d != "placeholder" for d in drivers)


def status():
    """{"how": "ppd"|"governor"|None, "mode": key|None}"""
    g = _governor()
    if shutil.which("powerprofilesctl"):
        rc, out = run_user(["powerprofilesctl", "list"])
        if rc == 0 and (ppd_works(out) or not g):
            m = re.search(r"^\s*\*\s*([\w-]+):", out, re.M)
            if m and m.group(1) in dict(MODES):
                return {"how": "ppd", "mode": m.group(1)}
    if g:
        back = {v: k for k, v in GOVERNOR.items()}
        back.update({"ondemand": "balanced", "conservative": "power-saver"})
        if g == "powersave" and not re.search(r"schedutil|ondemand", _available()):
            back[g] = "balanced"                 # the drivers of newer PCs know only two, this is their normal one
        return {"how": "governor", "mode": back.get(g, "balanced")}
    return {"how": None, "mode": None}


def governor_script(mode, keep=True):
    """Root script: use the CPU governor for `mode` now, and (keep) after every start."""
    want = {"power-saver": "powersave", "balanced": "schedutil ondemand powersave", "performance": "performance"}[mode]
    # one line that works in the unit file as well as here; $$ is systemd's way to write $
    apply = ("for p in /sys/devices/system/cpu/cpufreq/policy*; do for g in " + want + "; do "
             "grep -qw $g $p/scaling_available_governors && echo $g > $p/scaling_governor && break; done; done")
    lines = [apply, f"grep -qxE '{want.replace(' ', '|')}' /sys/devices/system/cpu/cpufreq/policy*/scaling_governor "
                    "|| { echo 'the processor did not take this mode'; exit 1; }"]
    if keep and mode == "balanced":         # what the system does by itself
        lines.append(f"[ ! -e {UNIT} ] || {{ systemctl disable tapdeck-power.service; rm -f {UNIT}; systemctl daemon-reload; }} >/dev/null 2>&1")
    elif keep:
        unit = ("[Unit]\nDescription=Tapdeck: processor mode " + mode + "\nAfter=raspi-config.service cpufrequtils.service "
                "power-profiles-daemon.service\n\n[Service]\nType=oneshot\nExecStart=/bin/sh -c '"
                + apply.replace("$", "$$") + "'\n\n[Install]\nWantedBy=multi-user.target\n")
        lines.append(f"if [ -d /run/systemd/system ]; then cat > {UNIT} <<'TAPDECK_UNIT'\n{unit}TAPDECK_UNIT\n"
                     "systemctl daemon-reload; systemctl enable tapdeck-power.service >/dev/null 2>&1; fi")
    return "\n".join(lines + ["exit 0"])


def set_mode(how, mode):
    """(ok, message, root_script_or_None)"""
    if mode not in dict(MODES):
        return False, "unknown mode", None
    if how == "ppd":
        rc, out = run_user(["powerprofilesctl", "set", mode])
        return rc == 0, out, None
    if how == "governor":
        return False, "needs root", governor_script(mode)
    return False, "not supported here", None
