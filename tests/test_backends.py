"""Parsing tests for the real backends, with canned command output (no hardware needed).
Run: python -m unittest discover -s tests"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import bt, net, updater  # noqa: E402

IW_DEV = """phy#1
\tInterface wlan1
\t\tifindex 4
\t\ttype monitor
phy#0
\tInterface wlan0
\t\tifindex 3
\t\ttype managed
\t\tssid Home:Net
\t\tchannel 6 (2437 MHz), width: 20 MHz
"""
IW_PHY0 = "Wiphy phy0\n\tSupported interface modes:\n\t\t * IBSS\n\t\t * managed\n\t\t * AP\n\tBand 1:\n"
IW_PHY1 = "Wiphy phy1\n\tSupported interface modes:\n\t\t * managed\n\t\t * monitor\n\tBand 1:\n"
NM_DEV = "wlan0:wifi:connected:Home\\:Net\nwlan1:wifi:unmanaged:\neth0:ethernet:unavailable:\nlo:loopback:unmanaged:\n"
NM_LIST = "*:Home\\:Net:78:WPA2\n :Home\\:Net:40:WPA2\n :Cafe:55:\n ::30:WPA2\n :Office:61:WPA1 WPA2\n"
NM_CON = "Home\\:Net:802-11-wireless\nWired connection 1:802-3-ethernet\n"


def fake_run(table):
    def run(argv, timeout=20):
        key = " ".join(argv)
        for k, v in table.items():
            if key.startswith(k):
                return v
        return 1, ""
    return run


class WifiTests(unittest.TestCase):
    def test_split_terse(self):
        self.assertEqual(net.split_terse("a\\:b:c\\\\d:"), ["a:b", "c\\d", ""])

    def test_scan(self):
        table = {"nmcli -t -f IN-USE": (0, NM_LIST), "nmcli -t -f NAME,TYPE": (0, NM_CON)}
        with mock.patch.multiple(net, run_user=fake_run(table), read_nm=fake_run(table)):
            nets = net.scan("wlan0")
        self.assertEqual([n["ssid"] for n in nets], ["Home:Net", "Office", "Cafe"])  # in-use first, hidden dropped
        self.assertTrue(nets[0]["in_use"] and nets[0]["known"])
        self.assertEqual(nets[0]["signal"], 78)  # the in-use BSS wins over the weaker duplicate
        self.assertEqual(nets[2]["security"], "")

    def test_status(self):
        table = {"iw dev": (0, IW_DEV), "iw phy phy0": (0, IW_PHY0), "iw phy phy1": (0, IW_PHY1),
                 "nmcli radio wifi": (0, "enabled"), "nmcli -t -f DEVICE": (0, NM_DEV),
                 "ip -4 -o addr show dev wlan0": (0, "3: wlan0    inet 192.168.1.5/24 brd ..."),
                 "nmcli -t -f IN-USE": (0, NM_LIST), "nmcli -t -f NAME,TYPE": (0, NM_CON)}
        with mock.patch.multiple(net, run_user=fake_run(table), read_nm=fake_run(table)), mock.patch.object(net, "have_nm", lambda: True):
            st = net.status()
        w = {x["name"]: x for x in st["wifi"]}
        self.assertTrue(st["radio"])
        self.assertEqual(w["wlan0"]["mode"], "managed")
        self.assertIs(w["wlan0"]["monitor_ok"], False)
        self.assertEqual(w["wlan1"]["mode"], "monitor")
        self.assertIs(w["wlan1"]["monitor_ok"], True)
        self.assertEqual(w["wlan0"]["connection"], "Home:Net")
        self.assertEqual(w["wlan0"]["ip"], "192.168.1.5")
        self.assertEqual(w["wlan0"]["signal"], 78)
        self.assertEqual(st["ethernet"][0]["name"], "eth0")

    def test_monitor_script_rejects_bad_names(self):
        with self.assertRaises(ValueError):
            net.monitor_script("wlan0; rm -rf /", True)
        self.assertIn("set type monitor", net.monitor_script("wlan1", True))
        self.assertIn("managed yes", net.monitor_script("wlan1", False))


class WifiAdvancedTests(unittest.TestCase):
    def test_band(self):
        self.assertEqual(net.band("2437 MHz"), "2.4 GHz")
        self.assertEqual(net.band("5180 MHz"), "5 GHz")
        self.assertEqual(net.band("6115 MHz"), "6 GHz")
        self.assertEqual(net.band(""), "")

    def test_connection_settings(self):
        out = "yes\nrandom\nmanual\n192.168.1.50/24\n192.168.1.1\n1.1.1.1,9.9.9.9\n"
        with mock.patch.multiple(net, read_nm=lambda argv, timeout=20: (0, out)):
            c = net.connection_settings("Home")
        self.assertEqual(c["802-11-wireless.cloned-mac-address"], "random")
        self.assertEqual(c["ipv4.dns"], "1.1.1.1,9.9.9.9")

    def test_hotspot_argv_keeps_password_last(self):
        argv = net.hotspot_argv("wlan0", "My Hotspot", "pw12345678")
        self.assertEqual(argv[-2:], ["password", "pw12345678"])
        self.assertIn("Tapdeck-Hotspot", argv)

    def test_scan_extra_fields(self):
        line = "*:Home:78:WPA2:AA\\:BB\\:CC\\:DD\\:EE\\:FF:36:5180 MHz:270 Mbit/s\n"
        table = {"nmcli -t -f IN-USE": (0, line), "nmcli -t -f NAME,TYPE": (0, "")}
        with mock.patch.multiple(net, run_user=fake_run(table), read_nm=fake_run(table)):
            n = net.scan("wlan0")[0]
        self.assertEqual((n["bssid"], n["chan"], n["freq"]), ("AA:BB:CC:DD:EE:FF", "36", "5180 MHz"))


class BluetoothTests(unittest.TestCase):
    def test_status_and_devices(self):
        table = {"rfkill list bluetooth": (0, "0: hci0: Bluetooth\n\tSoft blocked: no\n\tHard blocked: no"),
                 "bluetoothctl show": (0, "Controller B8:27:EB:11:22:33 (public)\n\tName: pocketterm\n\tAlias: pocketterm\n\tPowered: yes"),
                 "bluetoothctl devices Paired": (0, "Device AA:BB:CC:DD:EE:01 Keyboard K380"),
                 "bluetoothctl devices Connected": (0, "Device AA:BB:CC:DD:EE:01 Keyboard K380"),
                 "bluetoothctl devices": (0, "Device AA:BB:CC:DD:EE:01 Keyboard K380\nDevice AA:BB:CC:DD:EE:02 Phone")}
        with mock.patch.object(bt, "run_user", fake_run(table)), mock.patch.object(bt, "available", lambda: True):
            st = bt.status()
            devs = bt.devices()
        self.assertTrue(st["powered"])
        self.assertEqual(st["name"], "pocketterm")
        self.assertEqual([(d["name"], d["paired"], d["connected"]) for d in devs],
                         [("Keyboard K380", True, True), ("Phone", False, False)])

    def test_bad_mac(self):
        with self.assertRaises(ValueError):
            bt.connect("AA:BB; reboot")


class UpdaterTests(unittest.TestCase):
    def test_progress_and_summary(self):
        j = updater.UpdateJob()
        for line in ["@@STEP 1 4 Refreshing package lists", "dlstatus:3:50.0:Retrieving file 3 of 6",
                     "@@STEP 2 4 Upgrading packages",
                     "5 upgraded, 1 newly installed, 0 to remove and 0 not upgraded.",
                     "pmstatus:libc6:50.0:Unpacking libc6"]:
            j.feed(line)
        self.assertAlmostEqual(j.progress, 1.5 / 4)
        self.assertEqual(j.detail, "Unpacking libc6")
        j.feed("@@STEP 3 4 Removing unused packages")
        j.feed("0 upgraded, 0 newly installed, 3 to remove and 0 not upgraded.")
        j.finish(0)
        self.assertEqual(j.progress, 1.0)
        self.assertEqual(j.summary(), "Up to date · 6 packages upgraded, 3 removed")

    def test_failure_detail(self):
        j = updater.UpdateJob()
        j.feed("@@STEP 1 4 Refreshing package lists")
        j.feed("E: Could not get lock /var/lib/dpkg/lock-frontend")
        j.finish(100)
        self.assertEqual(j.state, "failed")
        self.assertIn("Another installer is running", j.detail)       # plain language ...
        self.assertIn("Could not get lock", j.raw_detail)              # ... the apt line is kept too

    def test_repaired_problems_are_not_errors(self):
        bad = ["Errors were encountered while processing:", " libfoo1:arm64", " /var/cache/apt/archives/libbar_1.2_arm64.deb",
               "E: Sub-process /usr/bin/dpkg returned an error code (1)"]
        j = updater.UpdateJob()
        for l in ["@@STEP 1 2 Upgrading packages", "@@TRY 1"] + bad + ["@@HEAL Finishing half-installed packages"]:
            j.feed(l)
        self.assertEqual((j.state, j.healing), ("running", "Finishing half-installed packages"))
        j.feed("@@TRY 2")
        self.assertIsNone(j.healing)
        j.finish(0)
        self.assertEqual(j.state, "done")
        self.assertIn("finishing half-installed packages", " ".join(j.notes()))
        # still failing after the last try: say which packages, and offer the repair
        j = updater.UpdateJob()
        for l in ["@@TRY 1", "E: Could not get lock x", "@@TRY 2"] + bad:
            j.feed(l)
        j.finish(100)
        self.assertEqual(j.problem, "repair")
        self.assertIn("libfoo1:arm64, libbar", j.detail)
        # everything but one package went through: a finished update with a note
        j = updater.UpdateJob()
        j.feed("@@PARTIAL libfoo1 ")
        j.finish(0)
        self.assertEqual(j.summary(), "Updated, but 1 package could not be finished")

    def test_script_is_the_requested_sequence(self):
        s = updater.SCRIPT[updater.SCRIPT.index("@@STEP 1"):]
        order = [s.index(x) for x in (" update", "-y full-upgrade", "-y autoremove", " clean")]
        self.assertEqual(order, sorted(order))




class MonitorTests(unittest.TestCase):
    def test_human(self):
        from tapdeck import monitor
        self.assertEqual(monitor.human_bytes(512), "512 B")
        self.assertEqual(monitor.human_bytes(3 * 1024 ** 3), "3.0 GB")
        self.assertEqual(monitor.human_duration(90061), "1 d 1 h 1 min")

    def test_cpu_rate(self):
        from tapdeck import monitor
        stats = iter(["cpu  100 0 100 800 0 0 0 0\ncpu0 100 0 100 800 0 0 0 0\n",
                      "cpu  150 0 150 900 0 0 0 0\ncpu0 150 0 150 900 0 0 0 0\n"])

        def fake_read(path):
            if path == "/proc/stat":
                return next(stats)
            return ""
        with mock.patch.object(monitor, "_read", fake_read):
            s = monitor.Sampler()
            r = s.sample()
        self.assertAlmostEqual(r["cpu"], 50.0)  # 100 busy of 200 total ticks
        self.assertEqual(len(r["cores"]), 1)

    def test_network_counts_only_real_adapters(self):
        from tapdeck import monitor
        line = "%6s: 1000 1 0 0 0 0 0 0 500 1 0 0 0 0 0 0\n"
        dev = "head\nhead\n" + "".join(line % n for n in ("lo", "wlan0", "tun0", "docker0", "ppp0"))
        with mock.patch.object(monitor, "_read", lambda p: dev), \
                mock.patch.object(monitor.os.path, "exists", lambda p: p == "/sys/class/net/wlan0/device"):
            self.assertEqual(monitor._net_bytes(), (2000, 1000))

    def test_top_processes_shows_current_use(self):
        from tapdeck import monitor
        stat = "%d (a (b) c) S 1 1 1 0 -1 0 0 0 0 0 %d %d 0 0 20 0"
        reads = {"10": iter([(90000, 0), (90001, 0)]),            # busy long ago, idle now
                 "20": iter([(100, 50), (160, 70)])}              # 80 ticks in this second
        clock = iter([0.0, 1.0])
        ps = "   10 root  1.5 old one\n   20 kali  2.5 new\n   30 kali  0.1 ps\n"
        with mock.patch.object(monitor.os, "listdir", lambda p: ["10", "20", "self"]), \
                mock.patch.object(monitor, "_read", lambda p: stat % ((1,) + next(reads[p.split("/")[2]]))), \
                mock.patch.object(monitor.os, "sysconf", lambda n: 100, create=True), \
                mock.patch.object(monitor, "time", mock.Mock(monotonic=lambda: next(clock))), \
                mock.patch.object(monitor, "run_user", lambda a, timeout=20: (0, ps)):
            top = monitor.top_processes(6)
        self.assertEqual([(t["pid"], t["name"], round(t["cpu"])) for t in top], [(20, "new", 80), (10, "old one", 1)])
        self.assertEqual((top[0]["user"], top[0]["mem"]), ("kali", 2.5))


class UpdateOptionTests(unittest.TestCase):
    def test_build_script_options(self):
        safe = updater.build_script(full=False, autoremove=False, clean=False)
        safe = safe[safe.index("@@STEP 1"):]
        self.assertIn("-y upgrade", safe)
        self.assertNotIn("full-upgrade", safe)
        self.assertNotIn("autoremove", safe)
        self.assertIn("@@STEP 2 2", safe)

    def test_check_parses_upgradable(self):
        j = updater.UpdateJob()
        j.kind = "check"
        for l in ["@@STEP 1 1 Refreshing package lists", "@@UPGRADABLE",
                  "libc6/kali-rolling 2.41-9 arm64 [upgradable from: 2.41-7]",
                  "openssl/kali-rolling 3.5.1-1 arm64 [upgradable from: 3.5.0-2]", "@@DONE"]:
            j.feed(l)
        j.finish(0)
        self.assertEqual(j.upgradable[0], ("libc6", "2.41-9", "2.41-7"))
        self.assertEqual(j.summary(), "2 updates available")

    def test_summary_by_label_when_autoremove_off(self):
        j = updater.UpdateJob()
        for l in ["@@STEP 1 3 Refreshing package lists", "@@STEP 2 3 Upgrading packages",
                  "4 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.",
                  "@@STEP 3 3 Cleaning the package cache"]:
            j.feed(l)
        j.finish(0)
        self.assertEqual(j.summary(), "Up to date · 4 packages upgraded")


class ScreenTests(unittest.TestCase):
    def test_xrandr_rotation_parse(self):
        from tapdeck import screen
        out = ("Screen 0: minimum 320 x 200, current 480 x 640, maximum 8192 x 8192\n"
               "DPI-1 connected primary 480x640+0+0 left (normal left inverted right x axis y axis) 0mm x 0mm\n"
               "   640x480       60.00*+\n")
        env = {"DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"}
        with mock.patch.dict(os.environ, env), mock.patch.object(screen, "run_user", lambda a, timeout=20: (0, out)), \
                mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n):
            r = screen.rotation()
        self.assertEqual((r["how"], r["output"], r["value"]), ("xrandr", "DPI-1", "left"))

    def test_blanking_parse(self):
        from tapdeck import screen
        out = "DPMS (Energy Star):\n  Standby: 600    Suspend: 600    Off: 600\n  DPMS is Enabled\n"
        with mock.patch.dict(os.environ, {"DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"}), \
                mock.patch.object(screen, "run_user", lambda a, timeout=20: (0, out)), \
                mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n):
            self.assertEqual(screen.blanking(), {"supported": True, "seconds": 600})

    def test_kscreen_old_and_new_text(self):
        from tapdeck import screen
        old = "Output: 1 DP-1 enabled connected priority 1\n\tBrightness: 50\n\tRotation: 2\n"
        new = ("Output: 1 DP-1 5c1e2f3a-0b1c-4d5e-8f90-a1b2c3d4e5f6\n\tenabled\n\tconnected\n\tRotation: 2\n"
               "\tBrightness control: supported, set to 50% and dimming to 100%\n")
        for out in (old, new):
            with self.subTest(out=out), mock.patch.dict(os.environ, {"XDG_SESSION_TYPE": "wayland"}), \
                    mock.patch.object(screen, "run_user", lambda a, timeout=20: (0, out)), \
                    mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n):
                self.assertEqual(screen._det_kscreen(), {"mode": "kscreen", "value": 0.5, "detail": "DP-1"})
                self.assertEqual(screen._kde_output(), ("DP-1", "left"))
        off = new.replace("\tenabled", "\tdisabled")
        self.assertIsNone(screen.KDE_OUTPUT.search(off))

    def test_slider_newest_value_wins(self):
        import threading
        import time
        from tapdeck import screen
        done, gate = [], threading.Event()

        def slow(mode, v):
            if v == 0.1:
                gate.wait(5)
            done.append(v)
            return True, "", None
        with mock.patch.object(screen, "_set_level", slow):
            ts = []
            for v in (0.1, 0.2, 0.3, 0.6):
                ts.append(threading.Thread(target=screen.set_level, args=("x", v)))
                ts[-1].start()
                time.sleep(0.05)
            gate.set()
            for t in ts:
                t.join(5)
        self.assertEqual(done, [0.1, 0.6], "the steps in between are left out, the last one is set last")


class BluetoothAdvancedTests(unittest.TestCase):
    def test_device_info(self):
        out = ("Device AA:BB:CC:DD:EE:01 (public)\n\tName: Keyboard K380\n\tIcon: input-keyboard\n\tPaired: yes\n"
               "\tTrusted: yes\n\tConnected: yes\n\tBattery Percentage: 0x55 (85)\n")
        with mock.patch.object(bt, "run_user", lambda a, timeout=20: (0, out)):
            d = bt.device_info("AA:BB:CC:DD:EE:01")
        self.assertEqual((d["name"], d["type"], d["trusted"], d["battery"]), ("Keyboard K380", "input-keyboard", True, 85))

    def test_alias_validation(self):
        self.assertFalse(bt.set_alias("bad;name")[0])


class FilesTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        for name, size in (("b.txt", 10), ("a.log", 500), (".hidden", 1)):
            with open(os.path.join(self.d, name), "wb") as fh:
                fh.write(b"x" * size)
        os.mkdir(os.path.join(self.d, "zdir"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_sort_and_hidden(self):
        from tapdeck import files
        names = [e["name"] for e in files.list_dir(self.d)]
        self.assertEqual(names, ["zdir", "a.log", "b.txt"])  # folders first, hidden skipped
        self.assertIn(".hidden", [e["name"] for e in files.list_dir(self.d, show_hidden=True)])
        self.assertEqual([e["name"] for e in files.list_dir(self.d, sort="size")], ["zdir", "a.log", "b.txt"])

    def test_rename_and_mkdir_validation(self):
        from tapdeck import files
        self.assertFalse(files.rename(os.path.join(self.d, "b.txt"), "a/b")[0])
        self.assertFalse(files.rename(os.path.join(self.d, "b.txt"), "a.log")[0])  # exists
        ok, target = files.rename(os.path.join(self.d, "b.txt"), "c.txt")
        self.assertTrue(ok and os.path.exists(target))
        self.assertFalse(files.mkdir(self.d, "..")[0])
        self.assertTrue(files.mkdir(self.d, "new")[0])

    def test_trash_fallback_writes_trashinfo(self):
        from tapdeck import files
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": os.path.join(self.d, "share")}), \
                mock.patch.object(files.shutil, "which", lambda n: None):
            ok, _ = files.trash(os.path.join(self.d, "a.log"))
            ok2, _ = files.trash(os.path.join(self.d, "zdir"))
        trash = os.path.join(self.d, "share", "Trash")
        self.assertTrue(ok and ok2)
        self.assertTrue(os.path.exists(os.path.join(trash, "files", "a.log")))
        with open(os.path.join(trash, "info", "a.log.trashinfo"), encoding="utf-8") as fh:
            info = fh.read()
        self.assertIn("[Trash Info]", info)
        self.assertIn("DeletionDate=", info)
        self.assertFalse(os.path.exists(os.path.join(self.d, "a.log")))


class AutostartTests(unittest.TestCase):
    def test_toggle(self):
        import tempfile
        from tapdeck import autostart
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "autostart", "tapdeck.desktop")
            with mock.patch.object(autostart, "AUTO_DIR", os.path.dirname(f)), mock.patch.object(autostart, "AUTO_FILE", f):
                self.assertFalse(autostart.enabled())
                self.assertTrue(autostart.set_enabled(True)[0])
                self.assertTrue(autostart.enabled())
                with open(f, encoding="utf-8") as fh:
                    txt = fh.read()
                self.assertIn("Exec=", txt)
                self.assertIn("Type=Application", txt)
                self.assertTrue(autostart.set_enabled(False)[0])
                self.assertFalse(os.path.exists(f))


class AudioTests(unittest.TestCase):
    def test_wpctl_parse(self):
        from tapdeck import audio
        with mock.patch.object(audio.shutil, "which", lambda n: "/usr/bin/" + n if n == "wpctl" else None), \
                mock.patch.object(audio, "run_user", lambda a, timeout=20: (0, "Volume: 0.40 [MUTED]")):
            st = audio.status()
        self.assertEqual(st, {"tool": "wpctl", "volume": 0.4, "muted": True})

    def test_amixer_parse(self):
        from tapdeck import audio
        out = "Simple mixer control 'Master',0\n  Mono: Playback 39 [61%] [-12.00dB] [on]\n"
        with mock.patch.object(audio.shutil, "which", lambda n: "/usr/bin/amixer" if n == "amixer" else None), \
                mock.patch.object(audio, "run_user", lambda a, timeout=20: (0, out)):
            st = audio.status()
        self.assertEqual(st, {"tool": "amixer", "volume": 0.61, "muted": False})


class ProgramTests(unittest.TestCase):
    def test_program_from_menu_exec(self):
        from tapdeck.catalog import App
        cases = {'sh -c "nmap;${SHELL:-bash}"': "nmap", "wireshark %f": "wireshark", "sudo -E wifite": "wifite",
                 'bash -c "msfconsole -q && exec bash"': "msfconsole", "env FOO=1 htop": "htop",
                 "/usr/bin/kismet": "/usr/bin/kismet",
                 '/usr/share/kali-menu/exec-in-shell "nmap --help"': "nmap",
                 'sh -c "cd /usr/share/foo && ./foo -x"': "./foo", 'sh -c "cd /tmp"': "cd"}
        for exec_line, prog in cases.items():
            with self.subTest(exec_line=exec_line):
                self.assertEqual(App("x", "x", "", exec_line, True).program(), prog)

    def test_percent_sign_in_exec(self):
        from tapdeck.catalog import App
        self.assertEqual(App("x", "x", "", 'sh -c "date +%%m-%%d" %U', True).command(), 'sh -c "date +%m-%d"')

    def test_command_with_arguments(self):
        from tapdeck.catalog import App
        from tapdeck.pages_main import MainPages
        page = mock.Mock(spec=MainPages)

        def cmd(exec_line, root=False):
            page.app_opts = lambda a: {"root": root, "hold": "", "args": ""}
            return MainPages.app_command(page, App("x", "x", "", exec_line, True), "-a b")
        self.assertEqual(cmd('sh -c "cd /usr/share/foo && ./foo"'), "cd /usr/share/foo && ./foo -a b")
        self.assertEqual(cmd('sh -c "cd /usr/share/foo; ./foo"', root=True), "cd /usr/share/foo; sudo ./foo -a b")
        self.assertEqual(cmd('"/opt/My App/bin/run" --x'), "'/opt/My App/bin/run' -a b")
        self.assertEqual(cmd("nmap", root=True), "sudo nmap -a b")

    def test_unreadable_app_folder_is_skipped(self):
        import tempfile
        from tapdeck import catalog
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "a.desktop"), "w", encoding="utf-8") as fh:
                fh.write("[Desktop Entry]\nName=A\nExec=a\n")
            real = os.listdir

            def listdir(p):
                if p == "/locked":
                    raise PermissionError(13, "no")
                return real(p)
            with mock.patch.object(catalog.os, "listdir", listdir), mock.patch.object(catalog.os.path, "isdir", lambda p: True):
                self.assertEqual([a.name for a in catalog.load_apps(["/locked", d])], ["A"])


class EjectTests(unittest.TestCase):
    def test_removable_mount_walks_up(self):
        from tapdeck import files
        mounts = {"/media/kali/STICK"}
        with mock.patch.object(files.os.path, "ismount", lambda p: p in mounts or p == "/"), \
                mock.patch.object(files.os.path, "abspath", lambda p: p):
            self.assertEqual(files.removable_mount("/media/kali/STICK/a/b.txt"), "/media/kali/STICK")
            self.assertIsNone(files.removable_mount("/home/kali/Downloads"))

    def test_eject_falls_back_to_udisksctl(self):
        from tapdeck import files
        calls = []

        def fake_run(argv, timeout=20):
            calls.append(argv[:2])
            if argv[0] == "gio":
                return 1, "gio failed"
            if argv[0] == "findmnt":
                return 0, "/dev/sda1\n"
            return 0, ""
        with mock.patch.object(files.shutil, "which", lambda n: "/usr/bin/" + n), \
                mock.patch.object(files, "run_user", fake_run):
            ok, _ = files.eject("/media/kali/STICK")
        self.assertTrue(ok)
        self.assertIn(["udisksctl", "unmount"], calls)
        self.assertIn(["udisksctl", "power-off"], calls)


class SearchActionTests(unittest.TestCase):
    def test_actions_match(self):
        from tapdeck.pages_main import MainPages
        m = MainPages()
        self.assertEqual(m.search_actions("hot")[0][1], "Hotspot")
        self.assertEqual(m.search_actions("rot")[0][1], "Display")
        self.assertIn("Files", [a[1] for a in m.search_actions("eject")])
        self.assertEqual(m.search_actions("x"), [])       # one letter is too vague


class SavedNetworksTests(unittest.TestCase):
    def test_saved_list(self):
        out = "Home\\:Net:802-11-wireless:yes:yes\nTapdeck-Hotspot:802-11-wireless:no:no\nCafe:802-11-wireless:no:no\nWired:802-3-ethernet:yes:yes\n"
        with mock.patch.multiple(net, read_nm=lambda a, timeout=20: (0, out)):
            s = net.saved_networks()
        self.assertEqual([(n["name"], n["autoconnect"], n["active"]) for n in s],
                         [("Home:Net", True, True), ("Cafe", False, False)])


class CategoryNameTests(unittest.TestCase):
    def test_directory_file_name_wins(self):
        import tempfile
        from tapdeck import catalog
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "09-sniffing-spoofing.directory"), "w", encoding="utf-8") as fh:
                fh.write("[Desktop Entry]\nType=Directory\nName=Sniffing & Spoofing\n")
            apps = [catalog.App("ws", "Wireshark", "", "wireshark", False, ["09-sniffing-spoofing"]),
                    catalog.App("x", "Tool", "", "tool", True, ["06-wireless-attacks"])]
            cats = {c.key: c.label for c in catalog.build_categories(apps, dir_dirs=[d])}
        self.assertEqual(cats["09-sniffing-spoofing"], "Sniffing & Spoofing")
        self.assertEqual(cats["06-wireless-attacks"], "Wireless Attacks")   # no file: made from the slug


class ReviewFixTests(unittest.TestCase):
    """Regression tests for the independent review's findings."""

    def test_sudo_always_reads_the_password_line(self):
        from tapdeck import privileged
        r = privileged.Root(tk_root=None)
        r.password = "pw"
        with mock.patch.object(privileged, "_is_root", lambda: False):
            argv, stdin = r._argv("true")
        self.assertIn("-k", argv)   # cached ticket ignored -> password never leaks into the script's stdin
        self.assertEqual(stdin, "pw\n")

    def test_tools_run_untranslated(self):
        from tapdeck import privileged
        seen = {}

        def fake(argv, **kw):
            seen.update(kw.get("env") or {})
            return mock.Mock(returncode=0, stdout="enabled", stderr="")
        with mock.patch.object(privileged.subprocess, "run", fake), mock.patch.dict(os.environ, {"LANG": "de_DE.UTF-8"}):
            privileged.run_user(["nmcli", "radio", "wifi"])
        self.assertEqual(seen.get("LC_ALL"), "C.UTF-8")

    def test_monitor_failure_restores(self):
        s = net.monitor_script("wlan1", True)
        self.assertIn("trap", s)
        self.assertIn("managed yes", s.split("\n")[1])

    def test_last_line_skips_warnings(self):
        self.assertEqual(net.last_line("sudo: unable to resolve host pi\nsecret pw\n"), "secret pw")

    def test_quote_mistake_is_reported(self):
        import shutil
        from tapdeck import terminal
        if not shutil.which("bash"):
            self.skipTest("no bash")
        self.assertIsNone(terminal.syntax_error("nmap -sn 10.0.0.0/24"))
        self.assertIsNotNone(terminal.syntax_error("echo don't"))

    def test_autostart_exec_quoting(self):
        from tapdeck import autostart
        self.assertEqual(autostart._quote("/usr/bin/python3"), "/usr/bin/python3")
        self.assertEqual(autostart._quote('a b"c'), '"a b\\"c"')


