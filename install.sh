#!/usr/bin/env bash
# Install Tapdeck for the current user.
#   ./install.sh                 install, app menu entry, start at login (KDE, GNOME, XFCE)
#   ./install.sh --boot          also log in automatically at boot and keep Tapdeck on top (asks for sudo)
#   ./install.sh --no-autostart  don't start Tapdeck at login
#   ./install.sh --no-deps       skip the apt step (python3-tk)
#   ./install.sh --extras        also install optional helpers (brightness, eject, Wi-Fi tools)
set -euo pipefail

AUTOSTART=1; DEPS=1; EXTRAS=0; BOOT=0
for a in "$@"; do
  case "$a" in
    --autostart) AUTOSTART=1 ;;
    --no-autostart) AUTOSTART=0 ;;
    --boot) BOOT=1; AUTOSTART=1 ;;
    --no-deps) DEPS=0 ;;
    --extras) EXTRAS=1 ;;
    -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
    *) echo "Unknown option: $a"; exit 2 ;;
  esac
done

[ "$(id -u)" -ne 0 ] || { echo "Run this as your normal user, not with sudo. It asks for sudo only for apt."; exit 1; }
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/tapdeck"
BIN="$HOME/.local/bin"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
AUTO="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"

echo "==> Tapdeck install"
command -v python3 >/dev/null || { echo "python3 is missing: sudo apt install python3"; exit 1; }
if ! python3 -c 'import tkinter' 2>/dev/null; then
  if [ "$DEPS" = 1 ]; then
    echo "    installing python3-tk (needs sudo)"
    sudo apt-get update -qq && sudo apt-get install -y python3-tk
  else
    echo "    python3-tk is missing; install it: sudo apt install python3-tk"; exit 1
  fi
fi
fc-list 2>/dev/null | grep -qi "DejaVu Sans" || echo "    tip: sudo apt install fonts-dejavu-core for the intended font"

if [ "$EXTRAS" = 1 ]; then
  # tool -> package; only missing ones are installed
  WANT=""
  for pair in nmcli:network-manager iw:iw rfkill:rfkill bluetoothctl:bluez brightnessctl:brightnessctl \
              iwgetid:wireless-tools udisksctl:udisks2 xdg-open:xdg-utils xrandr:x11-xserver-utils; do
    tool=${pair%%:*}; pkg=${pair#*:}
    command -v "$tool" >/dev/null 2>&1 || WANT="$WANT $pkg"
  done
  if [ -n "$WANT" ]; then
    echo "    installing optional helpers:$WANT"
    # shellcheck disable=SC2086
    sudo apt-get install -y $WANT
  else
    echo "    optional helpers already installed"
  fi
fi

mkdir -p "$DEST" "$BIN" "$APPS" "$ICONS"
rm -rf "$DEST/tapdeck"
cp -r "$SRC/tapdeck" "$DEST/"
find "$DEST/tapdeck" -name '__pycache__' -prune -exec rm -rf {} +
install -m 644 "$SRC/data/tapdeck.svg" "$ICONS/tapdeck.svg"

cat > "$BIN/tapdeck" <<EOF
#!/bin/sh
cd "$DEST" && exec python3 -m tapdeck "\$@"
EOF
chmod 755 "$BIN/tapdeck"

sed "s|@BIN@|$BIN/tapdeck|" "$SRC/data/tapdeck.desktop" > "$APPS/tapdeck.desktop"
if [ "$AUTOSTART" = 1 ]; then
  mkdir -p "$AUTO"
  sed "s|@BIN@|$BIN/tapdeck|" "$SRC/data/tapdeck.desktop" > "$AUTO/tapdeck.desktop"
  echo "X-GNOME-Autostart-enabled=true" >> "$AUTO/tapdeck.desktop"
  echo "    autostart: $AUTO/tapdeck.desktop"
fi
if [ "$AUTOSTART" = 0 ] && [ -f "$AUTO/tapdeck.desktop" ]; then rm -f "$AUTO/tapdeck.desktop"; fi
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true

if [ "$BOOT" = 1 ]; then
  echo "    boot straight into Tapdeck: automatic login + stay on top"
  SCRIPT="$(cd "$DEST" && python3 -c 'from tapdeck import startup as s; print(s.autologin_script(s.display_manager(), True, s.current_user(), s.current_session()))' 2>&1)" || {
    echo "    could not set automatic login: $SCRIPT"; SCRIPT=""; }
  if [ -n "$SCRIPT" ]; then sudo bash -c "$SCRIPT" && echo "    automatic login on for $(id -un)"; fi
  (cd "$DEST" && python3 -c 'from tapdeck.settings import Settings; s = Settings(); s.set("on_top", True)')
fi

echo "    installed to $DEST"
echo "    start it from the app menu (Tapdeck) or run: $BIN/tapdeck"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "    note: $BIN is not in PATH yet; log out and back in, or use the full path" ;; esac
