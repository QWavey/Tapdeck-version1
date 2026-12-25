"""Wi-Fi and Bluetooth: odd names, saved profiles, hotspot, late answers. No hardware needed: nmcli, iw and
the app are faked. The windows at the end are tested in preview mode (skipped where Tk has no display)."""
import argparse
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import bt, net, pages_conn, privileged  # noqa: E402

try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))
except ImportError:
    HAVE_TK = False

ODD = ["Home:Net", "back\\slash", "semi;colon", "it's \"me\"", "Café 📶", "-rf $(reboot)"]


def esc(s):
    """What nmcli -t makes of a name."""
    return s.replace("\\", "\\\\").replace(":", "\\:")


class FakeNmcli:
    """profiles: {name: (ssid, key-mgmt, psk)}; `fail`: {part of the command: (rc, text)}"""

    def __init__(self, profiles, nets=(), fail=None):
        self.profiles, self.nets, self.fail, self.calls = profiles, nets, fail or {}, []

    def __call__(self, argv, timeout=20):
        self.calls.append(argv)
        for part, res in self.fail.items():
            if part in " ".join(argv):
                return res
        fields = argv[argv.index("-g") + 1] if "-g" in argv else ""
        if "NAME,TYPE" in argv:
            return 0, "\n".join(f"{esc(n)}:802-11-wireless" for n in self.profiles) + "\nWired:802-3-ethernet"
        if "wifi" in argv and "list" in argv:
            return 0, "\n".join(f" :{esc(s)}:{sig}:{sec}" for s, sig, sec in self.nets)
        if argv[-3:-1] == ["show", "id"]:
            if argv[-1] not in self.profiles:
                return 10, f"Error: {argv[-1]} - no such connection profile."
            ssid, key, psk = self.profiles[argv[-1]]
            keep = (lambda s: s) if "--escape" in argv else esc
            vals = {"802-11-wireless.ssid": keep(ssid), "802-11-wireless-security.key-mgmt": key,
                    "802-11-wireless-security.psk": keep(psk)}
            vals["802-11-wireless.hidden"] = "yes" if argv[-1] in getattr(self, "hidden", ()) else "no"
            return 0, "\n".join(vals.get(f, "") for f in fields.split(",")) + "\n"
        return 0, ""

    def acts(self):
        return [c for c in self.calls if not {"show", "list"} & set(c)]


class FakeApp:
    """Runs background work at once and writes down what the user would see."""

    def __init__(self, backend=net):
        self.net, self.toasts, self.qr, self.asked, self.roots = backend, [], [], [], []
        self.root = SimpleNamespace(after=lambda ms, fn: self.later.append((ms, fn)))
        self.later = []

    def bg(self, fn, done=None):
        res = fn()
        if done:
            done(res)

    def toast(self, text):
        self.toasts.append(text)

    def show_qr(self, title, payload, lines=()):
        self.qr.append((title, payload, lines[0]))

    def ask_text(self, title, prompt, on_submit, **kw):
        self.asked.append(SimpleNamespace(title=title, prompt=prompt, submit=on_submit, **kw))

    def as_root(self, reason, script, on_done, stdin_text=None, on_cancel=None):
        self.roots.append(SimpleNamespace(script=script, done=on_done, stdin=stdin_text, cancel=on_cancel))

    def sheet(self, title, sub, actions, **kw):
        self.actions = {label: fn for label, _, fn in actions}


def wifi_page(app):
    page = pages_conn.WifiPage.__new__(pages_conn.WifiPage)
    page.app, page.iface, page.st, page.nets, page.scanning = app, "wlan0", None, None, False
    page.loads = []
    page.alive = lambda: True
    page.load = lambda scan=False: page.loads.append(scan)
    return page


def words(script):
    return shlex.split(script)


class IwTests(unittest.TestCase):
    def test_p2p_device_of_the_next_card_does_not_change_the_mode(self):
        out = ("phy#1\n\tInterface wlan1\n\t\ttype monitor\n\t\tchannel 6 (2437 MHz)\n"
               "phy#0\n\tUnnamed/non-netdev interface\n\t\twdev 0x2\n\t\taddr 2e:cf:67:00:00:00\n\t\ttype P2P-device\n"
               "\tInterface wlan0\n\t\tssid type AP\n\t\ttype managed\n"
               "\tUnnamed/non-netdev interface\n\t\ttype P2P-device\n")
        with mock.patch.object(net, "run_user", lambda argv, timeout=20: (0, out)):
            d = net._iw_dev()
        self.assertEqual({k: (v["phy"], v["mode"]) for k, v in d.items()},
                         {"wlan1": ("phy1", "monitor"), "wlan0": ("phy0", "managed")})
        self.assertEqual(d["wlan0"]["ssid"], "type AP")


class NmcliCase(unittest.TestCase):
    def use(self, fake):
        for name in ("run_user", "read_nm"):
            p = mock.patch.object(net, name, fake)
            p.start()
            self.addCleanup(p.stop)
        return fake


