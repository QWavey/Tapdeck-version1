"""Performance modes: power-profiles-daemon when present, otherwise the CPU frequency governor."""
import glob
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


def status():
    """{"how": "ppd"|"governor"|None, "mode": key|None}"""
    if shutil.which("powerprofilesctl"):
        rc, out = run_user(["powerprofilesctl", "get"])
        if rc == 0 and out.strip() in dict(MODES):
            return {"how": "ppd", "mode": out.strip()}
    g = _governor()
    if g:
        back = {v: k for k, v in GOVERNOR.items()}
        back.update({"ondemand": "balanced", "conservative": "power-saver"})
        return {"how": "governor", "mode": back.get(g, "balanced")}
    return {"how": None, "mode": None}


def set_mode(how, mode):
    """(ok, message, root_script_or_None)"""
    if mode not in dict(MODES):
        return False, "unknown mode", None
    if how == "ppd":
        rc, out = run_user(["powerprofilesctl", "set", mode])
        return rc == 0, out, None
    if how == "governor":
        gov = GOVERNOR[mode]
        files = glob.glob("/sys/devices/system/cpu/cpufreq/policy*/scaling_governor")
        avail = ""
        try:
            with open("/sys/devices/system/cpu/cpufreq/policy0/scaling_available_governors") as fh:
                avail = fh.read()
        except OSError:
            pass
        if gov not in avail and gov == "schedutil" and "ondemand" in avail:
            gov = "ondemand"
        return False, "needs root", "for f in " + " ".join(files) + f"; do echo {gov} > $f; done"
    return False, "not supported here", None
