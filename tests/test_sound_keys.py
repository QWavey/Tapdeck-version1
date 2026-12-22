"""Typing sounds: which key makes which sound, the one audio stream, the on-screen keyboard, the drawer."""
import argparse
import os
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tapdeck import sound  # noqa: E402

try:
    import tkinter as tk
    HAVE_TK = os.name == "nt" or bool(os.environ.get("DISPLAY"))     # (opening a test window costs seconds)
except ImportError:
    HAVE_TK = False


class KindTests(unittest.TestCase):
    def test_every_key_has_its_sound(self):
        k = sound.key_kind
        self.assertEqual([k("a", "a"), k("BackSpace", "\b"), k("Return", "\r"), k("space", " "), k("Left"), k("Shift_L"), k("F5")],
                         ["key", "back", "enter", "space", "nav", "mod", "mod"])
        self.assertEqual((k("Caps_Lock", "", 0), k("Caps_Lock", "", 2)), ("caps_on", "caps_off"))
        self.assertEqual(k("adiaeresis", "ä"), "key")
        self.assertIsNone(k("XF86AudioRaiseVolume"))

    def test_sounds_start_and_end_softly(self):
        import struct
        for kind in sound.LENGTH:
            pcm = sound._pcm(0.6, kind)
            v = struct.unpack(f"<{len(pcm) // 2}h", pcm)
            self.assertLess(max(abs(v[0]), abs(v[-1])), 200, kind)       # no pop
            self.assertLess(max(map(abs, v)), 32767, kind)                # no clipping
            self.assertGreater(max(map(abs, v)), 5000, kind)

    @unittest.skipUnless(os.name == "posix", "uses cat as the player")
    def test_one_stream_for_many_sounds(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "pcm")
            s = sound.Stream(["bash", "-c", f"echo x >> {d}/starts; cat >> {out}"])
            s.IDLE = 0.3
            for _ in range(3):
                self.assertTrue(s.play(b"ab" * 10))
                time.sleep(0.05)
            for _ in range(60):
                if s.thread is None:
                    break
                time.sleep(0.05)
            self.assertIsNone(s.thread, "ends by itself when nobody types")
            time.sleep(0.2)
            self.assertEqual(os.path.getsize(out), 60)
            self.assertTrue(s.play(b"cd"))                                # and starts again
            time.sleep(0.8)
            with open(d + "/starts") as fh:
                self.assertEqual(len(fh.read().split()), 2)

    @unittest.skipUnless(os.name == "posix", "needs true/false")
    def test_stream_that_does_not_work_falls_back(self):
        s = sound.Stream(["/nonexistent/pacat"])
        s.play(b"ab")
        time.sleep(0.3)
        self.assertFalse(s.play(b"ab"))


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class KeyboardTests(unittest.TestCase):
    def setUp(self):
        from tapdeck import ui
        from tapdeck.settings import Settings
        self.ui = ui
        self.root = tk.Tk()
        self.got, self.heard = [], []
        ui.Pressable.tap_hook = self.heard.append
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tempfile.mkdtemp()}):
            pal = Settings().palette()
        self.pal = pal
        self.kb = ui.Keyboard(self.root, pal, self.got.append, font=("DejaVu Sans", -14), small=("DejaVu Sans", -12))
        self.kb.pack()
        self.root.update()

    def tearDown(self):
        self.ui.Pressable.tap_hook = None
        self.root.destroy()

    def key(self, text):
        for f in self.kb.winfo_children():
            for b in f.winfo_children():
                if b.text == text:
                    return b
        self.fail("no key " + text)

    def tap(self, text):
        b = self.key(text)
        e = types.SimpleNamespace(x=5, y=5, widget=b)
        b._down(e)
        b._up(e)

    def pump(self, s):
        self.root.after(int(s * 1000), self.root.quit)
        self.root.mainloop()

    def until(self, cond, what, seconds=4):
        end = time.monotonic() + seconds
        while not cond():
            self.assertLess(time.monotonic(), end, what)
            self.pump(0.03)

    def test_letters_shift_and_caps_lock(self):
        self.tap("a")
        self.tap("⇧")
        self.tap("B")
        self.tap("c")                                      # one-shot shift is over
        self.tap("⇧")
        self.tap("⇧")                                      # twice: caps lock
        self.tap("D")
        self.tap("E")
        self.tap("⇪")
        self.tap("f")
        self.tap("space")
        self.tap("⌫")
        self.assertEqual("".join(self.got), "aBcDEf \b")
        self.assertIn("caps_on", self.heard)
        self.assertIn("caps_off", self.heard)
        self.assertEqual(self.heard[-2:], ["space", "back"])

    def test_backspace_repeats_while_held(self):
        b = self.key("⌫")
        e = types.SimpleNamespace(x=5, y=5, widget=b)
        b._down(e)
        self.pump(0.8)
        b._up(e)
        n = len(self.got)
        self.assertGreater(n, 3)
        self.pump(0.3)
        self.assertEqual(len(self.got), n, "stops when the finger lifts")

    def test_enter_fires_once_on_release(self):
        b = self.key("Enter")
        e = types.SimpleNamespace(x=5, y=5, widget=b)
        b._down(e)
        self.assertEqual(self.got, [])
        b._up(e)
        self.pump(0.15)
        self.assertEqual(self.got, ["\n"])

    def test_closed_drawer_leaves_nothing_behind(self):
        def build(body):
            tk.Label(body, text="first line").pack()
            self.late = tk.Frame(body, height=10)
            self.late.pack()
        ex = self.ui.Expander(self.root, self.pal, "Advanced", build)
        ex.pack(fill="x")
        full = lambda: ex.clip.winfo_ismapped() and ex.clip.winfo_height() == ex.body.winfo_reqheight() > 1  # noqa: E731
        for i in range(2):
            ex.toggle()
            self.until(full, "opens completely")
            self.late.configure(height=60 + 20 * i)        # content that arrives later is not cut off
            self.root.update_idletasks()
            self.until(full, "grows with its content")
            ex.toggle()
            self.until(lambda: not ex.clip.winfo_ismapped(), "nothing stays on screen")
            self.pump(0.1)
            self.assertFalse(ex.clip.winfo_ismapped())


