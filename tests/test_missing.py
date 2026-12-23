"""Missing programs: what is read from a program's output, which packages are offered, and the pages for it."""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tapdeck import catalog, missing

try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))
except ImportError:
    HAVE_TK = False

# (what is printed, {name: kind})
SAMPLES = {
    "coloured tags, web addresses": (
        " \x1b[33m[!]\x1b[0m \x1b[33mWarning: Recommended app \x1b[31mfoocap\x1b[33m was not found. \x1b[0minstall @ "
        "\x1b[36mhttps://github.com/x/foocap\x1b[0m\r\n"
        " \x1b[31m[!]\x1b[0m Error: Required app bar-ng was not found. install @ https://www.bar-ng.org/install.html\r\n"
        " [!] At least 1 Required app is missing. Fooscan needs Required apps to run\r\n",
        {"foocap": "program", "bar-ng": "program"}),
    "shell script": ("/usr/bin/fooscan: line 12: hydra: command not found\n", {"hydra": "program"}),
    "dash script": ("/usr/sbin/foo: 41: jq: not found\n/usr/sbin/foo: 42: exec: yq: not found\n",
                    {"jq": "program", "yq": "program"}),
    "sh -c": ("sh: 1: fooscan: not found\n", {"fooscan": "program"}),
    "typed in bash": ("-bash: lss: command not found\n", {"lss": "typed"}),
    "typed in zsh": ("zsh: command not found: lss\n", {"lss": "typed"}),
    "typed, answered by the system": (
        "Command 'lss' not found, did you mean:\n  command 'ls' from deb coreutils\n  command 'lsw' from deb suckless-tools\n"
        "Try: sudo apt install <deb name>\n", {"lss": "typed"}),
    "sudo": ("sudo: fooscan: command not found\n", {"fooscan": "typed"}),
    "python module": ('Traceback (most recent call last):\n  File "/usr/share/foo/foo.py", line 3, in <module>\n'
                      "    import yaml.loader\nModuleNotFoundError: No module named 'yaml.loader'\n", {"yaml": "module"}),
    "python -m": ("/usr/bin/python3: No module named venvx\n", {"venvx": "module"}),
    "python starts a program": ('Traceback (most recent call last):\n  File "/usr/lib/python3.13/subprocess.py", line 1972\n'
                                "FileNotFoundError: [Errno 2] No such file or directory: 'airmon-ng'\n", {"airmon-ng": "exact"}),
    "own python": ('  File "/opt/foo/.venv/lib/python3.13/site-packages/foo/cli.py", line 1\n'
                   "ModuleNotFoundError: No module named 'requests'\n", {}),
    "library": ("foo: error while loading shared libraries: libpcap.so.0.8: cannot open shared object file: "
                "No such file or directory\n", {"libpcap.so.0.8": "library"}),
    "env": ("/usr/bin/env: ‘node’: No such file or directory\n", {"node": "exact"}),
    "bad interpreter": ("bash: ./x.pl: /usr/bin/perl6: bad interpreter: No such file or directory\n", {"perl6": "exact"}),
    "go": ('2026/01/02 10:00:00 exec: "chromium": executable file not found in $PATH\n', {"chromium": "program"}),
    "perl module": ("Can't locate Net/DNS.pm in @INC (you may need to install the Net::DNS module) (@INC entries checked: /etc/perl)"
                    " at /usr/bin/foo line 9.\n", {"libnet-dns-perl": "package"}),
    "ruby gem": ("<internal:rb>:136:in 'Kernel#require': cannot load such file -- http_parser (LoadError)\n",
                 {"ruby-http-parser": "package"}),
    "list on one line": ("Missing tools: hashcat, hcxtools (for PMKID), john and pixiewps.\n",
                         {n: "program" for n in ("hashcat", "hcxtools", "john", "pixiewps")}),
    "list after dots": ("Missing tools ..... hashcat hcxtools\n", {"hashcat": "program", "hcxtools": "program"}),
    "list below": ("[-] The following required tools are not installed:\n\n    - hashcat (GPU cracking)\n    - john: passwords\n"
                   "    * tshark\n\nExiting.\n", {"hashcat": "program", "john": "program", "tshark": "program"}),
    "list below, bare": ("Missing dependencies:\nhashcat\njohn\n\nPlease read the manual\n", {"hashcat": "program", "john": "program"}),
    "a closing word after an indented list": ("Required programs not found:\n  hashcat\n  john\nAborting.\n",
                                              {"hashcat": "program", "john": "program"}),
    "a closing word after a bare list": ("Required programs not found:\nhashcat\nExiting...\n", {"hashcat": "program"}),
    "sentence with several": ("Error: hydra, medusa and ncrack are not installed\n",
                              {n: "program" for n in ("hydra", "medusa", "ncrack")}),
    "python modules in a list": ("Missing required Python modules: requests, bs4\n", {"requests": "module", "bs4": "module"}),
    "one missing": ("Missing dependency 'nmap'\n", {"nmap": "program"}),
    "table": ("aircrack-ng .... Ok\nhostapd ..... Not installed\ncrunch       [ MISSING ]\nettercap .... Error (Possible package name : "
              "ettercap-text-only)\n", {"hostapd": "program", "crunch": "exact", "ettercap-text-only": "package"}),
    "plain sentences": ("ffmpeg is not installed.\n[ERROR] foo: 'sox' not found in PATH\nThis script requires dialog to be installed\n"
                        "tmux is required but it's not installed. Aborting.\ncould not find program gawk\n",
                        {n: "program" for n in ("ffmpeg", "sox", "dialog", "tmux", "gawk")}),
    "advice": ("Error: no player.\nPlease install mpv first.\n", {"mpv": "program"}),
    "apt advice": ("Cannot capture packets.\nTry: sudo apt-get install -y tshark tcpdump\n", {"tshark": "package", "tcpdump": "package"}),
    "pip advice": ("Error: the scapy library is required.\n  pip3 install scapy>=2.4\n", {"scapy": "module"}),
}

