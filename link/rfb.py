"""Minimal VNC (RFB 3.8) client for Tapdeck Link: VNC password auth, raw + CopyRect,
pointer and key events. Pure Python, no dependencies; works with x11vnc / wayvnc."""
import socket
import struct
import threading

# ---------------------------------------------------------------- DES (only encryption, as VNC auth needs)
_PC1 = [56, 48, 40, 32, 24, 16, 8, 0, 57, 49, 41, 33, 25, 17, 9, 1, 58, 50, 42, 34, 26, 18, 10, 2, 59, 51, 43, 35,
        62, 54, 46, 38, 30, 22, 14, 6, 61, 53, 45, 37, 29, 21, 13, 5, 60, 52, 44, 36, 28, 20, 12, 4, 27, 19, 11, 3]
_PC2 = [13, 16, 10, 23, 0, 4, 2, 27, 14, 5, 20, 9, 22, 18, 11, 3, 25, 7, 15, 6, 26, 19, 12, 1,
        40, 51, 30, 36, 46, 54, 29, 39, 50, 44, 32, 47, 43, 48, 38, 55, 33, 52, 45, 41, 49, 35, 28, 31]
_SHIFTS = [1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1]
_IP = [57, 49, 41, 33, 25, 17, 9, 1, 59, 51, 43, 35, 27, 19, 11, 3, 61, 53, 45, 37, 29, 21, 13, 5, 63, 55, 47, 39, 31, 23, 15, 7,
       56, 48, 40, 32, 24, 16, 8, 0, 58, 50, 42, 34, 26, 18, 10, 2, 60, 52, 44, 36, 28, 20, 12, 4, 62, 54, 46, 38, 30, 22, 14, 6]
_FP = [39, 7, 47, 15, 55, 23, 63, 31, 38, 6, 46, 14, 54, 22, 62, 30, 37, 5, 45, 13, 53, 21, 61, 29, 36, 4, 44, 12, 52, 20, 60, 28,
       35, 3, 43, 11, 51, 19, 59, 27, 34, 2, 42, 10, 50, 18, 58, 26, 33, 1, 41, 9, 49, 17, 57, 25, 32, 0, 40, 8, 48, 16, 56, 24]
_E = [31, 0, 1, 2, 3, 4, 3, 4, 5, 6, 7, 8, 7, 8, 9, 10, 11, 12, 11, 12, 13, 14, 15, 16,
      15, 16, 17, 18, 19, 20, 19, 20, 21, 22, 23, 24, 23, 24, 25, 26, 27, 28, 27, 28, 29, 30, 31, 0]
