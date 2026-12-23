"""System update without a terminal:
   apt update && apt full-upgrade -y && apt autoremove -y && apt clean

Uses apt-get (apt's stable interface for scripts) with APT::Status-Fd so the progress
is machine-readable. Config-file questions keep your current file (--force-confold),
so nothing can stop and wait for input.

A failed step is not an error yet: the script repairs what went wrong (half-installed packages, damaged
downloads, full storage, file conflicts, a service that won't start, …) and tries again.
"""
import glob
import os
import re
import shlex
import threading
import time

STEPS = ["Refreshing package lists", "Upgrading packages", "Removing unused packages", "Cleaning the package cache"]

RUN_DIR = "/run/tapdeck"          # the running update: log (readable by you), pid, exit code
POLICY_FILE = "/usr/sbin/policy-rc.d"

# The toolbox every run shares. `try_apt LABEL CMD…` runs one apt step and, when it fails, works out why,
# repairs that and tries again (up to 4 times) before anything is called an error.
HEAL = r"""
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l APT_LISTCHANGES_FRONTEND=none UCF_FORCE_CONFFOLD=1
export LC_ALL=C.UTF-8 LANG=C.UTF-8
O="-o APT::Status-Fd=1 -o DPkg::Lock::Timeout=300 -o Acquire::Retries=3 -o Dpkg::Use-Pty=0 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"
D=${TAPDECK_RUN_DIR:-/run/tapdeck}
OUT="$D/step.out"
POLICY=${TAPDECK_POLICY:-/usr/sbin/policy-rc.d}     # (the variables are for the tests)
LISTS=${TAPDECK_LISTS:-/var/lib/apt/lists}
MADE_POLICY=
say() { echo "@@HEAL $*"; }
has() { grep -qiE "$1" "$OUT" 2>/dev/null; }
run() { "$@" 2>&1 | tee "$OUT"; return "${PIPESTATUS[0]}"; }
more() { "$@" 2>&1 | tee -a "$OUT"; return "${PIPESTATUS[0]}"; }
# packages dpkg has not finished: unpacked, half-configured, half-installed, waiting for triggers
broken() { dpkg-query -W -f='${db:Status-Abbrev}|${binary:Package}\n' 2>/dev/null | awk -F'|' 'substr($1,2,1) ~ /[UFHWt]/ || substr($1,3,1)=="R" {print $2}'; }
no_services() {   # let packages finish even when their service cannot start right now
    [ -e "$POLICY" ] && return
    # it says "no" only while this very run lives: after a power cut the file is left, but does nothing
    printf '#!/bin/sh\n# made by Tapdeck\ngrep -qa tapdeck-run /proc/%s/cmdline 2>/dev/null && exit 101\nexit 0\n' $$ > "$POLICY" &&
        chmod 755 "$POLICY" && MADE_POLICY=1
}
services_again() { [ -n "$MADE_POLICY" ] && rm -f "$POLICY"; MADE_POLICY=; }
trap services_again EXIT
online() { getent hosts http.kali.org >/dev/null 2>&1 || getent hosts deb.debian.org >/dev/null 2>&1; }
# The package lists are never deleted before new ones are there: without them apt finds "nothing to upgrade"
lists_aside() {
    mkdir -p "$LISTS.tapdeck" || return
    for f in "$LISTS"/*; do
        case "$f" in */lock|*/partial) ;; *) mv -f "$f" "$LISTS.tapdeck/" 2>/dev/null ;; esac
    done
    return 0
}
lists_back() {
    [ -d "$LISTS.tapdeck" ] || return 0
    for f in "$LISTS.tapdeck"/*; do [ -e "$f" ] && mv -f "$f" "$LISTS/" 2>/dev/null; done
    rm -rf "$LISTS.tapdeck"
}
# left over from a run that lost its power (only one run is active at a time)
grep -qs 'made by Tapdeck' "$POLICY" && rm -f "$POLICY"
lists_back

# apt-get update also ends with 0 when a server could not be reached and it kept the old lists: not a success
apt_update() {
    apt-get $O update 2>&1 | tee "$D/lists.out"
    set -- "${PIPESTATUS[0]}"
    [ "$1" = 0 ] && grep -qE '^(E: |W: Failed to fetch|W: Some index files failed)' "$D/lists.out" && return 100
    return "$1"
}
# Did only extra sources fail in the last apt_update? Kali's (or Debian's) own ones, also on a mirror, must work.
only_extra_failed() {
    grep -qE '^(Hit|Get):' "$D/lists.out" || return 1            # nothing at all answered
    grep -qiE '^E: (could not get lock|unable to (lock|acquire))|no space left|enough free space' "$D/lists.out" && return 1
    ! grep -E '^(E:|Err:|W: Failed to fetch|W: GPG error)' "$D/lists.out" |
        grep -qiE "[/.](kali\.org|kali\.download|debian\.org)([/:_ ']|$)|/kali/? |/kali/dists/"
}
refresh_lists() {
    try_apt apt_update && return 0
    set -- $?
    only_extra_failed || return "$1"
    echo "@@WARN One of your extra package sources does not answer; the others were updated."
}

heal() {   # $1 = attempt number; 1 = no use in trying again
    if has 'temporary failure resolving|could not resolve|connection timed out|connection failed|unable to connect|could not connect|network is unreachable'; then
        say "Waiting for the internet connection"
        for _ in 1 2 3 4 5 6 7 8 9 10; do online && break; sleep 5; done
        online || return 1
    fi
    if has 'could not get lock|unable to acquire the dpkg|is another process using it'; then
        say "Waiting for another installer to finish"
        sleep 20
    fi
    if has 'is not valid yet|not live until'; then          # apt itself, and sqv, its signature checker
        say "Setting the clock from the internet"
        timedatectl set-ntp true >/dev/null 2>&1; systemctl restart systemd-timesyncd >/dev/null 2>&1; sleep 12
    fi
    if has 'no space left on device|enough free space|disk quota exceeded'; then
        say "Storage is full: clearing downloaded packages${AUTOREMOVE:+, unused packages} and old logs"
        apt-get clean; journalctl --vacuum-size=40M >/dev/null 2>&1
        [ -n "${AUTOREMOVE:-}" ] && more apt-get $O -y autoremove >/dev/null      # only when you chose that
    fi
    bad=$(grep -iE 'unexpected end of file|corrupt|not a debian format|lzma error|unable to decompress|cannot access archive|unexpected size|dpkg-deb: error' "$OUT" 2>/dev/null | grep -oE '/var/cache/apt/archives/[^ :'"'"'"]+\.deb' | sort -u)
    # (a "broken pipe" only means that dpkg stopped reading, e.g. because of a file conflict: the download is fine)
    if [ -n "$bad" ] || grep -iE 'dpkg-deb: error|not a debian format archive|corrupted filesystem tarfile|unexpected end of file or stream' "$OUT" 2>/dev/null | grep -qvi 'broken pipe'; then
        say "A download was damaged: fetching it again"
        # only the damaged files; all of them when none is named, or when that did not help
        if [ -n "$bad" ] && [ "$1" -lt 2 ]; then echo "$bad" | xargs -r rm -f; else apt-get clean; fi
    fi
    if has 'hash sum mismatch|unexpected size|mirror sync in progress|404 +not found|failed to fetch|unable to fetch'; then
        say "The package lists are out of date: loading them again"
        rm -rf "$LISTS"/partial/*
        [ "$1" -ge 2 ] && online && lists_aside      # the finished downloads stay: on weak Wi-Fi they are precious
        if more apt_update >/dev/null || only_extra_failed; then
            rm -rf "$LISTS.tapdeck"
        else                           # the connection broke off: the old lists are better than none
            lists_back; sleep 10
        fi
    fi
    if has 'trying to overwrite'; then
        say "Two packages share a file: letting the newer one have it"
        extra="-o Dpkg::Options::=--force-overwrite"
    fi
    if [ "$1" -ge 2 ] && [ -n "$(broken)" ]; then no_services; fi
    if [ -n "$(broken)" ] || has 'dpkg was interrupted|dpkg --configure -a|dpkg returned an error code|errors were encountered'; then
        say "Finishing half-installed packages"
        more dpkg --force-confdef --force-confold --configure -a
    fi
    if [ -n "$(broken)$extra" ] || has 'unmet dependencies|fix-broken install|held broken packages|dpkg returned an error code'; then
        say "Repairing dependencies"
        more apt-get $O $extra -y -f install
    fi
    for pkg in $(broken); do
        say "Installing $pkg again"
        more apt-get $O $extra -y --reinstall install "$pkg" || more dpkg --force-confdef --force-confold --configure "$pkg"
    done
    [ -n "$(broken)" ] && more dpkg --force-confdef --force-confold --configure -a >/dev/null
    services_again
    if has "files list file for package '[^']+' is missing"; then
        for pkg in $(grep -oE "files list file for package '[^']+' is missing" "$OUT" | cut -d"'" -f2 | sort -u | head -20); do
            say "Installing $pkg again"
            apt-get $O -y --reinstall install "$pkg" >/dev/null 2>&1
        done
    fi
    return 0
}

try_apt() {   # try_apt CMD…: 0 = done (maybe after repairs), otherwise apt's exit code
    n=1; extra=                    # extra: options a repair found necessary, also for the next tries
    while :; do
        echo "@@TRY $n"
        run "$@" $extra; rc=$?
        [ "$rc" = 0 ] && return 0
        [ "$n" -ge 4 ] && return "$rc"
        [ "$1" = apt_update ] && [ "$n" -ge 2 ] && only_extra_failed && return "$rc"   # goes on without it
        heal "$n" || return "$rc"
        n=$((n + 1))
    done
}

# Everything else is up to date, only these packages refuse: that is a finished update with a note, not a failure
only_stuck() {
    stuck=$(broken | tr '\n' ' ')
    [ -n "$stuck" ] || return 1
    apt-get -s "$@" 2>/dev/null | grep -qE '^0 upgraded, 0 newly installed' || return 1
    echo "@@PARTIAL $stuck"
}
"""

