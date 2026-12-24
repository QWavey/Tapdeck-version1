"""Runs, results, own scripts and tapdeck-ui: everything that needs no window."""
import json
import os
import shlex
import socket
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import cliform, numberpad, pages_guide, runs, scripts, uicli, uiserver  # noqa: E402

HELP = ("Usage: grab [OPTION]... URL [DIR]\nFetch things.\n\n  -o, --output=FILE   write to FILE\n  -q, --quiet         say nothing\n"
        "  -p, --password=PASS   the password\n  -n, --number=N   how many (default: 3)\n")


def spec_of(text, name="grab"):
    return cliform.make(name, (), {"text": text, "short": "", "why": ""})["spec"]


def request(spec=None, values=None, **kw):
    return dict({"title": "grab", "tool": "grab", "sub": [], "saved": None, "plain": False, "spec": spec, "values": values or {},
                 "root": False, "cwd": ""}, **kw)


class UsageLineTests(unittest.TestCase):
    """Help texts that were read wrongly: the command was another one than the form showed."""

    def read(self, name, text):
        from tapdeck import cliform
        spec = cliform.parse_help(text, name)
        return {n: o for o in spec["opts"] for n in o["names"]}, [a["name"] for a in spec["usages"][0]["args"] if a["required"]], spec

    def test_pieces_of_one_word(self):
        opts, need, spec = self.read("ssh", "usage: ssh [-46AaCf] [-c cipher_spec] [-D [bind_address:]port] [-p port]\n           [-w local_tun[:remote_tun]] destination [command [argument ...]]\n")
        self.assertEqual((opts["-D"]["kind"], opts["-w"]["meta"], need), ("text", "local_tun:remote_tun", ["destination"]))
        self.assertEqual([a["name"] for a in spec["usages"][0]["args"]], ["destination", "command", "argument"])
        self.assertEqual(self.read("chown", "Usage: chown [OPTION]... [OWNER][:[GROUP]] FILE...\n")[1], ["OWNER:GROUP", "FILE"])

    def test_ip(self):
        from tapdeck import cliform
        address = ("Usage: ip address {add|change|replace} IFADDR dev IFNAME [ LIFETIME ]\n       ip address {save|flush} [ dev IFNAME ] [ scope SCOPE-ID ]\n"
                   "       ip address [ show [ dev IFNAME ] [ scope SCOPE-ID ] ]\nIFADDR := PREFIX | ADDR peer PREFIX\nSCOPE-ID := [ host | link | global | NUMBER ]\n"
                   "LIFETIME := [ valid_lft LFT ] [ preferred_lft LFT ]\n")
        route = ("Usage: ip route { list | flush } SELECTOR\n       ip route get [ to ] ADDRESS\n                            [ from ADDRESS iif STRING ]\n"
                 "                            [ oif STRING ]\n       ip route { add | del } ROUTE\nSELECTOR := [ root PREFIX ] [ match PREFIX ]\nROUTE := NODE_SPEC [ INFO_SPEC ]\n")

        def line(sub, text, usage, **values):
            spec = cliform.parse_help(text, "ip", (sub,))
            by = {a["name"]: a["id"] for a in spec["usages"][usage]["args"]}
            by.update({o["names"][0]: o["id"] for o in spec["opts"]})
            got = {by[k]: v for k, v in values.items()}
            got[cliform.USAGE] = usage
            return " ".join(cliform.build(spec, got)), cliform.missing(spec, got)
        self.assertEqual(line("address", address, 2, dev="wlan0"), ("show dev wlan0", []))
        self.assertEqual(line("address", address, 1, **{"save,flush": "flush", "dev": "wlan0"}), ("flush dev wlan0", []))
        self.assertEqual(line("address", address, 0, **{"add,change,replace": "add", "IFADDR": "10.0.0.2/24", "IFNAME": "eth0"}), ("add 10.0.0.2/24 dev eth0", []))
        self.assertEqual(line("route", route, 1, ADDRESS="1.1.1.1"), ("get 1.1.1.1", []))
        self.assertEqual(line("route", route, 1, ADDRESS="1.1.1.1", to="to"), ("get to 1.1.1.1", []))
        self.assertEqual(line("route", route, 0, **{"list,flush": "list"}), ("list", []))
        spec = cliform.parse_help(route, "ip", ("route",))
        values = {a["id"]: v for a, v in zip(spec["usages"][2]["args"], ("add", "default via 192.168.1.1"))}
        self.assertEqual(cliform.build(spec, {**values, cliform.USAGE: 2}), ["add", "default", "via", "192.168.1.1"])

    def test_words_that_explain_a_line(self):
        self.assertEqual(self.read("vim", "Usage: vim [arguments] [file ..]       edit specified file(s)\n   or: vim [arguments] -               read text from stdin\n\n"
                                          "Arguments:\n   -R\t\t\tReadonly mode\n")[1], [])
        self.assertEqual(self.read("perl", "Usage: perl [switches] [--] [programfile] [arguments]\n  -0[octal/hexadecimal] specify record separator (\\0, if no argument)\n"
                                           "  -a                    autosplit mode with -n or -p\n")[1], [])

    def test_options_joined_by_a_slash(self):
        opts, _, spec = self.read("nmap", "Usage: nmap [Scan Type(s)] [Options] {target specification}\nSCAN TECHNIQUES:\n  -sS/sT/sA: TCP SYN/Connect()/ACK scans\n"
                                          "  --min-hostgroup/max-hostgroup <size>: Parallel host scan group sizes\n  -f; --mtu <val>: fragment packets\n"
                                          "  -g/--source-port <portnum>: Use given port number\n  -oN/-oX <file>: Output scan in normal or XML\n")
        self.assertLessEqual({"-sS", "-sT", "-sA", "--min-hostgroup", "--max-hostgroup", "-f", "--mtu", "-oN", "-oX"}, set(opts))
        self.assertIsNot(opts["-oN"], opts["-oX"])
        self.assertIs(opts["-g"], opts["--source-port"])
        self.assertEqual([bool(opts[n]["meta"]) for n in ("-sT", "--max-hostgroup", "-f", "--mtu", "-oX")], [False, True, False, True, True])