HARMLESS = {
    "network things": "Interface wlan1 was not found\nDevice not found\nHost example is not available\nThe file was not found.\n"
                      "Error: config.yml could not be found\nNo wireless interfaces were found\nNetwork HomeNet was not found\n",
    "help text": "Usage: foo [options]\n  --with-x   use x (only if hashcat is not installed)\nExamples:\n  apt install foo\n"
                 "  pip install foo\n",
    "remote": "hydra: 1 of 1 target completed, 0 valid password found\n[ssh] target: rsync is not installed on the remote host\n",
    "all fine": "Checking tools\nhashcat .... Ok\njohn: found\nAll required tools are installed.\nMissing tools: none\n",
    "dpkg": "Package 'hashcat' is not installed, so not removed\n"
            "dpkg-query: package 'john' is not installed and no information is available\n",
    "apt": "The following packages were automatically installed and are no longer required:\n  libfoo1 libbar2\n"
           "Suggested packages:\n  foo-doc\nThe following NEW packages will be installed:\n  hashcat\n",
    "pip": "[notice] A new release of pip is available: 25.0 -> 25.1\n[notice] To update, run: pip install --upgrade pip\n"
           "ERROR: Could not open requirements file. Please run pip install -r requirements.txt\n",
    "command line errors": "Error: Missing command.\nerror: the following arguments are required: target\nMissing command: specify a target\n",
    "a file": "./setup.sh: line 3: ./helper: No such file or directory\ncat: notes.txt: No such file or directory\n",
    "node modules": "Error: Cannot find module 'dotenv'\nRequire stack:\n- /home/kali/x/index.js\n"
                    "Error [ERR_MODULE_NOT_FOUND]: Cannot find package 'redis' imported from /home/kali/x/index.mjs\n",
    "a web server": "GET /admin 404 Not Found\n[+] /index.php (Status: 200)\n404 page not found\n",
    "please": "Please install the latest version from our web site\nPlease install it with the package manager\n",
}


class FindTests(unittest.TestCase):
    def test_samples(self):
        for title, (text, want) in SAMPLES.items():
            with self.subTest(title):
                self.assertEqual({w.name: w.kind for w in missing.find(text.encode())}, want)

    def test_harmless(self):
        """Nothing at all, or names that only count when a package has exactly that command."""
        for title, text in HARMLESS.items():
            with self.subTest(title):
                self.assertEqual([w for w in missing.find(text) if w.kind != "exact"], [])

    def test_web_address(self):
        got = {w.name: w.url for w in missing.find(SAMPLES["coloured tags, web addresses"][0])}
        self.assertEqual(got["foocap"], "https://github.com/x/foocap")
        got = missing.find("[!] Required tool zed was not found\n    https://zed.example/get).\n")
        self.assertEqual(got[0].url, "https://zed.example/get")

    def test_escapes(self):
        self.assertEqual(missing.plain(b"\x1b]0;title\x07\x1b[1;31ma\x1b[0m\x1b(B b\r\n\x1b[2J\x1b[Hc\rd"), "a b\n\nc\nd")

    def test_much_output_is_quick(self):
        import time
        for line in ("a " * 300, "x" * 500, "word, " * 90, "Error: " * 80, "[ ] - " * 90, "-" * 500, "the " * 140, "a.b-" * 120):
            t = time.time()
            missing.find((line + "\n") * 100)
            self.assertLess(time.time() - t, 4, line[:20])


