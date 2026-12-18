"""Tapdeck Link VNC client: DES vector, and a full session against an in-process fake server."""
import os
import socket
import struct
import sys
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "link"))
import rfb  # noqa: E402


class FakeServer(threading.Thread):
    """RFB 3.8 server: VNC auth with `password`, 4x2 framebuffer, records client input."""

    def __init__(self, password="secret12"):
        super().__init__(daemon=True)
        self.password = password
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.events, self.auth_ok = [], None

    def run(self):
        c, _ = self.srv.accept()
        rd = lambda n: self._rd(c, n)
        c.sendall(b"RFB 003.008\n")
        rd(12)
        c.sendall(bytes([1, 2]))
        rd(1)
        chal = os.urandom(16)
        c.sendall(chal)
        self.auth_ok = rd(16) == rfb.vnc_response(self.password, chal)
        c.sendall(struct.pack(">I", 0 if self.auth_ok else 1))
        if not self.auth_ok:
            c.close()
            return
        rd(1)                                                     # ClientInit
        c.sendall(struct.pack(">HH", 4, 2) + bytes(16) + struct.pack(">I", 4) + b"Fake")
        while True:
            try:
                t = rd(1)[0]
            except OSError:
                return
            if t == 0:
                rd(19)
            elif t == 2:
                n = struct.unpack(">xH", rd(3))[0]
                rd(4 * n)
            elif t == 3:
                inc = rd(9)[0]
                if not inc:   # first full request: raw 4x2 + CopyRect of the first pixel to (3,1)
                    px = b"".join(bytes([i, i, i, 0]) for i in range(8))
                    c.sendall(struct.pack(">BxH", 0, 2) + struct.pack(">HHHHi", 0, 0, 4, 2, 0) + px
                              + struct.pack(">HHHHi", 3, 1, 1, 1, 1) + struct.pack(">HH", 0, 0))
            elif t == 4:
                down, key = struct.unpack(">BxxI", rd(7))
                self.events.append(("key", key, down))
            elif t == 5:
                b, x, y = struct.unpack(">BHH", rd(5))
                self.events.append(("ptr", b, x, y))

    @staticmethod
    def _rd(c, n):
        buf = b""
        while len(buf) < n:
            chunk = c.recv(n - len(buf))
            if not chunk:
                raise OSError("closed")
            buf += chunk
        return buf


class LinkTests(unittest.TestCase):
    def test_des_reference_vector(self):
        out = rfb.des_encrypt(bytes.fromhex("133457799BBCDFF1"), bytes.fromhex("0123456789ABCDEF"))
        self.assertEqual(out.hex().upper(), "85E813540F0AB405")

    def test_session(self):
        srv = FakeServer()
        srv.start()
        done = threading.Event()
        updates = []

        def upd(*r):
            updates.append(r)
            if len(updates) >= 2:
                done.set()
        cl = rfb.RFBClient("127.0.0.1", srv.port, "secret12", on_update=upd)
        threading.Thread(target=cl.run, daemon=True).start()
        self.assertTrue(done.wait(5))
        self.assertTrue(srv.auth_ok)
        self.assertEqual((cl.width, cl.height, cl.name), (4, 2, "Fake"))
        self.assertEqual(cl.fb[5 * 4], 5)                          # raw pixel 5
        self.assertEqual(cl.fb[7 * 4], 0)                          # (3,1) overwritten by CopyRect of pixel 0
        cl.pointer(2, 1, 1)
        cl.key(0xFF0D, True)
        import time
        time.sleep(0.3)
        self.assertIn(("ptr", 1, 2, 1), srv.events)
        self.assertIn(("key", 0xFF0D, 1), srv.events)
        cl.close()

    def test_wrong_password(self):
        srv = FakeServer()
        srv.start()
        with self.assertRaises(rfb.RFBError) as ctx:
            rfb.RFBClient("127.0.0.1", srv.port, "nope")
        self.assertIn("wrong password", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