class TypedSecretTests(unittest.TestCase):
    """A password typed under "More arguments"."""
    HELP = "Usage: get [OPTION]... URL\n\nOptions:\n  -p, --password=PASS     the password\n  -o, --output=FILE       where to\n  -v, --verbose           say more\n"

    def test_never_kept_or_shown(self):
        from tapdeck import cliform, runs
        spec = cliform.parse_help(self.HELP, "get")
        self.assertTrue(any(o["secret"] for o in spec["opts"]), spec["opts"])
        for typed, rest in (("--password=hunter22 -v *.txt", "-v *.txt"), ("-v -p 'hunter 22'", "-v"), ("--password hunter22", None)):
            values = {cliform.EXTRA: typed}
            self.assertEqual(cliform.without_secrets(spec, values).get(cliform.EXTRA), rest, typed)
            self.assertNotIn("hunter", cliform.shown_command("get", spec, values))
            self.assertIn("hunter", cliform.shown_command("get", spec, values, hide=False))
            self.assertTrue(any("hunter" in x for x in runs.secrets(spec, values)))
        harmless = {cliform.EXTRA: "-v --output=a.txt '*.x'"}
        self.assertEqual(cliform.without_secrets(spec, harmless), harmless)

    def test_value_that_starts_with_a_dash(self):
        from tapdeck import cliform
        spec = cliform.parse_help("usage: t [-h] [--pattern PATTERN] host\n\noptions:\n  --pattern PATTERN  what to find\n", "t")
        opt = next(o for o in spec["opts"] if "--pattern" in o["names"])
        self.assertEqual(cliform._option_argv(opt, "-foo"), ["--pattern=-foo"])
        self.assertEqual(cliform._option_argv(opt, "foo"), ["--pattern", "foo"])


