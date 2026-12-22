#!/usr/bin/env bash
# Remove Tapdeck for the current user. Settings stay unless you pass --purge.
set -euo pipefail
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
SRC="$(cd "$(dirname "$0")" && pwd)"
[ -d "$SRC/tapdeck" ] || SRC="$DATA/tapdeck"
# the login screen first: putting it back needs Tapdeck's own script
if [ -e /usr/share/sddm/themes/tapdeck ] || [ -e /etc/sddm.conf.d/zz-tapdeck-theme.conf ] || [ -e /usr/share/themes/Tapdeck ]; then
  (cd "$SRC" && python3 -c 'from tapdeck.logintheme import login_theme_script as s; print(s(False))') | sudo bash \
    || echo "The login screen could not be put back; run this again with sudo rights."
fi
if [ -d /usr/share/plymouth/themes/tapdeck ]; then           # the boot picture
  (cd "$SRC" && python3 -c 'from tapdeck.bootsplash import disable_script as s; print(s())') | sudo sh || true
fi
rm -rf "$DATA/tapdeck"
if command -v gnome-extensions >/dev/null; then gnome-extensions disable tapdeck-kiosk@tapdeck 2>/dev/null || true; fi
rm -rf "$HOME/.local/share/gnome-shell/extensions/tapdeck-kiosk@tapdeck"
BARS="${XDG_STATE_HOME:-$HOME/.local/state}/tapdeck/bars-restore.sh"     # KDE/XFCE panels still hidden
if [ -f "$BARS" ]; then sh "$BARS" || true; fi
rm -f "$HOME/.local/bin/tapdeck" "$DATA/applications/tapdeck.desktop" \
      "$DATA/icons/hicolor/scalable/apps/tapdeck.svg" "$CONF/autostart/tapdeck.desktop"
if [ -e /etc/systemd/system/tapdeck-power.service ]; then       # the processor mode Tapdeck sets at startup
  sudo sh -c 'systemctl disable tapdeck-power.service; rm -f /etc/systemd/system/tapdeck-power.service; systemctl daemon-reload' >/dev/null 2>&1 || true
fi
[ -e /etc/udev/rules.d/71-tapdeck-power-button.rules ] && sudo rm -f /etc/udev/rules.d/71-tapdeck-power-button.rules || true
if [ "${1:-}" = "--purge" ]; then rm -rf "$CONF/tapdeck"; echo "settings removed"; fi
echo "Tapdeck removed"