# Sets SCOPE, the words before a command that take it out of the desktop's own group of processes: logging out
# ends everything in there, root's programs too. Tried out first, so that a systemd-run that does not work here
# can't stop anything from starting. (missing.py uses it as well.)
LEAVE_SESSION = r"""SD=${TAPDECK_SYSTEMD:-/run/systemd/system}     # (the variable is for the tests)
SCOPE="systemd-run --scope --quiet --collect --slice=system.slice --"
{ [ -d "$SD" ] && command -v systemd-run >/dev/null 2>&1 && $SCOPE true >/dev/null 2>&1 </dev/null; } || SCOPE="""

# Runs INNER on its own, detached from Tapdeck: closing, freezing or restarting Tapdeck (or switching to
# another app) can no longer stop dpkg halfway. Tapdeck only reads the log. A second start attaches to it.
DETACH = r"""D=__DIR__
mkdir -p "$D" && chmod 755 "$D" || exit 1
L="$D/update.log"
alive() { p=$(cat "$D/pid" 2>/dev/null) && [ -n "$p" ] && kill -0 "$p" 2>/dev/null && grep -qa tapdeck "/proc/$p/cmdline" 2>/dev/null; }
if ! alive; then
    rm -f "$D/rc" "$D/pid"
    cat > "$D/tapdeck-run.sh" <<'TAPDECK_INNER_END'
echo $$ > "$TAPDECK_RUN_DIR/pid"
finish() { rc=$?; services_again; echo "$rc" > "$TAPDECK_RUN_DIR/rc"; rm -f "$TAPDECK_RUN_DIR/pid" "$TAPDECK_RUN_DIR/step.out" "$TAPDECK_RUN_DIR/lists.out"; }
__INNER__
TAPDECK_INNER_END
    echo "__KIND__" > "$D/kind"
    : > "$L"; chmod 644 "$L" "$D/kind"
__LEAVE_SESSION__
    KEEP=
    [ -d "$SD" ] && command -v systemd-inhibit >/dev/null 2>&1 && \
        KEEP="systemd-inhibit --what=sleep:idle --who=Tapdeck --why=Updating --mode=block"
    TAPDECK_RUN_DIR="$D" setsid $SCOPE $KEEP bash "$D/tapdeck-run.sh" >> "$L" 2>&1 </dev/null &
    for _ in $(seq 150); do [ -s "$D/pid" ] || [ -s "$D/rc" ] && break; sleep 0.1; done
fi
P=$(cat "$D/pid" 2>/dev/null)
if [ -n "$P" ]; then tail -s 0.3 -n +1 -f --pid="$P" "$L"; else cat "$L"; fi
for _ in $(seq 30); do [ -s "$D/rc" ] && break; sleep 0.1; done
exit "$(cat "$D/rc" 2>/dev/null || echo 1)"
""".replace("__LEAVE_SESSION__", LEAVE_SESSION)