class SelfUpdateTests(unittest.TestCase):
    def test_versions(self):
        from tapdeck import selfupdate as su
        self.assertTrue(su.is_newer("v1.10.0", "1.9.9"))
        self.assertFalse(su.is_newer("v1.3.0", "1.3.0"))
        self.assertEqual(su.parse_version("v2"), (2, 0, 0))

    def _tar(self, d, members):
        import io
        import tarfile
        path = os.path.join(d, "r.tar.gz")
        with tarfile.open(path, "w:gz") as tf:
            for name, data in members:
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
        return path

    def test_safe_extract_accepts_release_layout(self):
        import tempfile
        from tapdeck import selfupdate as su
        with tempfile.TemporaryDirectory() as d:
            t = self._tar(d, [("QWavey-Tapdeck-abc/install.sh", b"#!/bin/sh\n"),
                              ("QWavey-Tapdeck-abc/tapdeck/__init__.py", b"")])
            out = os.path.join(d, "out")
            os.makedirs(out)
            su._safe_extract(t, out)
            self.assertTrue(os.path.exists(os.path.join(out, "QWavey-Tapdeck-abc", "install.sh")))

    def test_safe_extract_rejects_escape(self):
        import tempfile
        from tapdeck import selfupdate as su
        with tempfile.TemporaryDirectory() as d:
            t = self._tar(d, [("../evil.sh", b"x")])
            out = os.path.join(d, "out")
            os.makedirs(out)
            with self.assertRaises(su.UpdateError):
                su._safe_extract(t, out)
            self.assertFalse(os.path.exists(os.path.join(d, "evil.sh")))


