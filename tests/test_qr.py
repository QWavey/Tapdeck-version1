"""QR encoder tests. Decoding uses OpenCV when it is installed (a dev-only check)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import qr  # noqa: E402

try:
    import cv2
    import numpy as np
    HAVE_CV = True
except Exception:
    HAVE_CV = False


def decode(matrix):
    n = len(matrix)
    scale, quiet = 8, 4
    size = (n + 2 * quiet) * scale
    img = np.full((size, size), 255, np.uint8)
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if dark:
                y0, x0 = (y + quiet) * scale, (x + quiet) * scale
                img[y0:y0 + scale, x0:x0 + scale] = 0
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    return text


class QRTests(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual(len(qr.encode("hi")), 21)                  # version 1
        self.assertEqual(len(qr.encode("x" * 100)), 17 + 4 * 6)     # version 6 holds up to 106 bytes at level M
        with self.assertRaises(ValueError):
            qr.encode("x" * 300)

    def test_wifi_payload_escaping(self):
        self.assertEqual(qr.wifi_payload("My;Net", "pa:ss"), "WIFI:T:WPA;S:My\\;Net;P:pa\\:ss;;")
        self.assertEqual(qr.wifi_payload("Cafe", None), "WIFI:T:nopass;S:Cafe;;")

    @unittest.skipUnless(HAVE_CV, "OpenCV not installed")
    def test_decodes_every_version(self):
        samples = ["A", "Tapdeck", "x" * 30, "WIFI:T:WPA;S:HomeNet;P:correct horse battery staple;;",
                   "y" * 85, "z" * 120, "q" * 150, "WIFI:T:WPA;S:" + "S" * 32 + ";P:" + "p" * 63 + ";;",
                   "Grüße 😀 ünïcödé", "w" * 210]
        for s in samples:
            with self.subTest(length=len(s.encode())):
                self.assertEqual(decode(qr.encode(s)), s)


if __name__ == "__main__":
    unittest.main()