_P = [15, 6, 19, 20, 28, 11, 27, 16, 0, 14, 22, 25, 4, 17, 30, 9, 1, 7, 23, 13, 31, 26, 2, 8, 18, 12, 29, 5, 21, 10, 3, 24]
_S = [
    [14, 4, 13, 1, 2, 15, 11, 8, 3, 10, 6, 12, 5, 9, 0, 7, 0, 15, 7, 4, 14, 2, 13, 1, 10, 6, 12, 11, 9, 5, 3, 8,
     4, 1, 14, 8, 13, 6, 2, 11, 15, 12, 9, 7, 3, 10, 5, 0, 15, 12, 8, 2, 4, 9, 1, 7, 5, 11, 3, 14, 10, 0, 6, 13],
    [15, 1, 8, 14, 6, 11, 3, 4, 9, 7, 2, 13, 12, 0, 5, 10, 3, 13, 4, 7, 15, 2, 8, 14, 12, 0, 1, 10, 6, 9, 11, 5,
     0, 14, 7, 11, 10, 4, 13, 1, 5, 8, 12, 6, 9, 3, 2, 15, 13, 8, 10, 1, 3, 15, 4, 2, 11, 6, 7, 12, 0, 5, 14, 9],
    [10, 0, 9, 14, 6, 3, 15, 5, 1, 13, 12, 7, 11, 4, 2, 8, 13, 7, 0, 9, 3, 4, 6, 10, 2, 8, 5, 14, 12, 11, 15, 1,
     13, 6, 4, 9, 8, 15, 3, 0, 11, 1, 2, 12, 5, 10, 14, 7, 1, 10, 13, 0, 6, 9, 8, 7, 4, 15, 14, 3, 11, 5, 2, 12],
    [7, 13, 14, 3, 0, 6, 9, 10, 1, 2, 8, 5, 11, 12, 4, 15, 13, 8, 11, 5, 6, 15, 0, 3, 4, 7, 2, 12, 1, 10, 14, 9,
     10, 6, 9, 0, 12, 11, 7, 13, 15, 1, 3, 14, 5, 2, 8, 4, 3, 15, 0, 6, 10, 1, 13, 8, 9, 4, 5, 11, 12, 7, 2, 14],
    [2, 12, 4, 1, 7, 10, 11, 6, 8, 5, 3, 15, 13, 0, 14, 9, 14, 11, 2, 12, 4, 7, 13, 1, 5, 0, 15, 10, 3, 9, 8, 6,
     4, 2, 1, 11, 10, 13, 7, 8, 15, 9, 12, 5, 6, 3, 0, 14, 11, 8, 12, 7, 1, 14, 2, 13, 6, 15, 0, 9, 10, 4, 5, 3],
    [12, 1, 10, 15, 9, 2, 6, 8, 0, 13, 3, 4, 14, 7, 5, 11, 10, 15, 4, 2, 7, 12, 9, 5, 6, 1, 13, 14, 0, 11, 3, 8,
     9, 14, 15, 5, 2, 8, 12, 3, 7, 0, 4, 10, 1, 13, 11, 6, 4, 3, 2, 12, 9, 5, 15, 10, 11, 14, 1, 7, 6, 0, 8, 13],
    [4, 11, 2, 14, 15, 0, 8, 13, 3, 12, 9, 7, 5, 10, 6, 1, 13, 0, 11, 7, 4, 9, 1, 10, 14, 3, 5, 12, 2, 15, 8, 6,
     1, 4, 11, 13, 12, 3, 7, 14, 10, 15, 6, 8, 0, 5, 9, 2, 6, 11, 13, 8, 1, 4, 10, 7, 9, 5, 0, 15, 14, 2, 3, 12],
    [13, 2, 8, 4, 6, 15, 11, 1, 10, 9, 3, 14, 5, 0, 12, 7, 1, 15, 13, 8, 10, 3, 7, 4, 12, 5, 6, 11, 0, 14, 9, 2,
     7, 11, 4, 1, 9, 12, 14, 2, 0, 6, 10, 13, 15, 3, 5, 8, 2, 1, 14, 7, 4, 10, 8, 13, 15, 12, 9, 0, 3, 5, 6, 11]]