class StartupTests(unittest.TestCase):
    def test_scripts_and_validation(self):
        from tapdeck import startup
        self.assertIn("User=kali", startup.autologin_script("sddm", True, "kali", "plasma"))
        self.assertIn("Session=plasma.desktop", startup.autologin_script("sddm", True, "kali", "plasma"))
        self.assertIn("rm -f", startup.autologin_script("lightdm", False, "kali"))
        self.assertIn("tapdeck-bak", startup.autologin_script("gdm", True, "kali"))
        with self.assertRaises(ValueError):
            startup.autologin_script("sddm", True, "kali; reboot")
        with self.assertRaises(ValueError):
            startup.autologin_script(None, True, "kali")
        # a weird session name is dropped rather than written into the config
        self.assertNotIn("Session=", startup.autologin_script("sddm", True, "kali", "x;y"))

    def test_status_reads_drop_in(self):
        from tapdeck import startup
        files = {"/etc/X11/default-display-manager": "/usr/bin/sddm\n",
                 startup.SDDM_FILE: "[Autologin]\nUser=kali\nRelogin=false\n"}
        with mock.patch.object(startup, "_read", lambda p: files.get(p)):
            st = startup.autologin_status()
        self.assertEqual(st, {"dm": "sddm", "enabled": True, "user": "kali"})


