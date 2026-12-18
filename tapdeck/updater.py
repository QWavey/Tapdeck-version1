"""System update without a terminal:
   apt update && apt full-upgrade -y && apt autoremove -y && apt clean

Uses apt-get (apt's stable interface for scripts) with APT::Status-Fd so the progress
is machine-readable. Config-file questions keep your current file (--force-confold),
so nothing can stop and wait for input.
"""
import re
import time

STEPS = ["Refreshing package lists", "Upgrading packages", "Removing unused packages", "Cleaning the package cache"]

SCRIPT = r"""set -e
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
O="-o APT::Status-Fd=1 -o DPkg::Lock::Timeout=180 -o Dpkg::Use-Pty=0 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"
echo '@@STEP 1 4 Refreshing package lists'
apt-get $O update
echo '@@STEP 2 4 Upgrading packages'
apt-get $O -y full-upgrade
echo '@@STEP 3 4 Removing unused packages'
apt-get $O -y autoremove
echo '@@STEP 4 4 Cleaning the package cache'
apt-get $O clean
echo '@@DONE'
"""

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
        return STEPS[self.step - 1] if 1 <= self.step <= self.total else "Preparing"

    def feed(self, line):
        self.log.append(line)
        if len(self.log) > 600:
            del self.log[:100]
        if line.startswith("@@STEP "):
            parts = line.split(" ", 3)
            self.step = int(parts[1])
            self.step_pct = 0.0
            self.detail = parts[3] if len(parts) > 3 else ""
        elif line.startswith(("dlstatus:", "pmstatus:")):
            f = line.split(":", 3)
            if len(f) == 4:
                try:
                    self.step_pct = float(f[2])
                except ValueError:
                    pass
                self.detail = f[3]
        elif line.startswith("@@DONE"):
            pass
        else:
            m = SUMMARY_RE.search(line)
            if m:
                if self.step == 2:
                    self.upgraded = int(m.group(1)) + int(m.group(2))
                elif self.step == 3:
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
            return "Update failed"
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
