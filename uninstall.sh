#!/usr/bin/env bash
# Remove Tapdeck for the current user. Settings, your own scripts and kept results stay unless you pass --purge
# (scripts in ~/Tapdeck always stay).
set -euo pipefail
[ "$(id -u)" -ne 0 ] || { echo "Run this as your normal user, not with sudo (it asks for sudo itself). Nothing was removed."; exit 1; }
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
# automatic login, if Tapdeck turned it on: without Tapdeck there is no switch for it any more
for f in /etc/sddm.conf.d/zz-tapdeck-autologin.conf /etc/lightdm/lightdm.conf.d/50-tapdeck-autologin.conf; do
  if [ -e "$f" ]; then sudo rm -f "$f" || echo "Could not remove $f: automatic login is still on."; fi
done
GDM=/etc/gdm3/daemon.conf
if [ -e "$GDM.tapdeck-bak" ]; then        # Tapdeck wrote into this file; the copy can be older than your own changes
  sudo sh -c "sed -i -E '/^#?\s*AutomaticLogin(Enable)?\s*=/d' $GDM && rm -f $GDM.tapdeck-bak" \
    || echo "Could not change $GDM: automatic login may still be on."
fi
if grep -qs 'made by Tapdeck' /usr/sbin/policy-rc.d; then sudo rm -f /usr/sbin/policy-rc.d || true; fi
if [ -e /etc/systemd/system/tapdeck-power.service ]; then       # the processor mode Tapdeck sets at startup
  sudo sh -c 'systemctl disable tapdeck-power.service; rm -f /etc/systemd/system/tapdeck-power.service; systemctl daemon-reload' >/dev/null 2>&1 || true
fi
[ -e /etc/udev/rules.d/71-tapdeck-power-button.rules ] && sudo rm -f /etc/udev/rules.d/71-tapdeck-power-button.rules || true
for f in /boot/firmware/config.txt /boot/config.txt; do      # the fan: back to automatic after the next restart
  if grep -qs '^# >>> tapdeck fan profile' "$f"; then
    (cd "$SRC" && python3 -c 'import sys; from tapdeck.fan import profile_script as s; print(s("auto", sys.argv[1]))' "$f") | sudo sh \
      || echo "Could not change $f: the fan keeps Tapdeck's profile."
  fi
done
# An open Tapdeck is ended now: it would write its settings again. (After everything that may ask for the password:
# this can run in Tapdeck's own terminal. That one goes too, and the rest has to work without it.)
trap '' HUP
(cd "$SRC" && python3 -c 'from tapdeck import rescue as r; r._end(r._running_holder())') >/dev/null 2>&1 || true
echo "Removing Tapdeck's files" 2>/dev/null || exec >/dev/null 2>&1
# the desktop's edge swipes, its own keyboard and the key Ctrl+Alt+R
(cd "$SRC" && python3 -c 'from tapdeck.startup import leave_desktop as f; f()') >/dev/null 2>&1 || true
if [ "${1:-}" = "--purge" ]; then rm -rf "$DATA/tapdeck"
elif [ -d "$DATA/tapdeck" ]; then
  find "$DATA/tapdeck" -mindepth 1 -maxdepth 1 ! -name scripts ! -name results -exec rm -rf {} +
  rmdir "$DATA/tapdeck" 2>/dev/null || true
fi
if command -v gnome-extensions >/dev/null; then gnome-extensions disable tapdeck-kiosk@tapdeck 2>/dev/null || true; fi
rm -rf "$HOME/.local/share/gnome-shell/extensions/tapdeck-kiosk@tapdeck"
BARS="${XDG_STATE_HOME:-$HOME/.local/state}/tapdeck/bars-restore.sh"     # KDE/XFCE panels still hidden
if [ -f "$BARS" ]; then sh "$BARS" || true; fi
[ -f "$BARS" ] || rm -rf "${BARS%/*}"
for d in "$HOME/.cache/tapdeck" "${XDG_CACHE_HOME:-$HOME/.cache}/tapdeck"; do      # icons, sounds, logs
  [ -d "$d" ] || continue
  # (these are only there while a setting of the desktop could not be put back: the next login does it)
  find "$d" -mindepth 1 -maxdepth 1 ! -name 'desktop-before.*' -exec rm -rf {} +
  rmdir "$d" 2>/dev/null || true
done
rm -f "$HOME/.local/bin/tapdeck" "$HOME/.local/bin/tapdeck-ui" "$DATA/applications/tapdeck.desktop" \
      "$DATA/icons/hicolor/scalable/apps/tapdeck.svg" "$CONF/autostart/tapdeck.desktop"
DESK="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
[ "$DESK" = "$HOME" ] && DESK="$HOME/Desktop"
rm -f "$DESK/tapdeck.desktop"
if [ "${1:-}" = "--purge" ]; then rm -rf "$CONF/tapdeck"; echo "settings, results and scripts in $DATA/tapdeck removed"; fi
echo "Tapdeck removed"
