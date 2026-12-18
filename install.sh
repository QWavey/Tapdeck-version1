#!/usr/bin/env bash
# Install Tapdeck for the current user.
#   ./install.sh              install, add an app menu entry
#   ./install.sh --autostart  also start Tapdeck when you log in (KDE, GNOME, XFCE)
#   ./install.sh --no-deps    skip the apt step (python3-tk)
set -euo pipefail

AUTOSTART=0; DEPS=1
for a in "$@"; do
  case "$a" in
    --autostart) AUTOSTART=1 ;;
    --no-deps) DEPS=0 ;;
    -h|--help) sed -n '2,5p' "$0"; exit 0 ;;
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
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true

echo "    installed to $DEST"
echo "    start it from the app menu (Tapdeck) or run: $BIN/tapdeck"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "    note: $BIN is not in PATH yet; log out and back in, or use the full path" ;; esac
