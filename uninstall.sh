#!/usr/bin/env bash
# Remove Tapdeck for the current user. Settings stay unless you pass --purge.
set -euo pipefail
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
rm -rf "$DATA/tapdeck"
rm -f "$HOME/.local/bin/tapdeck" "$DATA/applications/tapdeck.desktop" \
      "$DATA/icons/hicolor/scalable/apps/tapdeck.svg" "$CONF/autostart/tapdeck.desktop"
if [ "${1:-}" = "--purge" ]; then rm -rf "$CONF/tapdeck"; echo "settings removed"; fi
echo "Tapdeck removed"