class ProfileTests(NmcliCase):
    def test_odd_names_are_recognised_as_saved(self):
        self.use(FakeNmcli({f"p{i} {s}": (s, "wpa-psk", "x") for i, s in enumerate(ODD)}, [(s, 50, "WPA2") for s in ODD]))
        found = {n["ssid"]: n for n in net.scan("wlan0")}
        for i, s in enumerate(ODD):
            self.assertTrue(found[s]["known"], s)
            self.assertEqual(found[s]["profiles"], [f"p{i} {s}"])

    def test_profile_named_like_another_network_does_not_count(self):
        self.use(FakeNmcli({"Cafe": ("Home", "wpa-psk", "x")}, [("Cafe", 50, "WPA2"), ("Home", 40, "WPA2")]))
        self.assertEqual({n["ssid"]: n["known"] for n in net.scan()}, {"Cafe": False, "Home": True})

    def test_own_hotspot_is_no_saved_network(self):
        self.use(FakeNmcli({net.HOTSPOT: ("PocketTerm", "wpa-psk", "x")}, [("PocketTerm", 50, "WPA2")]))
        self.assertFalse(net.scan()[0]["known"])

    def test_status_does_not_read_every_profile(self):
        fake = self.use(FakeNmcli({"A": ("A", "", "")}, [("A", 50, "")]))
        with mock.patch.object(net, "have_nm", lambda: True), \
                mock.patch.object(net, "_iw_dev", lambda: {"wlan0": {"mode": "managed", "ssid": "A"}}):
            self.assertEqual(net.status()["wifi"][0]["name"], "wlan0")
        self.assertFalse([c for c in fake.calls if "NAME,TYPE" in c])

    def test_profile_info(self):
        self.use(FakeNmcli({"MyNet 1": ("My:Net\\", "wpa-psk", "x"), "Open": ("Café", "", "")}))
        self.assertEqual(net.profile_info("MyNet 1"), {"ssid": "My:Net\\", "security": "wpa-psk"})
        self.assertEqual(net.profile_info("Open"), {"ssid": "Café", "security": ""})
        self.assertIsNone(net.profile_info("gone"))

    def test_hidden_and_the_connected_adapter(self):
        fake = self.use(FakeNmcli({"A": ("A", "wpa-psk", "x"), "B": ("B", "wpa-psk", "x")}))
        fake.hidden = ("B",)
        self.assertEqual([net.is_hidden(n) for n in ("A", "B", "gone")], [False, True, False])
        idle, busy = {"name": "wlan0", "connection": None}, {"name": "wlan1", "connection": "Home"}
        self.assertEqual([net.main_adapter(w)["name"] for w in ([idle, busy], [idle], [busy, idle])], ["wlan1", "wlan0", "wlan1"])

    def test_signal_of_each_adapter(self):
        def nm(argv, timeout=20):
            line = " ".join(argv)
            if "DEVICE,TYPE" in line:
                return 0, "wlan0:wifi:connected:Home\nwlan1:wifi:connected:Work\nwlan2:wifi:disconnected:"
            if "list" in argv:
                return 0, "*:Home:70:WPA2" if argv[-1] == "wlan0" else "*:Work:40:WPA2" if argv[-1] == "wlan1" else " :Home:20:WPA2"
            return 0, "enabled"
        with mock.patch.object(net, "read_nm", nm), mock.patch.object(net, "have_nm", lambda: True), mock.patch.object(net, "_iw_dev", dict):
            self.assertEqual([w["signal"] for w in net.status()["wifi"]], [70, 40, None])

    def test_connect_with_profile(self):
        fake = self.use(FakeNmcli({"MyNet": ("MyNet", "wpa-psk", "x"), "MyNet 1": ("MyNet", "wpa-psk", "x")}))
        self.assertTrue(net.connect("MyNet 1", None, "wlan0", profile="MyNet 1")[0])
        self.assertEqual(fake.acts(), [["nmcli", "connection", "up", "id", "MyNet 1", "ifname", "wlan0"]])
        fake.calls.clear()
        net.connect("MyNet", "new password", "wlan0", profile="MyNet 1")
        self.assertEqual(fake.acts(), [["nmcli", "connection", "modify", "id", "MyNet 1", "802-11-wireless-security.psk",
                                        "new password"], ["nmcli", "connection", "up", "id", "MyNet 1", "ifname", "wlan0"]])

    def test_saved_enterprise_network_never_asks_for_a_wifi_password(self):
        secrets = (4, "Error: Connection activation failed: (7) Secrets were required, but not provided.")
        self.use(FakeNmcli({"eduroam": ("eduroam", "wpa-eap", ""), "Home": ("Home", "wpa-psk", "x")},
                           fail={"connection up": secrets}))
        self.assertEqual(net.connect("eduroam"), (False, net.NEEDS_USER, False))
        self.assertIn("Secrets", net.connect("Home")[1])
        self.assertEqual(pages_conn._short(net.NEEDS_USER), net.NEEDS_USER)      # shown in full, not "explained"

    def test_refused_hotspot_change_keeps_the_old_hotspot(self):
        fake = self.use(FakeNmcli({net.HOTSPOT: ("Old", "wpa-psk", "x")}, fail={"modify": (2, "Error: invalid")}))
        self.assertFalse(net.hotspot_on("wlan0", "New", "12345678")[0])
        self.assertFalse([c for c in fake.calls if "delete" in c or "up" in c])
        fake = self.use(FakeNmcli({}))
        self.assertTrue(net.hotspot_on("wlan0", "New", "12345678")[0])
        self.assertEqual(fake.acts(), [net.hotspot_argv("wlan0", "New", "12345678")])

    def test_hotspot_script_quotes_and_has_no_password(self):
        self.assertEqual(net.hotspot_script("wlan0"), net.up_script(net.HOTSPOT, "wlan0"))
        for name in ODD:
            w = words(net.hotspot_script("wlan0", name))
            self.assertEqual(w.count(name), 2)
            self.assertEqual(w.count("$PW"), 2)
            self.assertNotIn("delete", w)

    def test_hotspot_limits(self):
        self.assertIsNone(net.hotspot_name_error("x" * 32))
        self.assertTrue(net.hotspot_name_error("ä" * 17))
        for pw, ok in (("1234567", False), ("12345678", True), ("x" * 63, True), ("x" * 64, False), ("pässword1", False)):
            self.assertEqual(net.hotspot_password_error(pw) is None, ok, pw)