def detached(inner, kind="update", run_dir=RUN_DIR):
    """Wrap a root script so it keeps running without Tapdeck; its output is followed from a log file."""
    inner = HEAL.strip("\n") + "\ntrap finish EXIT\n" + inner.strip("\n")
    return DETACH.replace("__DIR__", run_dir).replace("__KIND__", kind).replace("__INNER__", inner)


def build_script(full=True, autoremove=True, clean=True, run_dir=RUN_DIR):
    """The update as a root script. Defaults = apt update && apt full-upgrade -y &&
    apt autoremove -y && apt clean. Every step repairs what it can and goes on."""
    mode = "full-upgrade" if full else "upgrade --with-new-pkgs"      # what `apt upgrade` does: new kernels come too
    steps = [("Refreshing package lists", "refresh_lists || exit $?     # apt-get update"),
             ("Upgrading packages" if full else "Upgrading packages (safe mode)",
              f"try_apt apt-get $O -y {mode} || {{ rc=$?; only_stuck {mode} || exit $rc; }}")]
    if autoremove:
        steps.append(("Removing unused packages",
                      'try_apt apt-get $O -y autoremove || { rc=$?; [ -n "$(broken)" ] || exit $rc; }'))
    if clean:
        steps.append(("Cleaning the package cache", "try_apt apt-get $O clean || exit $?"))
    body = "AUTOREMOVE=1\n" if autoremove else ""
    body += "".join(f"echo '@@STEP {i} {len(steps)} {label}'\n{cmd}\n" for i, (label, cmd) in enumerate(steps, 1))
    return detached(body + "echo '@@DONE'\nexit 0\n", "update", run_dir)


