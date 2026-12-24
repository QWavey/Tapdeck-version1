"""Live system readings for the Monitor page. Sampler keeps the previous counters so
CPU and network figures are rates over the last interval. All reads are cheap /proc files."""
import os
import shutil
import time

from .privileged import run_user
from .sysinfo import cpu_temp


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _cpu_times():
    """{name: (busy, total)} for 'cpu' and each 'cpuN' from /proc/stat."""
    res = {}
    for line in _read("/proc/stat").splitlines():
        if not line.startswith("cpu"):
            continue
        parts = line.split()
        vals = [int(x) for x in parts[1:]]
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        total = sum(vals[:8])
        res[parts[0]] = (total - idle, total)
    return res


def _net_bytes():
    rx = tx = 0
    for line in _read("/proc/net/dev").splitlines()[2:]:
        name, _, data = line.partition(":")
        name = name.strip()
        # only real adapters: what goes through a VPN or container counts again on the one below
        if not data or not (name.startswith("ppp") or os.path.exists(f"/sys/class/net/{name}/device")):
            continue
        f = data.split()
        rx += int(f[0])
        tx += int(f[8])
    return rx, tx


def memory():
    info = {}
    for line in _read("/proc/meminfo").splitlines():
        k, _, v = line.partition(":")
        if v.strip():
            info[k] = int(v.split()[0]) * 1024
    total = info.get("MemTotal", 0)
    avail = info.get("MemAvailable", info.get("MemFree", 0))
    return {"total": total, "used": max(0, total - avail),
            "swap_total": info.get("SwapTotal", 0), "swap_used": info.get("SwapTotal", 0) - info.get("SwapFree", 0)}


def disk(path="/"):
    try:
        u = shutil.disk_usage(path)
        return {"total": u.total, "used": u.used, "free": u.free}      # (free: without what the system keeps for root)
    except OSError:
        return {"total": 0, "used": 0}


def uptime():
    v = _read("/proc/uptime").split()
    return float(v[0]) if v else None


def cpu_freq():
    v = _read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq").strip()
    return int(v) / 1000 if v.isdigit() else None  # MHz


THROTTLE_BITS = {0: "under-voltage now", 1: "CPU frequency capped now", 2: "throttled now",
                 3: "soft temperature limit now", 16: "under-voltage happened", 17: "frequency cap happened",
                 18: "throttling happened", 19: "soft temperature limit happened"}


def throttled():
    """List of Raspberry Pi throttling flags from vcgencmd, [] when fine, None when unknown."""
    if not shutil.which("vcgencmd"):
        return None
    rc, out = run_user(["vcgencmd", "get_throttled"], timeout=4)
    if rc != 0 or "=" not in out:
        return None
    try:
        val = int(out.split("=")[1].strip(), 16)
    except ValueError:
        return None
    return [txt for bit, txt in THROTTLE_BITS.items() if val & (1 << bit)]


def _proc_ticks():
    """{pid: processor time used so far, in clock ticks}"""
    res = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        f = _read(f"/proc/{pid}/stat").rpartition(")")[2].split()     # the name before it may hold spaces
        if len(f) > 12:
            res[int(pid)] = int(f[11]) + int(f[12])
    return res


def top_processes(n=6):
    """The busiest processes right now (takes a second). ps alone only knows the average since each started."""
    before, t0 = _proc_ticks(), time.monotonic()
    time.sleep(1)
    after, took = _proc_ticks(), time.monotonic() - t0
    rc, out = run_user(["ps", "-eo", "pid,user,pmem,comm", "--no-headers"], timeout=5)
    res = []
    for line in out.splitlines() if rc == 0 else []:
        f = line.split(None, 3)
        if len(f) == 4 and f[0].isdigit() and int(f[0]) in before and int(f[0]) in after:
            pid = int(f[0])
            cpu = 100 * max(0, after[pid] - before[pid]) / os.sysconf("SC_CLK_TCK") / max(0.1, took)
            res.append({"pid": pid, "user": f[1], "cpu": cpu, "mem": float(f[2]), "name": f[3]})
    return sorted(res, key=lambda r: -r["cpu"])[:n]


def end_process(pid):
    """SIGTERM a process. Returns (ok, message, needs_root)."""
    try:
        os.kill(int(pid), 15)
        return True, "", False
    except PermissionError:
        return False, "belongs to another user", True
    except ProcessLookupError:
        return True, "already gone", False
    except OSError as exc:
        return False, str(exc), False


class Sampler:
    def __init__(self):
        self.cpu_prev = _cpu_times()
        self.net_prev = (_net_bytes(), time.monotonic())

    def sample(self):
        cur = _cpu_times()
        cores = {}
        for name, (busy, total) in cur.items():
            pb, pt = self.cpu_prev.get(name, (busy, total))
            dt = total - pt
            cores[name] = 100.0 * (busy - pb) / dt if dt > 0 else 0.0
        self.cpu_prev = cur
        (rx, tx), now = _net_bytes(), time.monotonic()
        (prx, ptx), pnow = self.net_prev
        el = max(0.001, now - pnow)
        self.net_prev = ((rx, tx), now)
        return {
            "cpu": cores.get("cpu", 0.0),
            "cores": [cores[k] for k in sorted(cores, key=lambda k: int(k[3:]) if k[3:].isdigit() else -1) if k != "cpu"],
            "temp": cpu_temp(), "mem": memory(), "disk": disk(), "uptime": uptime(), "freq": cpu_freq(),
            "rx": max(0.0, (rx - prx) / el), "tx": max(0.0, (tx - ptx) / el),
            "load": os.getloadavg() if hasattr(os, "getloadavg") else None,
        }


def human_bytes(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


def human_duration(sec):
    if sec is None:
        return "?"
    sec = int(sec)
    d, h, m = sec // 86400, sec % 86400 // 3600, sec % 3600 // 60
    return (f"{d} d " if d else "") + (f"{h} h " if h or d else "") + f"{m} min"


class Backend:
    """The interface the Monitor page uses (preview.PreviewMonitor has the same one)."""

    def sampler(self):
        return Sampler()

    throttled = staticmethod(throttled)
    top_processes = staticmethod(top_processes)
    end_process = staticmethod(end_process)