class WifiPageTests(NmcliCase):
    """What a tap leads to, with the profile named differently from the network."""

    def setUp(self):
        self.app = FakeApp()
        self.page = wifi_page(self.app)

    def scan_tap(self, fake):
        self.use(fake)
        self.page._net_tap(net.scan()[0])

    def test_forget_removes_every_profile_of_the_network(self):
        fake = FakeNmcli({"MyNet": ("MyNet", "wpa-psk", "x"), "MyNet 1": ("MyNet", "wpa-psk", "x")}, [("MyNet", 50, "WPA2")])
        self.scan_tap(fake)
        self.app.actions["Forget network"]()
        self.assertEqual(fake.acts(), [["nmcli", "connection", "delete", "id", "MyNet", "id", "MyNet 1"]])
        self.assertEqual(self.app.toasts, ["Forgot MyNet"])

    def test_forget_as_root_uses_the_same_profiles(self):
        self.scan_tap(FakeNmcli({"it's 1": ("MyNet", "wpa-psk", "x")}, [("MyNet", 50, "WPA2")],
                                {"delete": (1, "Error: not authorized")}))
        self.app.actions["Forget network"]()
        self.assertEqual(words(self.app.roots[0].script), ["nmcli", "connection", "delete", "id", "it's 1"])

    def test_share_from_both_lists(self):
        fake = FakeNmcli({"MyNet 1": ("My;Net", "wpa-psk", "pa:ss word")}, [("My;Net", 50, "WPA2")])
        self.scan_tap(fake)
        self.app.actions["Share (QR code)"]()
        self.page._saved_menu({"name": "MyNet 1", "active": True, "autoconnect": True})
        self.app.actions["Share (QR code)"]()
        want = ("My;Net", "WIFI:T:WPA;S:My\\;Net;P:pa\\:ss word;;", "Password: pa:ss word")
        self.assertEqual(self.app.qr, [want, want])

    def test_share_of_a_hidden_network(self):
        self.use(FakeNmcli({"MyNet 1": ("MyNet", "wpa-psk", "secret123")})).hidden = ("MyNet 1",)
        self.page._share("MyNet 1")
        self.assertTrue(self.app.qr[0][1].endswith("H:true;;"), self.app.qr)

    def test_share_says_open_only_for_an_open_network(self):
        self.use(FakeNmcli({"Open": ("Cafe", "", ""), "eduroam": ("eduroam", "wpa-eap", ""), "NoPsk": ("N", "wpa-psk", "")}))
        self.page._share("Open")
        self.assertEqual(self.app.qr, [("Cafe", "WIFI:T:nopass;S:Cafe;;", "Open network")])
        self.page._share("eduroam")
        self.page._share("gone")
        self.assertEqual((len(self.app.qr), len(self.app.toasts), self.app.roots), (1, 2, []))
        self.page._share("NoPsk")                       # asks for sudo; root finds nothing either
        self.app.roots[0].done(0, "")
        self.assertEqual((len(self.app.qr), len(self.app.toasts)), (1, 3))
        self.app.roots[0].done(0, "sudo: warning\nsecret123")
        self.assertIn("P:secret123;", self.app.qr[1][1])

    def test_changed_password_goes_into_the_saved_profile(self):
        fails = {"connection up": (4, "Error: Secrets were required, but not provided.")}
        fake = self.use(FakeNmcli({"MyNet 1": ("MyNet", "wpa-psk", "x")}, fail=fails))
        self.page._saved_menu({"name": "MyNet 1", "active": False, "autoconnect": True})
        self.app.actions["Connect"]()
        self.assertEqual((self.app.asked[0].prompt[:14], self.app.toasts), ("Wrong password", ["Connecting to MyNet 1…"]),
                         "said in the dialog, which would cover a toast")
        fake.fail = {"modify": (1, "Error: not authorized")}
        self.app.asked[0].submit("new password", SimpleNamespace(close=lambda: None))
        self.assertFalse([c for c in fake.calls if "device" in c])
        root = self.app.roots[0]
        self.assertEqual(root.stdin, "new password\n")
        self.assertNotIn("new password", root.script)
        w = words(root.script)
        self.assertEqual(w[w.index("nmcli"):], ["nmcli", "connection", "modify", "id", "MyNet 1",
                                                "802-11-wireless-security.psk", "$PW", "&&"]
                         + words(net.up_script("MyNet 1", "wlan0")))
        root.cancel()
        self.assertEqual(len(self.page.loads), 1, "cancelled: the list is read again")

    def test_password_question(self):
        self.use(FakeNmcli({}))
        self.page._connect({"ssid": "Uni", "known": False, "security": "WPA2 802.1X"})
        self.assertEqual((self.app.toasts, self.app.asked), ([net.NEEDS_USER], []))
        self.page._connect({"ssid": "Cafe", "known": False, "security": "OWE-TM"})
        self.assertEqual((self.app.toasts[-1], self.app.asked), ("Connected to Cafe", []))
        self.page._connect({"ssid": "Home", "known": False, "security": "WPA2"})
        check = self.app.asked[0].validate
        self.assertEqual([check(p) is None for p in ("", "1234567", "12345678", "12345")], [False, False, True, True])

    def test_second_look_after_wifi_comes_back(self):
        for msg, again in (("Wi-Fi on", 1), ("Hotspot off", 1), ("wlan1: monitor mode off", 1),
                           ("wlan1: monitor mode on", 0), ("Wi-Fi off", 0), ("Forgot X", 0)):
            self.app.later.clear()
            self.page._after_action(True, msg)
            self.assertEqual(len(self.app.later), again, msg)

    def test_cancelled_monitor_switch_reads_the_page_again(self):
        sw = SimpleNamespace(set_busy=lambda b: None, set=mock.Mock())
        self.page.mon_row = SimpleNamespace(switch=sw, set_sub=lambda t: None)
        self.page._monitor(True)
        self.app.roots[0].cancel()
        sw.set.assert_called_once_with(False)
        self.assertEqual(self.page.loads, ["list"])

    def test_hotspot_settings_need_wifi(self):
        for radio, mode in ((False, "managed"), (True, "monitor")):
            self.page.st = {"radio": radio, "wifi": [{"name": "wlan0", "mode": mode}], "hotspot": {"active": True}}
            self.page._hotspot_settings()
        self.assertEqual((len(self.app.toasts), self.app.asked), (2, []))


