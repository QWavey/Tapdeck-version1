import unittest

from tapdeck import hz

TEXT = """Screen 0: minimum 320 x 200, current 3840 x 2160, maximum 16384 x 16384
HDMI-1 connected 1920x1080+0+0 (normal left inverted right x axis y axis) 0mm x 0mm
   1920x1080     60.00*+  50.00
DSI-1 connected primary 1440x3168+0+0 (normal left inverted right x axis y axis) 0mm x 0mm
   1440x3168    120.00 + 60.00*  59.94
DP-1 disconnected (normal left inverted right x axis y axis)
"""


class Hz(unittest.TestCase):
    def test_the_main_screen(self):
        self.assertEqual(hz.parse(TEXT), {"output": "DSI-1", "size": "1440x3168", "now": "60.00", "rates": ["60.00", "120.00"]})

    def test_nothing_to_choose(self):
        self.assertIsNone(hz.parse(TEXT.replace("120.00 +", "")))
        self.assertIsNone(hz.parse(""))


if __name__ == "__main__":
    unittest.main()