SCRIPT = build_script()

CHECK_SCRIPT = detached(r"""echo '@@STEP 1 1 Refreshing package lists'
refresh_lists || exit $?
echo '@@UPGRADABLE'
apt list --upgradable 2>/dev/null | tail -n +2
echo '@@DONE'
exit 0
""", "check")

REPAIR_SCRIPT = detached(r"""echo '@@STEP 1 2 Finishing interrupted installs'
run dpkg --force-confdef --force-confold --configure -a || heal 1
echo '@@STEP 2 2 Fixing broken dependencies'
try_apt apt-get $O -y -f install || { rc=$?; only_stuck -f install || exit $rc; }
echo '@@DONE'
exit 0
""", "repair")


def _alive(pid_file):
    """Is the script that wrote its number there still at work? (the number may belong to another program by now)"""
    try:
        with open(pid_file, encoding="ascii") as fh:
            pid = int(fh.read().strip())
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            return b"tapdeck" in fh.read()
    except (OSError, ValueError):
        return False


def running(run_dir=RUN_DIR):
    """The kind ('update', 'check', 'repair') of an update that is still running without Tapdeck, else None."""
    if not _alive(os.path.join(run_dir, "pid")):
        return None
    try:
        with open(os.path.join(run_dir, "kind"), encoding="utf-8") as fh:
            return fh.read().strip() or "update"
    except OSError:
        return None