class ReadTests(unittest.TestCase):
    """The real read_nm(), with what NetworkManager prints after its package was updated."""
    WARNING = "Warning: nmcli (1.52.1) and NetworkManager (1.50.0) versions don't match. Restarting is advised.\n"

    def answer(self, table):
        def run(argv, **kw):
            line = " ".join(argv)
            out = next((v for k, v in table.items() if k in line), "")
            return SimpleNamespace(returncode=0, stdout=out, stderr=self.WARNING)
        for p in (mock.patch.object(net.subprocess, "run", run), mock.patch.object(net, "have_nm", lambda: True),
                  mock.patch.object(net.shutil, "which", lambda n: n)):
            p.start()
            self.addCleanup(p.stop)

    def test_version_warning_is_no_value(self):
        self.answer({"radio wifi": "enabled\n", "NAME,TYPE": "MyNet 1:802-11-wireless\n", "IN-USE": " :MyNet:50:WPA2\n",
                     "key-mgmt": "Cafe\n\n", "ssid connection": "MyNet\n", "security.psk": "secret123\n",
                     "connectivity": "full\n"})
        self.assertIs(net.status()["radio"], True)
        self.assertEqual(net.scan()[0]["profiles"], ["MyNet 1"])
        self.assertEqual(net.profile_info("Cafe"), {"ssid": "Cafe", "security": ""})
        self.assertEqual(net.saved_password("MyNet 1"), (True, "secret123", False))
        self.assertEqual(net.hotspot_state()["ssid"], "MyNet")
        self.assertEqual(net.connectivity(), "full")

    def test_spaces_belong_to_names_and_passwords(self):
        self.answer({"NAME,TYPE": "p:802-11-wireless\n", "IN-USE": " :MyNet :50:WPA2\n", "key-mgmt": "MyNet \nwpa-psk\n",
                     "ssid connection": "MyNet \n", "security.psk": " secret 12 \n"})
        self.assertEqual(net.scan()[0]["profiles"], ["p"])
        self.assertEqual(net.saved_profiles(), {"MyNet ": "p"})
        app = FakeApp()
        wifi_page(app)._share("p")
        self.assertEqual(app.qr[0][1], "WIFI:T:WPA;S:MyNet ;P: secret 12 ;;")
        self.assertEqual(net.last_line("sudo: warning\n secret 12 \n", strip=False), " secret 12 ")

    def test_failures_keep_the_error_text(self):
        for effect, want in ((FileNotFoundError("nmcli"), 127), (subprocess.TimeoutExpired("nmcli", 1), 124)):
            with mock.patch.object(net.subprocess, "run", side_effect=effect):
                self.assertEqual(net.read_nm(["nmcli"])[0], want)
        res = SimpleNamespace(returncode=8, stdout="", stderr="Error: NetworkManager is not running.\n")
        with mock.patch.object(net.subprocess, "run", return_value=res):
            self.assertEqual(net.read_nm(["nmcli"]), (8, "Error: NetworkManager is not running."))


MISMATCH = ("Error: device 'wlan1' not compatible with connection 'X': The interface names of the device and the "
            "connection didn't match.")
MISMATCH2 = ("Error: Connection activation failed: Connection 'X' is not available on device wlan1 because profile is "
             "not compatible with device (mismatching interface name)")


class OtherAdapterTests(NmcliCase):
    """A profile made on wlan0 is started on wlan1."""

    def tied(self, text, fail=None):
        fake = self.use(FakeNmcli({"X": ("X", "wpa-psk", "x"), net.HOTSPOT: ("H", "wpa-psk", "x")}, fail=fail))

        def run(argv, timeout=20):
            res = fake(argv, timeout)
            freed = any("connection.interface-name" in c for c in fake.calls)
            return (4, text) if "up" in argv and not freed else res
        self.use(run)
        return fake

    def test_profile_is_freed_only_after_that_failure(self):
        for text in (MISMATCH, MISMATCH2):
            for start, name in ((lambda: net.connect("X", None, "wlan1"), "X"), (lambda: net.hotspot_on("wlan1"), net.HOTSPOT)):
                fake = self.tied(text)
                self.assertTrue(start()[0])
                up = net.up_argv(name, "wlan1")
                self.assertEqual(fake.acts(), [up, net.modify_argv(name, {"connection.interface-name": ""}), up])
        fake = self.tied("Error: something else")
        self.assertFalse(net.connect("X", None, "wlan1")[0])
        self.assertEqual(len(fake.acts()), 1)

    def test_refused_change_goes_on_as_root(self):
        self.tied(MISMATCH, fail={"modify": (1, "Error: not authorized")})
        self.assertIs(net.connect("X", None, "wlan1")[2], True)

    def test_root_script(self):
        bash = shutil.which("bash")
        if not bash or subprocess.run([bash, "-c", "echo hi"], capture_output=True).stdout.strip() != b"hi":
            self.skipTest("no bash")
        # nmcli as a shell function: "up" fails until the profile was changed
        fake = ('F=$(mktemp); trap \'rm -f "$F"\' EXIT\nnmcli() { case "$*" in *interface-name*) %s;; '
                '*" up "*) if [ -s "$F" ]; then echo started; else echo "%s"; return 4; fi;; esac; }\n')
        run = lambda change, text: subprocess.run([bash], input=(fake % (change, text) + net.up_script("it's", "wlan1") + "\n")
                                                  .encode(), capture_output=True)
        r = run('echo x > "$F"', MISMATCH)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, b"started"), r.stderr)
        r = run("return 1", MISMATCH)
        self.assertEqual((r.returncode, b"didn't match" in r.stdout), (1, True))
        r = run('echo x > "$F"', "Error: other")
        self.assertEqual((r.returncode, r.stdout.strip()), (4, b"Error: other"))

    def test_new_hotspot_name_repairs_its_addresses(self):
        argv = net.hotspot_change_argv("New", "12345678")
        self.assertEqual(argv[argv.index("ipv4.method") + 1], "shared")
        self.assertEqual(argv[-2:], ["802-11-wireless-security.psk", "12345678"])


