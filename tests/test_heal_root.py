"""Breaks a real dpkg/apt on purpose and checks that the update repairs it and carries on.

Only for a throw-away container (needs root and TAPDECK_ROOT_TESTS=1): it installs and breaks packages.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tapdeck import updater  # noqa: E402

OK = os.environ.get("TAPDECK_ROOT_TESTS") == "1" and hasattr(os, "geteuid") and os.geteuid() == 0


def sh(cmd, **kw):
    return subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, **kw)


@unittest.skipUnless(OK, "only in a throw-away container")
class HealTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = tempfile.mkdtemp(prefix="tdrepo")
        os.chmod(cls.repo, 0o755)
        cls.saved = tempfile.mkdtemp(prefix="tdsources")
        if os.path.exists(updater.POLICY_FILE):        # container images bring their own
            os.unlink(updater.POLICY_FILE)
        for f in ("/etc/apt/sources.list", "/etc/apt/sources.list.d"):
            if os.path.exists(f):
                shutil.move(f, cls.saved)
        os.makedirs("/etc/apt/sources.list.d", exist_ok=True)
        with open("/etc/apt/sources.list", "w") as fh:
            fh.write(f"deb [trusted=yes] file:{cls.repo} ./\n")

    @classmethod
    def tearDownClass(cls):
        sh("dpkg -l 'td-*' | awk '/^[a-z]/{print $2}' | xargs -r dpkg --purge --force-all")
        shutil.rmtree("/etc/apt/sources.list.d", ignore_errors=True)
        os.unlink("/etc/apt/sources.list")
        for f in os.listdir(cls.saved):
            shutil.move(os.path.join(cls.saved, f), "/etc/apt/")
        shutil.rmtree(cls.repo)

    def deb(self, name, version, postinst="", files=(), depends=""):
        d = tempfile.mkdtemp()
        os.makedirs(d + "/DEBIAN")
        os.chmod(d + "/DEBIAN", 0o755)
        with open(d + "/DEBIAN/control", "w") as fh:
            fh.write(f"Package: {name}\nVersion: {version}\nArchitecture: all\nMaintainer: t <t@example.org>\n" +
                     (f"Depends: {depends}\n" if depends else "") + f"Description: test {name}\n")
        if postinst:
            with open(d + "/DEBIAN/postinst", "w") as fh:
                fh.write("#!/bin/sh\nset -e\n" + postinst + "\n")
            os.chmod(d + "/DEBIAN/postinst", 0o755)
        for f in files:
            os.makedirs(d + os.path.dirname(f), exist_ok=True)
            with open(d + f, "w") as fh:
                fh.write(name + version)
        out = f"{self.repo}/{name}_{version}_all.deb"
        r = sh(f"dpkg-deb --root-owner-group -b {d} {out}")
        self.assertEqual(r.returncode, 0, r.stderr)
        shutil.rmtree(d)
        self.index()
        return out

    def index(self):
        text = ""
        for f in sorted(os.listdir(self.repo)):
            if f.endswith(".deb"):
                p = os.path.join(self.repo, f)
                text += sh(f"dpkg-deb -f {p}").stdout.strip() + f"\nFilename: ./{f}\nSize: {os.path.getsize(p)}\n" + \
                    "SHA256: " + sh(f"sha256sum {p}").stdout.split()[0] + "\n\n"
        with open(self.repo + "/Packages", "w") as fh:
            fh.write(text)

    def setUp(self):
        sh("dpkg -l 'td-*' | awk '/^[a-z]/{print $2}' | xargs -r dpkg --purge --force-all; rm -rf /var/lib/tdtest; "
           "mkdir -p /var/lib/tdtest")
        for f in os.listdir(self.repo):
            os.unlink(os.path.join(self.repo, f))
        self.index()                    # (empty, but there: without a list the source counts as unreachable)

    def install(self, *debs):
        r = sh("dpkg -i " + " ".join(debs))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def version(self, name):
        return sh(f"dpkg-query -W -f='${{db:Status-Abbrev}}${{Version}}' {name}").stdout

    def update(self, script=None):
        """Runs like Tapdeck does and returns the finished job."""
        job = updater.UpdateJob()
        p = subprocess.Popen(["bash", "-c", script or updater.build_script(autoremove=False)], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True)
        for line in p.stdout:
            job.feed(line.rstrip("\n"))
        job.finish(p.wait())
        self.assertFalse(os.path.exists(updater.POLICY_FILE), "the temporary 'start no services' file is gone again")
        return job

    def log(self, job):
        return job.summary() + "\n" + "\n".join(job.log)

    def test_plain_update(self):
        self.install(self.deb("td-a", "1"))
        self.deb("td-a", "2")
        job = self.update()
        self.assertEqual(job.state, "done", self.log(job))
        self.assertEqual(self.version("td-a"), "ii 2")
        self.assertEqual((job.repairs, job.upgraded), ([], 1), self.log(job))

    def test_interrupted_install_is_finished_first(self):
        self.install(self.deb("td-a", "1"))
        self.deb("td-a", "3")
        sh("dpkg --unpack " + self.deb("td-b", "1", postinst="true"))
        self.assertTrue(self.version("td-b").startswith("iU"))
        job = self.update()
        self.assertEqual(job.state, "done", self.log(job))
        self.assertEqual((self.version("td-a"), self.version("td-b")), ("ii 3", "ii 1"), self.log(job))

    def test_package_script_that_fails_at_first(self):
        """The reported error: Sub-process /usr/bin/dpkg returned an error code (1)."""
        self.install(self.deb("td-lib", "1"), self.deb("td-a", "1"))
        self.deb("td-lib", "2", postinst="if [ ! -e /var/lib/tdtest/tried ]; then touch /var/lib/tdtest/tried; exit 1; fi")
        self.deb("td-a", "2")
        job = self.update()
        self.assertEqual(job.state, "done", self.log(job))
        self.assertEqual((self.version("td-lib"), self.version("td-a")), ("ii 2", "ii 2"), self.log(job))
        self.assertTrue(job.repairs)
        self.assertEqual(job.partial, [])
        self.assertEqual(job.upgraded, 2, "not the 0 of the last try")

    def test_service_that_cannot_start(self):
        self.install(self.deb("td-svc", "1"))
        self.deb("td-svc", "2", postinst="if [ -x /usr/sbin/policy-rc.d ] && ! /usr/sbin/policy-rc.d td start; then exit 0; fi\n"
                                         "echo 'Job for td.service failed'; exit 1")
        job = self.update()
        self.assertEqual(job.state, "done", self.log(job))
        self.assertEqual(self.version("td-svc"), "ii 2", self.log(job))

    def test_two_packages_with_the_same_file(self):
        self.install(self.deb("td-old", "1", files=["/usr/share/tdtest/x"]), self.deb("td-new", "1"))
        self.deb("td-new", "2", files=["/usr/share/tdtest/x"])
        job = self.update()
        self.assertEqual(job.state, "done", self.log(job))
        self.assertEqual(self.version("td-new"), "ii 2", self.log(job))
        self.assertNotIn("damaged", " ".join(job.repairs))

    def test_safe_mode_installs_new_packages(self):
        self.install(self.deb("td-meta", "1"))
        self.deb("td-kernel", "2")
        self.deb("td-meta", "2", depends="td-kernel")
        job = self.update(updater.build_script(full=False, autoremove=False))
        self.assertEqual(job.state, "done", self.log(job))
        self.assertEqual((self.version("td-meta"), self.version("td-kernel")), ("ii 2", "ii 2"), self.log(job))

    def test_missing_dependency(self):
        self.deb("td-dep", "1")
        sh("dpkg -i " + self.deb("td-main", "1", depends="td-dep"))
        job = self.update()
        self.assertEqual(job.state, "done", self.log(job))
        self.assertEqual((self.version("td-dep"), self.version("td-main")), ("ii 1", "ii 1"), self.log(job))

    def test_hopeless_package_does_not_hold_back_the_rest(self):
        self.install(self.deb("td-bad", "1"), self.deb("td-a", "1"), self.deb("td-z", "1"))
        self.deb("td-bad", "2", postinst="echo no; exit 1")
        self.deb("td-a", "2")
        self.deb("td-z", "2")
        job = self.update()
        self.assertEqual((self.version("td-a"), self.version("td-z")), ("ii 2", "ii 2"), self.log(job))
        self.assertEqual((job.state, job.partial), ("done", ["td-bad"]), self.log(job))
        self.assertIn("1 package could not be finished", job.summary())

    def test_broken_extra_repository(self):
        self.install(self.deb("td-a", "1"))
        self.deb("td-a", "2")
        with open("/etc/apt/sources.list.d/extra.list", "w") as fh:
            fh.write("deb [trusted=yes] file:/nonexistent-tapdeck ./\n")
        try:
            job = self.update()
        finally:
            os.unlink("/etc/apt/sources.list.d/extra.list")
        self.assertEqual(job.state, "done", self.log(job))
        self.assertEqual(self.version("td-a"), "ii 2", self.log(job))
        self.assertTrue(job.warning, self.log(job))

    def test_servers_that_do_not_answer(self):
        """apt-get update ends with 0 here. An extra source: go on with a note. Kali's own: no internet."""
        self.install(self.deb("td-a", "1"))
        self.deb("td-a", "2")
        for source, state in (("http://127.0.0.1:9/deb stable main", "done"), ("http://127.0.0.1:9/kali kali-rolling main", "failed")):
            with open("/etc/apt/sources.list.d/extra.list", "w") as fh:
                fh.write(f"deb [trusted=yes] {source}\n")
            try:
                job = self.update(updater.CHECK_SCRIPT)
            finally:
                os.unlink("/etc/apt/sources.list.d/extra.list")
            self.assertEqual(job.state, state, self.log(job))
            if state == "done":
                self.assertTrue(job.warning, self.log(job))
                self.assertIn("td-a", [u[0] for u in job.upgradable], self.log(job))
            else:
                self.assertEqual(job.problem, "offline", self.log(job))

    def test_service_block_left_by_a_power_cut(self):
        with open(updater.POLICY_FILE, "w") as fh:
            fh.write("#!/bin/sh\n# made by Tapdeck\nexit 101\n")
        self.assertEqual(self.update().state, "done")            # update() checks that the file is gone

    def test_repair_button(self):
        sh("dpkg --unpack " + self.deb("td-b", "1", postinst="true"))
        job = self.update(updater.REPAIR_SCRIPT)
        self.assertEqual(job.state, "done", self.log(job))
        self.assertEqual(self.version("td-b"), "ii 1")

    def test_goes_on_when_tapdeck_dies_and_can_be_picked_up(self):
        self.install(self.deb("td-slow", "1"))
        self.deb("td-slow", "2", postinst="sleep 6")
        p = subprocess.Popen(["bash", "-c", updater.build_script(autoremove=False)], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, start_new_session=True)
        for _ in range(100):
            if self.version("td-slow").startswith("iF"):
                break
            time.sleep(0.1)
        os.killpg(p.pid, 9)                     # Tapdeck (and its pipe) is gone, dpkg is in the middle
        p.stdout.close()
        self.assertEqual(updater.running(), "update")
        if os.path.isdir("/run/systemd/system"):        # a real system: not in the desktop's group of processes
            with open("/run/tapdeck/pid") as pid, open(f"/proc/{pid.read().strip()}/cgroup") as fh:
                self.assertIn("/system.slice/", fh.read())
        job, done = updater.UpdateJob(), []
        updater.follow(job.feed, done.append)
        for _ in range(300):
            if done:
                break
            time.sleep(0.1)
        self.assertEqual(done, [0], self.log(job))
        self.assertEqual(self.version("td-slow"), "ii 2", self.log(job))
        self.assertIsNone(updater.running())

    def test_second_start_attaches_instead_of_fighting_for_the_lock(self):
        self.install(self.deb("td-slow", "1"))
        self.deb("td-slow", "2", postinst="sleep 5")
        script = updater.build_script(autoremove=False)
        ps = []
        for _ in range(2):
            ps.append(subprocess.Popen(["bash", "-c", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True))
            time.sleep(1)
        outs = [p.communicate()[0] for p in ps]
        self.assertEqual([p.returncode for p in ps], [0, 0], outs)
        self.assertEqual(outs[0], outs[1])


if __name__ == "__main__":
    unittest.main()