class RunTests(unittest.TestCase):
    def test_states(self):
        def ended(code, stopping=False):
            r = runs.Run(request())
            r.stopping = stopping
            r.finish(code)
            return r.state
        self.assertEqual([ended(0), ended(2), ended(-11), ended(130), ended(None), ended(1, True), ended(0, True)],
                         ["done", "failed", "failed", "stopped", "stopped", "stopped", "stopped"])
        r = runs.Run(request())
        self.assertEqual(r.headline(), "Running 0:00")
        r.t0 -= 72
        r.finish(0)
        self.assertEqual(r.headline(), "Done in 1:12")
        self.assertEqual((runs.clock(3725), runs.fail_text(-9), runs.fail_text(2)), ("1:02:05", "signal 9", "code 2"))

    def test_a_usage_error_is_a_failure_and_a_closed_terminal_is_not(self):
        r = runs.Run(request())
        r.finish(129, "usage: git clone")            # git's code for a wrong use
        self.assertEqual((r.state, r.hint[0]), ("failed", "option"))

    def test_refused_login_is_not_about_root(self):
        for text in ("me@host: Permission denied (publickey,password).", "Permission denied, please try again.",
                     "Access denied for user 'x'"):
            self.assertEqual(runs.why(text, 255)[0], "login", text)
        self.assertEqual(runs.why("open /dev/x: Permission denied", 1)[0], "root")

    def test_password_broken_at_the_edge_of_the_terminal(self):
        for text in ("token hunter22x", "token hun\nter22x", "h\nunter22\nx"):
            self.assertNotIn("22", runs.redact(text, ["hunter22x"]), text)
        self.assertEqual(runs.redact("my big\nsecret!", ["my big secret"]), "•••!", "the space at the edge is not in the text")
        self.assertEqual(runs.redact("a b", ["      "]), "a b")
        self.assertIn("hunter22", runs.secrets(spec_of(HELP), {"-p": "me:hunter22"}), "printed without the name in front")
        self.assertIn("two words", runs.secrets(spec_of(HELP), {"-p": "me 'two words'"}), "name and password in one field")

    def test_plain_reasons(self):
        for text, want in (("socket: Operation not permitted", "root"), ("You must be root to run this", "root"),
                           ("this requires root privileges.", "root"), ("Are you root?", "root"),
                           ("curl: (6) Could not resolve host: x", "net"), ("ls: cannot access 'x': No such file or directory", "file"),
                           ("bash: foo: command not found", "missing"), ("foo: unrecognized option '--x'", "option"),
                           ("No space left on device", "disk")):
            self.assertEqual((runs.why(text, 1) or ("",))[0], want, text)
        self.assertIsNone(runs.why("3 hosts were down", 1))
        self.assertEqual(runs.why("Permission denied", 1, root=True)[0], "denied", "root again would not help")
        self.assertEqual(runs.why("", 127)[0], "missing")
        self.assertIsNone(runs.why("Permission denied\n" + "fine\n" * 40, 1), "only the end counts")

    def test_password_prompt(self):
        self.assertTrue(runs.asks_password("[sudo] password for kali: "))
        self.assertFalse(runs.asks_password("password changed"))

    def test_command_line(self):
        spec = spec_of(HELP)
        vals = {"URL": "http://a/b c", "-p": "hunter22"}
        self.assertNotIn("hunter22", runs.command_line("grab", spec, vals))
        self.assertEqual(shlex.split(runs.command_line("grab", spec, vals, root=True, cwd="/my dir", hide=False)),
                         ["cd", "/my dir", "&&", "sudo", "grab", "--password=hunter22", "http://a/b c"]
                         if "--password=hunter22" in runs.command_line("grab", spec, vals, hide=False) else
                         ["cd", "/my dir", "&&", "sudo", "grab", "-p", "hunter22", "http://a/b c"])


class ResultTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.res = runs.Results(os.path.join(self.tmp.name, "results"), keep=3)

    def add(self, text="hello", code=0, **kw):
        r = runs.Run(request(**kw))
        r.finish(code, text)
        return self.res.add(r, text)

    def test_newest_first_and_only_the_last_ones_stay(self):
        for i in range(5):
            self.add(f"run {i}", title=f"n{i}")
        self.assertEqual([x["title"] for x in self.res.items()], ["n4", "n3", "n2"])
        self.assertEqual(len([f for f in os.listdir(self.res.folder) if f.endswith(".txt")]), 3)
        first = self.res.items()[0]
        with open(self.res.path(first), encoding="utf-8") as fh:
            self.assertIn("run 4", fh.read())
        self.res.delete(first)
        self.assertEqual([x["title"] for x in self.res.items()], ["n3", "n2"])
        self.res.clear()
        self.assertEqual((self.res.items(), os.listdir(self.res.folder)), ([], ["index.json"]))

    def test_no_password_anywhere(self):
        spec = spec_of(HELP)
        item = self.add("login with hunter22 ok", spec=spec, values={"URL": "x", "-p": "hunter22"})
        self.assertTrue(item["secret"])
        for f in os.listdir(self.res.folder):
            with open(os.path.join(self.res.folder, f), encoding="utf-8") as fh:
                self.assertNotIn("hunter22", fh.read(), f)
        self.assertEqual(self.res.items()[0]["values"], {"URL": "x"})

    @unittest.skipUnless(os.name == "posix", "file rights")
    def test_only_for_the_owner(self):
        self.add()
        for f in os.listdir(self.res.folder):
            self.assertEqual(os.stat(os.path.join(self.res.folder, f)).st_mode & 0o077, 0, f)

    def test_long_output_keeps_its_end(self):
        item = self.add("x" * 99 + "\n" + "line\n" * 90000 + "the end")
        with open(self.res.path(item), encoding="utf-8") as fh:
            text = fh.read()
        self.assertLess(len(text), runs.MAX_TEXT + 2000)
        self.assertTrue(text.endswith("the end\n"))
        self.assertIn("left out", text)

    def test_lost_beginning_is_said(self):
        r = runs.Run(request())
        r.finish(0)
        with open(self.res.path(self.res.add(r, "short", cut=True)), encoding="utf-8") as fh:
            self.assertIn("left out", fh.read())

    def test_file_name_that_is_no_text(self):
        item = self.add("ok", values={cliform.EXTRA: "old\udce4name"})
        with open(self.res.path(item), encoding="utf-8") as fh:
            self.assertIn("ok", fh.read())
        self.assertEqual(len(self.res.items()), 1)

    def test_damaged_index(self):
        self.add()
        for bad in ("{", "[1, {\"file\": \"../../x\"}]", "{}"):
            with open(os.path.join(self.res.folder, "index.json"), "w", encoding="utf-8") as fh:
                fh.write(bad)
            self.assertEqual(self.res.items(), [])
        self.add()
        self.assertEqual(len(self.res.items()), 1)

    def test_when(self):
        now = time.mktime((2026, 12, 23, 10, 0, 0, 0, 0, -1))
        self.assertEqual([runs.when(now - 3600, now), runs.when(now - 11 * 3600, now)], ["09:00", "yesterday 23:00"])


class ScriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(path, 0o755)
        return path

    def test_header(self):
        s = scripts.read(self.write("a.sh", "#!/bin/sh\n# title: My thing\n#Description: does it\n# Needs: sh, no-such-prog\n# Category: Net\n"
                                            "# Ask: HOST | Which host?\n# Ask: bad name | x\n# Ask: N | How many? | number | 5\n"
                                            "# Ask: MODE | Which mode? | choice: fast, slow | fast\n# Ask: WHO | Who? | text optional\n"
                                            "# Ask: PW | Password? | password\n# Ask: ALL | All? | yes/no | yes\n# Ask: C | c | a/b/c\n"))
        self.assertEqual((s["title"], s["description"], s["category"], s["needs"]), ("My thing", "does it", "Net", ["sh", "no-such-prog"]))
        a = {x["name"]: x for x in s["asks"]}
        self.assertEqual(list(a), ["HOST", "N", "MODE", "WHO", "PW", "ALL", "C"])
        self.assertEqual([x["required"] for x in s["asks"]], [True, False, False, False, True, False, True])
        self.assertEqual([x["kind"] for x in s["asks"]], ["text", "number", "choice", "text", "text", "switch", "choice"])
        self.assertEqual((a["MODE"]["choices"], a["C"]["choices"], a["PW"]["secret"], a["ALL"]["on"]),
                         (["fast", "slow"], ["a", "b", "c"], True, True))

    def test_what_is_listed(self):
        self.write("no_header.sh", "#!/bin/sh\necho hi\n")
        self.write("b.sh", "#!/bin/sh\n# Title: Bee\n# Category: Zoo\n")
        self.write("notes.txt", "# Title: not a script\n")
        self.write(".hidden", "#!/bin/sh\n# Title: x\n")
        self.write("data", "just text\n")
        self.assertEqual([x["title"] for x in scripts.scan([self.tmp.name, "/nowhere"])], ["Bee", "No header"])

    def test_command(self):
        path = self.write("my s.sh", "#!/bin/sh\n# Ask: A | a? \n# Ask: PATH | which? | text\n# Ask: PW | pw? | password\n# Ask: X | x? | yes/no\n"
                                     "# Ask: D | d? | text | it's\n")
        spec = scripts.info(path)["spec"]
        vals = {"A": "one two; rm -rf /", "PATH": "/p", "PW": "hunter22", "X": True}
        line = scripts.command(spec, vals, hide=False)
        self.assertEqual(shlex.split(line), ["A=one two; rm -rf /", "X=yes", "D=it's", path, "one two; rm -rf /", "/p", "", "yes", "it's"])
        self.assertNotIn("hunter22", line, "other users could read it in the list of processes")
        self.assertEqual(scripts.secret_env(spec, vals), {"PW": "hunter22"})
        self.assertIn("PW=•••", scripts.command(spec, vals))
        line = scripts.command(spec, vals, hide=False, root=True)
        self.assertTrue(line.startswith("sudo --preserve-env=PW A="))
        words = shlex.split(line)
        self.assertEqual(words[words.index(path) - 2], "env", "sudo has a path of its own")
        self.assertTrue(words[words.index(path) - 1].endswith(":" + os.path.expanduser("~/.local/bin")), "tapdeck-ui is found")
        self.assertNotIn(".local/bin", scripts.command(spec, vals, root=True), "not in the line that is shown")
        self.assertEqual(cliform.missing(spec, {}), ["A", "PATH", "PW"])
        self.assertNotIn("hunter22", scripts.summary(spec, vals))

    def test_example(self):
        path = scripts.create_example(os.path.join(self.tmp.name, "Tapdeck"))
        s = scripts.read(path)
        self.assertEqual((s["title"], [a["name"] for a in s["asks"]]), ("Disk space report", ["FOLDER", "COUNT", "HIDDEN"]))
        self.assertEqual(cliform.missing(scripts.info(path)["spec"], {}), [], "everything has an answer already")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("# mine\n")
        scripts.create_example(os.path.dirname(path))
        with open(path, encoding="utf-8") as fh:
            self.assertIn("# mine", fh.read(), "a changed example is never written over")
        self.assertIn("gone", scripts.info(path + "x")["why"])


