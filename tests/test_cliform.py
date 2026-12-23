"""Command forms (cliform.py): reading help texts of many styles, building the arguments, running a
program's help safely. On Linux also against the programs that are really installed."""
import json
import os
import shlex
import shutil
import stat
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tapdeck import cliform  # noqa: E402

HELP = [os.path.join(ROOT, "tests", "help"), os.path.join(ROOT, "tapdeck", "preview_help")]


def text(name):
    path = next(p for d in HELP for p in [os.path.join(d, name + ".txt")] if os.path.exists(p))
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def spec(fixture, tool=None, sub=()):
    return cliform.parse_help(text(fixture), tool or fixture, sub)


def opt(s, name):
    return next((o for o in s["opts"] if name in o["names"]), None)


def names(s, usage=0):
    return [a["name"] for a in s["usages"][usage]["args"]]


class ParseTests(unittest.TestCase):
    def has(self, s, *wanted):
        for n in wanted:
            self.assertIsNotNone(opt(s, n), f"{s['name']}: {n} is missing")

    def test_gnu_tar(self):
        s = spec("tar")
        self.has(s, "-c", "--create", "-z", "-x", "-f", "--exclude", "--strip-components")
        self.assertEqual((opt(s, "-f")["kind"], opt(s, "-f")["meta"]), ("file", "ARCHIVE"))
        self.assertEqual(opt(s, "-C")["kind"], "folder")
        self.assertEqual(opt(s, "--format")["choices"], ["gnu", "oldgnu", "pax", "posix", "ustar", "v7"])
        self.assertEqual(opt(s, "--sort")["choices"], ["none", "name", "inode"])
        self.assertTrue(opt(s, "--one-top-level")["maybe"])
        a = s["usages"][0]["args"][0]
        self.assertEqual((a["name"], a["required"], a["repeat"], a["kind"]), ("FILE", False, True, "file"))
        # what the examples in the help show comes first, everything else is "Advanced"
        _, main, rest = cliform.arrange(s)
        self.assertEqual([o["id"] for o in main], ["-c", "-f", "-t", "-v", "-x"])
        self.assertGreater(len(rest), 100)
        self.assertIsNone(opt(s, "--help"), "a form needs no switch for the help")

    def test_gnu_ls_and_grep(self):
        s = spec("ls")
        self.has(s, "-l", "-a", "--sort", "-1", "-h")
        self.assertEqual(opt(s, "--color")["choices"], ["always", "auto", "never"])
        self.assertIn("size", opt(s, "--sort")["choices"])
        self.assertIn("long-iso", opt(s, "--time-style")["choices"])
        g = spec("grep")
        self.assertEqual(names(g), ["PATTERNS", "FILE"])
        self.assertEqual([a["required"] for a in g["usages"][0]["args"]], [True, False])
        self.assertEqual(opt(g, "-d")["choices"], ["read", "recurse", "skip"])
        self.assertEqual(opt(g, "--colour")["names"], ["--color", "--colour"])
        self.assertEqual(opt(g, "-m")["kind"], "number")
        self.assertEqual(opt(g, "-i")["group"], "Pattern selection and interpretation")
        self.assertIn("MSDOS", opt(g, "-u")["help"], "wrapped descriptions are complete")

    def test_find_words_with_one_dash_and_the_expression(self):
        s = spec("find")
        self.has(s, "-name", "-maxdepth", "-delete", "-mtime", "-exec", "-perm")
        self.assertEqual(opt(s, "-type")["choices"], list("bcdpflsD"))
        self.assertEqual(names(s), ["path"])
        v = {"path": ["."], "-L": True, "-name": "*.txt", "-exec": "ls -l {}"}
        self.assertEqual(cliform.build(s, v), ["-L", ".", "-name", "*.txt", "-exec", "ls", "-l", "{}", ";"])

    def test_curl_brief_and_complete(self):
        got = cliform.read_help("curl", name="curl", run=lambda argv: (
            text("curl.all") if argv[-1] == "all" else text("curl"), True))
        info = cliform.make("curl", (), got)
        s = info["spec"]
        self.has(s, "--data", "--proxy", "--max-time", "--output")
        self.assertEqual(names(s), ["url"])
        self.assertIn("-o", info["short"])
        _, main, rest = cliform.arrange(s, short=info["short"])
        self.assertIn("-o", [o["id"] for o in main])
        self.assertIn("--proxy-user", " ".join(n for o in rest for n in o["names"]))
        for n in ("-u", "--pass", "--proxy-pass", "--oauth2-bearer"):
            self.assertTrue(opt(s, n)["secret"], n)
        self.assertEqual(opt(s, "--dns-interface")["kind"], "iface")
        self.assertEqual(opt(s, "-b")["kind"], "file", "<data|filename> is no list of two words")

    def test_ping_iputils(self):
        s = spec("ping")
        self.has(s, "-c", "-4", "-6", "-W")
        self.assertEqual(opt(s, "-I")["kind"], "iface")
        self.assertEqual(opt(s, "-M")["choices"], ["do", "dont", "want", "probe"])
        a = s["usages"][0]["args"][0]
        self.assertEqual((a["name"], a["required"], a["help"]), ("destination", True, "DNS name or IP address"))

    def test_argparse(self):
        s = spec("http.server", "server.py")
        self.assertEqual((opt(s, "-b")["names"], opt(s, "-b")["default"]), (["-b", "--bind"], "all interfaces"))
        self.assertEqual(opt(s, "-d")["kind"], "folder")
        a = s["usages"][0]["args"][0]
        self.assertEqual((a["name"], a["required"], a["kind"], a["default"]), ("port", False, "number", "8000"))
        s = cliform.parse_help("usage: photos [-h] [--size {small,big}] [-v] {sort,rename} ...\n\npositional arguments:\n"
                               "  {sort,rename}\n    sort         by date\n    rename       by date\n\n"
                               "options:\n  -h, --help     show this help message and exit\n  --size {small,big}\n"
                               "  -v, --verbose  can be given multiple times\n", "photos")
        self.assertEqual(opt(s, "--size")["choices"], ["small", "big"])
        self.assertTrue(opt(s, "-v")["repeat"])
        self.assertEqual(s["subs"], [["sort", "by date"], ["rename", "by date"]])
        s = cliform.parse_help("usage: photos [-h] folder {sort,rename} ...\n\npositional arguments:\n  folder  where\n"
                               "  {sort,rename}\n", "photos")
        self.assertEqual((s["subs"], names(s)), ([], ["folder", "sort,rename"]), "the folder comes before the command")

    def test_click(self):
        s = spec("black")
        self.assertEqual((opt(s, "-l")["kind"], opt(s, "-l")["default"]), ("number", "88"))
        self.assertIn("py311", opt(s, "-t")["choices"])
        self.assertEqual((opt(s, "--color")["names"], opt(s, "--color")["neg"]), (["--color"], "--no-color"))
        self.assertEqual(opt(s, "--config")["kind"], "file")
        self.assertEqual((names(s), s["usages"][0]["args"][0]["repeat"]), (["SRC"], True))

    def test_go_flags_and_cobra(self):
        s = spec("go-flag", "staticserve")
        self.assertEqual((opt(s, "-addr")["default"], opt(s, "-dir")["kind"], opt(s, "-workers")["kind"]),
                         ("localhost:8080", "folder", "number"))
        self.assertEqual(opt(s, "-log-level")["choices"], ["debug", "info", "warn", "error"])
        self.assertEqual(opt(s, "-v")["kind"], "switch")
        s = spec("gh-clone", "gh", ["repo", "clone"])
        self.assertEqual(names(s)[:2], ["repository", "directory"])
        self.assertEqual(opt(s, "-u")["default"], "upstream")
        self.assertEqual(opt(s, "--no-upstream")["kind"], "switch")

    def test_busybox(self):
        s = spec("busybox-wget", "wget")
        self.has(s, "-c", "-q", "-S", "-P", "-O", "--header", "--spider")
        self.assertEqual((opt(s, "-P")["kind"], opt(s, "-T")["kind"], names(s)), ("folder", "number", ["URL"]))

    def test_bsd_usage_lines_only(self):
        s = spec("ssh-keygen")
        self.assertGreater(len(s["usages"]), 20)
        self.assertIn("ed25519", opt(s, "-t")["choices"])
        self.has(s, "-l", "-v")
        self.assertIsNone(opt(s, "-lv"), "[-lv] are two switches")
        self.assertTrue(opt(s, "-N")["secret"])
        sign = next(i for i, u in enumerate(s["usages"]) if u["set"].get("-Y") == "sign")
        v = {cliform.USAGE: sign, "-f": "key", "-n": "file", "file": ["a.txt"]}
        self.assertEqual(cliform.build(s, v), ["-Y", "sign", "-f", "key", "-n", "file", "a.txt"])
        self.assertEqual(cliform.missing(s, {cliform.USAGE: sign}), ["-f", "-n", "file"])

    def test_git_and_a_subcommand(self):
        s = spec("git")
        self.assertIn(["clone", "Clone a repository into a new directory"], s["subs"])
        self.assertIn("status", [x[0] for x in s["subs"]])
        c = spec("git-clone", "git", ["clone"])
        self.assertEqual(names(c), ["repo", "dir"])
        self.assertEqual((opt(c, "--depth")["kind"], opt(c, "--verbose")["neg"]), ("number", "--no-verbose"))
        self.assertEqual(cliform.shown_command("git", c, {"--depth": "1", "repo": "https://x.org/y"}),
                         "git clone --depth 1 https://x.org/y")

    def test_ip_grammar(self):
        s = spec("ip")
        self.assertIn("link", [x[0] for x in s["subs"]])
        self.assertNotIn("help", [x[0] for x in s["subs"]])
        self.assertEqual(opt(s, "-s")["names"], ["-s", "-statistics"])
        self.assertEqual(opt(s, "-family")["choices"], ["inet", "inet6", "mpls", "bridge", "link"])
        sub = cliform.parse_help("Usage: ip link add [link DEV] [ name ] NAME\n\t\t    [ mtu MTU ]\n\t\t    type TYPE [ ARGS ]\n\n"
                                 "\tip link show [ DEVICE ] [up]\n\nTYPE := { bridge | dummy | vlan }\n", "ip", ["link"])
        self.assertEqual(sub["usages"][0]["words"], ["add"])
        self.assertEqual(cliform.build(sub, {"NAME": "br0", "TYPE": "bridge", "mtu": "1400"}),
                         ["add", "mtu", "1400", "br0", "type", "bridge"])

    def test_apt_and_dpkg(self):
        s = spec("apt-get")
        self.assertTrue({"update", "install", "remove"} <= {x[0] for x in s["subs"]})
        i = spec("apt-get", "apt-get", ["install"])       # prints the general help again
        self.assertEqual(cliform.build(i, {"pkg": ["vim", "nano"]}), ["vim", "nano"])
        self.assertTrue(i["ok"])
        d = spec("dpkg")
        self.assertEqual(cliform.build(d, {"-i": ["a.deb", "b.deb"]}), ["-i", "a.deb", "b.deb"])
        self.assertEqual(opt(d, "--root")["kind"], "folder")
        self.assertEqual(cliform.missing(d, {}), [])

    def test_ps_rsync_wget_htop_ffmpeg(self):
        s = spec("ps-all", "ps")
        self.has(s, "-e", "-f", "--sort", "-p", "x")
        self.assertEqual(opt(s, "-p")["names"], ["-p", "--pid"])
        s = spec("rsync")
        self.assertEqual((names(s), len(s["usages"])), (["SRC", "DEST"], 7))
        self.assertEqual(names(s, 1), ["SRC", "USER@HOST:DEST"])
        self.has(s, "-a", "--archive", "--delete", "-P")
        s = spec("wget")
        self.assertEqual(opt(s, "--prefer-family")["choices"], ["IPv6", "IPv4", "none"])
        self.has(s, "-nc", "-c", "-O" if opt(s, "-O") else "-o")
        s = spec("htop")
        self.assertEqual(opt(s, "-d")["names"], ["-d", "--delay"])
        self.assertTrue(opt(s, "-u")["maybe"])
        s = spec("ffmpeg")
        self.assertEqual(cliform.build(s, {"-c": "copy", "-y": True, "-i": ["in put.mp4"], "outfile": ["out.mkv"]}),
                         ["-i", "in put.mp4", "-y", "-c", "copy", "out.mkv"])

    def test_several_ways_cp_and_pip(self):
        s = spec("cp")
        self.assertEqual([names(s, i) for i in range(3)], [["SOURCE", "DEST"], ["SOURCE", "DIRECTORY"], ["SOURCE"]])
        self.assertEqual(cliform.missing(s, {cliform.USAGE: 2, "SOURCE": ["a"]}), ["Target directory"])
        self.assertIn("install", [x[0] for x in spec("pip")["subs"]])
        d = spec("pip-download", "pip", ["download"])
        self.assertTrue(opt(d, "-r")["repeat"])
        self.assertEqual(opt(d, "--progress-bar")["choices"], ["on", "off", "raw"])

    def test_man_page(self):
        bold = text("man-df").replace("NAME", "N\bNA\bAM\bME\bE")
        s = cliform.parse_help(bold, "df")
        self.assertEqual(s["about"], "report file system space usage")
        self.has(s, "-a", "-h", "-B")
        self.assertEqual(names(s), ["FILE"])
        self.assertTrue(opt(s, "-h")["help"].startswith("print sizes"))

    def test_systemctl_commands_with_arguments(self):
        s = spec("systemctl")
        subs = dict(s["subs"])
        self.assertTrue({"list-units", "status", "set-property", "start", "stop", "restart", "mount-image", "service-log-level",
                         "daemon-reload", "reboot"} <= set(subs), subs)
        self.assertEqual((subs["start"], subs["set-property"]),
                         ("Start (activate) one or more units", "Sets one or more properties of a unit"))
        for sub in ("start", "daemon-reload"):              # it prints the general help again: a form, not the same list
            one = spec("systemctl", "systemctl", [sub])
            self.assertEqual((one["subs"], one["ok"]), ([], True))
            self.assertIsNotNone(opt(one, "--no-pager"))
        self.assertEqual(cliform.shown_command("systemctl", one, {"arguments": ["x"]}), "systemctl daemon-reload x")
        t0 = time.monotonic()
        cliform.parse_help("Commands:\n  a " + "[A...] A... " * 400 + "x\n", "x")
        self.assertLess(time.monotonic() - t0, 3)

    def test_hydra_two_options_on_one_line(self):
        s = spec("hydra")
        self.assertEqual([opt(s, n)["names"] for n in ("-l", "-L", "-p", "-P")], [["-l"], ["-L"], ["-p"], ["-P"]])
        self.assertEqual([opt(s, n)["kind"] for n in ("-l", "-L", "-p", "-P")], ["text", "file", "text", "file"])
        self.assertEqual((opt(s, "-p")["secret"], opt(s, "-P")["secret"]), (True, False))
        self.assertEqual(opt(s, "-p")["help"], opt(s, "-P")["help"])
        s = cliform.parse_help("Usage: x [options]\n\nOptions:\n  -n NUM or --lines=N  how many\n  -a FILE or -b FILE  same\n", "x")
        self.assertEqual([o["names"] for o in s["opts"]], [["-n", "--lines"], ["-a", "-b"]], "still one option")

    def test_a_file_or_a_folder(self):
        kind = lambda meta: cliform._kind("", meta, "", [])  # noqa: E731
        self.assertEqual([kind(m) for m in ("dictionary,mask,directory", "file|dir", "FILE or DIR", "dir|folder", "path/to/dir", "dir")],
                         ["file", "file", "file", "folder", "folder", "folder"])

    def test_subcommand_without_a_form_stays_in_the_command(self):
        info = cliform.make("tool", ["update"], {"text": "usage: tool update [-h]\n\n  -h, --help  help\n", "short": "", "why": ""})
        self.assertIsNone(info["spec"])
        self.assertEqual(cliform.shown_command("tool", None, {cliform.EXTRA: "now"}, sub=["update"]), "tool update now")

    def test_wildcards_in_more_arguments(self):
        line = lambda text: cliform.shown_command("ls", None, {cliform.EXTRA: text})  # noqa: E731
        for typed, want in (("*.txt", "ls *.txt"), ("'*.txt'", "ls '*.txt'"), ('"a b"*.[ch]', "ls 'a b'*.[ch]"), (r"\*", "ls '*'"),
                            ("$HOME; x&", "ls '$HOME;' 'x&'"), ("''", "ls ''"), ("a?b", "ls a?b"),
                            ("[!k]*", "ls [!k]*"), ("[^k]*", "ls [^k]*"), ("'[!k]*'", "ls '[!k]*'"), ("!", "ls '!'"),
                            ("[a-zä]*", "ls [a-'zä']*"), ("a-ä [x]", "ls 'a-ä' [x]"), ('"it\'s" *', "ls 'it'\"'\"'s' *")):
            self.assertEqual(line(typed), want, typed)
        self.assertTrue(line("~/logs/*.log").endswith("*.log"))
        self.assertNotIn("~", line("~/logs/*.log"))
        self.assertEqual(cliform.shown_command("ls", None, {cliform.EXTRA: ["*", "a b"]}), "ls '*' 'a b'", "from an older version")
        with self.assertRaises(ValueError):
            line("'open *")

    def test_hashcat_table_and_alternatives(self):
        s = spec("hashcat")
        self.assertEqual([opt(s, n)["kind"] for n in ("-m", "-a", "-o", "--outfile-format", "--quiet", "-V")],
                         ["number", "number", "file", "text", "switch", "switch"])
        self.assertEqual(opt(s, "-m")["help"], "Hash-type, references below (otherwise autodetect)")
        self.assertEqual([(a["name"], a["required"]) for a in s["usages"][0]["args"]],
                         [("hash or hashfile or hccapxfile", True), ("dictionary,mask,directory", False)])
        self.assertEqual(cliform.missing(s, {"hash": "a.txt"}), [])
        self.assertEqual(cliform.build(s, {"-m": "1000", "hash": "a.txt"}), ["-m", "1000", "a.txt"])
        s = cliform.parse_help("Usage: svc start|stop <name>\n", "svc")
        self.assertEqual([(a["name"], a["choices"]) for a in s["usages"][0]["args"]], [("start,stop", ["start", "stop"]), ("name", [])])

    def test_nmap_placeholders_of_several_words(self):
        s = spec("nmap")
        self.assertEqual([(a["name"], a["required"], a["kind"]) for a in s["usages"][0]["args"]],
                         [("Scan Type", False, "words"), ("target specification", True, "words")])
        self.assertEqual(cliform.build(s, {"-F": True, "target specification": "10.0.0.1 10.0.0.2"}), ["-F", "10.0.0.1", "10.0.0.2"])
        s = cliform.parse_help("Usage: tool [options] file(s)\n\nOptions:\n  -a  all\n", "tool")
        self.assertEqual([(a["name"], a["repeat"]) for a in s["usages"][0]["args"]], [("file", True)])
        s = cliform.parse_help("Usage: tool [command arguments]\n\nOptions:\n  -a  all\n", "tool")
        self.assertEqual(names(s)[0], "command", "a command stays a word of its own")

    def test_values_of_an_option_are_no_arguments(self):
        s = cliform.parse_help("usage: nxc smb [-h] [-u USERNAME [USERNAME ...]] [-p PASSWORD [PASSWORD ...]] [--x [X ...]] [--y [Y]]\n"
                               "               [--chg OLD PASSWORD] [--size W H] target [target ...]\n\npositional arguments:\n"
                               "  target  the host\n\noptions:\n  -u USERNAME [USERNAME ...]  names\n"
                               "  -p PASSWORD [PASSWORD ...]  passwords\n  --x [X ...]  some\n  --y [Y]  one\n"
                               "  --chg OLD PASSWORD  change it\n  --size W H  size\n", "nxc", ["smb"])
        self.assertEqual(names(s), ["target"])
        self.assertEqual([(opt(s, n)["kind"], opt(s, n)["secret"]) for n in ("-p", "--chg", "-u")],
                         [("words", True), ("words", True), ("words", False)])
        v = {"-p": "hunter2 '~/x'", "target": ["h"]}
        self.assertNotIn("hunter2", cliform.shown_command("nxc", s, v))
        self.assertEqual(cliform.without_secrets(s, v), {"target": ["h"]})
        self.assertEqual(cliform.build(s, v)[:3], ["-p", "hunter2", "~/x"], "a password is never changed")
        s = cliform.parse_help("usage: t -f FILE [FILE ...]\n\noptions:\n  -f FILE  a file\n", "t")
        self.assertEqual(names(s), ["FILE"], "outside the option's brackets it is an argument")

    def test_what_is_secret(self):
        for line, want in (("--auth TOKEN", True), ("-p PASS", True), ("-passin arg", True), ("--compass N", False),
                           ("--bypass HOST", False), ("--password PASSWORD  of the wireless device", True), ("--max-tokenize X", False)):
            s = cliform.parse_help("Usage: x [options]\n\nOptions:\n  " + line + "\n  -a  all\n", "x")
            self.assertEqual(s["opts"][0]["secret"], want, line)

    def test_name_behind_an_interpreter(self):
        for line in ("python3 sqlmap [options] URL", "python3 -m sqlmap [options] URL", "/usr/bin/python3.13 ./sqlmap.py [options] URL"):
            s = cliform.parse_help(f"Usage: {line}\n\nOptions:\n  -a  all\n", "sqlmap")
            self.assertEqual((names(s), [o["id"] for o in s["opts"]]), (["URL"], ["-a"]), line)
        s = cliform.parse_help("Usage: bash [options] script\n\nOptions:\n  -a  all\n", "bash")
        self.assertEqual(names(s), ["script"])

    def test_a_list_of_keys_is_no_list_of_subcommands(self):
        s = cliform.parse_help("   SUMMARY OF COMMANDS\n\n  h  H     Display this help.\n  q  :q    Exit.\n  e  ^E    Forward.\n\n"
                               "   OPTIONS\n\n  -i  --ignore-case\n        Ignore case.\n  -N  --LINE-NUMBERS\n        Numbers.\n",
                               "less")
        self.assertEqual(s["subs"], [])
        self.has(s, "-i", "-N")

    def test_nonsense_never_fails(self):
        for t in ("", "\n\n", "Usage:", "usage: [[[{{ | | ]", "-", "--", "\x00\x1b[31m\b\b", "Usage: x " + "[" * 3000,
                  "a" * 100000, "-x " * 20000, "{a," * 5000, "Usage: a\n" + "  -a, " * 3000, "[no-" * 5000,
                  "X := {" * 3000):
            t0 = time.monotonic()
            info = cliform.make("x", (), {"text": t, "short": "", "why": ""})
            self.assertLess(time.monotonic() - t0, 5, repr(t[:20]))
            self.assertTrue(info["ok"] or info["why"])

    def test_every_fixture_survives_json_and_builds(self):
        for d in HELP:
            for f in sorted(os.listdir(d)):
                s = json.loads(json.dumps(cliform.parse_help(text(f[:-4]), f[:-4].split("-")[0])))
                ids = [o["id"] for o in s["opts"]]
                self.assertEqual(len(ids), len(set(ids)), f)
                everything = {o["id"]: True if o["kind"] == "switch" else "v" for o in s["opts"]}
                self.assertTrue(all(isinstance(a, str) for a in cliform.build(s, everything)), f)
                self.assertTrue(all(cliform.label(o) for o in s["opts"]), f)


