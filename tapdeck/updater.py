"""System update without a terminal:
   apt update && apt full-upgrade -y && apt autoremove -y && apt clean

Uses apt-get (apt's stable interface for scripts) with APT::Status-Fd so the progress
is machine-readable. Config-file questions keep your current file (--force-confold),
so nothing can stop and wait for input.
"""
import re
import time

STEPS = ["Refreshing package lists", "Upgrading packages", "Removing unused packages", "Cleaning the package cache"]

HEAD = r"""set -e
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
O="-o APT::Status-Fd=1 -o DPkg::Lock::Timeout=180 -o Dpkg::Use-Pty=0 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"
"""


def build_script(full=True, autoremove=True, clean=True):
    """The update as a root script. Defaults = apt update && apt full-upgrade -y &&
    apt autoremove -y && apt clean."""
    steps = [("Refreshing package lists", "apt-get $O update"),
             ("Upgrading packages" if full else "Upgrading packages (safe mode)",
              "apt-get $O -y full-upgrade" if full else "apt-get $O -y upgrade")]
    if autoremove:
        steps.append(("Removing unused packages", "apt-get $O -y autoremove"))
    if clean:
        steps.append(("Cleaning the package cache", "apt-get $O clean"))
    body = "".join(f"echo '@@STEP {i} {len(steps)} {label}'\n{cmd}\n" for i, (label, cmd) in enumerate(steps, 1))
    return HEAD + body + "echo '@@DONE'\n"


SCRIPT = build_script()

CHECK_SCRIPT = HEAD + r"""echo '@@STEP 1 1 Refreshing package lists'
apt-get $O update
echo '@@UPGRADABLE'
apt list --upgradable 2>/dev/null | tail -n +2
echo '@@DONE'
"""

REPAIR_SCRIPT = HEAD + r"""echo '@@STEP 1 2 Finishing interrupted installs'
dpkg --configure -a
echo '@@STEP 2 2 Fixing broken dependencies'
apt-get $O -y -f install
echo '@@DONE'
"""

UPGRADABLE_RE = re.compile(r"^(\S+?)/\S+\s+(\S+)\s+\S+(?:\s+\[upgradable from: ([^\]]+)\])?")


def parse_upgradable(lines):
    """[(package, new_version, old_version)] from `apt list --upgradable` lines."""
    res = []
    for line in lines:
        m = UPGRADABLE_RE.match(line.strip())
        if m:
            res.append((m.group(1), m.group(2), m.group(3) or ""))
    return res


def reboot_required():
    import os
    return os.path.exists("/var/run/reboot-required")

SUMMARY_RE = re.compile(r"(\d+) upgraded, (\d+) newly installed, (\d+) to remove")


class UpdateJob:
    """Holds the state of one run. feed(line) parses output; the page reads the fields."""

    def __init__(self):
        self.state = "running"      # running | done | failed
        self.step = 0
        self.total = len(STEPS)
        self.step_pct = 0.0
        self.detail = "Starting…"
        self.log = []
        self.upgraded = None
        self.removed = None
        self.started = time.time()
        self.labels = {}
        self.kind = "update"       # update | check | repair
        self.upgradable = None     # for check runs: [(pkg, new, old)]
        self._collect = False
        self.finished = None
        self.listeners = []

    @property
    def progress(self):
        if self.state == "done":
            return 1.0
        if self.step == 0:
            return 0.0
        return min(1.0, ((self.step - 1) + self.step_pct / 100.0) / self.total)

    @property
    def step_label(self):
        return self.labels.get(self.step, "Preparing")

    def feed(self, line):
        self.log.append(line)
        if len(self.log) > 600:
            del self.log[:100]
        if line.startswith("@@UPGRADABLE"):
            self._collect = True
            self.upgradable = []
        elif line.startswith("@@STEP "):
            parts = line.split(" ", 3)
            self.step = int(parts[1])
            self.total = int(parts[2])
            self.step_pct = 0.0
            self.detail = parts[3] if len(parts) > 3 else ""
            self.labels[self.step] = self.detail
        elif self._collect and not line.startswith("@@"):
            self.upgradable.extend(parse_upgradable([line]))
        elif line.startswith(("dlstatus:", "pmstatus:")):
            f = line.split(":", 3)
            if len(f) == 4:
                try:
                    self.step_pct = float(f[2])
                except ValueError:
                    pass
                self.detail = f[3]
        elif line.startswith("@@DONE"):
            self._collect = False
        else:
            m = SUMMARY_RE.search(line)
            if m:
                label = self.labels.get(self.step, "")
                if label.startswith("Upgrading"):
                    self.upgraded = int(m.group(1)) + int(m.group(2))
                elif label.startswith("Removing"):
                    self.removed = int(m.group(3))
            elif line.strip() and not line.startswith(("Reading", "Building", "Hit:", "Get:", "Ign:")):
                self.detail = line.strip()[:120]
        self._notify()

    def finish(self, rc):
        self.state = "done" if rc == 0 else "failed"
        self.finished = time.time()
        if rc != 0:
            errs = [l for l in self.log if l.startswith(("E:", "W:", "dpkg:")) or "error" in l.lower()]
            self.detail = (errs[-1] if errs else (self.log[-1] if self.log else f"exit code {rc}"))[:160]
        self._notify()

    def summary(self):
        if self.state == "failed":
            return {"check": "Check failed", "repair": "Repair failed"}.get(self.kind, "Update failed")
        if self.kind == "check":
            n = len(self.upgradable or [])
            return "Everything is up to date" if n == 0 else f"{n} update{'s' if n != 1 else ''} available"
        if self.kind == "repair":
            return "Package system repaired"
        parts = []
        if self.upgraded is not None:
            parts.append("nothing to upgrade" if self.upgraded == 0 else f"{self.upgraded} packages upgraded")
        if self.removed:
            parts.append(f"{self.removed} removed")
        return "Up to date" + (" · " + ", ".join(parts) if parts else "")

    def _notify(self):
        for fn in list(self.listeners):
            try:
                fn()
            except Exception:
                self.listeners.remove(fn)