def _bits(data):
    return [(data[i // 8] >> (7 - i % 8)) & 1 for i in range(len(data) * 8)]


def _bytes(bits):
    return bytes(sum(b << (7 - j) for j, b in enumerate(bits[i:i + 8])) for i in range(0, len(bits), 8))


def des_encrypt(key8, block8):
    k = [_bits(key8)[i] for i in _PC1]
    c, d, subkeys = k[:28], k[28:], []
    for s in _SHIFTS:
        c, d = c[s:] + c[:s], d[s:] + d[:s]
        cd = c + d
        subkeys.append([cd[i] for i in _PC2])
    b = [_bits(block8)[i] for i in _IP]
    left, right = b[:32], b[32:]
    for sk in subkeys:
        e = [right[i] ^ sk[n] for n, i in enumerate(_E)]
        out = []
        for j in range(8):
            chunk = e[j * 6:j * 6 + 6]
            row, col = chunk[0] * 2 + chunk[5], int("".join(map(str, chunk[1:5])), 2)
            v = _S[j][row * 16 + col]
            out += [(v >> (3 - t)) & 1 for t in range(4)]
        f = [out[i] for i in _P]
        left, right = right, [x ^ y for x, y in zip(left, f)]
    pre = right + left
    return _bytes([pre[i] for i in _FP])


def vnc_response(password, challenge16):
    """VNC auth: DES with the password (max 8 chars, each byte's bits mirrored) as key."""
    pw = (password.encode("latin-1", "replace") + b"\0" * 8)[:8]
    key = bytes(int(f"{b:08b}"[::-1], 2) for b in pw)
    return des_encrypt(key, challenge16[:8]) + des_encrypt(key, challenge16[8:16])


# ---------------------------------------------------------------- client
class RFBError(Exception):
    pass


class RFBClient:
    """Connects, authenticates and keeps a framebuffer (bytearray, 4 bytes/pixel B,G,R,X).
    on_update(x, y, w, h) runs in the reader thread after each changed rectangle."""

    def __init__(self, host, port=5900, password="", on_update=None, on_close=None, timeout=8):
        self.host, self.port, self.password = host, port, password
        self.on_update, self.on_close = on_update, on_close
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(None)
        self.lock = threading.Lock()
        self.alive = True
        self._handshake()

    # -- low level
    def _recv(self, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise RFBError("connection closed")
            buf += chunk
        return bytes(buf)

    def _send(self, data):
        with self.lock:
            self.sock.sendall(data)

    def _handshake(self):
        ver = self._recv(12)
        if not ver.startswith(b"RFB "):
            raise RFBError("not a VNC server")
        self._send(b"RFB 003.008\n")
        n = self._recv(1)[0]
        if n == 0:
            raise RFBError(self._reason())
        types = list(self._recv(n))
        if 2 in types and self.password:
            self._send(b"\x02")
            self._send(vnc_response(self.password, self._recv(16)))
        elif 1 in types:
            self._send(b"\x01")
        elif 2 in types:
            raise RFBError("the PocketTerm asks for a password")
        else:
            raise RFBError(f"unsupported security types {types}")
        if struct.unpack(">I", self._recv(4))[0] != 0:
            raise RFBError("wrong password" if 2 in types else "authentication failed")
        self._send(b"\x01")                                    # shared session
        w, h = struct.unpack(">HH", self._recv(4))
        self._recv(16)                                          # server pixel format (we set our own)
        name_len = struct.unpack(">I", self._recv(4))[0]
        self.name = self._recv(name_len).decode("utf-8", "replace")
        self.width, self.height = w, h
        self.fb = bytearray(w * h * 4)
        # 32 bpp, depth 24, little endian, true colour; red shift 16, green 8, blue 0 -> bytes B,G,R,X
        self._send(struct.pack(">BxxxBBBBHHHBBBxxx", 0, 32, 24, 0, 1, 255, 255, 255, 16, 8, 0))
        self._send(struct.pack(">BxH", 2, 2) + struct.pack(">ii", 1, 0))   # CopyRect, Raw
        self.request(incremental=False)

    def _reason(self):
        n = struct.unpack(">I", self._recv(4))[0]
        return self._recv(n).decode("utf-8", "replace")

    # -- requests and input
    def request(self, incremental=True):
        self._send(struct.pack(">BBHHHH", 3, 1 if incremental else 0, 0, 0, self.width, self.height))

    def pointer(self, x, y, buttons):
        x = max(0, min(self.width - 1, int(x)))
        y = max(0, min(self.height - 1, int(y)))
        self._send(struct.pack(">BBHH", 5, buttons & 0xFF, x, y))

    def key(self, keysym, down):
        self._send(struct.pack(">BBxxI", 4, 1 if down else 0, keysym))

    # -- reader loop
    def run(self):
        try:
            while self.alive:
                t = self._recv(1)[0]
                if t == 0:
                    self._framebuffer_update()
                    self.request(incremental=True)
                elif t == 1:                                   # colour map (unused in true colour)
                    _, first, n = struct.unpack(">xHH", self._recv(5))
                    self._recv(6 * n)
                elif t == 2:                                   # bell
                    pass
                elif t == 3:                                   # server cut text
                    n = struct.unpack(">xxxI", self._recv(7))[0]
                    self._recv(n)
                else:
                    raise RFBError(f"unknown message {t}")
        except (OSError, RFBError) as exc:
            if self.alive and self.on_close:
                self.on_close(str(exc))
        finally:
            self.alive = False

    def _framebuffer_update(self):
        n = struct.unpack(">xH", self._recv(3))[0]
        for _ in range(n):
            x, y, w, h, enc = struct.unpack(">HHHHi", self._recv(12))
            if enc == 0:                                         # raw
                data = self._recv(w * h * 4)
                stride = self.width * 4
                for row in range(h):
                    start = (y + row) * stride + x * 4
                    self.fb[start:start + w * 4] = data[row * w * 4:(row + 1) * w * 4]
            elif enc == 1:                                       # CopyRect
                sx, sy = struct.unpack(">HH", self._recv(4))
                stride = self.width * 4
                rows = [bytes(self.fb[(sy + r) * stride + sx * 4:(sy + r) * stride + (sx + w) * 4]) for r in range(h)]
                for r, data in enumerate(rows):
                    start = (y + r) * stride + x * 4
                    self.fb[start:start + w * 4] = data
            elif enc == -223:                                    # DesktopSize pseudo-encoding
                self.width, self.height = w, h
                self.fb = bytearray(w * h * 4)
            else:
                raise RFBError(f"server sent unsupported encoding {enc}")
            if self.on_update:
                self.on_update(x, y, w, h)

    def close(self):
        self.alive = False
        try:
            self.sock.close()
        except OSError:
            pass