MAC = "AA:BB:CC:DD:EE:01"
COLOR = "\x1b[0;94m[bluetooth]\x1b[0m# \r\x1b[K"


class FakeCtl:
    """An interactive bluetoothctl. script: {start of a line it gets: what it prints then}"""

    def __init__(self, script):
        self.script = dict({"scan on": f"[NEW] Device {MAC} Thing\n", "connect": "Connection successful\n"}, **script)
        self.got, self.stdin = [], self
        r, self.w = os.pipe()
        self.stdout = os.fdopen(r, "rb")
        self.say("Agent registered\n")

    def __call__(self, argv, **kw):
        self.argv = argv
        return self

    def say(self, text):
        os.write(self.w, (COLOR + text).encode())

    def write(self, data):
        line = data.decode().strip()
        self.got.append(line)
        for start, out in self.script.items():
            if line.startswith(start):
                self.say(out)
        if line == "quit":
            os.close(self.w)

    def flush(self):
        pass

    def wait(self, timeout=None):
        return 0


class PairTests(unittest.TestCase):
    CONFIRM = ("Request confirmation\n\x1b[0;91m[agent]\x1b[0m Confirm passkey 012345 (yes/no): "
               "[CHG] Device 11:22:33:44:55:66 RSSI: -70\n[agent] Confirm passkey 012345 (yes/no): ")

    def pair(self, script, answer=None):
        """(result, questions, lines bluetoothctl got)"""
        ctl, asked = FakeCtl(script), []

        def ask(kind, code, reply):
            asked.append((kind, code))
            if kind and answer is not False:
                reply(answer)
        with mock.patch("subprocess.Popen", ctl), mock.patch("shutil.which", lambda n: n):
            res = bt.pair(MAC, ask, timeout=3)
        ctl.stdout.close()
        return res, asked, ctl.got

    def test_just_works(self):
        res, asked, got = self.pair({"pair": "Pairing successful\n"})
        self.assertEqual((res, asked), ((True, "", False), []))
        self.assertEqual(got, ["default-agent", "scan on", f"pair {MAC}", f"trust {MAC}", f"connect {MAC}", "scan off", "quit"])

    def test_same_code_on_both(self):
        res, asked, got = self.pair({"pair": self.CONFIRM, "yes": "Pairing successful\n"}, "yes")
        self.assertTrue(res[0])
        self.assertEqual(asked, [("confirm", "012345")], "asked once although the prompt is printed again")
        self.assertEqual(got.count("yes"), 1)

    def test_no_cancels(self):
        res, asked, got = self.pair({"pair": self.CONFIRM, "no": "Failed to pair: org.bluez.Error.AuthenticationRejected\n"})
        self.assertEqual(res, (False, "Pairing cancelled", False))
        self.assertIn(f"cancel-pairing {MAC}", got)
        self.assertNotIn(f"trust {MAC}", got)

    def test_code_to_type_on_a_keyboard(self):
        key = "[agent] Passkey: \x1b[1;30m{}\x1b[1;37m{}\n\x1b[0m"
        res, asked, got = self.pair({"pair": key.format("", "123456") + key.format("12", "3456") + "Pairing successful\n"}, False)
        self.assertTrue(res[0])
        self.assertEqual(asked, [("show", "123456"), (None, "")], "shown once, closed at the end")

    def test_code_to_type_here(self):
        res, asked, got = self.pair({"pair": "Request PIN code\n[agent] Enter PIN code: ", "0000": "Pairing successful\n"}, "0000")
        self.assertEqual((res[0], asked, "0000" in got), (True, [("pin", "")], True))

    def test_device_gives_up_while_asking(self):
        res, asked, got = self.pair({"pair": self.CONFIRM + "Request canceled\nFailed to pair: org.bluez.Error.AuthenticationFailed\n"
                                     "[CHG] Device 11:22:33:44:55:66 RSSI: -71\n", "scan off": "Discovery stopped\n"}, False)
        self.assertEqual(res[1], "Failed to pair: org.bluez.Error.AuthenticationFailed")
        self.assertEqual(asked[-1], (None, ""))

    def test_paired_but_not_connected(self):
        res = self.pair({"pair": "Pairing successful\n", "scan off": "Discovery stopped\n",
                         "connect": "Failed to connect: org.bluez.Error.Failed br-connection-page-timeout\n"})[0]
        self.assertFalse(res[0])
        self.assertEqual(pages_conn._short_bt(res[1]), "Paired, but it could not connect. The device did not answer. "
                         "Switch it on and bring it closer.")

    def test_own_question_of_the_paired_device_is_answered(self):
        res, asked, got = self.pair({"pair": "Pairing successful\nAuthorize service\n[agent] Authorize service 0000110b (yes/no): "})
        self.assertEqual((res[0], asked), (True, []))
        self.assertLess(got.index("yes"), got.index(f"trust {MAC}"), "else the prompt would swallow it")


class BluetoothTextTests(unittest.TestCase):
    def test_no_router_advice(self):
        for text in ("Failed to connect: org.bluez.Error.Failed br-connection-page-timeout\n[DEL] Device x", "bluetoothctl timed out",
                     "Failed to pair: org.bluez.Error.AuthenticationTimeout"):
            self.assertEqual(pages_conn._short_bt(text), "The device did not answer. Switch it on and bring it closer.")
        self.assertEqual(pages_conn._short_bt("Failed to remove device\nother"), "Failed to remove device")
        self.assertEqual(pages_conn._short_bt(""), "Failed")

    def test_connect_needs_the_success_line(self):
        for out, want in (("Attempting to connect to X", False), ("Attempting to connect to X\nConnection successful", True)):
            with mock.patch.object(bt, "run_user", lambda argv, timeout=20: (0, out)):
                self.assertIs(bt.connect(MAC)[0], want)

    def test_service_not_running(self):
        for active, folder, want in ((3, True, False), (0, True, True), (3, False, True)):
            def run(argv, timeout=20):
                return {"rfkill": (0, ""), "bluetoothctl": (124, "bluetoothctl timed out"), "systemctl": (active, "")}[argv[0]]
            with mock.patch.object(bt, "run_user", run), mock.patch.object(bt, "available", lambda: True), \
                    mock.patch.object(bt.os.path, "isdir", lambda p: folder):
                self.assertEqual((bt.status()["service"], bt.status()["controller"]), (want, None))