class AskTests(unittest.TestCase):
    """Which questions a program is asked (nothing is started here)."""

    def ask(self, answers, name="tool"):
        asked = []

        def run(argv):
            asked.append(argv[1:])
            return answers.get(" ".join(argv[1:]), "bad option"), True
        with mock.patch.object(cliform.shutil, "which", lambda n: None):
            return cliform.read_help("/x/" + name, name=name, run=run), asked

    def test_h_is_not_tried_when_it_could_be_an_action(self):
        got, asked = self.ask({"--help": "ssh-keygen: unknown option -- -\n" + text("ssh-keygen")}, "ssh-keygen")
        self.assertEqual(asked, [["--help"]], "ssh-keygen -h starts to make a key")
        self.assertTrue(cliform.make("ssh-keygen", (), got)["ok"])

    def test_h_is_tried_when_offered_or_nothing_else_came(self):
        long = "usage: tool [-a] X\n\noptions:\n  -a  all\n  -b  b\n  -c  c\n"
        for first in ("usage: tool X\nTry 'tool -h' for more.", "usage: tool X\n-h for help", "bad option"):
            got, asked = self.ask({"--help": first, "-h": long})
            self.assertEqual((asked, got["text"].strip()), ([["--help"], ["-h"]], long.strip()), first)