def installing(run_dir=RUN_DIR):
    """Is an install of single programs (missing.SCRIPT) at work, also one from before Tapdeck was restarted?"""
    return _alive(os.path.join(run_dir, "install.pid"))


def follow(on_line, on_done, run_dir=RUN_DIR, stop=lambda: False):
    """Watch an update that is already running (no root needed): called after Tapdeck was restarted.
    on_line(text) and on_done(rc) are called from the watching thread."""
    def work():
        rc = 1
        try:
            with open(os.path.join(run_dir, "update.log"), encoding="utf-8", errors="replace") as fh:
                part = ""
                last_look = False
                while not stop():
                    chunk = fh.readline()
                    if chunk:
                        part += chunk
                        if part.endswith("\n"):
                            on_line(part.rstrip("\n"))
                            part = ""
                        continue
                    if last_look:
                        break
                    if running(run_dir) is None:
                        last_look = True          # ended: read what came in between, then stop
                    time.sleep(0.3)
            with open(os.path.join(run_dir, "rc"), encoding="ascii") as fh:
                rc = int(fh.read().strip() or 1)
        except (OSError, ValueError):
            pass
        if not stop():
            on_done(rc)
    threading.Thread(target=work, daemon=True).start()


def watch_command(run_dir=RUN_DIR):
    """For a terminal tab: shows a running update live. It only reads the log, so closing the tab stops nothing."""
    # the lines for the progress bar are left out, the others get plain words (as in pages_conn._log_line)
    words = (r"/^(dl|pm)status:|^@@(DONE|TRY 1$|PARTIAL|UPGRADABLE)/d; s/^@@STEP [0-9]+ [0-9]+ (.*)/== \1 ==/; "
             r"s/^@@HEAL /-- repairing: /; s/^@@TRY (.*)/-- trying again (\1 of 4)/; s/^@@WARN /-- /")
    return (f"cd {shlex.quote(run_dir)} || exit; for i in $(seq 50); do [ -s pid ] || [ -s rc ] && break; sleep 0.3; done; "
            "p=$(cat pid 2>/dev/null); { if [ -n \"$p\" ]; then tail -s 0.3 -n +1 -f --pid=\"$p\" update.log; "
            f"else cat update.log; fi; }} | sed -u -E {shlex.quote(words)}; echo '-- it has ended'")


UPGRADABLE_RE = re.compile(r"^(\S+?)/\S+\s+(\S+)\s+\S+(?:\s+\[upgradable from: ([^\]]+)\])?")