class WrongPasswordTests(unittest.TestCase):
    NO = "Error: Connection activation failed: (7) Secrets were required, but not provided."

    def join(self, alive, *answers):
        app = FakeApp(net)
        page = wifi_page(app)
        page.alive = lambda: alive
        with mock.patch.object(net, "connect", lambda *a, **k: answers[0]):
            page._do_connect("Cafe", "wrong one")
        if len(answers) > 1:
            app.roots[0].done(*answers[1])
        return app

    def test_asked_again_only_on_its_page(self):
        self.assertEqual([a.title for a in self.join(True, (False, self.NO, False)).asked], ["Password for Cafe"])
        app = self.join(False, (False, self.NO, False))
        self.assertEqual((app.asked, app.toasts[-1]), ([], "Wrong password for Cafe"), "no dialog over something else")

    def test_asked_again_when_root_joined(self):
        app = self.join(True, (False, "Not authorized to control networking.", True), (4, self.NO))
        self.assertEqual([a.title for a in app.asked], ["Password for Cafe"])

    def test_fixed_address_without_dns(self):
        app = FakeApp(net)
        page, got = wifi_page(app), []
        page._modify = lambda name, props, **k: got.append(props)
        page._ip_settings("Home", {"ipv4.method": "auto", "ipv4.addresses": "", "ipv4.gateway": "", "ipv4.dns": ""})
        app.actions["Static address…"]()
        for text in ("192.168.1.50", "192.168.1.1", ""):
            app.asked[-1].submit(text, mock.Mock())
        self.assertEqual(got[0]["ipv4.dns"], "192.168.1.1", "the router, or no name would be found")


class LateAnswerTests(unittest.TestCase):
    """A slow scan that ends after something newer must not bring the old state back."""

    def test_wifi(self):
        st = {"radio": True}
        backend = SimpleNamespace(status=lambda: {"nm": True, "wifi": [{"name": "wlan0"}], "radio": st["radio"]},
                                  hotspot_state=lambda: None, scan=lambda i, rescan=True: ["net"])
        app = FakeApp(backend)
        jobs = []
        app.bg = lambda fn, done=None: jobs.append((fn(), done))
        page = wifi_page(app)
        del page.load
        page.render = lambda: None
        page.load(scan=True)
        st["radio"] = False
        page.load()
        for res, done in reversed(jobs):
            done(res)
        self.assertIs(page.st["radio"], False)
        self.assertEqual(page.nets, ["net"], "the first list is still used")

    def test_bluetooth(self):
        state = {"powered": True}

        def scan():
            state["powered"] = False                      # switched off while it scans
            return ["phone"]
        bt = SimpleNamespace(status=lambda: dict(state), scan=scan, devices=lambda: ["keyboard"])
        page = pages_conn.BluetoothPage.__new__(pages_conn.BluetoothPage)
        page.app, page.alive, page.render = FakeApp(), lambda: True, lambda: None
        page.app.bt = bt
        page.scanning = True
        page.load()
        self.assertTrue(page.scanning, "another load does not end the scan")
        page.load(scan=True)
        self.assertEqual((page.st, page.devs, page.scanning), ({"powered": False}, [], False))

    def test_bluetooth_password_cancelled(self):
        page = pages_conn.BluetoothPage.__new__(pages_conn.BluetoothPage)
        page.app, page.alive, page.load = FakeApp(), lambda: True, mock.Mock()

        def set_power(on):
            return False, "not permitted", True
        page._act(set_power, (True,), "Bluetooth on")
        page.app.roots[0].cancel()
        page.load.assert_called_once_with()


