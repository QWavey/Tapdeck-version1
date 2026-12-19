"""Check keys & sound: which input devices count as keyboards."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEVICES = """I: Bus=0019 Vendor=0000 Product=0001 Version=0000
N: Name="pwr_button"
H: Handlers=kbd event0
B: EV=3

I: Bus=0003 Vendor=1234 Product=abcd Version=0111
N: Name="PocketTerm Keyboard"
H: Handlers=sysrq kbd leds event3
B: EV=120013

I: Bus=0018 Vendor=0000 Product=0000 Version=0000
N: Name="ft5x06 touchscreen"
H: Handlers=mouse0 event4
B: EV=b

I: Bus=0003 Vendor=1234 Product=abcd Version=0111
N: Name="PocketTerm Keyboard Consumer Control"
H: Handlers=kbd event5
B: EV=1f
"""


class KeyboardListTests(unittest.TestCase):
    def test_only_real_keyboards(self):
        try:
            from tapdeck.pages_diag import keyboards
        except ImportError as exc:                     # no Tk on this machine
            self.skipTest(str(exc))
        d = tempfile.mkdtemp()
        p = os.path.join(d, "devices")
        with open(p, "w") as fh:
            fh.write(DEVICES)
        self.assertEqual(keyboards(p), ["PocketTerm Keyboard"])   # not the power button, touch or media keys
        open(p, "w").close()
        self.assertEqual(keyboards(p), [])
        self.assertIsNone(keyboards(os.path.join(d, "missing")))


if __name__ == "__main__":
    unittest.main()
