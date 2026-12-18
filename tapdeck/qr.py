"""Small QR code encoder (byte mode, error correction level M, versions 1-10, up to 213 bytes).
Pure Python, no dependencies. Used to share Wi-Fi networks: a phone scans the code and joins.
Structure follows ISO/IEC 18004; placement order is the usual zigzag from the bottom right."""

# version -> (EC codewords per block, [(block count, data codewords per block), ...]) for level M
_BLOCKS_M = {
    1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
    6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}
_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
          9: [6, 26, 46], 10: [6, 28, 50]}
_REMAINDER_BITS = {1: 0, 2: 7, 3: 7, 4: 7, 5: 7, 6: 7, 7: 0, 8: 0, 9: 0, 10: 0}

# ---------------------------------------------------------------- GF(256) and Reed-Solomon
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gmul(a, b):
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _rs_generator(degree):
    g = [1]
    for i in range(degree):
        nxt = [0] * (len(g) + 1)
        for j, c in enumerate(g):
            nxt[j] ^= c
            nxt[j + 1] ^= _gmul(c, _EXP[i])
        g = nxt
    return g


def _rs_remainder(data, degree):
    gen = _rs_generator(degree)
    res = list(data) + [0] * degree
    for i in range(len(data)):
        coef = res[i]
        if coef:
            for j in range(1, len(gen)):
                res[i + j] ^= _gmul(gen[j], coef)
    return res[len(data):]


# ---------------------------------------------------------------- data codewords
def _capacity(version):
    ec, groups = _BLOCKS_M[version]
    return sum(n * d for n, d in groups)


def _data_codewords(payload, version):
    cap = _capacity(version)
    bits = []

    def put(value, length):
        bits.extend((value >> (length - 1 - i)) & 1 for i in range(length))
    put(0b0100, 4)                                   # byte mode
    put(len(payload), 8 if version < 10 else 16)     # character count
    for b in payload:
        put(b, 8)
    put(0, min(4, cap * 8 - len(bits)))              # terminator
    while len(bits) % 8:
        bits.append(0)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(words) < cap:
        words.append(pad)
        pad = 0x11 if pad == 0xEC else 0xEC
    return words


def _interleave(data, version):
    ec, groups = _BLOCKS_M[version]
    blocks, pos = [], 0
    for count, size in groups:
        for _ in range(count):
            blocks.append(data[pos:pos + size])
            pos += size
    ecs = [_rs_remainder(b, ec) for b in blocks]
    out = []
    for i in range(max(len(b) for b in blocks)):
        out += [b[i] for b in blocks if i < len(b)]
    for i in range(ec):
        out += [e[i] for e in ecs]
    return out


# ---------------------------------------------------------------- matrix
class _Matrix:
    def __init__(self, version):
        self.v = version
        self.n = 17 + 4 * version
        self.m = [[False] * self.n for _ in range(self.n)]
        self.fn = [[False] * self.n for _ in range(self.n)]   # function modules (not data)

    def set(self, x, y, dark, fn=True):
        self.m[y][x] = bool(dark)
        if fn:
            self.fn[y][x] = True

    def draw_function_patterns(self):
        n = self.n
        for i in range(n):                       # timing patterns
            self.set(6, i, i % 2 == 0)
            self.set(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):   # finders + separators
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < n and 0 <= y < n:
                        d = max(abs(dx), abs(dy))
                        self.set(x, y, d not in (2, 4))
        pos = _ALIGN[self.v]
        for i, ax in enumerate(pos):              # alignment patterns
            for j, ay in enumerate(pos):
                if (i == 0 and j == 0) or (i == 0 and j == len(pos) - 1) or (i == len(pos) - 1 and j == 0):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.set(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)
        self.draw_format(0)                       # reserve format areas (real bits drawn later)
        if self.v >= 7:
            self.draw_version()

    def draw_format(self, mask):
        data = (0b00 << 3) | mask                 # level M = 00
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = ((data << 10) | rem) ^ 0x5412
        bit = lambda i: (bits >> i) & 1
        n = self.n
        for i in range(6):
            self.set(8, i, bit(i))
        self.set(8, 7, bit(6))
        self.set(8, 8, bit(7))
        self.set(7, 8, bit(8))
        for i in range(9, 15):
            self.set(14 - i, 8, bit(i))
        for i in range(8):
            self.set(n - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.set(8, n - 15 + i, bit(i))
        self.set(8, n - 8, True)                  # dark module

    def draw_version(self):
        rem = self.v
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        bits = (self.v << 12) | rem
        for i in range(18):
            b = (bits >> i) & 1
            a, c = self.n - 11 + i % 3, i // 3
            self.set(a, c, b)
            self.set(c, a, b)

    def draw_codewords(self, words):
        n, i, total = self.n, 0, len(words) * 8
        right = n - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(n):
                for j in range(2):
                    x = right - j
                    upward = ((right + 1) & 2) == 0
                    y = n - 1 - vert if upward else vert
                    if not self.fn[y][x] and i < total:
                        self.m[y][x] = bool((words[i >> 3] >> (7 - (i & 7))) & 1)
                        i += 1
            right -= 2

    def apply_mask(self, mask):
        f = [lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0,
             lambda x, y: (x + y) % 3 == 0, lambda x, y: (x // 3 + y // 2) % 2 == 0,
             lambda x, y: x * y % 2 + x * y % 3 == 0, lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
             lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0][mask]
        for y in range(self.n):
            for x in range(self.n):
                if not self.fn[y][x] and f(x, y):
                    self.m[y][x] = not self.m[y][x]

    def penalty(self):
        n, m, score = self.n, self.m, 0
        lines = m + [[m[y][x] for y in range(n)] for x in range(n)]
        for line in lines:                         # rule 1: runs of 5+ same colour
            run, prev = 0, None
            for c in line:
                run = run + 1 if c == prev else 1
                prev = c
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            s = "".join("1" if c else "0" for c in line)   # rule 3: finder-like patterns
            score += 40 * (s.count("10111010000") + s.count("00001011101"))
        for y in range(n - 1):                     # rule 2: 2x2 blocks
            for x in range(n - 1):
                if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                    score += 3
        dark = sum(sum(r) for r in m)              # rule 4: dark balance
        score += 10 * (abs(dark * 20 - n * n * 10) // (n * n))
        return score


def encode(text):
    """Returns a square list of rows of booleans (True = dark), without the quiet zone."""
    payload = text.encode("utf-8")
    version = next((v for v in range(1, 11) if len(payload) <= _capacity(v) - (2 if v < 10 else 3)), None)
    if version is None:
        raise ValueError("too long for a QR code here (max 213 bytes)")
    words = _interleave(_data_codewords(payload, version), version)
    best, best_score = None, None
    for mask in range(8):
        mt = _Matrix(version)
        mt.draw_function_patterns()
        mt.draw_codewords(words)
        mt.apply_mask(mask)
        mt.draw_format(mask)
        s = mt.penalty()
        if best_score is None or s < best_score:
            best, best_score = mt, s
    return best.m


def wifi_payload(ssid, password=None, security="WPA", hidden=False):
    """The text phones understand: WIFI:T:WPA;S:name;P:secret;;"""
    esc = lambda s: "".join("\\" + c if c in '\\;,:"' else c for c in s)
    t = "nopass" if not password else ("WEP" if security.upper().startswith("WEP") else "WPA")
    s = f"WIFI:T:{t};S:{esc(ssid)};"
    if password:
        s += f"P:{esc(password)};"
    if hidden:
        s += "H:true;"
    return s + ";"
