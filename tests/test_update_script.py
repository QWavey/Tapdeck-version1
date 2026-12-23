"""The update's root script with fake apt-get/dpkg programs: what it says when the internet, a mirror or an
extra package source fails, and that it never loses the package lists. (The real thing: test_heal_root.py)"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import updater  # noqa: E402

BASH = "/bin/bash" if os.name == "posix" else r"C:\Program Files\Git\bin\bash.exe"
KALI = "http://http.kali.org/kali"
OFFLINE = (f"Err:1 {KALI} kali-rolling InRelease\n  Temporary failure resolving 'http.kali.org'\n"
           f"W: Failed to fetch {KALI}/dists/kali-rolling/InRelease  Temporary failure resolving 'http.kali.org'\n"
           "W: Some index files failed to download. They have been ignored, or old ones used instead.")
NO_FILE = f"E: Failed to fetch {KALI}/pool/main/a/a_2_arm64.deb  404  Not Found"
GOOD = f"Hit:1 {KALI} kali-rolling InRelease"
SQV = (f"W: Failed to fetch {KALI}/dists/kali-rolling/InRelease  Sub-process /usr/bin/sqv returned an error code (1), error "
       "message is: Missing key 827C8569F2518CC677FECA1AED65462EC8D5E4C5, which is needed to verify signature.\n"
       "W: Some index files failed to download. They have been ignored, or old ones used instead.")
NOTHING = "0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded."

# Each call takes the next answer for its command ("update.1", "update.2", … then the last one again): the
# first line is the exit code, the rest is what it prints. Fake programs are shell functions, and only use
# what bash has built in: starting a program costs seconds on a busy Windows PC.
APT = r"""
    local a cmd= n=0 text rc
    for a in "$@"; do case "$a" in update|upgrade|full-upgrade|autoremove|clean|install) cmd=$a; break ;; esac; done
    echo "$cmd" >> "$FAKE/calls"
    while read -r a; do [ "$a" = "$cmd" ] && n=$((n + 1)); done < "$FAKE/calls"
    case "$cmd" in *upgrade) echo "$TAPDECK_LISTS"/* > "$FAKE/lists-at-upgrade" ;; esac
    while [ "$n" -gt 1 ] && [ ! -f "$FAKE/$cmd.$n" ]; do n=$((n - 1)); done
    [ -f "$FAKE/$cmd.$n" ] || return 0
    { read -r rc; IFS= read -r -d '' text; } < "$FAKE/$cmd.$n"
    printf %s "$text"
    [ "$cmd$rc" = update0 ] && [[ "$text" != *"W: Failed"* ]] && echo new > "$TAPDECK_LISTS/kali_Packages"
    return "$rc"
"""


SLOW = os.name != "posix" and not os.environ.get("TAPDECK_SLOW_TESTS")


class Case(unittest.TestCase):
    def setUp(self):
        if SLOW or not os.path.exists(BASH):
            self.skipTest("minutes per test in Git Bash: set TAPDECK_SLOW_TESTS=1 to run them")
        self.dir = tempfile.mkdtemp(prefix="tapdeck-apt-").replace("\\", "/")
        self.addCleanup(shutil.rmtree, self.dir, True)
        for d in ("run", "fake", "lists/partial"):
            os.makedirs(f"{self.dir}/{d}")
        self.put("lists/kali_Packages", "old\n")
        self.put("lists/lock", "")
        self.put("fake/online", "")
        self.tool("apt-get", APT)
        self.tool("apt", "echo Listing...; echo 'a/kali-rolling 2 arm64 [upgradable from: 1]'")
        self.tool("getent", '[ -e "$FAKE/online" ]')
        for name in ("sleep", "dpkg", "dpkg-query", "journalctl", "timedatectl", "systemctl"):
            self.tool(name, "return 0")

    def put(self, path, text):
        with open(f"{self.dir}/{path}", "w", encoding="utf-8", newline="") as fh:
            fh.write(text)

    def tool(self, name, text):
        with open(self.dir + "/fakes.sh", "a", encoding="utf-8", newline="") as fh:
            fh.write(f"{name}() {{\n{text}\n}}\n")

    def read(self, path):
        with open(f"{self.dir}/{path}", encoding="utf-8") as fh:
            return fh.read()

    def answer(self, cmd, *answers):
        for i, (rc, text) in enumerate(answers, 1):
            self.put(f"fake/{cmd}.{i}", f"{rc}\n{text}\n")

    def run_script(self, script, kind="update"):
        """Runs what DETACH would start in the background; returns the finished job."""
        inner = script.split("<<'TAPDECK_INNER_END'\n", 1)[1].split("\nTAPDECK_INNER_END\n", 1)[0]
        self.put("run/tapdeck-run.sh", inner + "\n")
        env = dict(os.environ, FAKE=self.dir + "/fake", TAPDECK_RUN_DIR=self.dir + "/run",
                   TAPDECK_LISTS=self.dir + "/lists", TAPDECK_POLICY=self.dir + "/policy-rc.d", BASH_ENV=self.dir + "/fakes.sh")
        r = subprocess.run([BASH, self.dir + "/run/tapdeck-run.sh"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", env=env)
        job = updater.UpdateJob()
        job.kind = kind
        for line in r.stdout.splitlines():
            job.feed(line)
        job.finish(r.returncode)
        self.out = r.stdout
        self.assertFalse(os.path.exists(self.dir + "/lists.tapdeck"), "no second set of lists stays behind")
        return job

    def calls(self, cmd):
        return self.read("fake/calls").split().count(cmd)


class OfflineTests(Case):
    def test_check_without_internet_is_not_up_to_date(self):
        os.unlink(self.dir + "/fake/online")
        self.answer("update", (0, OFFLINE))                # apt-get really ends with 0 here
        job = self.run_script(updater.CHECK_SCRIPT, "check")
        self.assertEqual((job.state, job.problem, job.summary()), ("failed", "offline", "Check failed"), self.out)
        self.assertIsNone(job.upgradable)
        self.assertEqual(self.read("lists/kali_Packages"), "old\n")

    def test_update_with_an_unreachable_server(self):
        self.answer("update", (0, f"Err:1 {KALI} kali-rolling InRelease\n  Could not connect to http.kali.org:80 (1.2.3.4). - "
                                  f"connect (111: Connection refused)\nW: Failed to fetch {KALI}/dists/kali-rolling/InRelease  "
                                  "Could not connect to http.kali.org:80 (1.2.3.4). - connect (111: Connection refused)"))
        job = self.run_script(updater.SCRIPT)
        self.assertEqual((job.state, job.problem), ("failed", "offline"), self.out)
        self.assertEqual(self.calls("full-upgrade"), 0)
        self.assertEqual(self.read("lists/kali_Packages"), "old\n")

    def test_connection_lost_while_downloading(self):
        self.answer("update", (0, GOOD), (0, OFFLINE))
        self.answer("full-upgrade", (100, NO_FILE), (100, NO_FILE.replace("404  Not Found", "Temporary failure resolving")),
                    (100, NO_FILE), (0, NOTHING))
        os.unlink(self.dir + "/fake/online")
        job = self.run_script(updater.SCRIPT)
        self.assertEqual((job.state, job.problem), ("failed", "offline"), self.out)
        self.assertIn("kali_Packages", self.read("fake/lists-at-upgrade"))

    def test_lists_come_back_when_the_new_ones_do_not_load(self):
        self.answer("update", (0, GOOD), (0, OFFLINE))
        self.answer("full-upgrade", (100, NO_FILE))
        job = self.run_script(updater.SCRIPT)
        self.assertEqual(job.state, "failed", self.out)
        self.assertEqual(self.calls("full-upgrade"), 4)
        self.assertIn("kali_Packages", self.read("fake/lists-at-upgrade"))
        self.assertEqual(self.read("lists/kali_Packages"), "new\n")        # from the first step, not lost since

    def test_outdated_lists_are_loaded_again(self):
        self.answer("update", (0, GOOD))
        self.answer("full-upgrade", (100, NO_FILE), (100, NO_FILE), (0, "3 upgraded, 0 newly installed, 0 to remove"))
        job = self.run_script(updater.SCRIPT)
        self.assertEqual((job.state, job.upgraded), ("done", 3), self.out)

    def test_lists_left_aside_by_a_power_cut(self):
        os.makedirs(self.dir + "/lists.tapdeck")
        os.replace(self.dir + "/lists/kali_Packages", self.dir + "/lists.tapdeck/kali_Packages")
        self.run_script(updater.REPAIR_SCRIPT, "repair")
        self.assertEqual(self.read("lists/kali_Packages"), "old\n")


class ExtraSourceTests(Case):
    GONE = (f"{GOOD}\nErr:2 https://extra.example/deb stable Release\n  404  Not Found\n"
            "E: The repository 'https://extra.example/deb stable Release' does not have a Release file.")
    DEAD = (f"{GOOD}\nErr:2 https://extra.example/deb stable InRelease\n  Could not resolve 'extra.example'\n"
            "W: http://http.kali.org/kali/dists/kali-rolling/InRelease: Key is stored in legacy trusted.gpg keyring\n"
            "W: Failed to fetch https://extra.example/deb/dists/stable/InRelease  Could not resolve 'extra.example'\n"
            "W: Some index files failed to download. They have been ignored, or old ones used instead.")

    def test_check_and_update_go_on(self):
        for rc, text in ((100, self.GONE), (0, self.DEAD)):
            for script, kind in ((updater.CHECK_SCRIPT, "check"), (updater.SCRIPT, "update")):
                with self.subTest(kind=kind, rc=rc):
                    self.put("fake/calls", "")
                    self.answer("update", (rc, text))
                    self.answer("full-upgrade", (0, "1 upgraded, 0 newly installed, 0 to remove"))
                    job = self.run_script(script, kind)
                    self.assertEqual(job.state, "done", self.out)
                    self.assertIn("extra package sources", job.warning)
                    self.assertEqual(len(job.upgradable) if kind == "check" else job.upgraded, 1)

    def test_kali_itself_must_work(self):
        for url in ("http://ftp.example.org/kali", "https://kali.download/kali"):       # mirrors count as Kali
            with self.subTest(url):
                self.put("fake/calls", "")
                self.answer("update", (100, f"Hit:1 https://extra.example/deb stable InRelease\nE: Failed to fetch "
                                            f"{url}/dists/kali-rolling/main/binary-arm64/Packages.xz  Hash Sum mismatch"))
                job = self.run_script(updater.CHECK_SCRIPT, "check")
                self.assertEqual((job.state, job.problem), ("failed", "mirror"), self.out)

    def test_nothing_answered_or_sources_unreadable(self):
        self.answer("update", (100, "E: Malformed entry 1 in list file /etc/apt/sources.list.d/x.list (URI)\n"
                                    "E: The list of sources could not be read."))
        self.assertEqual(self.run_script(updater.CHECK_SCRIPT, "check").state, "failed", self.out)


class RepairTests(Case):
    FULL = "E: You don't have enough free space in /var/cache/apt/archives/."

    def test_full_disk_removes_packages_only_when_wanted(self):
        self.answer("update", (0, GOOD))
        self.answer("full-upgrade", (100, self.FULL), (0, NOTHING))
        job = self.run_script(updater.build_script(autoremove=False))
        self.assertEqual((job.state, self.calls("autoremove")), ("done", 0), self.out)
        self.put("fake/calls", "")
        job = self.run_script(updater.build_script(autoremove=True))
        self.assertEqual((job.state, self.calls("autoremove")), ("done", 2), self.out)       # repair and its own step
        self.assertIn("unused packages", job.repairs[0])

    def test_service_block_ends_with_the_repair(self):
        self.answer("update", (0, GOOD))
        self.answer("full-upgrade", (100, "E: Sub-process /usr/bin/dpkg returned an error code (1)"))
        # a package that never gets ready; dpkg asks the policy the way its scripts do
        self.tool("dpkg-query", "echo 'iF |td-bad'")
        self.tool("dpkg", '[ -e "$TAPDECK_POLICY" ] || return 1\nsh "$TAPDECK_POLICY" td start\n'
                          'echo "policy says $?"\ncp "$TAPDECK_POLICY" "$FAKE/kept"\nreturn 1')
        self.run_script(updater.SCRIPT)
        self.assertIn("policy says 101", self.out)
        self.assertFalse(os.path.exists(self.dir + "/policy-rc.d"))
        # the power goes off: the file is left, but says yes, and the next run removes it
        shutil.copy(self.dir + "/fake/kept", self.dir + "/policy-rc.d")
        self.assertEqual(subprocess.run([BASH, self.dir + "/policy-rc.d"]).returncode, 0)
        self.tool("dpkg-query", "return 0")
        self.run_script(updater.CHECK_SCRIPT, "check")
        self.assertFalse(os.path.exists(self.dir + "/policy-rc.d"))

    def test_somebody_elses_policy_stays(self):
        self.put("policy-rc.d", "#!/bin/sh\nexit 101\n")
        self.run_script(updater.CHECK_SCRIPT, "check")
        self.assertEqual(self.read("policy-rc.d"), "#!/bin/sh\nexit 101\n")


    def test_finished_downloads_are_kept_on_weak_wifi(self):
        self.answer("update", (0, GOOD))
        self.answer("full-upgrade", (100, NO_FILE))
        job = self.run_script(updater.build_script(clean=False))
        self.assertEqual((job.state, self.calls("full-upgrade"), self.calls("clean")), ("failed", 4, 0), self.out)

    def test_file_conflict_is_not_a_damaged_download(self):
        self.answer("update", (0, GOOD))
        self.answer("full-upgrade", (100, "dpkg: error processing archive /var/cache/apt/archives/b_2_all.deb (--unpack):\n"
                                          " trying to overwrite '/usr/share/x', which is also in package a 1\n"
                                          "dpkg-deb: error: paste subprocess was killed by signal (Broken pipe)"), (0, NOTHING))
        job = self.run_script(updater.build_script(clean=False))
        self.assertEqual((job.state, self.calls("clean")), ("done", 0), self.out)
        self.assertNotIn("damaged", " ".join(job.repairs))
        self.put("fake/calls", "")
        self.answer("full-upgrade", (100, "dpkg-deb: error: archive has premature member"), (0, NOTHING))
        self.run_script(updater.build_script(clean=False))
        self.assertEqual(self.calls("clean"), 1, self.out)

    def test_signature_problem_does_not_start_a_package_repair(self):
        self.answer("update", (0, f"{GOOD}\n{SQV}"))
        job = self.run_script(updater.CHECK_SCRIPT, "check")
        self.assertEqual((job.state, job.problem, self.calls("install")), ("failed", "key", 0), self.out)
        self.assertNotIn("Repairing dependencies", job.repairs)


@unittest.skipUnless(os.name == "posix", "needs setsid and /proc")
class DetachTests(unittest.TestCase):
    """The whole script with stand-ins for systemd's programs in PATH."""
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="tapdeck-detach-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        for name in ("systemd-inhibit", "systemd-run"):     # notes its options, then becomes the command
            self.tool(name, f'echo "{name} $*" >> "$FAKE/calls"\nwhile [ "${{1#--}}" != "$1" ]; do shift; done\nexec "$@"')

    def tool(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w") as fh:
            fh.write("#!/bin/bash\n" + text + "\n")
        os.chmod(path, 0o755)

    def run_it(self):
        env = dict(os.environ, FAKE=self.dir, TAPDECK_SYSTEMD=self.dir, PATH=self.dir + ":" + os.environ["PATH"],
                   TAPDECK_POLICY=self.dir + "/policy", TAPDECK_LISTS=self.dir + "/lists")
        script = updater.detached("echo hello\nexit 7\n", "update", self.dir + "/run")
        r = subprocess.run([BASH, "-c", script], capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual((r.stdout, r.returncode), ("hello\n", 7), r.stderr)
        self.assertIsNone(updater.running(self.dir + "/run"))
        done = []
        updater.follow(lambda line: None, done.append, self.dir + "/run")       # what a restarted Tapdeck sees
        for _ in range(100):
            if done:
                break
            time.sleep(0.1)
        self.assertEqual(done, [7])

    def test_runs_outside_of_the_desktops_session(self):
        self.run_it()
        with open(self.dir + "/calls") as fh:
            probe, run = [line for line in fh if line.startswith("systemd-run")]
        self.assertIn("--scope", probe)
        self.assertRegex(run, r"--slice=system\.slice -- systemd-inhibit .*tapdeck-run\.sh")

    def test_starts_without_a_working_systemd_run(self):
        self.tool("systemd-run", "exit 1")
        self.run_it()


class ParserTests(unittest.TestCase):
    def test_signature_errors_of_sqv(self):
        self.assertEqual(updater.explain(SQV.splitlines())[0], "key")
        late = SQV.replace("Missing key 827C8569F2518CC677FECA1AED65462EC8D5E4C5", "Verifying signature: Not live until 2026-01-01")
        self.assertEqual(updater.explain(late.splitlines())[0], "clock")
        self.assertEqual(updater.explain(["E: Sub-process /usr/bin/dpkg returned an error code (1)"])[0], "repair")

    def job(self, *lines):
        j = updater.UpdateJob()
        for line in lines:
            j.feed(line)
        return j

    def test_counts_the_whole_upgrade_not_the_last_try(self):
        j = self.job("@@STEP 1 2 Upgrading packages", "50 upgraded, 2 newly installed, 0 to remove and 0 not upgraded.",
                     "@@HEAL x", "@@TRY 2", NOTHING, "@@STEP 2 2 Removing unused packages",
                     "0 upgraded, 0 newly installed, 3 to remove and 0 not upgraded.", NOTHING)
        j.finish(0)
        self.assertEqual(j.summary(), "Up to date · 52 packages upgraded, 3 removed")
        self.assertNotIn("held back", " ".join(j.notes()))

    def test_says_what_was_held_back(self):
        j = self.job("@@STEP 1 1 Upgrading packages (safe mode)", "0 upgraded, 0 newly installed, 0 to remove and 57 not upgraded.")
        j.finish(0)
        self.assertIn("57 updates held back", " ".join(j.notes()))

    def test_safe_mode_is_like_apt_upgrade(self):
        safe = updater.build_script(full=False)
        self.assertIn("-y upgrade --with-new-pkgs ||", safe)
        self.assertIn("only_stuck upgrade --with-new-pkgs ||", safe)

    def test_end_time_of_a_run_that_ended_without_tapdeck(self):
        j = self.job()
        j.finish(0, 1000.5)
        self.assertEqual(j.finished, 1000.5)
        j.finish(0)
        self.assertAlmostEqual(j.finished, time.time(), delta=5)


class RebootTests(unittest.TestCase):
    def test_a_kernel_installed_since_the_start(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("6.12.34+rpt", "6.18.2+rpt"):
                os.mkdir(f"{d}/{name}")
                open(f"{d}/{name}/modules.builtin", "w").close()
            os.utime(f"{d}/6.18.2+rpt/modules.builtin", (1, 1))      # dpkg keeps the package's own date
            files = d + "/*/modules.builtin"
            self.assertTrue(updater.new_kernel(files, time.time() - 60))
            self.assertFalse(updater.new_kernel(files, time.time() + 60))
        self.assertFalse(updater.new_kernel(files, 0), "no kernel there")


class SyntaxTests(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(BASH), "no bash")
    def test_bash_accepts_every_script(self):
        from tapdeck.missing import install_script
        from tapdeck.pages_conn import KEY_SCRIPT
        for script in (install_script(["john"]), updater.SCRIPT, updater.CHECK_SCRIPT, updater.REPAIR_SCRIPT, KEY_SCRIPT,
                       updater.SCRIPT.split("<<'TAPDECK_INNER_END'\n", 1)[1].split("\nTAPDECK_INNER_END\n", 1)[0]):
            r = subprocess.run([BASH, "-n"], input=script.encode(), capture_output=True)
            self.assertEqual((r.returncode, r.stderr), (0, b""))

    def test_login_page_and_refused_connection_are_no_internet(self):
        for text in ("E: Failed to fetch http://x/InRelease  Clearsigned file isn't valid, got 'NOSPLIT' (does the network "
                     "require authentication?)", "Could not connect to x:80 (1.2.3.4). - connect (111: Connection refused)",
                     "Cannot initiate the connection to x:80 (2a01::1). - connect (101: Network is unreachable)"):
            self.assertEqual(updater.explain([text])[0], "offline", text)


if __name__ == "__main__":
    unittest.main()