class QuestionTests(unittest.TestCase):
    def test_what_is_asked(self):
        spec = spec_of(HELP)
        asked, offered = pages_guide.questions(spec, {})
        self.assertEqual([q["id"] for q in asked], ["URL", "DIR"])
        self.assertIn("-o", [q["id"] for q in offered])
        self.assertEqual(pages_guide.wording(asked[0])[1:], ("URL", ""))
        self.assertEqual(pages_guide.wording(asked[1])[1], "Which folder?")
        opt = {o["id"]: o for o in spec["opts"]}
        self.assertEqual(pages_guide.wording(opt["-q"])[1], "Say nothing?")
        self.assertEqual(pages_guide.wording(opt["-n"])[1:], ("Number", "How many (default: 3)"))

    def test_several_ways(self):
        spec = spec_of("usage: key [-v] file\n       key -l -f keyfile\n\n  -l  list them\n  -f keyfile  the file\n", "key")
        self.assertEqual(pages_guide.questions(spec, {})[0][0]["kind"], "usage")
        self.assertIn("-f", [q["id"] for q in pages_guide.questions(spec, {cliform.USAGE: 1})[0]])

    def test_first_sentence(self):
        self.assertEqual(pages_guide.first_sentence("stop after <count> replies. More text here."), "Stop after count replies")
        self.assertEqual(pages_guide.first_sentence(""), "")

    def test_number_steps(self):
        self.assertEqual([numberpad.stepped(*a) for a in (("5", 1), ("0", -1), ("-2", -1), ("", 1), ("", -1), ("10M", 1), ("1.5", 1), ("abc", 1))],
                         ["6", "0", "-3", "1", "0", "11M", "2.5", "abc"])


class UiCliTests(unittest.TestCase):
    def plain(self, argv, *typed):
        it, out = iter(typed), mock.Mock()

        def ask():
            try:
                return next(it)
            except StopIteration:
                raise EOFError from None
        return uicli.plain(uicli.request(argv), ask, out)

    def test_plain_questions(self):
        self.assertEqual(self.plain(["ask-text", "Name?", "Kali"], ""), {"ok": True, "value": "Kali"})
        self.assertEqual(self.plain(["ask-number", "N?"], "x", "7"), {"ok": True, "value": "7"})
        self.assertEqual(self.plain(["pick", "Which?", "red", "blue"], "9", "2"), {"ok": True, "value": "blue"})
        self.assertEqual(self.plain(["pick", "Which?", "red", "blue"], ""), {"ok": False})
        self.assertEqual([self.plain(["confirm", "Sure?"], x)["ok"] for x in ("y", "", "n")], [True, False, False])
        self.assertEqual(self.plain(["ask-text", "Name?"]), {"ok": False}, "end of input = cancelled")

    def test_wrong_use(self):
        for argv in ([], ["dance"], ["pick", "only a question"], ["confirm"]):
            self.assertIsNone(uicli.request(argv), argv)
        with mock.patch("sys.stderr"):
            self.assertEqual(uicli.main(["dance"]), 2)
        with mock.patch("builtins.print") as out:
            self.assertEqual(uicli.main(["pick", "?"] + ["x"] * 250), 2)
        self.assertIn("at most 199", out.call_args[0][0], "says why")
        self.assertIsNotNone(uicli.request(["pick", "?"] + ["x"] * 199))

    def test_exit_codes(self):
        with mock.patch.object(uicli, "connect", return_value=None), mock.patch("builtins.print") as out:
            with mock.patch.object(uicli, "plain", return_value={"ok": True, "value": "x"}):
                self.assertEqual(uicli.main(["ask-text", "?"]), 0)
            out.assert_called_once_with("x")
            with mock.patch.object(uicli, "plain", return_value={"ok": False}):
                self.assertEqual(uicli.main(["confirm", "?"]), 1)


