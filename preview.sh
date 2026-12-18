#!/bin/sh
# Try Tapdeck with sample data on any Linux/macOS PC (changes nothing).
cd "$(dirname "$0")" && exec python3 -m tapdeck --preview --windowed "$@"