class NetworkErrorTextTests(unittest.TestCase):
    def test_kinds(self):
        import errno
        import socket
        import urllib.error
        from tapdeck import selfupdate as su
        U = urllib.error.URLError
        self.assertEqual(su.explain_network_error(U(socket.gaierror(-3, "Temporary failure in name resolution")))[0], "offline")
        self.assertEqual(su.explain_network_error(U(socket.gaierror(-2, "Name or service not known")))[0], "dns")
        self.assertEqual(su.explain_network_error(U(TimeoutError("timed out")))[0], "timeout")
        self.assertEqual(su.explain_network_error(U(OSError(errno.ECONNREFUSED, "Connection refused")))[0], "refused")
        self.assertEqual(su.explain_network_error("error connecting to api.github.com\ncheck your internet connection")[0], "offline")
        self.assertEqual(su.explain_network_error(U("certificate has expired"))[0], "ssl")
        self.assertIn("clock", su.explain_network_error(U("certificate has expired"))[1])


class AptProblemTests(unittest.TestCase):
    def test_explain(self):
        from tapdeck import updater
        cases = {
            "Err:1 http://http.kali.org/kali kali-rolling InRelease\n  Temporary failure resolving 'http.kali.org'": "offline",
            "E: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 1234": "lock",
            "E: dpkg was interrupted, you must manually run 'sudo dpkg --configure -a' to correct the problem.": "repair",
            "W: GPG error: http://http.kali.org/kali kali-rolling InRelease: EXPKEYSIG ED444FF07D8D0BF6": "key",
            "E: Release file for http://http.kali.org/kali/dists/kali-rolling/InRelease is not valid yet": "clock",
            "dpkg: error processing archive: No space left on device": "disk",
        }
        for log, kind in cases.items():
            self.assertEqual(updater.explain(log.splitlines())[0], kind, log)
        self.assertEqual(updater.explain(["E: something new"]), (None, None))