class BuildTests(unittest.TestCase):
    def test_spaces_and_quotes_stay_one_argument(self):
        s = spec("tar")
        v = {"-c": True, "-z": True, "-f": "my \"best\" backup's.tgz", "FILE": ["a b", "$HOME;rm x"]}
        argv = cliform.build(s, v)
        self.assertEqual(argv, ["-czf", "my \"best\" backup's.tgz", "a b", "$HOME;rm x"])
        self.assertEqual(shlex.split(cliform.shown_command("tar", s, v)), ["tar"] + argv)

    def test_leading_dashes(self):
        self.assertEqual(cliform.build(spec("tar"), {"-c": True, "FILE": ["-odd", "b"]}), ["-c", "--", "-odd", "b"])
        self.assertEqual(cliform.build(spec("grep"), {"-e": "-x", "FILE": ["a"]}), ["--regexp=-x", "a"])
        # programs with one-dash words may not know "--": the file is named so that it can't be an option
        self.assertEqual(cliform.build(spec("ffmpeg"), {"outfile": ["-o.mkv"]}), ["./-o.mkv"])
        self.assertEqual(cliform.build(spec("tar"), {"-f": "-", "-x": True}), ["-xf", "-"], "- is standard input")

    def test_values_that_can_be_left_out(self):
        s = spec("ls")
        self.assertEqual(cliform.build(s, {"--color": True}), ["--color"])
        self.assertEqual(cliform.build(s, {"--color": "auto"}), ["--color=auto"])
        self.assertEqual(cliform.build(s, {"--color": None, "-l": False}), [])

    def test_repeated_negated_and_extra(self):
        s = spec("pip")
        self.assertEqual(cliform.build(s, {"-v": 3}), ["-v", "-v", "-v"])
        c = spec("git-clone", "git", ["clone"])
        self.assertEqual(cliform.build(c, {"--config": 0, "-v": "no"}), ["--no-verbose"])
        self.assertEqual(cliform.build(c, {"-c": ["a=1", "b=2 3"]}), ["-c", "a=1", "-c", "b=2 3"])
        self.assertEqual(cliform.build(c, {cliform.EXTRA: "--x 'a b'"}), ["--x", "a b"])
        with self.assertRaisesRegex(ValueError, "quote is not closed"):
            cliform.build(c, {cliform.EXTRA: "don't"})

    def test_home_folder(self):
        home, s = os.path.expanduser("~/a.tgz"), spec("tar")
        self.assertEqual(cliform.build(s, {"-x": True, "-f": "~/a.tgz", "FILE": ["~/a.tgz", "b~"]}), ["-xf", home, home, "b~"])
        self.assertEqual(cliform.build(s, {cliform.EXTRA: "~/a.tgz $HOME"}), [home, "$HOME"])

    def test_words_are_split_once(self):
        s = cliform.parse_help("Usage: nice [OPTION] [COMMAND [ARG]...]\n\n  -n, --adjustment=N   add N\n", "nice")
        self.assertEqual(s["usages"][0]["args"][0]["kind"], "words")
        self.assertEqual(cliform.build(s, {"COMMAND": 'cp "my file" backup'}), ["cp", "my file", "backup"])
        self.assertEqual(cliform.build(s, {"COMMAND": ["cp", "it's here"]}), ["cp", "it's here"], "kept by an older version")

    def test_no_window_for_graphical_programs(self):
        with mock.patch.dict(os.environ, DISPLAY=":0", WAYLAND_DISPLAY="wayland-0", WAYLAND_SOCKET="7"):
            env = cliform._help_env()
        self.assertEqual((env.get("DISPLAY"), env.get("WAYLAND_SOCKET"), env["WAYLAND_DISPLAY"]), (None, None, "tapdeck-none"))

    def test_passwords_are_hidden_and_not_kept(self):
        s = spec("ssh-keygen")
        v = {"-N": "hunter2", "-f": "key"}
        self.assertNotIn("hunter2", cliform.shown_command("ssh-keygen", s, v))
        self.assertIn("hunter2", cliform.shown_command("ssh-keygen", s, v, hide=False))
        self.assertEqual(cliform.without_secrets(s, v), {"-f": "key"})