# (patterns, kind, plain-language explanation) for apt/dpkg failures, most specific first
APT_PROBLEMS = [
    (("temporary failure resolving", "could not resolve"), "offline",
     "No internet connection: the package servers could not be found. Connect to Wi-Fi and try again."),
    (("does the network require authentication",), "offline",
     "This network shows a login page instead of the internet. Log in to it first, then try again."),
    (("connection timed out", "connection failed", "unable to connect", "could not connect", "cannot initiate the connection",
      "connection refused", "connection reset", "network is unreachable", "no route to host"), "offline",
     "The package servers did not answer. The connection is slow or blocked; try again or use another network."),
    (("could not get lock", "unable to acquire the dpkg frontend lock", "is another process using it"), "lock",
     "Another installer is running (maybe automatic updates). Wait a few minutes, then try again."),
    (("dpkg was interrupted", "you must manually run 'sudo dpkg --configure -a'"), "repair",
     "An earlier install was interrupted. Use Advanced → Repair interrupted installs, then update again."),
    (("unmet dependencies", "held broken packages", "you might want to run 'apt --fix-broken install'"), "repair",
     "Some packages don't fit together right now. Use Advanced → Repair interrupted installs, or wait a day for the mirror to catch up."),
    (("no space left on device",), "disk",
     "The storage is full. Delete files you don't need, then try again."),
    (("is not valid yet", "not live until"), "clock",
     "The clock is wrong, so the package lists look like they come from the future. Connect to the internet so "
     "the time syncs, then try again."),
    (("expkeysig", "no_pubkey", "signatures were invalid", "is not signed", "sqv returned an error code",
      "signature verification failed", "needed to verify signature"), "key",
     "The repository's signing key is expired or missing. Install the current key (kali-archive-keyring) and "
     "try again."),
    (("hash sum mismatch", "file has unexpected size", "mirror sync in progress"), "mirror",
     "The download mirror is being updated right now. Try again in a few minutes."),
    (("404  not found", "404 not found", "failed to fetch"), "mirror",
     "Some files were missing on the mirror (lists out of date). Try again: the lists are refreshed first."),
    (("returned an error code", "errors were encountered while processing"), "repair",
     "A package could not finish installing, even after repairing. The rest of the system is fine."),
]


def explain(log):
    """(kind, text) for a failed apt run, or (None, None) when no known problem is found."""
    # only the last attempt counts: problems before it were repaired already
    tries = [i for i, l in enumerate(log) if l.startswith("@@TRY ")]
    text = "\n".join(log[tries[-1]:] if tries else log).lower()
    for pats, kind, msg in APT_PROBLEMS:
        if any(p in text for p in pats):
            return kind, msg
    return None, None


def stuck_packages(log):
    """Names from dpkg's "Errors were encountered while processing:" list (last one in the log)."""
    names, on = [], False
    for line in log:
        if line.lower().startswith("errors were encountered while processing"):
            names, on = [], True
        elif on and line.startswith(" ") and line.strip():
            n = line.strip().rsplit("/", 1)[-1]
            names.append(re.sub(r"_.*\.deb$", "", n))
        else:
            on = False
    return names


def parse_upgradable(lines):
    """[(package, new_version, old_version)] from `apt list --upgradable` lines."""
    res = []
    for line in lines:
        m = UPGRADABLE_RE.match(line.strip())
        if m:
            res.append((m.group(1), m.group(2), m.group(3) or ""))
    return res


def new_kernel(files="/lib/modules/*/modules.builtin", booted=None):
    """Was a kernel installed since the device started? (By the time its files were put there. Not by its version:
    a device can stay on an older kernel on purpose.)"""
    try:
        if booted is None:
            booted = time.time() - time.clock_gettime(time.CLOCK_BOOTTIME)
        return any(os.stat(f).st_ctime > booted for f in glob.glob(files))
    except (OSError, AttributeError):            # (AttributeError: Windows, for the tests)
        return False


def reboot_required():
    # the file is written by other packages, and a plain Kali has none of them: look for a new kernel as well
    return os.path.exists("/var/run/reboot-required") or new_kernel()


SUMMARY_RE = re.compile(r"(\d+) upgraded, (\d+) newly installed, (\d+) to remove(?: and (\d+) not upgraded)?")