class SettingsRecoveryTests(unittest.TestCase):
    def test_broken_file_falls_back_to_backup(self):
        import tempfile
        from tapdeck.settings import Settings
        d = tempfile.mkdtemp()
        path = os.path.join(d, "settings.json")
        s = Settings(path)
        s.set("theme", "light")
        s.set("columns", 2)
        with open(path, "w") as fh:
            fh.write("{broken")
        again = Settings(path)
        self.assertEqual(again["theme"], "light")       # from the backup: only the last change is lost


class SettingsResetTests(unittest.TestCase):
    def test_reset_keeps_what_tapdeck_did_to_the_system(self):
        import tempfile
        from tapdeck.settings import Settings
        with tempfile.TemporaryDirectory() as d:
            s = Settings(os.path.join(d, "settings.json"))
            s.data.update(osk_disabled=["gnome"], kiosk="on_top", seen_version="1.12.0", theme="light", on_top=True,
                          rotation="left")
            s.reset()
            again = Settings(s.path)
        self.assertEqual((again["osk_disabled"], again["kiosk"], again["seen_version"]), (["gnome"], "on_top", "1.12.0"))
        self.assertEqual(again["rotation"], "left", "the screen does not turn back either")
        self.assertEqual((again["theme"], again["on_top"], again["welcomed"]), ("dark", False, True))


