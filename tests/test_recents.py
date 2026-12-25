"""What is open, as cards (recents.py): what Tapdeck says to the program of PocketTerm OS that shows them, and what it does when that one asks. Here the test is that program."""
import base64
import json
import os
import socket
import tempfile
import time
import types
import unittest
from unittest import mock

from tapdeck import recents, term, ui
from tests import test_transitions


@unittest.skipUnless(os.environ.get("DISPLAY"), "needs a screen")
class RecentsTests(unittest.TestCase):
    setUpClass, tearDownClass, pump = (classmethod(getattr(test_transitions.PhoneCase, n).__func__) for n in ("setUpClass", "tearDownClass", "pump"))       # (the same phone, without its tests)

    def setUp(self):
        self.r = self.app.recents
        self.place = os.path.join(os.environ["XDG_RUNTIME_DIR"], "ptos-recents")
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.s.bind(self.place)
        self.s.setblocking(False)
        self.app.go("home", reset=True)
        self.pump(.4)
        self.heard()

    def tearDown(self):
        self.s.close()
        os.unlink(self.place)
        self.app.close_overlay(animate=False)
        for s in list(self.app.sessions):
            self.app.term_close(s)
        self.pump(.3)
        self.assertEqual(self.wrong, [])

    def heard(self):
        out = {}
        while True:
            try:
                out.update(json.loads(self.s.recv(1 << 18)))
            except OSError:
                return out

    def ask(self, **what):
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(json.dumps(what).encode(), self.place + "-tapdeck")
        self.pump(.3)
        return self.heard()

    def shown(self):
        return self.app.stack[-1][0]

    def test_it_says_where_it_is(self):
        self.app.go("system")
        self.pump(.4)
        self.assertEqual({k: v for k, v in self.heard()["state"].items() if k in ("page", "busy", "session")}, {"page": "system", "busy": False, "session": None})
        self.app.confirm("Really?", "", "Yes", lambda: None)
        self.pump(.4)
        self.assertTrue(self.heard()["state"]["busy"], "a question lies over the page: the lower edge belongs to that")
        self.app.back()
        self.pump(.4)
        self.assertFalse(self.heard()["state"]["busy"])
        self.app.cover.show_saver()
        self.assertTrue(self.heard()["state"]["cover"], "at once, before anything else is drawn")
        self.app.cover.close()
        self.pump(.4)
        self.assertFalse(self.heard()["state"]["cover"])

    def test_the_list_only_when_nobody_answers(self):
        self.app.open_windows()
        self.assertEqual(self.heard(), {"say": "open", "keys": False})
        self.assertIsNone(self.app.overlay)
        os.rename(self.place, self.place + "-away")
        try:
            self.app.open_windows()
            self.assertTrue(hasattr(self.app.overlay, "switcher"))
        finally:
            os.rename(self.place + "-away", self.place)

    def test_terminals_are_cards(self):
        app = self.app
        app.term_new("One", "sleep 9")
        app.term_new("Two", "sleep 9")
        self.pump(.5)
        got = self.ask(do="cards")
        self.assertEqual([c["name"] for c in got["cards"]], ["One", "Two"])
        one, two = (c["id"] for c in got["cards"])
        self.assertEqual((got["state"]["page"], got["state"]["session"]), ("terminal", two))
        self.assertGreaterEqual(got["cards"][1]["used"], got["cards"][0]["used"])
        self.ask(do="begin")
        got = self.ask(do="peek", id=one)
        p = self.r.peeks[one]
        self.assertEqual((got["peek"], got["window"], p.frame.winfo_width(), p.frame.winfo_height()), (one, p.frame.winfo_id(), app.root.winfo_width(), app.root.winfo_height()))
        self.assertGreaterEqual(p.frame.winfo_rootx(), app.root.winfo_rootx() + app.root.winfo_width(), "nobody sees it but the X server")
        self.assertEqual((app.term_cur, app.sessions[0].cols), (1, app.sessions[1].cols), "looking changes nothing")
        self.assertTrue(p.canvas.find_all())
        self.assertEqual(self.ask(do="open", id=one)["there"], one)
        self.assertEqual((self.shown(), app.term_cur, getattr(app, "_slide", None)), ("terminal", 0, None))
        self.ask(do="over")
        self.assertEqual((self.r.peeks, p.frame.winfo_exists()), ({}, 0))
        self.assertEqual([c["name"] for c in self.ask(do="end", ids=[two])["cards"]], ["One"])

    def test_three_buttons_and_no_swipes(self):
        app, g = self.app, ui.Pressable.gestures
        told, turned, up = [], [], []
        self.addCleanup(app.s.set, "navigation", app.s["navigation"])
        self.addCleanup(setattr, g, "turn", g.turn)
        self.addCleanup(setattr, g, "lead", g.lead)
        self.addCleanup(setattr, g, "rise", g.rise)
        g.turn, g.lead = (lambda way, rim: turned.append((way, rim))), (lambda *a: told.append(a[0]) or True)
        g.rise = g.rise[0], lambda: up.append(1)

        def under(x, y):
            """What lies there of the page and the bar. (Not winfo_containing: on a screen with other tests another program's window may lie there)"""
            found, todo = None, [w for w in (app.body.master, app.nav) if w.winfo_ismapped()]
            for w in todo:
                if w.winfo_ismapped() and 0 <= x - w.winfo_rootx() < w.winfo_width() and 0 <= y - w.winfo_rooty() < w.winfo_height():
                    found = w
                    todo += w.winfo_children()
            return found

        def finger(x0, y0, x1, y1):
            w = under(app.root.winfo_rootx() + x0, app.root.winfo_rooty() + y0)
            at = [types.SimpleNamespace(widget=w, x=0, y=0, num=1, time=1000 + 12 * i, x_root=app.root.winfo_rootx() + round(x0 + (x1 - x0) * i / 10),
                                        y_root=app.root.winfo_rooty() + round(y0 + (y1 - y0) * i / 10)) for i in range(11)]
            g._press(at[0])
            for e in at[1:]:
                g._motion(e)
            g._release(at[-1])
            self.pump(.05)
        for launcher in ("tiles", "thumb"):
            app.s.set("launcher", launcher)
            for nav, rims, swipes in (("line", True, True), ("bar", True, True), ("buttons", False, False)):
                with self.subTest(nav, launcher=launcher):
                    app._set("navigation", nav)
                    app.go("terminal")
                    self.pump(.4)
                    w, h = app.root.winfo_width(), app.root.winfo_height()
                    self.assertEqual(self.r.state()["three"], nav == "buttons")
                    for list_ in (told, turned, up):
                        list_.clear()
                    finger(3, h // 2, 200, h // 2 + 4)
                    finger(w - 3, h // 2, w - 200, h // 2 + 4)
                    self.assertEqual(turned, [(1, True), (-1, True)] if rims else [], "from the side edges")
                    finger(w // 2, h - 12, w // 2, h - 260)
                    self.assertEqual(bool(told or up), swipes, "from the lower edge")
                    app.go("home", reset=True)
                    self.pump(.4)
                    before = app.stack[-1][0]
                    told.clear(), up.clear()
                    finger(w // 2, h - 12, w // 2, h - 260)
                    self.assertEqual((bool(told or up), app.stack[-1][0]), (False, before) if nav == "buttons" else (bool(told or up), app.stack[-1][0]))

    @unittest.skipUnless(os.path.isdir("/proc/self"), "needs Linux")
    def test_what_runs_in_a_terminal_is_never_ended_without_a_question(self):
        app, made = self.app, []

        def tab(title, command, typed=None, wait=None):
            s = term.Session(title, command, env=dict(os.environ, SHELL="/bin/bash", PS1="$ "))
            made.append(s)
            app.sessions.append(s)
            if typed:
                time.sleep(.4)
                s.write(typed)
            self.wait(lambda: recents.running(s) == wait, title)
            return s
        self.addCleanup(lambda: [s.kill() for s in made])
        with tempfile.NamedTemporaryFile("w", suffix=".sh") as script:
            script.write("while :; do read -t 1 x < /dev/zero || :; done\n")
            script.flush()
            idle = tab("Shell", None, wait="")
            inner = tab("Shell in a shell", None, b"bash\r", "")
            tabs = [tab("notes.txt", "sleep 60", wait="sleep"), tab("Typed", None, b"sleep 61\r", "sleep"), tab("Behind", None, b"sleep 62 &\r", "sleep"),
                    tab("A script", f"bash {script.name}; true", wait=os.path.basename(script.name)), tab("Words", "while read -t 60 x; do :; done; true", wait="Words")]
            ids = [self.r._id(s) for s in tabs]
            got = self.ask(do="end", ids=[self.r._id(idle), *ids, self.r._id(inner)])
            self.assertEqual([a["id"] for a in got["asks"]], ids)
            self.assertEqual([a["what"] for a in got["asks"]], ["sleep"] * 3 + [os.path.basename(script.name), "Words"])
            self.assertTrue(all(s.alive and s in app.sessions for s in tabs), "nothing is touched before somebody has said Close")
            self.assertFalse(idle in app.sessions or inner in app.sessions, "a shell that waits goes just like that")
            self.assertNotIn("asks", self.ask(do="close", id=ids[0]), "the word of an older program of the system")
            self.assertTrue(tabs[0].alive)
            self.assertNotIn("asks", self.ask(do="end", ids=ids, sure=True))
            self.wait(lambda: not any(s.alive for s in tabs), "all of them end")
        self.assertNotIn(tabs[0], app.sessions)

    def wait(self, ready, what):
        end = time.monotonic() + 6
        while not ready():
            self.assertLess(time.monotonic(), end, what)
            self.pump(.05)

    def test_home_at_once(self):
        app = self.app
        app.go("system")
        app.go("sys_power")
        self.pump(.5)
        app.confirm("Really?", "", "Yes", lambda: None)
        self.pump(.3)
        self.heard()
        got = self.ask(do="home")
        self.assertEqual((got["there"], app.stack, app.overlay, getattr(app, "_slide", None)), ("home", [("home", {})], None, None))
        self.assertEqual((app.body.winfo_rootx(), app.body.winfo_rooty() >= 0), (app.stage.winfo_rootx(), True))
        app.cover.show_saver()
        self.assertNotIn("there", self.ask(do="home"), "never behind the lock page or the screen saver")
        app.cover.close()

    def test_names_and_icons(self):
        app = self.app
        a = app.apps[0]
        with mock.patch.object(app.icons, "loader", types.SimpleNamespace(load=lambda batch: {k: b"PNG" for k in batch})), mock.patch.object(app, "bg", lambda fn, done: done(fn())):
            got = self.ask(do="names", size=100, of=[{"id": 5, "wm_class": "", "app_id": a.id, "title": "x"}])["names"][0]
        self.assertEqual((got["id"], got["name"], base64.b64decode(got["icon"])), (5, a.name, b"PNG"))

    def test_a_finger_from_the_lower_edge(self):
        app, g = self.app, ui.Pressable.gestures
        app.go("sys_power")                              # (a page with the line below it)
        self.pump(.5)
        self.heard()
        edge = next(w for w in self.every(app.root) if ".loweredge" in str(w) and w.winfo_ismapped())
        x, y = edge.winfo_rootx() + 30, edge.winfo_rooty() + 5

        def at(up, t):
            return types.SimpleNamespace(widget=edge, x_root=x, y_root=y - up, time=t, x=30, y=5)
        z = self.r.scale
        g._press(at(0, 0))
        g._motion(at(6, 10))
        self.assertNotIn("finger", self.heard(), "it may still be a tap")
        g._motion(at(20, 20))
        self.assertEqual(self.heard(), {"finger": [round(x * z), round(y * z)], "move": [round(x * z), round((y - 20) * z)]})
        g._motion(at(90, 30))
        g._release(at(100, 40))
        self.assertEqual(self.heard(), {"move": [round(x * z), round((y - 90) * z)], "up": [round(x * z), round((y - 100) * z)]})
        self.pump(.4)
        self.assertEqual((self.shown(), app.overlay), ("sys_power", None), "from there on the other one decides")

    @staticmethod
    def every(top):
        todo = [top]
        for w in todo:
            yield w
            todo += w.winfo_children()


if __name__ == "__main__":
    unittest.main()
