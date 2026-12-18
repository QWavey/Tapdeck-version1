# Bundled libraries

Tapdeck ships these so its built-in terminal works right after an update, without system packages.
A system copy (e.g. Debian/Kali `python3-pyte`, `python3-wcwidth`) is preferred when installed.

- `pyte/`: pyte 0.8.2, VT100/xterm terminal emulator, https://github.com/selectel/pyte —
  LGPL-3.0, see `pyte/LICENSE` and `pyte/AUTHORS`. Unmodified.
- `wcwidth_shim/wcwidth.py`: Tapdeck's own minimal stand-in for the `wcwidth` package
  (character cell width from Python's `unicodedata`), used only when `wcwidth` is not installed.