class KwinTests(unittest.TestCase):
    """What was set in KDE's kwinrc before comes back exactly."""

    def setUp(self):
        self.rc = {}
        env = mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE"})
        which = mock.patch("shutil.which", lambda n: "/usr/bin/" + n if n in ("kreadconfig6", "kwriteconfig6") else None)
        for p in (env, which, mock.patch("tapdeck.privileged.run_user", self.run_user),
                  mock.patch("tapdeck.osk.run_user", self.run_user)):
            p.start()
            self.addCleanup(p.stop)

    def run_user(self, cmd, timeout=None):
        self.assertEqual(cmd[1:4], ["--file", "kwinrc", "--group"])
        key = (cmd[4], cmd[6])
        if "kreadconfig6" in cmd[0]:
            return 0, self.rc.get(key, "")
        if cmd[7] == "--delete":
            self.rc.pop(key, None)
        else:
            self.rc[key] = cmd[7]
        return 0, ""

    def test_keyboard(self):
        from tapdeck import osk
        key = ("Wayland", "InputMethod")
        self.rc[key] = "/opt/mine/my.keyboard.desktop"
        found = osk.detect()
        self.assertTrue(osk.disable(found)[0])
        self.assertEqual((self.rc[key], osk.detect()), ("", []))
        self.assertTrue(osk.enable(found)[0])
        self.assertEqual(self.rc[key], "/opt/mine/my.keyboard.desktop")
        self.rc[key] = "/usr/share/applications/org.fcitx.Fcitx5.desktop"
        self.assertEqual(osk.detect(), [], "that one is not a keyboard on the screen")
        with mock.patch("os.path.exists", lambda p: p == osk.KDE_IM_FILES[1]):
            osk.enable(["kde"])                            # noted by an older Tapdeck
        self.assertEqual(self.rc[key], osk.KDE_IM_FILES[1])

    def test_edge_swipes(self):
        from tapdeck import startup
        for before in ({}, {("TouchEdges", "Top"): "ShowDesktop"}):
            self.rc = dict(before)
            startup.edge_block(True)
            self.assertTrue(startup.edge_block_status()["on"])
            startup.edge_block(True)                       # twice: what was yours stays known
            startup.edge_block(False)
            self.assertEqual(self.rc, before)


class SystemKeyboardTests(unittest.TestCase):
    def test_own_autostart_file_comes_back(self):
        import tempfile
        from tapdeck import osk
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "onboard-autostart.desktop")
            own = "[Desktop Entry]\nName=my onboard\nExec=onboard --size 600x200\n"
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(own)
            text = osk._autostart("onboard")[1]
            with mock.patch.object(osk, "_autostart", lambda n: (f, text)), mock.patch.object(osk.subprocess, "run"), \
                    mock.patch.object(osk.subprocess, "Popen"), \
                    mock.patch.object(osk.shutil, "which", lambda n: n if n == "onboard" else None):
                for _ in range(2):                       # turned off twice: the copy must survive that
                    self.assertTrue(osk.disable(["onboard"])[0])
                    with open(f, encoding="utf-8") as fh:
                        self.assertIn("Hidden=true", fh.read())
                self.assertTrue(osk.enable(["onboard"])[0])
                with open(f, encoding="utf-8") as fh:
                    self.assertEqual(fh.read(), own)
                self.assertEqual(os.listdir(d), [os.path.basename(f)])


class ConnectivityTests(unittest.TestCase):
    def test_portal_detected(self):
        from unittest import mock
        from tapdeck import net
        with mock.patch.object(net.shutil, "which", lambda n: "/usr/bin/nmcli"):
            for out, want in (("portal\n", "portal"), ("full\n", "full"), ("weird", None)):
                with mock.patch.multiple(net, read_nm=lambda argv, timeout=None, o=out: (0, o)):
                    self.assertEqual(net.connectivity(), want)


