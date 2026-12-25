"""Auto-rotate and the brightness that follows the light: only where PocketTerm OS has its program for it. And touchscreens that do not say "touch" in their name."""
import json
import os
import tempfile
import unittest
from unittest import mock

from tapdeck import screen, sense

LIST = """\u23a1 Virtual core pointer                    \tid=2\t[master pointer  (3)]
\tReporting 1 classes:
\t\tClass originated from: 7. Type: XITouch
\t\tTouch mode: direct
\u239c   \u21b3 Virtual core XTEST pointer              \tid=4\t[slave  pointer  (2)]
\tReporting 1 classes:
\t\tClass originated from: 4. Type: XIButton
\u239c   \u21b3 s6sy761                                 \tid=7\t[slave  pointer  (2)]
\tReporting 2 classes:
\t\tClass originated from: 7. Type: XIValuator
\t\tClass originated from: 7. Type: XITouch
\t\tTouch mode: direct
\t\tMax number of touches: 10
\u239c   \u21b3 ADS7846 Touchscreen                     \tid=9\t[slave  pointer  (2)]
\tReporting 1 classes:
\t\tClass originated from: 9. Type: XIValuator
\u239c   \u21b3 SynPS/2 Synaptics TouchPad              \tid=11\t[slave  pointer  (2)]
\tReporting 1 classes:
\t\tClass originated from: 11. Type: XITouch
\t\tTouch mode: dependent
\u23a3 Virtual core keyboard                   \tid=3\t[master keyboard (2)]
    \u21b3 Touch keys                              \tid=8\t[slave  keyboard (3)]
"""


class Touch(unittest.TestCase):
    def test_every_touchscreen_turns_with_the_picture(self):
        done = []

        def run(cmd, **_):
            done.append(cmd)
            return (0, LIST) if cmd[:2] == ["xinput", "list"] else (0, "")
        with mock.patch.object(screen, "run_user", run), mock.patch.object(screen.shutil, "which", lambda n: "/usr/bin/" + n), mock.patch.object(sense, "there", lambda: False):
            self.assertEqual(screen._touch_devices(), ["7", "9"])
            self.assertEqual(screen.set_rotation({"how": "xrandr", "output": "DSI-1"}, "left"), (True, ""))
        self.assertIn(["xrandr", "--output", "DSI-1", "--rotate", "left"], done)
        self.assertEqual([c for c in done if "map-to-output" in c], [["xinput", "map-to-output", n, "DSI-1"] for n in ("7", "9")])

    def test_pocketterm_os_turns_it_itself(self):
        for answer, plain in (((0, ""), False), ((1, "no"), True)):
            done = []

            def run(cmd, answer=answer, done=done, **_):
                done.append(cmd)
                return answer if cmd[0] == "ptos-sense" else (0, "")
            with mock.patch.object(screen, "run_user", run), mock.patch.object(sense, "run_user", run), mock.patch.object(sense, "there", lambda: True):
                self.assertTrue(screen.set_rotation({"how": "xrandr", "output": "DSI-1"}, "right")[0])
            self.assertEqual(done[0], ["ptos-sense", "to", "right"])
            self.assertEqual(any(c[0] == "xrandr" for c in done), plain, "when it can't, the usual way")


class Switches(unittest.TestCase):
    def test_nothing_of_it_anywhere_else(self):
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "XFCE"}):
            self.assertIsNone(sense.status())
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "PTOS"}), mock.patch.object(sense.shutil, "which", lambda n: None):
            self.assertIsNone(sense.status())

    def test_what_the_phone_has(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "PTOS", "XDG_RUNTIME_DIR": t}), \
                mock.patch.object(sense.shutil, "which", lambda n: "/usr/bin/" + n):
            self.assertIsNone(sense.status(), "it does not run yet")
            for text, want in (('{"turn": true, "can_turn": true, "light": 1}', {"turn": True, "light": False, "can_turn": True, "can_light": False}), ("[]", None), ("{", None)):
                with open(os.path.join(t, "ptos-sense.json"), "w", encoding="utf-8") as fh:
                    fh.write(text)
                self.assertEqual(sense.status(), want, json.dumps(text))


if __name__ == "__main__":
    unittest.main()