class GermanSystemTests(unittest.TestCase):
    def test_tools_are_asked_for_english(self):
        seen = {}

        def run(argv, **kw):
            seen.update(kw["env"])
            return SimpleNamespace(returncode=0, stdout="enabled", stderr="")
        with mock.patch.dict(os.environ, {"LANG": "de_DE.UTF-8", "LC_ALL": "de_DE.UTF-8", "LANGUAGE": "de"}), \
                mock.patch.object(privileged.subprocess, "run", run):
            net.run_user(["nmcli", "radio", "wifi"])
        self.assertEqual((seen["LC_ALL"], seen["LANGUAGE"]), ("C.UTF-8", ""))


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class WindowTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.TemporaryDirectory()
        os.environ["XDG_CONFIG_HOME"] = self.cfg.name
        from tapdeck.app import Tapdeck
        self.root = tk.Tk()
        self.errors = []
        self.root.report_callback_exception = lambda *a: self.errors.append(a[1])
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.wait(lambda: self.app.overlay is not None)     # the first-start window, else it opens in the test
        self.app.s.set("welcomed", True)
        self.app.close_overlay()

    def tearDown(self):
        self.app.shutdown()
        self.cfg.cleanup()
        self.assertEqual(self.errors, [])

    def pump(self, seconds):
        """Tk's real main loop: only then can worker threads hand over their results."""
        self.root.after(int(seconds * 1000), self.root.quit)
        self.root.mainloop()

    def test_window_stays_closed_but_comes_back_after_a_password(self):
        from tapdeck.popup import WifiPopup
        app = self.app
        app.net.scan = lambda *a, **k: []
        pop = WifiPopup(app)
        app.close_layer()                                  # Done
        self.pump(0.1)
        pop._after_action(True, "")                        # the slow join ends now
        self.assertIsNone(app.overlay)
        pop = WifiPopup(app)
        pop._connect({"ssid": "New", "known": False, "security": "WPA2"})
        self.wait(lambda: pop._replaced)
        self.assertFalse(pop.alive())
        app.back()                                         # Cancel
        self.assertTrue(pop.alive())
        app.open_quick()
        self.pump(0.5)
        pop = WifiPopup(app)
        app.close_layer()                                  # back to the quick panel, which is then closed too
        self.pump(0.1)
        app.close_overlay()
        pop._after_action(True, "")
        self.assertIsNone(app.overlay)

    def test_networks_are_still_to_come_after_switching_on(self):
        from tapdeck.popup import WifiPopup
        app = self.app
        app.net.scan = lambda *a, **k: []
        pop = WifiPopup(app)
        self.wait(lambda: not pop.scanning)
        notes, later = [], []
        pop._note = notes.append
        pop._power_switch(True)
        with mock.patch.object(app.root, "after", side_effect=lambda ms, *a: later.append((ms, a)) if ms == 4000
                               else tk.Misc.after(app.root, ms, *a)):
            self.wait(lambda: later)
        self.wait(lambda: notes)
        self.pump(0.8)                                     # the list was read meanwhile: still empty
        self.assertEqual(set(notes), {"Scanning…"})
        later[0][1][0]()
        self.wait(lambda: notes[-1] == "No networks found.")
        app.close_overlay()

    def opened(self, name):
        """The page, for the second time: what was there the last time is shown at once, then the state is read again"""
        app = self.app
        app.net.scan = lambda *a, **k: []
        for _ in range(2):
            app.go(name, direction=0)
            page = app.current_page
            self.wait(lambda: page.st is not None and not getattr(page, "looking", False) and not page.scanning)
            self.pump(0.3)
        return page

    def test_a_switch_that_did_not_work_goes_back(self):
        page = self.opened("wifi")
        for what in (page.mon_row, page.radio_row):
            old = what
            what.switch.set(not what.switch.value)
            page._after_action(False, "Not allowed")
            self.wait(lambda: not old.winfo_exists())          # drawn again, with what is true
        self.assertFalse(page.mon_row.switch.value)
        page = self.opened("bluetooth")
        first = page.area.inner.winfo_children()[0]
        page._act(lambda on: (False, "no", False), (False,), "Off")
        self.wait(lambda: not first.winfo_exists())

    def test_the_page_looks_until_it_is_connected(self):
        page = self.opened("wifi")
        page.st["wifi"][0].update(connection="Home", state="connecting (getting IP configuration)")
        now = page.st
        self.app.net.status = lambda: now
        page.render()
        for _ in range(3):
            job = page._look_again
            self.assertTrue(job)
            self.root.after_cancel(job)
            page._again()
            self.wait(lambda: page._look_again)
        self.root.after_cancel(page._look_again)

    def test_an_error_is_not_kept(self):
        app = self.app
        app.quick_state = {"wifi": {}, "bt": {}}                # (what the quick panel keeps of an error)
        app._wifi_seen = None
        app.go("wifi", direction=0)
        self.wait(lambda: app.current_page.st)
        page = self.opened("bluetooth")
        with self.assertRaises(ValueError):
            page._loaded((False, "broken", False))
        self.opened("bluetooth")

    def test_a_finger_on_the_brightness_is_not_interrupted(self):
        app = self.app
        app.go("display", direction=0)
        page = app.current_page
        self.wait(lambda: getattr(page, "seen", None))
        app.go("display", direction=0)
        page = app.current_page                                  # as it was the last time, at once
        there = page.area.inner.winfo_children()[0]
        page._bright(0.4, False)
        page._loaded(({**page.bri, "value": 0.41}, page.rot, page.blank, page.hz))
        self.pump(0.4)
        self.assertTrue(there.winfo_exists())
        self.assertEqual(page.bri["value"], 0.4)

    def test_pairing_question(self):
        from tapdeck.popup import BluetoothPopup
        app = self.app
        app.go("bluetooth")
        ask = app.current_page._pair_questions("Phone")
        for kind, code in (("confirm", "123456"), ("accept", ""), ("show", "123456"), ("pin", ""), ("passkey", "")):
            said = []
            ask(kind, code, said.append)
            self.wait(lambda: app.overlay is not None)
            app.back()
            self.wait(lambda: said)
            self.assertEqual(said, [None], kind)
        said = []
        ask("show", "123456", said.append)
        self.wait(lambda: app.overlay is not None)
        ask(None, "", None)
        self.wait(lambda: app.overlay is None)
        # from the floating window, which is there again afterwards
        app.bt.scan()
        app.confirm = mock.Mock(wraps=app.confirm)
        pop = BluetoothPopup(app)
        self.wait(lambda: pop.devs)
        pop._dev_tap(next(d for d in pop.devs if d["name"] == "Phone"))
        self.wait(lambda: app.confirm.called)
        self.assertEqual(app.confirm.call_args.args[0], "Code 123456")
        self.wait(lambda: pop._replaced)                   # (a slow PC: the window has to notice it first)
        app.close_overlay()
        app.confirm.call_args.args[3]()                    # "Yes, the same"
        self.wait(pop.alive)
        self.wait(lambda: pop.devs and next(d for d in pop.devs if d["name"] == "Phone")["connected"])
        app.close_overlay()

    def test_service_can_be_started(self):
        from tapdeck.popup import BluetoothPopup
        app = self.app
        st = {"available": True, "controller": None, "powered": False, "blocked": False, "name": None, "service": False}
        app.bt.status = lambda: st
        app.as_root = mock.Mock()
        app.go("bluetooth")
        self.wait(lambda: app.current_page.st)
        app.current_page._start_service()
        self.assertIn("enable --now bluetooth", app.as_root.call_args.args[1])
        pop = BluetoothPopup(app)
        self.wait(lambda: pop.devs is not None)
        app.close_overlay()
        app.as_root.call_args.args[2](0, "")

    def test_hotspot_has_no_ip_settings(self):
        app = self.app
        app.go("wifi")
        page = app.current_page
        self.wait(lambda: page.nets)
        rows = []
        for name in ("HomeNet", net.HOTSPOT):
            page.cur = lambda: {"name": "wlan0", "connection": name}
            with mock.patch.object(pages_conn, "Row", side_effect=lambda h, p, title, *a, **k: (rows.append(title), mock.Mock())[1]):
                page._advanced_show(tk.Frame(app.root), ({}, app.net.connection_settings(name)))
        self.assertEqual((rows.count("IP settings"), rows.count("Show saved password")), (1, 2))

    def wait(self, what, seconds=15):
        end = time.monotonic() + seconds
        while not what() and time.monotonic() < end:
            self.pump(0.05)
        self.assertTrue(what())

    def test_pages_in_preview_mode(self):
        app, qr = self.app, []
        app.show_qr = lambda title, payload, lines=(): qr.append(payload)
        app.go("wifi")
        page = app.current_page
        self.wait(lambda: page.nets)
        shop = next(n for n in page.nets if n["ssid"] == "Workshop")
        page._share("Workshop")
        page._share("Cafe Guest")
        self.wait(lambda: len(qr) == 2)
        self.assertEqual(sorted(q[:13] for q in qr), ["WIFI:T:WPA;S:", "WIFI:T:nopass"])
        page._connect(shop)
        self.wait(lambda: page.cur()["connection"] == "Workshop")
        page._nm(app.net.forget, (shop["profiles"],), [])
        self.wait(lambda: page.cur()["connection"] is None)
        self.assertNotIn("Workshop", app.net.known)
        app.go("bluetooth")
        page = app.current_page
        self.wait(lambda: page.devs)
        page._scan()
        self.wait(lambda: not page.scanning)
        self.assertEqual(len(page.devs), 4)

    def test_quick_panel(self):
        from tapdeck import quick
        from tapdeck.ui import Pressable
        app = self.app
        q = quick.QuickPanel(app)
        q.begin()
        self.assertGreater(q.h, 100, "the height is known before the first pull")
        taps = []
        t = quick.QuickToggle(q, app.pal, "wifi", "W", lambda: taps.append("switch"), lambda: taps.append("more"),
                              width=280, height=74)
        t.winfo_width = lambda: 280
        on_arrow, away = SimpleNamespace(x=270, y=0), SimpleNamespace(x=270, y=-50)

        def enter():
            app.keynav.focus = t
            with mock.patch.object(app.keynav, "_valid", lambda: True):
                app.keynav.press()
            self.pump(0.15)
        t._down(on_arrow)
        t._up(on_arrow)
        self.pump(0.15)
        enter()
        t._down(on_arrow)                                  # moved off the tile: no tap
        t._up(away)
        enter()
        t._down(on_arrow)                                  # held
        t._fire_long()
        t._up(on_arrow)
        enter()
        self.assertEqual(taps, ["more", "switch", "switch", "more", "switch"])
        app.keynav.focus = None
        # sliders: one call at a time, the newest value last
        jobs, done = [], []
        app.bg = lambda fn, cb=None: jobs.append((fn, cb))
        for v in (1, 2, 3):
            q._latest("vol", lambda v=v: v, done.append)
        self.assertEqual(len(jobs), 1)
        while jobs:
            fn, cb = jobs.pop(0)
            cb(fn())
        self.assertEqual(done, [1, 3])
        # failures are told and the real state is read again
        q.refresh, app.toast = mock.Mock(), mock.Mock()
        q.known.update(audio={"tool": "wpctl"}, screen={"mode": "ddc"}, perf={"how": "ppd"})
        app.preview = False
        q._mute()
        jobs.pop()[1]((False, ""))
        q._bright(0.5, True)
        jobs.pop()[1]((False, "ddcutil timed out", None))
        q._volume(0.5, True)
        jobs.pop()[1]((False, "no sink"))
        q._set_perf("balanced")
        jobs.pop()[1]((False, "refused", None))
        app.preview = True
        self.assertEqual([c.args[0] for c in q.refresh.call_args_list], ["audio", "screen", "audio", "perf"])
        self.assertEqual(app.toast.call_count, 4)
        del app.bg, app.toast
        q.destroy()