class BatteryDetailTests(unittest.TestCase):
    def test_time_left_and_to_full(self):
        import tempfile
        from tapdeck.sysinfo import battery_details
        d = tempfile.mkdtemp()
        b = os.path.join(d, "BAT0")
        os.makedirs(b)
        for f, v in (("type", "Battery"), ("capacity", "64"), ("status", "Discharging"),
                     ("energy_now", "12000000"), ("power_now", "4000000")):
            with open(os.path.join(b, f), "w") as fh:
                fh.write(v)
        self.assertEqual(battery_details(d), {"percent": 64, "status": "Discharging", "minutes": 180})
        self.assertIsNone(battery_details(tempfile.mkdtemp()))

    def test_battery_of_a_connected_keyboard_is_not_ours(self):
        import tempfile
        from tapdeck.sysinfo import battery, battery_details, charging
        d = tempfile.mkdtemp()

        def node(name, **files):
            os.makedirs(os.path.join(d, name))
            for f, v in files.items():
                with open(os.path.join(d, name, f), "w") as fh:
                    fh.write(v)
        node("hid-aabb-battery", type="Battery", scope="Device", capacity="12", status="Charging")
        self.assertEqual((battery(d), battery_details(d), charging(d)), (None, None, False))
        node("rp1-bat", type="Battery", scope="System", capacity="71", status="Discharging")
        self.assertEqual((battery(d), battery_details(d)["percent"], charging(d)), (71, 71, False))


class SoundRetryTests(unittest.TestCase):
    def test_no_player_retries_later_and_test_resets(self):
        import time
        from unittest import mock
        from tapdeck import sound
        sound._player.update(argv=None, checked=False, busy=False, retry_at=0)
        with mock.patch.object(sound.shutil, "which", lambda n: None), \
                mock.patch.object(sound.os, "name", "posix"):
            sound._last[0] = 0
            sound.play("medium")
            for _ in range(50):                    # the check runs in a thread
                if not sound._player["busy"]:
                    break
                time.sleep(0.02)
            self.assertFalse(sound._player["checked"])                 # nothing worked: not given up for good
            self.assertGreater(sound._player["retry_at"], time.monotonic())
            res = sound.test()
            self.assertTrue(all(not ok for _, ok, _ in res))
        self.assertEqual(sound._player["retry_at"], 0)                 # the Check page's test: try again now


class RescueMatchTests(unittest.TestCase):
    def test_only_tapdeck_itself_counts(self):
        from unittest import mock
        from tapdeck import rescue
        cases = {b"python3\0-m\0tapdeck\0--windowed\0": True,
                 b"/home/kali/.local/bin/tapdeck\0": True,
                 b"/usr/bin/python3\0/home/kali/.local/bin/tapdeck\0": True,
                 b"nano\0tapdeck-notes.txt\0": False,
                 b"less\0/home/kali/.cache/tapdeck/hang.log\0": False,
                 b"python3\0-m\0tapdeck\0--restart\0": False,
                 b"bash\0-c\0cd tapdeck && make\0": False}
        for cmd, want in cases.items():
            with mock.patch("builtins.open", mock.mock_open(read_data=cmd)):
                self.assertEqual(rescue._is_tapdeck(1234), want, cmd)


class SavedProfileTests(unittest.TestCase):
    def test_profile_found_by_ssid_and_joined_on_chosen_adapter(self):
        from unittest import mock
        from tapdeck import net

        def fake(argv, timeout=None):
            if argv[:4] == ["nmcli", "-t", "-f", "NAME,TYPE"]:
                return 0, "MyNet 1:802-11-wireless\nWired:802-3-ethernet\n"
            if "802-11-wireless.ssid" in argv:
                return 0, "MyNet\n"
            return 0, ""
        calls = []
        with mock.patch.multiple(net, read_nm=fake), \
                mock.patch.object(net, "_act", lambda argv, timeout=45: (calls.append(argv), (True, "", False))[1]):
            self.assertEqual(net.saved_profiles(), {"MyNet": "MyNet 1"})
            net.connect("MyNet", None, "wlan1")
        self.assertEqual(calls[-1], ["nmcli", "connection", "up", "id", "MyNet 1", "ifname", "wlan1"])


class IwUnescapeTests(unittest.TestCase):
    def test_unicode_ssids(self):
        from tapdeck.net import _iw_unescape as u
        self.assertEqual(u(r"Caf\xc3\xa9 Gast"), "Caf\u00e9 Gast")
        self.assertEqual(u("plain"), "plain")
        self.assertEqual(u(r"bad\xff"), r"bad\xff")


class VersionCompareTests(unittest.TestCase):
    def test_numeric_not_alphabetical(self):
        from tapdeck.selfupdate import is_newer
        self.assertTrue(is_newer("v1.12.10", "1.12.9"))
        self.assertFalse(is_newer("v1.12.9", "1.12.10"))
        self.assertTrue(is_newer("v1.13.0", "1.12.17"))
        self.assertFalse(is_newer("v1.12.17", "1.12.17"))
        self.assertTrue(is_newer("v2.0", "1.12.17"))


class PreviewFilesTests(unittest.TestCase):
    def test_nothing_is_left_behind(self):
        import subprocess
        import sys
        code = "from tapdeck import preview; a, b = preview.PreviewFiles(), preview.PreviewFiles(); a.stop(); print(a.root); print(b.root)"
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=root)
        folders = got.stdout.split()
        self.assertEqual((len(folders), [os.path.exists(f) for f in folders]), (2, [False, False]), got.stderr)