class UpdateJob:
    """Holds the state of one run. feed(line) parses output; the page reads the fields."""

    def __init__(self):
        self.state = "running"      # running | done | failed
        self.raw_detail = ""
        self.problem = None         # failed: "offline", "lock", "repair", "disk", "clock", "key", "mirror"
        self.step = 0
        self.total = len(STEPS)
        self.step_pct = 0.0
        self.detail = "Starting…"
        self.log = []
        self.upgraded = None
        self.removed = None
        self.held = 0              # updates apt left out in its last try
        self.started = time.time()
        self.labels = {}
        self.kind = "update"       # update | check | repair
        self.upgradable = None     # for check runs: [(pkg, new, old)]
        self._collect = False
        self.finished = None
        self.listeners = []
        self.healing = None        # what is being repaired right now (None: nothing)
        self.repairs = []          # everything that was repaired during this run
        self.partial = []          # packages that could not be finished although the update went through
        self.warning = ""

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
            self.healing = None
            self.detail = parts[3] if len(parts) > 3 else ""
            self.labels[self.step] = self.detail
        elif line.startswith("@@TRY "):
            self.healing = None
        elif line.startswith("@@HEAL "):
            self.healing = line[7:].strip()
            if self.healing not in self.repairs:
                self.repairs.append(self.healing)
            self.detail = self.healing
        elif line.startswith("@@PARTIAL"):
            self.partial = line.split()[1:]
        elif line.startswith("@@WARN "):
            self.warning = line[7:].strip()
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
                # the first try names everything, later ones only what is left: the largest number counts
                if label.startswith("Upgrading"):
                    self.upgraded = max(self.upgraded or 0, int(m.group(1)) + int(m.group(2)))
                    self.held = int(m.group(4) or 0)
                elif label.startswith("Removing"):
                    self.removed = max(self.removed or 0, int(m.group(3)))
            elif line.strip() and not line.startswith(("Reading", "Building", "Hit:", "Get:", "Ign:")):
                self.detail = line.strip()[:120]
        self._notify()

    def finish(self, rc, when=None):
        """when: the time it ended, for a run that ended while Tapdeck was closed."""
        self.state = "done" if rc == 0 else "failed"
        self.finished = when or time.time()
        if rc != 0:
            errs = [l for l in self.log if l.startswith(("E:", "W:", "dpkg:")) or "error" in l.lower()]
            raw = (errs[-1] if errs else (self.log[-1] if self.log else f"exit code {rc}"))[:160]
            self.problem, nice = explain(self.log)
            self.raw_detail = raw
            self.detail = nice or raw
            names = stuck_packages(self.log)
            if self.problem == "repair" and names:
                self.detail += " Stuck: " + ", ".join(names[:4]) + ("…" if len(names) > 4 else "")
        self._notify()

    def summary(self):
        if self.state == "failed":
            return {"check": "Check failed", "repair": "Repair failed"}.get(self.kind, "Update failed")
        if self.kind == "check":
            n = len(self.upgradable or [])
            return "Everything is up to date" if n == 0 else f"{n} update{'s' if n != 1 else ''} available"
        if self.partial:
            return ("Repaired" if self.kind == "repair" else "Updated") + \
                f", but {len(self.partial)} package{'s' if len(self.partial) != 1 else ''} could not be finished"
        if self.kind == "repair":
            return "Package system repaired"
        parts = []
        if self.upgraded is not None:
            parts.append("nothing to upgrade" if self.upgraded == 0 else f"{self.upgraded} packages upgraded")
        if self.removed:
            parts.append(f"{self.removed} removed")
        return "Up to date" + (" · " + ", ".join(parts) if parts else "")

    def notes(self):
        """Extra lines for the result card: what was repaired, what is still open."""
        res = []
        if self.partial:
            res.append("Not finished: " + ", ".join(self.partial[:5]) + ("…" if len(self.partial) > 5 else "") +
                       ". Everything else is up to date; the next update tries again.")
        if self.held and self.state == "done" and not self.partial:
            res.append(f"{self.held} update{'s' if self.held != 1 else ''} held back: not installable right now "
                       "without removing or changing other packages.")
        if self.warning:
            res.append(self.warning)
        if self.repairs and self.state == "done":
            res.append("Repaired on the way: " + "; ".join(r[0].lower() + r[1:] for r in self.repairs[:3]) +
                       ("…" if len(self.repairs) > 3 else "") + ".")
        return res

    def _notify(self):
        for fn in list(self.listeners):
            try:
                fn()
            except Exception:
                self.listeners.remove(fn)