@unittest.skipUnless(HAVE_TK, "needs Tk with a display")
class AppKeySoundTests(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.TemporaryDirectory()
        os.environ["XDG_CONFIG_HOME"] = self.cfg.name
        from tapdeck.app import Tapdeck
        self.root = tk.Tk()
        self.app = Tapdeck(self.root, argparse.Namespace(windowed=True, fullscreen=False, preview=True))
        self.app.s.set("welcomed", True)
        self.heard = []
        p = mock.patch.object(sound, "play", lambda level, kind="tap": self.heard.append(kind))
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        self.app.shutdown()
        self.cfg.cleanup()

    def press(self, widget, keysym, char="", state=0):
        self.app._key_heard = (None, 0)
        self.app._key_sound(types.SimpleNamespace(widget=widget, keysym=keysym, char=char, state=state))

    def test_typing_in_a_field_and_in_the_terminal(self):
        a = self.app
        a.ask_text("t", "p", lambda t, d: None)
        entry = a.root.focus_get() or [w for w in self._all(a.overlay) if isinstance(w, tk.Entry)][0]
        a._hear_keys(entry)
        self.assertEqual(entry.bindtags()[0], "TapdeckKeys")
        for k, c in (("a", "a"), ("space", " "), ("BackSpace", "\b"), ("Return", "\r"), ("Left", "")):
            self.press(entry, k, c)
        self.assertEqual(self.heard, ["key", "space", "back", "enter", "nav"])
        a.close_overlay()
        a.go("terminal")
        self.heard.clear()
        self.press(a.current_page.canvas, "l", "l")
        self.press(a.current_page.canvas, "Return", "\r")
        self.assertEqual(self.heard, ["key", "enter"])

    def test_held_key_and_switches(self):
        a = self.app
        a.go("terminal")
        w = a.current_page.canvas
        e = types.SimpleNamespace(widget=w, keysym="BackSpace", char="\b", state=0)
        for _ in range(5):
            a._key_sound(e)
        self.assertEqual(self.heard, ["back"], "a held key does not rattle")
        a.s.set("key_sounds", False)
        self.press(w, "x", "x")
        self.assertEqual(self.heard, ["back"])
        a.s.set("key_sounds", True)
        a.s.set("tap_sound", "off")
        self.press(w, "x", "x")
        self.assertEqual(self.heard, ["back"])

    def test_moving_with_the_arrows_sounds_only_once(self):
        self.press(self.root, "Down")
        self.press(self.root, "Return", "\r")
        self.assertEqual(self.heard, [], "the key navigation plays its own")

    def _all(self, w):
        res = []
        for c in w.winfo_children():
            res += [c] + self._all(c)
        return res


if __name__ == "__main__":
    unittest.main()
