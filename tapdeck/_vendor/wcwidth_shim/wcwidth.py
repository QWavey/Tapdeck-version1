"""Minimal stand-in for the `wcwidth` package (only `wcwidth()`, which pyte needs): how many
terminal cells a character takes. Used only when the real package is not installed."""
import unicodedata


def wcwidth(char):
    if not char:
        return 0
    o = ord(char[0])
    if o == 0:
        return 0
    if o < 32 or 0x7F <= o < 0xA0:
        return -1                                   # control characters
    if unicodedata.combining(char[0]) or unicodedata.category(char[0]) in ("Mn", "Me", "Cf") \
            or 0x1160 <= o <= 0x11FF or o == 0x200B:
        return 0                                    # combining marks, zero-width characters
    if unicodedata.east_asian_width(char[0]) in ("W", "F"):
        return 2                                    # wide: CJK, most emoji
    return 1


def wcswidth(text):
    total = 0
    for ch in text:
        w = wcwidth(ch)
        if w < 0:
            return -1
        total += w
    return total
