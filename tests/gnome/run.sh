#!/bin/bash
# Real GNOME Shell without a screen, real Tapdeck in it (through XWayland): see check.py.
# Runs as a normal user inside a container: bash tests/gnome/run.sh <folder for logs and pictures>
set -u
cd "$(dirname "$0")/../.."
export OUT="$1" XDG_RUNTIME_DIR="$1/run" XDG_CURRENT_DESKTOP=GNOME XDG_SESSION_TYPE=wayland
export LIBGL_ALWAYS_SOFTWARE=1 GSETTINGS_BACKEND=keyfile NO_AT_BRIDGE=1
unset DISPLAY WAYLAND_DISPLAY
mkdir -p "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR"
exec dbus-run-session -- python3 tests/gnome/check.py