class ServerTests(unittest.TestCase):
    """The real conversation, over a local connection (Windows has no unix sockets in Python)."""

    def setUp(self):
        self.asked, self.gone = [], []
        self.reply = {"ok": True, "value": "blue"}

        def on_ask(req, pids, answer):
            self.asked.append(req)
            if self.reply != "wait":
                answer(self.reply)
        self.srv = uiserver.Server(on_ask, self.gone.append)
        sock = socket.create_server(("127.0.0.1", 0))
        self.addr = sock.getsockname()
        patch = mock.patch.object(uiserver.Server, "peer", staticmethod(lambda conn: 0))
        patch.start()
        self.addCleanup(patch.stop)
        self.srv.serve(sock)
        self.addCleanup(self.srv.stop)

    def send(self, req):
        return uicli.exchange(socket.create_connection(self.addr, timeout=10), req)

    def test_question_and_answer(self):
        self.assertEqual(self.send(uicli.request(["pick", "Which?", "red", "blue"])), self.reply)
        self.assertEqual(self.asked[0]["choices"], ["red", "blue"])

    def test_not_for_us_and_nonsense(self):
        self.reply = None
        self.assertIsNone(self.send(uicli.request(["confirm", "?"])), "then it asks in the terminal")
        n = len(self.asked)
        for bad in ({"kind": "run", "text": "x"}, {"kind": "pick", "text": "x"}, [1], "x"):
            self.assertIsNone(self.send(bad), bad)
        self.assertEqual(len(self.asked), n)

    def test_script_ended_while_asking(self):
        self.reply = "wait"
        s = socket.create_connection(self.addr, timeout=10)
        s.sendall(json.dumps({"kind": "confirm", "text": "?"}).encode() + b"\n")
        end = time.time() + 10
        while not self.asked and time.time() < end:
            time.sleep(0.05)
        s.close()
        while not self.gone and time.time() < end:
            time.sleep(0.05)
        self.assertEqual(self.gone, self.asked)

    def test_control_characters_go(self):
        self.assertEqual(uiserver.clean({"kind": "alert", "text": "a\x1b[2Jb\nc"})["text"], "a[2Jb\nc")

    def test_nothing_is_cut_without_a_sign(self):
        self.assertEqual(uiserver.clean({"kind": "pick", "text": "?", "choices": ["/x" * 200]})["choices"], ["/x" * 200])
        self.assertTrue(uiserver.clean({"kind": "confirm", "text": "a" * 9000})["text"].endswith("…"))
        self.assertEqual(uiserver.clean({"kind": "alert", "text": "b" * 3000})["text"], "b" * 3000)

    def test_parents(self):
        with tempfile.TemporaryDirectory() as d:
            for pid, up in ((40, 30), (30, 20), (20, 1)):
                os.makedirs(f"{d}/{pid}")
                with open(f"{d}/{pid}/stat", "w", encoding="utf-8") as fh:
                    fh.write(f"{pid} (odd ) name) S {up} 1 1")
            self.assertEqual(uiserver.parents(40, d), [40, 30, 20])

    @unittest.skipUnless(hasattr(socket, "AF_UNIX") and os.name == "posix", "needs unix sockets")
    def test_socket_file(self):
        with tempfile.TemporaryDirectory() as d:
            os.chmod(d, 0o700)
            mock.patch.stopall()
            srv = uiserver.Server(lambda req, pids, answer: answer({"ok": os.getpid() in pids}))
            self.assertTrue(srv.start(d))
            path = os.path.join(d, "tapdeck-ui.sock")
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": d}):
                self.assertEqual(uicli.exchange(uicli.connect(), {"kind": "confirm", "text": "?"}), {"ok": True})
            srv.stop()
            self.assertFalse(os.path.exists(path))
            os.chmod(d, 0o777)
            self.assertFalse(uiserver.Server(None).start(d), "not in a folder others can write to")


if __name__ == "__main__":
    unittest.main()