@unittest.skipUnless(os.name == "posix", "runs small shell scripts")
class RunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, HOME=self.tmp.name, PATH=self.tmp.name + os.pathsep + os.environ["PATH"])
        env.start()
        self.addCleanup(env.stop)

    def tool(self, name, body):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        return path

    def test_hanging_tool_is_ended_with_its_children(self):
        mark = os.path.join(self.tmp.name, "pid")
        self.tool("hangs", f"sleep 300 &\necho $! > {mark}\nsleep 300\n")
        t0 = time.monotonic()
        with mock.patch.object(cliform, "TIMEOUT", 1.0), mock.patch.object(cliform.run_capped, "__defaults__", (1.0, 1000)):
            info = cliform.load("hangs")
        self.assertLess(time.monotonic() - t0, 12)
        self.assertFalse(info["ok"])
        self.assertIn("did not answer", info["why"])
        with open(mark) as fh:
            pid = int(fh.read())
        for _ in range(40):
            try:
                with open(f"/proc/{pid}/stat") as fh:
                    gone = fh.read().rsplit(")", 1)[1].split()[0] == "Z"
            except OSError:
                gone = True
            if gone:
                break
            time.sleep(0.05)
        self.assertTrue(gone, "the background child is still running")

    def test_fifty_megabytes(self):
        self.tool("floods", "head -c 50000000 /dev/zero | tr '\\0' 'x'\n")
        t0 = time.monotonic()
        text_, finished = cliform.run_capped([os.path.join(self.tmp.name, "floods"), "--help"])
        self.assertLessEqual(len(text_), cliform.MAX_OUTPUT)
        self.assertFalse(finished)
        info = cliform.load("floods")
        self.assertFalse(info["ok"])
        self.assertTrue(info["why"])
        self.assertLess(time.monotonic() - t0, 25)

    def test_no_help_and_no_program(self):
        self.tool("mute", "exit 0\n")
        info = cliform.load("mute")
        self.assertEqual((info["ok"], info["spec"]), (False, None))
        self.assertIn("no help text", info["why"])
        self.assertIn("no program called", cliform.load("not-there-at-all")["why"])

    def test_how_it_is_started(self):
        log = os.path.join(self.tmp.name, "calls")
        self.tool("spy", f'echo "[$*] in $(ls | wc -l) stdin=$(cat | wc -c) display=$DISPLAY $TERM $LC_ALL" >> {log}\n'
                         '[ -t 0 ] || [ -t 1 ] && echo tty >> ' + log + "\necho nothing useful\n")
        with mock.patch.dict(os.environ, DISPLAY=":9"):
            cliform.load("spy")
        with open(log, encoding="utf-8") as fh:
            calls = fh.read().splitlines()
        self.assertTrue(calls)
        for c in calls:
            self.assertNotIn("[]", c, "never without arguments")
            self.assertRegex(c, r"in 0 stdin=0 display= dumb C.UTF-8$")
        self.assertEqual([c.split("]")[0] for c in calls], ["[--help", "[-h"], "the word help only when it is offered")

    def test_power_commands_get_no_short_option(self):
        log = os.path.join(self.tmp.name, "calls")
        path = self.tool("halt", f'echo "$*" >> {log}\n')
        cliform.read_help(path)
        with open(log, encoding="utf-8") as fh:
            self.assertEqual(fh.read().split(), ["--help"])

    def test_help_word_and_other_flag(self):
        self.tool("wordy", 'if [ "$1" = help ]; then printf "Usage: wordy [-a] [-b FILE] NAME\\n\\nOptions:\\n  -a  all\\n  '
                           '-b FILE  other\\n"; else echo "unknown option, try: wordy help"; fi\n')
        self.assertEqual(names(cliform.load("wordy")["spec"]), ["NAME"])
        self.tool("shorty", 'if [ "$1" = -h ]; then printf "Usage: shorty [-a] NAME\\n\\nOptions:\\n  -a  all\\n  -b  other\\n'
                            '  -c  more\\n"; else echo "bad option"; fi\n')
        self.assertIsNotNone(opt(cliform.load("shorty")["spec"], "-c"))

    def test_remembered_until_the_program_changes(self):
        path = self.tool("cached", 'echo x >> "$HOME/runs"\nprintf "Usage: cached [-a] FILE\\n\\nOptions:\\n  -a  all\\n  -b  b\\n  -c  c\\n"\n')
        runs = lambda: len(open(os.path.join(self.tmp.name, "runs")).read().split())
        first = cliform.load("cached")
        n = runs()
        self.assertEqual(cliform.load("cached"), first)
        self.assertEqual(runs(), n)
        os.utime(path, (1, 1))
        cliform.load("cached")
        self.assertGreater(runs(), n)
        self.assertIn("cached", cliform.programs())
        self.assertEqual(cliform.find_programs(["scatter", "cat", "concat", "catalog"], "cat"), ["cat", "catalog", "concat", "scatter"])