SHOW = """Package: {0}
Version: 1.0
Filename: pool/{0}.deb
Size: 150000
Description-en: about {0}
 more text
Description-md5: 0
"""


class FakeSystem:
    """dpkg and apt with a few packages."""
    listed = {"hcxtools", "hcxdumptool", "python3-yaml", "libpcap0.8t64", "tshark", "foo-doc", "mta-a", "john", "node-x", "sl"}
    commands = {"hcxpcapngtool": ["hcxtools"], "sl": ["sl"], "node": ["node-x"], "john": ["john"]}
    recommends = "tshark (>= 3) | wireshark, mail-transport-agent, hcxtools, base:any"
    suggests = "gone | foo-doc, unknown-thing"

    def __init__(self):
        self.calls = []

    def __call__(self, argv, timeout=0):
        self.calls.append(argv)
        out = self.answer(argv)
        return (0 if out else 1), out, ""

    def answer(self, a):
        if a[:2] == ["dpkg", "-S"]:
            return f"diversion by x from: {a[2]}\nfooscan, other:arm64: {a[2]}\n" if a[2] == "/usr/bin/fooscan" else ""
        if a[0] == "dpkg-query" and len(a) == 4:
            return "ii |base|\nii |fooscan|thing (= 1), other-thing\nrc |hcxtools|\n"
        if a[0] == "dpkg-query":
            return f"{self.recommends}\n{self.suggests}\n"
        if a[:2] == ["apt-cache", "show"]:
            return "\n".join(SHOW.format(n) for n in a[3:] if n in self.listed)
        if a[:2] == ["apt-cache", "showpkg"]:
            return "Package: x\nReverse Provides: \nmta-gone 1\nmta-a 2 (= )\n" if a[2] == "mail-transport-agent" else ""
        if "command-not-found" in a[0]:
            pk = self.commands.get(a[2])
            return f"Command '{a[2]}' not found, but can be installed with:\nsudo apt install {pk[0]}\n" if pk else \
                f"Command '{a[2]}' not found, did you mean:\n  command 'sl' from deb sl\nsudo apt install <deb name>\n"
        return ""


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.system = FakeSystem()
        self.p = missing.Packages(run=self.system, which=lambda n: "/usr/bin/" + n if n in ("nmap", "fooscan") else None)

    def offers(self, text, **kw):
        items, unknown = self.p.resolve(missing.find(text), **kw)
        return [i.package for i in items], [w.name for w in unknown]

    def test_only_what_is_missing_and_exists(self):
        self.assertEqual(self.offers("Missing tools: nmap, hcxpcapngtool, hcxdumptool, base, pyrit\n"),
                         (["hcxtools", "hcxdumptool"], ["pyrit"]))
        item = self.p.resolve(missing.find("hcxdumptool is not installed"))[0][0]
        self.assertEqual((item.text, item.size, item.wanted), ("about hcxdumptool", 150000, "hcxdumptool"))

    def test_module_and_library(self):
        self.assertEqual(self.offers("ModuleNotFoundError: No module named 'yaml'\n")[0], ["python3-yaml"])
        self.assertEqual(self.offers("ModuleNotFoundError: No module named 'mything'\n"), ([], []))
        self.assertEqual(self.offers("x: libpcap.so.0.8: cannot open shared object file: No such file\n")[0], ["libpcap0.8t64"])

    def test_mistyped_command(self):
        self.assertEqual(self.offers("bash: lss: command not found\n"), ([], []))
        self.assertEqual(self.offers("bash: tshark: command not found\n"), ([], []), "a package of that name is not enough")
        self.assertEqual(self.offers("bash: john: command not found\n")[0], ["john"])

    def test_plain_shell(self):
        self.assertEqual(self.offers("zsh: command not found: lss\n", shell=True), ([], []))
        self.assertEqual(self.offers("zsh: command not found: john\n", shell=True)[0], ["john"])
        self.assertEqual(self.offers("Oh dear.\nPlease run apt install tshark\ntshark is not installed\n", shell=True)[0], [])

    def test_extras(self):
        app = catalog.App("f", "Fooscan", "", 'sh -c "sudo fooscan -h;${SHELL:-bash}"', True)
        got = [(i.package, i.level) for i in self.p.extras(app)]
        self.assertEqual(got, [("tshark", "recommended"), ("mta-a", "recommended"), ("hcxtools", "recommended"),
                               ("foo-doc", "optional")])
        n = len(self.system.calls)
        self.p.extras(app)
        self.assertEqual(len(self.system.calls), n, "asked once only")

    def test_the_file_a_menu_entry_starts(self):
        def file(line, which=lambda n: "/usr/bin/" + n):
            return missing.program_file(catalog.App("x", "x", "", line, True), which)
        self.assertEqual(file("sudo wifite %U"), "/usr/bin/wifite")
        script = os.path.abspath(__file__).replace("\\", "/")
        with mock.patch("os.path.isfile", lambda p: p == "/usr/share/x/x.py"):
            self.assertEqual(file("python3 /usr/share/x/x.py --gui"), "/usr/share/x/x.py")
            self.assertEqual(file('sh -c "python3 /usr/share/x/x.py; bash"'), "/usr/share/x/x.py")
        self.assertTrue(script)
        self.assertIsNone(file("gone", which=lambda n: None))