class DevicePictureTests(unittest.TestCase):
    def test_kind_then_name(self):
        from tapdeck import bt, ui
        for d, want in (({"type": "audio-headset", "name": "WH-1000XM5"}, "headset"), ({"type": "audio-headset", "name": "Galaxy Buds2"}, "earbuds"),
                        ({"type": "input-keyboard", "name": "Galaxy thing"}, "kbd"), ({"name": "Pixel 9"}, "phone"),
                        ({"name": "Xbox Wireless Controller"}, "gamepad"), ({"name": "AA-BB-CC"}, "bt"), ({"type": "phone", "name": "x"}, "phone"),
                        ({"type": "strange", "name": "JBL Flip 6"}, "speaker"), ({}, "bt")):
            self.assertEqual(bt.picture(d), want, d)
        for icon in set(bt._KINDS.values()) | {i for _, i in bt._NAMES}:
            self.assertIn(icon, ui.ICONS)

    def test_types_from_bluez(self):
        from tapdeck import bt
        out = '{"type":"a{oa{sa{sv}}}","data":[{"/org/bluez/hci0":{"org.bluez.Adapter1":{}},"/org/bluez/hci0/dev_1":{"org.bluez.Device1":' \
              '{"Address":{"type":"s","data":"AA:BB:CC:00:00:01"},"Icon":{"type":"s","data":"audio-headset"}}}}]}'
        with mock.patch.object(bt, "run_user", lambda *a, **k: (0, out)):
            self.assertEqual(bt._types(), {"AA:BB:CC:00:00:01": "audio-headset"})
        for bad in ("", "nonsense", "[]"):
            with mock.patch.object(bt, "run_user", lambda *a, **k: (0, bad)):
                self.assertEqual(bt._types(), {})


if __name__ == "__main__":
    unittest.main()