class MenuEntryTests(unittest.TestCase):
    def test_folder_escapes_name_and_subfolders(self):
        import tempfile
        from tapdeck import catalog
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "wine", "Programs"))
            for name, lines in (("a.desktop", 'Name=A\nPath=/opt/my tool\nExec=./start.sh %F'), ("b.desktop", 'Name=My B\nExec=b --caption %c 100%% %U'),
                                ("c.desktop", 'Name=C\nExec=sh -c "for f in a b; do echo \\\\$f; done"'), ("wine/Programs/note.desktop", "Name=Note\nExec=wine note.exe")):
                with open(os.path.join(d, name), "w") as fh:
                    fh.write("[Desktop Entry]\nType=Application\n" + lines + "\n")
            apps = {a.id: a for a in catalog.load_apps([d])}
        self.assertEqual((apps["a"].cwd, apps["a"].command()), ("/opt/my tool", "./start.sh"))
        self.assertEqual(apps["b"].command(), "b --caption 'My B' 100%")
        self.assertEqual(apps["c"].command(), 'sh -c "for f in a b; do echo \\$f; done"')
        self.assertEqual(apps["wine-Programs-note"].name, "Note")

    def test_right_screen_of_two(self):
        from tapdeck import screen
        two = ("HDMI-1 connected (normal left inverted right x axis y axis)\n\tBrightness: 0.30\nDP-1 disconnected (normal)\n"
               "DSI-1 connected primary 640x480+0+0 (0x48) left (normal left inverted right)\n\tBrightness: 0.80\n")
        kde = ("Output: 1 HDMI-A-1 disabled connected\n  Brightness control: supported, set to 30%\n  Rotation: 1\n"
               "Output: 2 DSI-1 enabled connected\n  Brightness control: supported, set to 80%\n  Rotation: 2\n")
        env = {"DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"}
        with mock.patch.object(screen, "run_user", lambda *a, **k: (0, two)), mock.patch.object(screen.shutil, "which", lambda n: n), \
                mock.patch.dict(os.environ, env):
            self.assertEqual(screen._xrandr_output(), ("DSI-1", 0.8))
            self.assertEqual(screen.rotation()["output"], "DSI-1")
        with mock.patch.object(screen, "run_user", lambda *a, **k: (0, kde)), mock.patch.object(screen.shutil, "which", lambda n: n), \
                mock.patch.dict(os.environ, {"XDG_SESSION_TYPE": "wayland"}):
            self.assertEqual((screen._det_kscreen()["value"], screen._kde_output()), (0.8, ("DSI-1", "left")))

    def test_the_processors_own_sensor(self):
        import tempfile
        from tapdeck import sysinfo
        with tempfile.TemporaryDirectory() as d:
            zones = []
            for i, (kind, t) in enumerate((("acpitz", 27800), ("x86_pkg_temp", 91000))):
                os.makedirs(os.path.join(d, f"thermal_zone{i}"))
                for f, v in (("type", kind), ("temp", t)):
                    with open(os.path.join(d, f"thermal_zone{i}", f), "w") as fh:
                        fh.write(f"{v}\n")
                zones.append(os.path.join(d, f"thermal_zone{i}", "temp"))
            with mock.patch.object(sysinfo.glob, "glob", lambda p: zones if "thermal" in p else []):
                self.assertEqual(sysinfo.cpu_temp(), 91.0)

    def test_two_governors_only(self):
        from tapdeck import perf
        with mock.patch.object(perf.shutil, "which", lambda n: None), mock.patch.object(perf, "_governor", lambda: "powersave"):
            for there, mode in (("performance powersave", "balanced"), ("ondemand powersave performance", "power-saver")):
                with mock.patch.object(perf, "_available", lambda: there):
                    self.assertEqual(perf.status()["mode"], mode)


class KeptThingsTests(unittest.TestCase):
    def test_settings_of_a_newer_version_and_a_full_disk(self):
        import json
        import tempfile
        from tapdeck.settings import Settings
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "settings.json")
            with open(path, "w") as fh:
                json.dump({"theme": "light", "launcher": "of tomorrow", "new_thing": [1, 2]}, fh)
            s, said = Settings(path), []
            s.failed = said.append
            self.assertEqual((s["theme"], s["launcher"]), ("light", "tiles"))
            s.set("columns", 4)
            with open(path) as fh:
                self.assertEqual(json.load(fh)["new_thing"], [1, 2])
            with unittest.mock.patch("builtins.open", side_effect=OSError(28, "No space left on device")):
                s.set("columns", 3)
                s.set("columns", 2)
            self.assertEqual(said, ["No space left on device"], "said once")
            s.set("columns", 3)
            self.assertEqual(Settings(path)["columns"], 3)

    def test_autostart_and_a_full_disk(self):
        import tempfile
        from tapdeck import autostart
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(autostart, "AUTO_DIR", d), \
                unittest.mock.patch.object(autostart, "AUTO_FILE", os.path.join(d, "tapdeck.desktop")):
            self.assertTrue(autostart.set_enabled(True)[0])
            self.assertTrue(autostart.enabled())
            with unittest.mock.patch.object(autostart, "_entry_lines", side_effect=OSError(28, "No space left on device")):
                self.assertFalse(autostart.set_enabled(True)[0])
            self.assertTrue(autostart.enabled(), "the entry that works is still there")
            open(autostart.AUTO_FILE, "w").close()
            self.assertFalse(autostart.enabled(), "an empty one starts nothing")

    def test_what_another_computer_lacks(self):
        from types import SimpleNamespace as NS
        from tapdeck.pages_missing import _elsewhere
        self.assertEqual([_elsewhere(NS(in_front=lambda p=p: p), None) for p in ("ssh", "bash", "")], ["ssh", None, None])
        self.assertEqual([_elsewhere(None, c) for c in ("ssh pi@server", "cd /x && sudo mosh a", "sshuttle -r a", "ssh-audit x", "htop")], ["ssh", "mosh", None, None, None])

    def test_a_state_is_no_program(self):
        from types import SimpleNamespace as NS
        from tapdeck import missing
        p = missing.Packages.__new__(missing.Packages)
        p.by_command = lambda n: "tlp" if n in ("bluetooth", "wifi") else n + "-pkg"
        self.assertEqual([p.package_for(NS(name=n, kind="exact")) for n in ("Bluetooth", "wifi", "ffmpeg")], [None, None, "ffmpeg-pkg"])


class KaliMenuTests(unittest.TestCase):
    def test_group_and_links(self):
        import tempfile
        from tapdeck import catalog
        with tempfile.TemporaryDirectory() as d:
            for name, lines in (("wifite", "Exec=sudo wifite\nTerminal=true\nX-Kali-Package=wifite"),
                                ("bugs", "Exec=sh -c \"xdg-open https://bugs.kali.org\"\nX-Kali-Package=kali-menu"), ("odd", "Exec=odd")):
                with open(os.path.join(d, name + ".desktop"), "w") as fh:
                    fh.write(f"[Desktop Entry]\nType=Application\nName={name}\n{lines}\n")
            apps = catalog.load_apps([d])
        self.assertEqual({a.name: (a.kali, a.link) for a in apps}, {"wifite": (True, False), "bugs": (True, True), "odd": (False, False)})
        self.assertEqual({c.label: [a.name for a in c.apps] for c in catalog.build_categories(apps)}, {"Kali": ["bugs", "wifite"], "Other": ["odd"]})


class BacklightTests(unittest.TestCase):
    """Without the right to write to the light itself: the login service first, a password last."""

    def test_order(self):
        from tapdeck import screen
        calls = []

        def run(cmd, timeout=0):
            calls.append(cmd[0])
            return (0 if cmd[0] == works else 1), ""
        with mock.patch.object(screen, "_backlight", lambda: ("/nowhere/panel0", 50, 200)), \
                mock.patch.object(screen, "run_user", run), mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n):
            for works, tried, ok in (("busctl", ["busctl"], True), ("brightnessctl", ["busctl", "brightnessctl"], True),
                                     (None, ["busctl", "brightnessctl"], False)):
                calls.clear()
                res = screen._set_level("backlight", 0.5)
                self.assertEqual((calls, res[0], bool(res[2])), (tried, ok, not ok))
            self.assertIn("echo 100 > ", res[2])


if __name__ == "__main__":
    unittest.main()