class InstallTests(unittest.TestCase):
    def test_names_are_checked(self):
        self.assertIn("work john sl <", missing.install_script(["john", "sl"]))
        for bad in (["a;reboot"], ["-y"], ["$(x)"], []):
            self.assertRaises(ValueError, missing.install_script, bad)

    def test_progress_and_reasons(self):
        job = missing.InstallJob(["john", "pyrit"])
        job.feed("dlstatus:1:50.0:Retrieving file 1 of 2")
        self.assertEqual((job.part, job.text), (0.25, "Retrieving file 1 of 2"))
        job.feed("pmstatus:john:100.0:Installed john")
        self.assertEqual(job.part, 1.0)
        for line, word in (("E: Unable to locate package pyrit", "pyrit"), ("Temporary failure resolving 'http.kali.org'", "internet"),
                           ("E: Packages need to be removed but remove is disabled.", "remove"), ("E: Something odd", "odd")):
            job = missing.InstallJob(["john", "pyrit"])
            for x in ("E: Unable to locate package john", "@@REFRESH", "@@TRY 2", line):
                job.feed(x)
            job.end(100)
            self.assertEqual(job.state, "failed")
            self.assertIn(word, job.why)

    def test_other_ways_to_install(self):
        script = missing.install_script(["curl", "libc6:arm64"], "--only-upgrade")
        self.assertIn('HOW="--only-upgrade"', script)
        self.assertIn("work curl libc6:arm64 <", script)
        self.assertNotRegex(script, "@[A-Z_]+@")
        self.assertRaises(ValueError, missing.install_script, ["a:b;c"])


