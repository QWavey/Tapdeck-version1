"""Wi-Fi and Bluetooth: odd names, saved profiles, hotspot, late answers. No hardware needed: nmcli, iw and
the app are faked. The windows at the end are tested in preview mode (skipped where Tk has no display)."""
import argparse
import os
import shlex
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import net, pages_conn, privileged  # noqa: E402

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
            return 0, "\n".join(vals.get(f, "") for f in fields.split(",")).strip()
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
        self.asked.append(SimpleNamespace(title=title, submit=on_submit, **kw))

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
        p = mock.patch.object(net, "run_user", fake)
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
        self.assertEqual(words(net.hotspot_script("wlan0")), net.up_argv(net.HOTSPOT, "wlan0"))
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
        fake.fail = {"modify": (1, "Error: not authorized")}
        self.app.asked[0].submit("new password", SimpleNamespace(close=lambda: None))
        self.assertFalse([c for c in fake.calls if "device" in c])
        root = self.app.roots[0]
        self.assertEqual(root.stdin, "new password\n")
        self.assertNotIn("new password", root.script)
        w = words(root.script)
        self.assertEqual(w[w.index("nmcli"):], ["nmcli", "connection", "modify", "id", "MyNet 1",
                                                "802-11-wireless-security.psk", "$PW", "&&"]
                         + net.up_argv("MyNet 1", "wlan0"))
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
        self.pump(0.5)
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
        self.pump(0.1)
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
        t._x, Pressable.last_tap = 270, t                  # a tap on the arrow
        t._fire()
        t._fire()                                          # Enter
        self.assertEqual(taps, ["more", "switch"])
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


if __name__ == "__main__":
    unittest.main()