@unittest.skipUnless(sys.platform.startswith("linux"), "needs the programs of a Linux system")
class InstalledToolTests(unittest.TestCase):
    """The parser against what the installed programs print today."""
    WANT = {"ls": ["-l", "-a", "--sort"], "tar": ["-c", "-x", "-f", "--exclude"], "grep": ["-i", "-r", "-E", "--color"],
            "find": ["-name", "-type", "-maxdepth"], "ps": ["-e", "-f", "--sort"], "dpkg": ["-i", "-l", "--root"],
            "python3": ["-c", "-m", "-u"], "df": ["-h", "-T"], "sort": ["-n", "-k", "-u"], "cp": ["-r", "-a"]}
    SUBS = {"git": ["clone", "status", "commit"], "apt-get": ["update", "install"], "ip": ["link", "address", "route"]}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def load(self, tool, sub=()):
        info = cliform.load(tool, sub)
        self.assertTrue(info["ok"], f"{tool}: {info['why']}\n{info['text'][:600]}")
        return info["spec"]

    def test_options(self):
        for tool, wanted in self.WANT.items():
            if shutil.which(tool):
                with self.subTest(tool=tool):
                    s = self.load(tool)
                    lost = [w for w in wanted if opt(s, w) is None]
                    self.assertEqual(lost, [], f"{tool} has {[o['names'] for o in s['opts']][:80]}")

    def test_subcommands(self):
        for tool, wanted in self.SUBS.items():
            if shutil.which(tool):
                with self.subTest(tool=tool):
                    subs = [x[0] for x in self.load(tool)["subs"]]
                    self.assertEqual([w for w in wanted if w not in subs], [], subs)
        if shutil.which("git"):
            s = self.load("git", ["clone"])
            self.assertIsNotNone(opt(s, "--depth"))
            self.assertIn("repo", names(s)[0])

    def test_the_built_command_runs(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            for n in ("a b.txt", "-odd.txt"):
                with open(os.path.join(d, n), "w") as fh:
                    fh.write("x")
            argv = cliform.build(self.load("tar"), {"-c": True, "-z": True, "-f": "out one.tgz", "FILE": ["a b.txt", "-odd.txt"]})
            subprocess.run(["tar"] + argv, cwd=d, check=True)
            out = subprocess.run(["tar"] + cliform.build(self.load("tar"), {"-t": True, "-f": "out one.tgz"}), cwd=d, check=True,
                                 capture_output=True, text=True).stdout
            self.assertEqual(out.split("\n")[:2], ["a b.txt", "-odd.txt"])


if __name__ == "__main__":
    unittest.main()