@unittest.skipUnless(shutil.which("bash") and (os.name == "posix" or os.environ.get("TAPDECK_BASH_TESTS")), "needs bash")
class ScriptTests(unittest.TestCase):
    """The install script with stand-ins for apt-get and systemd's programs."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="tapdeck-install-").replace("\\", "/")
        self.addCleanup(shutil.rmtree, self.dir, True)
        if os.name != "posix":
            self.tool("setsid", 'exec "$@"')         # Git Bash has none

    def tool(self, name, text):
        with open(f"{self.dir}/{name}", "w", newline="\n") as fh:
            fh.write("#!/bin/bash\n" + text + "\n")
        os.chmod(f"{self.dir}/{name}", 0o755)

    def popen(self, script, **env):
        script = 'export T=$(cd "$T" && pwd); PATH="$T:$PATH"\n' + script
        return subprocess.Popen(["bash", "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                env=dict(os.environ, **{"T": self.dir, "TAPDECK_RUN_DIR": self.dir + "/run",
                                                        "TAPDECK_SYSTEMD": self.dir + "/none", **env}))

    def go(self, script, **env):
        p = self.popen(script, **env)
        out, err = p.communicate(timeout=120)
        self.assertEqual(err, "")
        return p.returncode, out

    def lines(self, name):
        with open(f"{self.dir}/{name}") as fh:
            return fh.read().splitlines()

    def test_one_broken_source_does_not_stop_the_second_try(self):
        self.tool("apt-get", 'case "$*" in *" update") touch "$T/new"; echo "E: The repository x is not signed."; exit 100;; esac\n'
                             '[ -e "$T/new" ] && exit 0\necho "E: Failed to fetch http://x/john.deb  404  Not Found"; exit 100')
        rc, out = self.go(missing.install_script(["john"]))
        self.assertEqual(rc, 0, out)

    def test_single_packages_refresh_too(self):
        from tapdeck.pages_pkgs import install_script
        self.tool("apt-get", 'echo "$*" >> "$T/calls"\ncase "$*" in *" update") touch "$T/new"; exit 0;; esac\n'
                             '[ -e "$T/new" ] && exit 0\necho "E: Failed to fetch http://x/curl.deb  404  Not Found"; exit 100')
        self.assertEqual(self.go(install_script(["curl"]))[0], 0)
        self.assertEqual([c.split()[-1] for c in self.lines("calls")], ["curl", "update", "curl"])
        self.assertIn("--only-upgrade -y install curl", self.lines("calls")[0])

    def test_runs_outside_of_the_session_and_says_so(self):
        os.mkdir(self.dir + "/systemd")
        self.tool("systemd-run", 'echo "$*" >> "$T/runs"\nwhile [ "${1#--}" != "$1" ]; do shift; done\nexec "$@"')
        # the number in install.pid belongs to a process that updater.installing() knows as ours
        self.tool("apt-get", 'tr "\\0" " " < "/proc/$(cat "$TAPDECK_RUN_DIR/install.pid")/cmdline" > "$T/who"; exit 7')
        rc, _ = self.go(missing.install_script(["john", "sl"]), TAPDECK_SYSTEMD=self.dir + "/systemd")
        self.assertEqual(rc, 7)
        probe, run = [x for x in self.lines("runs") if x.startswith("--scope")]
        self.assertTrue(probe.endswith("-- true"))
        self.assertIn("--slice=system.slice -- bash -c steps", run)
        self.assertIn("tapdeck-install john sl", " ".join(self.lines("who")))
        self.assertEqual(os.listdir(self.dir + "/run"), [])

    def test_goes_on_when_nobody_listens_any_more(self):
        self.tool("apt-get", 'for i in $(seq 20); do echo "Unpacking $i"; sleep 0.1; done; echo yes > "$T/finished"')
        p = self.popen(missing.install_script(["john"]))
        p.stdout.readline()
        p.stdout.close()                             # Tapdeck is gone
        p.stderr.close()
        p.wait(timeout=120)
        self.assertEqual(self.lines("finished"), ["yes"])

    def test_script_refreshes_the_lists_once(self):
        self.tool("apt-get", 'echo "$*" >> "$T/calls"\ncase "$*" in *" update") touch "$T/new"; exit 0;; esac\n'
                             '[ -e "$T/new" ] && [ -z "$NEVER" ] && { echo done; exit 0; }\n'
                             'echo "E: Unable to locate package john"; exit 100')
        script = missing.install_script(["john"])
        rc, out = self.go(script)
        self.assertEqual(rc, 0, out)
        self.assertIn("@@REFRESH", out)
        self.assertIn("done", out)
        calls = self.lines("calls")
        self.assertEqual([c.split()[-1] for c in calls], ["john", "update", "john"])
        self.assertTrue(all("--no-remove -y install" in c for c in (calls[0], calls[2])))
        self.assertEqual(self.go(script, NEVER="1")[0], 100)
        self.assertEqual(os.listdir(self.dir + "/run"), [])


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class MissingPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = tempfile.TemporaryDirectory()
        os.environ["XDG_CONFIG_HOME"] = cls.cfg.name
        from tapdeck.app import Tapdeck
        from tapdeck import pages_missing
        pages_missing.Watcher.LOOKS = (300,)
        cls.root = tk.Tk()
        cls.errors = []
        cls.root.report_callback_exception = lambda *a: cls.errors.append(a[1])
        cls.app = Tapdeck(cls.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        cls.pump(0.8)
        cls.app.s.set("welcomed", True)
        cls.app.root_runner.password = "test"        # (the password question has its own tests)

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        cls.cfg.cleanup()

    def setUp(self):
        app = self.app
        app.close_overlay()
        app.set_offer_missing(True)
        app._packages = app._missing_found = None
        for s in list(app.sessions):
            app.term_close(s)
        app.go("home", reset=True, direction=0)
        self.notes = []
        app._banner = mock.Mock(offer=False)
        patch = mock.patch.object(app, "notify", lambda text, label=None, action=None, seconds=0:
                                  "connected" in text or self.notes.append((text, label, action)))     # (sample USB drive)
        patch.start()
        self.addCleanup(patch.stop)

    def tearDown(self):
        self.assertEqual(self.errors, [])

    @classmethod
    def pump(cls, seconds):
        cls.root.after(int(seconds * 1000), cls.root.quit)
        cls.root.mainloop()

    def wait(self, cond, seconds=8.0):
        for _ in range(int(seconds / 0.05)):
            if cond():
                return
            self.pump(0.05)
        self.fail("did not happen in time")

    def all(self, cls, w=None):
        out = []
        for c in (w or self.app.body).winfo_children():
            out += ([c] if isinstance(c, cls) else []) + self.all(cls, c)
        return out

    def button(self, start):
        from tapdeck.ui import Button
        return next((b for b in self.all(Button) if b.text.startswith(start)), None)

    def app_named(self, name):
        return next(a for a in self.app.apps if a.name == name)

    def extras_row(self):
        from tapdeck.ui import Button
        return next((b for b in self.all(Button) if "not installed" in b.text), None)

    def open_app(self, name):
        # from within the main loop: Tk takes no answers of worker threads while it stands still
        self.root.after(1, lambda: self.app.go("app", app_id=self.app_named(name).id))

    def test_banner_choose_install_start_again(self):
        from tapdeck.pages_missing import CheckRow
        app = self.app
        app.launch(self.app_named("netdiscover"))
        self.wait(lambda: self.notes)
        text, label, _ = self.notes[0]
        self.assertEqual((text, label), ("netdiscover misses 2 programs: arp-scan, wireless-tools", "Install"))
        sess = app.sessions[-1]
        sess.missing.restart()                       # the tab starts again: a new tab may offer once more
        self.wait(lambda: len(self.notes) == 2)
        self.notes[1][2]()
        self.pump(0.4)
        self.assertEqual([r.title for r in self.all(CheckRow)], ["arp-scan", "wireless-tools"])
        labels = [w.cget("text") for w in self.all(tk.Label)]
        self.assertIn("lanmapper", labels)
        self.assertIn("https://example.org/lanmapper", labels)
        self.all(CheckRow)[0]._toggle()
        self.assertTrue(self.button("Install 1"))
        self.button("Install 1").command()
        self.wait(lambda: self.button("Start netdiscover again"))
        self.assertEqual(app.packages.have, {"nmap-common", "wireless-tools"})
        n = len(app.sessions)
        self.button("Start netdiscover again").command()
        self.pump(0.3)
        self.assertEqual(len(app.sessions), n, "in the place of the tab before")
        self.wait(lambda: len(self.notes) == 3)
        self.assertEqual(self.notes[2][0], "netdiscover misses 1 program: arp-scan")

    def test_nothing_for_a_plain_shell_and_mistyped_commands(self):
        app = self.app
        app.go("terminal")                           # its sample text has "zsh: command not found: lss"
        app.launch(self.app_named("nmap"))
        self.pump(1.5)
        self.assertEqual(self.notes, [])

    def test_shell_offers_an_exact_command(self):
        app = self.app
        app.go("terminal")
        sess = app.sessions[-1]
        sess.on_output(b"zsh: command not found: arp-scan\r\n")
        self.wait(lambda: self.notes)
        self.assertEqual(self.notes[0][0], "arp-scan can be installed")

    def test_shell_offers_only_the_new_command(self):
        app = self.app
        app.go("terminal")
        sess = app.sessions[-1]
        sess.on_output(b"sudo: arp-scan: command not found\r\n")
        self.wait(lambda: self.notes)
        sess.on_output(b"$ sudo iwpriv\r\nsudo: iwpriv: command not found\r\n")
        self.wait(lambda: len(self.notes) == 2, 12)
        self.assertEqual(self.notes[1][0], "iwpriv can be installed (package wireless-tools)")
        self.assertEqual([i.package for i in sess.missing.items], ["wireless-tools"])

    def test_installed_in_a_terminal_meanwhile(self):
        app = self.app
        app.missing_found["nmap"] = {"arp-scan": missing.Item("arp-scan"), "wireless-tools": missing.Item("wireless-tools")}
        app.packages.have.add("arp-scan")
        self.open_app("nmap")
        self.wait(self.extras_row)
        self.assertEqual(self.extras_row().text, "4 extras not installed")
        app.missing_found["netdiscover"] = {"arp-scan": missing.Item("arp-scan")}
        app.launch(self.app_named("netdiscover"))
        self.wait(lambda: self.notes)
        self.assertEqual([i.package for i in app.sessions[-1].missing.items], ["wireless-tools"])

    def test_menu_offers_the_rest(self):
        from tapdeck.pages_missing import CheckRow
        app, shown = self.app, []
        app.launch(self.app_named("netdiscover"))
        self.wait(lambda: self.notes)
        req, page = app.sessions[-1].missing, app.current_page

        def entry():
            shown.clear()
            with mock.patch.object(app, "sheet", lambda title, sub, acts, **k: shown.extend(acts)):
                page._more()
            return next((fn for label, _, fn in shown if label == "Install what it misses"), None)
        req.job = missing.InstallJob(["arp-scan"])
        req.job.end(0)
        req.items = [i for i in req.items if i.package != "arp-scan"]
        req.ticked.clear()
        entry()()
        self.pump(0.4)
        self.assertEqual([(r.title, r.on) for r in self.all(CheckRow)], [("wireless-tools", False)])
        req.items = []
        self.assertIsNone(entry(), "nothing is missing any more")

    def test_ends_under_a_dialog(self):
        app = self.app
        self.open_app("nmap")
        self.wait(self.extras_row)
        self.extras_row().command()
        self.pump(0.4)
        self.button("Install 1").command()
        self.pump(0.4)
        app.sheet("X", "", [])
        self.wait(lambda: self.notes)
        self.assertIsNotNone(app.overlay)
        app.close_overlay()
        self.wait(lambda: self.button("Start nmap again"))

    def test_shell_that_asks_itself(self):
        self.app.go("terminal")
        self.app.sessions[-1].on_output(b"Command 'arp-scan' not found, but can be installed with:\r\nsudo apt install arp-scan\r\n"
                                        b"Do you want to install it? (N/y)")
        self.pump(1.2)
        self.assertEqual(self.notes, [])

    def test_switched_off(self):
        self.app.set_offer_missing(False)
        self.app.launch(self.app_named("netdiscover"))
        self.pump(0.8)
        self.open_app("nmap")
        self.pump(0.6)
        self.assertEqual(self.notes, [])
        self.assertIsNone(self.extras_row())

    def test_app_page_row_and_never_again(self):
        from tapdeck.pages_missing import CheckRow
        from tapdeck.ui import SwitchRow
        app = self.app
        self.open_app("nmap")
        self.wait(self.extras_row)
        self.assertEqual(self.extras_row().text, "3 extras not installed")
        self.extras_row().command()
        self.pump(0.4)
        self.assertEqual([(r.title, r.on) for r in self.all(CheckRow)], [("ncat", True), ("ndiff", False), ("zenmap", False)])
        self.all(SwitchRow)[-1].switch._toggle()
        self.assertEqual(app.s["missing_off"], ["nmap"])
        app.back()
        self.pump(0.8)
        self.assertIsNone(self.extras_row())
        app.set_offer_missing(True)
        self.assertEqual(app.s["missing_off"], [])

    def test_failed_install_says_why(self):
        app = self.app
        self.open_app("nmap")
        self.wait(self.extras_row)
        self.extras_row().command()
        self.pump(0.4)

        def play(script, on_line, on_done):
            on_line("Temporary failure resolving 'http.kali.org'")
            on_done(100, "")
        with mock.patch.object(app.packages, "play", play):
            self.button("Install 1").command()
            self.wait(lambda: any("No internet" in w.cget("text") for w in self.all(tk.Label)))
        self.assertTrue(self.button("Install 1"), "it can be tried again")

    def test_left_the_page_meanwhile(self):
        app = self.app
        self.open_app("nmap")
        self.wait(self.extras_row)
        self.extras_row().command()
        self.pump(0.4)
        self.button("Install 1").command()
        self.pump(0.4)
        app.go("home", reset=True)
        self.wait(lambda: self.notes)
        self.assertEqual(self.notes[0][:2], ("Installed. Start nmap again?", "Start"))


if __name__ == "__main__":
    unittest.main()
