#!/usr/bin/env bash
# Install Tapdeck for the current user. Everything it needs is installed automatically.
#   ./install.sh                 install, app menu, Desktop icon, start after login (an update keeps your choice)
#   ./install.sh --boot          also keep Tapdeck full screen on top (login still asks for your password)
#   ./install.sh --no-autostart  don't start Tapdeck after login
#   ./install.sh --login-theme   also give the login screen Tapdeck's look
#   ./install.sh --no-deps       don't install system packages (no sudo)
set -uo pipefail

AUTOSTART=; DEPS=1; BOOT=0; FAILS=0; LOGIN_THEME=0
for a in "$@"; do
  case "$a" in
    --autostart) AUTOSTART=1 ;;
    --no-autostart) AUTOSTART=0 ;;
    --boot) BOOT=1; AUTOSTART=1 ;;
    --no-deps) DEPS=0 ;;
    --login-theme) LOGIN_THEME=1 ;;
    --extras) ;;   # kept for old instructions: helpers are always installed now
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "Unknown option: $a"; exit 2 ;;
  esac
done

W=$'\033[97m'; G=$'\033[92m'; R=$'\033[91m'; Y=$'\033[93m'; N=$'\033[0m'
ok()   { printf '%s[%s  OK  %s]%s %s\n' "$W" "$G" "$W" "$N" "$*"; }
fail() { printf '%s[%s FAIL %s]%s %s\n' "$W" "$R" "$W" "$N" "$*"; FAILS=$((FAILS + 1)); }
info() { printf '%s[%s .... %s]%s %s\n' "$W" "$Y" "$W" "$N" "$*"; }

# Asks for the password where you can see it. No terminal to ask in (automatic update): only without one.
get_root() {
  if sudo -n true 2>/dev/null; then return 0; fi
  [ -t 0 ] || return 1
  printf '\n%sType your login password and press Enter.%s Nothing shows while you type, that is normal.\n' "$Y" "$N"
  sudo -v -p "Password for %p: "
}

[ "$(id -u)" -ne 0 ] || { fail "run this as your normal user, not with sudo (it asks for sudo itself)"; exit 1; }
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/tapdeck"
BIN="$HOME/.local/bin"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
AUTO="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"

echo "${W}Tapdeck install${N}"
command -v python3 >/dev/null && ok "python3 $(python3 -c 'import sys; print(sys.version.split()[0])')" || { fail "python3 is missing"; exit 1; }

# ---------------------------------------------------------------- files
mkdir -p "$DEST" "$BIN" "$APPS" "$ICONS"
# the power went off between the two moves below: the old version is still there
[ -e "$DEST/tapdeck" ] || [ ! -d "$DEST/tapdeck.old" ] || mv "$DEST/tapdeck.old" "$DEST/tapdeck"

# Start after login: on for a first install. An update keeps what is set now (the switch in Tapdeck deletes
# the file, a desktop's own tool writes "off" into it). The launcher comes after this entry below: without it, the
# first install was cut off, or this is a git clone in the target folder.
if [ -z "$AUTOSTART" ]; then
  if [ ! -e "$DEST/tapdeck" ] || [ ! -e "$BIN/tapdeck" ]; then AUTOSTART=1
  elif [ -f "$AUTO/tapdeck.desktop" ] && ! grep -qiE '^(Hidden=true|X-GNOME-Autostart-enabled=false)' "$AUTO/tapdeck.desktop"; then AUTOSTART=1
  else AUTOSTART=keep; fi
fi

# Everything is copied next to the old version first. Only a complete copy takes its place, so a full
# storage or a power cut never leaves half a Tapdeck behind.
NEW="$DEST/new"
rm -rf "$NEW" "$DEST/tapdeck.old"
if mkdir -p "$NEW/data" && cp -r "$SRC/tapdeck" "$NEW/" && find "$NEW/tapdeck" -name '__pycache__' -prune -exec rm -rf {} + &&
   cp -r "$SRC/data/sddm-tapdeck" "$SRC/data/lightdm-tapdeck" "$SRC/data/plymouth-tapdeck" "$SRC/data/gnome-tapdeck-kiosk" \
      "$SRC/data/tapdeck.desktop" "$SRC/data/tapdeck.svg" "$NEW/data/" &&
   sync &&
   { [ ! -e "$DEST/tapdeck" ] || mv "$DEST/tapdeck" "$DEST/tapdeck.old"; } && mv "$NEW/tapdeck" "$DEST/tapdeck"; then
  rm -rf "$DEST/data" && mv "$NEW/data" "$DEST/data" || fail "could not renew $DEST/data"
  sync
  rm -rf "$NEW" "$DEST/tapdeck.old"
  python3 -m compileall -q "$DEST/tapdeck" >/dev/null 2>&1 || true      # or the first start has to do it
  ok "app files in $DEST"
else
  rm -rf "$NEW"
  [ -e "$DEST/tapdeck" ] || [ ! -d "$DEST/tapdeck.old" ] || mv "$DEST/tapdeck.old" "$DEST/tapdeck"
  fail "could not copy the app to $DEST (is the storage full?)"
  [ -e "$DEST/tapdeck" ] && info "nothing was changed: the version you had is still installed"
  exit 1
fi
# (what follows is written beside the old file and then moved: a full storage must not leave an empty one)
if install -m 644 "$SRC/data/tapdeck.svg" "$ICONS/tapdeck.svg.new" && mv -f "$ICONS/tapdeck.svg.new" "$ICONS/tapdeck.svg"
then ok "icon"
else rm -f "$ICONS/tapdeck.svg.new"; fail "could not write the icon $ICONS/tapdeck.svg"; fi
cp "$SRC/CHANGELOG.md" "$DEST/" 2>/dev/null || true      # for "What's new" after an update

# entry <file> [more lines]: Tapdeck's .desktop file (quoted: a home folder can have a space in its name)
entry() {
  { sed "s|@BIN@|\"$BIN/tapdeck\"|" "$SRC/data/tapdeck.desktop" && printf '%s' "${2:-}"; } > "$1.new" && mv -f "$1.new" "$1" \
    || { rm -f "$1.new"; return 1; }
}
# (before the packages: a first install that is stopped there has it too)
if [ "$AUTOSTART" = 1 ]; then
  if mkdir -p "$AUTO" && entry "$AUTO/tapdeck.desktop" \
    $'X-GNOME-Autostart-enabled=true\nX-GNOME-Autostart-Delay=3\nX-KDE-autostart-phase=2\nX-KDE-autostart-after=panel\n'
  then ok "starts after login"
  else fail "could not write $AUTO/tapdeck.desktop: Tapdeck does not start after login"; fi
elif [ "$AUTOSTART" = keep ]; then
  ok "start after login stays off, as you chose"
elif [ -f "$AUTO/tapdeck.desktop" ]; then
  rm -f "$AUTO/tapdeck.desktop" && ok "start after login turned off" || fail "could not remove $AUTO/tapdeck.desktop"
fi

if cat > "$BIN/tapdeck.new" <<EOF && chmod 755 "$BIN/tapdeck.new" && mv -f "$BIN/tapdeck.new" "$BIN/tapdeck"
#!/bin/sh
cd "$DEST" && exec python3 -m tapdeck "\$@"
EOF
then ok "launcher $BIN/tapdeck"
else rm -f "$BIN/tapdeck.new"; fail "could not write the launcher $BIN/tapdeck"; fi

# lets your own scripts ask with Tapdeck's touch dialogs (tapdeck-ui --help)
if cat > "$BIN/tapdeck-ui.new" <<EOF && chmod 755 "$BIN/tapdeck-ui.new" && mv -f "$BIN/tapdeck-ui.new" "$BIN/tapdeck-ui"
#!/bin/sh
cd "$DEST" && exec python3 -m tapdeck.uicli "\$@"
EOF
then ok "helper for scripts $BIN/tapdeck-ui"
else rm -f "$BIN/tapdeck-ui.new"; fail "could not write $BIN/tapdeck-ui"; fi

entry "$APPS/tapdeck.desktop" && ok "app menu entry" || fail "could not write $APPS/tapdeck.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true

# Desktop icon (KDE trusts executable .desktop files, GNOME needs the 'trusted' flag,
# XFCE the file's checksum)
DESK="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
[ "$DESK" = "$HOME" ] && DESK="$HOME/Desktop"
mkdir -p "$DESK"
if cp "$APPS/tapdeck.desktop" "$DESK/tapdeck.desktop" && chmod 755 "$DESK/tapdeck.desktop"; then
  if command -v gio >/dev/null; then
    gio set "$DESK/tapdeck.desktop" metadata::trusted true 2>/dev/null || true
    gio set -t string "$DESK/tapdeck.desktop" metadata::xfce-exe-checksum \
      "$(sha256sum "$DESK/tapdeck.desktop" | cut -d' ' -f1)" 2>/dev/null || true
  fi
  ok "Desktop icon $DESK/tapdeck.desktop"
else
  fail "could not place the Desktop icon"
fi

# ---------------------------------------------------------------- system packages (only missing ones)
if command -v apt-get >/dev/null; then
  WANT=""
  [ "$DEPS" = 0 ] || LOG="$(mktemp "${TMPDIR:-/tmp}/tapdeck-apt.XXXXXX" 2>/dev/null || echo /dev/null)"
  # Shows what apt does, and never waits for an answer nobody sees: questions like "keep the old settings
  # file?" (also from an install that was interrupted before) used to be hidden. Now: keep it.
  apt_get() {
    sudo DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a APT_LISTCHANGES_FRONTEND=none UCF_FORCE_CONFFOLD=1 \
      apt-get -o DPkg::Lock::Timeout=60 -o Acquire::Retries=2 -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20 \
      -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold -o Dpkg::Use-Pty=0 "$@" \
      </dev/null 2>&1 | tee -a "$LOG" | sed -u 's/^/       /'
  }
  # (grep without -q: with pipefail, -q stops reading early and the writer dies of SIGPIPE -> false "missing")
  installed() { dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep "install ok installed" >/dev/null; }
  need_pkg() { installed "$1" || WANT="$WANT $1"; }
  # app itself: Tk, the intended font, the built-in terminal
  for p in python3-tk fonts-dejavu-core python3-pyte; do need_pkg "$p"; done
  # the terminal shows recognized commands blue / unknown red as you type: zsh's syntax highlighting
  command -v zsh >/dev/null && need_pkg zsh-syntax-highlighting
  # helpers for Wi-Fi, Bluetooth, brightness, USB eject, tap sounds, performance modes, screenshots
  for pair in nmcli:network-manager iw:iw rfkill:rfkill bluetoothctl:bluez brightnessctl:brightnessctl \
              iwgetid:wireless-tools udisksctl:udisks2 xdg-open:xdg-utils xrandr:x11-xserver-utils \
              aplay:alsa-utils powerprofilesctl:power-profiles-daemon; do
    command -v "${pair%%:*}" >/dev/null 2>&1 || WANT="$WANT ${pair#*:}"
  done
  # screenshots (quick settings → Screenshot): the desktop's own tool, plus python3-gi for the
  # desktop screenshot service fallback (GNOME/KDE Wayland)
  python3 -c 'import gi' 2>/dev/null || WANT="$WANT python3-gi"
  # pictures in the file viewer: JPEG, WebP… need Pillow with its Tk bridge
  python3 -c 'from PIL import ImageTk' 2>/dev/null || WANT="$WANT python3-pil python3-pil.imagetk"
  # app pictures beside the app names: most icon themes are SVG files
  command -v rsvg-convert >/dev/null || WANT="$WANT librsvg2-bin"
  case "${XDG_CURRENT_DESKTOP:-}" in
    *GNOME*) command -v gnome-screenshot >/dev/null || WANT="$WANT gnome-screenshot" ;;
    *KDE*)   command -v spectacle >/dev/null || WANT="$WANT kde-spectacle" ;;
    *XFCE*)  command -v xfce4-screenshooter >/dev/null || WANT="$WANT xfce4-screenshooter" ;;
    *)       pgrep -x gnome-shell >/dev/null && ! command -v gnome-screenshot >/dev/null && WANT="$WANT gnome-screenshot"
             command -v scrot >/dev/null || WANT="$WANT scrot" ;;
  esac
  # the list of open windows; on Wayland the desktop is asked instead
  # (started with startx the type is empty or "tty"); libxtst6: Tapdeck's keyboard over other programs
  if [ "${XDG_SESSION_TYPE:-}" != wayland ]; then
    command -v wmctrl >/dev/null || WANT="$WANT wmctrl"
    need_pkg libxtst6
  fi
  if [ -n "$WANT" ] && [ "$DEPS" = 0 ]; then
    # (an automatic update reads this line: selfupdate.problems)
    info "missing, not installed because of --no-deps:$WANT"
  elif [ -n "$WANT" ]; then
    echo
    info "Tapdeck itself is installed. It also uses these programs:$WANT"
    if get_root; then
      # an install that was cut off in the middle (power, a closed terminal) blocks every other one
      sudo DEBIAN_FRONTEND=noninteractive UCF_FORCE_CONFFOLD=1 dpkg --force-confdef --force-confold --configure -a \
        </dev/null 2>&1 | tee -a "$LOG" | sed -u 's/^/       /' || true
      info "installing them (a few minutes; it waits up to a minute if another program is installing something)"
      # with the package lists that are there: most of the time that is enough, and it is quick
      if ! { apt_get install -y $WANT; } ; then
        info "loading the package lists (this can take a few minutes)"
        apt_get update || info "the package servers did not answer properly"
        # (the lock's path is the same in every language)
        if apt_get install -y $WANT; then :
        elif tail -n 4 "$LOG" | grep -E '/(dpkg|lists|archives)/lock' >/dev/null; then
          info "another program is still installing something. Run this again when it is done."
        else
          # one by one, so that one that can't be had does not block the rest
          for p in $WANT; do
            SINCE=$SECONDS
            apt_get install -y "$p" || [ $((SECONDS - SINCE)) -lt 60 ] \
              || { info "stopped waiting: the package servers do not answer, or another program is installing"; break; }
          done
        fi
      fi
      for p in $WANT; do
        if installed "$p"; then ok "$p"; else fail "$p could not be installed (see $LOG). Tapdeck works without it."; fi
      done
    else
      # (asked and got no password: a problem. Nobody there to ask: not)
      if [ -t 0 ]; then SAY=fail; else SAY=info; fi
      $SAY "skipped, no password. Tapdeck works, some extras are missing. To add them: sudo apt install$WANT"
    fi
  else
    ok "all system packages already installed"
  fi
elif [ "$DEPS" = 1 ]; then
  info "no apt-get here; install python3-tk and python3-pyte yourself"
fi

python3 -c 'import tkinter' 2>/dev/null && ok "Tk (python3-tk)" || fail "Tk is missing: sudo apt install python3-tk"
if python3 -c 'import pyte' 2>/dev/null; then ok "terminal emulator (python3-pyte)"
elif (cd "$SRC" && python3 -c 'from tapdeck import term; assert term.pyte') 2>/dev/null; then ok "terminal emulator (bundled pyte)"
else fail "terminal emulator missing: the built-in terminal falls back to the desktop's terminal"; fi
fc-list 2>/dev/null | grep -i "DejaVu Sans" >/dev/null && ok "font DejaVu Sans" || fail "font DejaVu Sans missing: sudo apt install fonts-dejavu-core"

# The device's power button: a rule that lets the person at the screen read it, so that Tapdeck can ask
# "Shut down, Sleep or Reboot?" (only the button, never a keyboard; uninstall.sh removes it)
RULE=/etc/udev/rules.d/71-tapdeck-power-button.rules
if [ "$DEPS" = 1 ] && command -v udevadm >/dev/null && [ ! -s "$RULE" ] && command -v sudo >/dev/null; then
  if ! get_root; then
    if [ -t 0 ]; then SAY=fail; else SAY=info; fi
    $SAY "power button: not set up, no password. Tapdeck offers it again"
  elif (cd "$DEST" && python3 -c 'from tapdeck import powerbutton as b; print(b.rule_script(b.devices()))') | sudo sh 2>/dev/null; then
    ok "power button: Tapdeck asks what to do"
  else
    fail "power button (System → Power → Advanced can set it up later)"
  fi
fi

if [ "$BOOT" = 1 ]; then
  # an open Tapdeck would soon write its own settings over these (and closing it here would end what runs in it)
  if (cd "$DEST" && python3 -c 'from tapdeck import rescue as r
p = r._running_holder(); raise SystemExit(0 if p and r._is_tapdeck(p) else 1)') 2>/dev/null; then
    fail 'full screen on top: not set, Tapdeck is open. In Tapdeck: System > Startup > "Start at login and stay on top"'
  else
    (cd "$DEST" && python3 -c 'from tapdeck.settings import Settings
Settings().set("on_top", True); assert Settings()["on_top"], "the settings could not be saved"') \
      && ok "full screen on top after login (login still asks for your password)" || fail "could not turn on on-top mode"
    # GNOME finds a new extension only at login: put it there now, so the next login already has it
    case "${XDG_CURRENT_DESKTOP:-}" in *GNOME*)
      case "$(cd "$DEST" && python3 -c 'import time
from tapdeck import startup
from tapdeck.settings import Settings
s = Settings(); s.set("kiosk", startup.follow_on_top(True, s["kiosk"])[0])
for _ in range(5):                      # (GNOME may save its list a moment later)
    on = startup.edge_block_status()["on"]
    if on: break
    time.sleep(0.4)
print("on" if on else "off" if s["kiosk"] == "off" else "failed")')" in
        on) ok "GNOME's bars stay away while Tapdeck is open (after the next login)" ;;
        off) ok "GNOME's own bars stay, as you chose" ;;
        *) fail "could not set up the GNOME extension" ;;
      esac ;;
    esac
  fi
fi

# The login screen: switched on with --login-theme, or already on and then brought up to date
theme_py() { (cd "$DEST" && python3 -c "from tapdeck import logintheme as t; $1"); }
STATE="$(theme_py 'c = t.login_theme_check(); print(c["dm"], "on" if c["on"] else "off", c["action"] or "fine")')"
case "$LOGIN_THEME $STATE" in
  "1 sddm "*|"1 lightdm "*|*" on repair")
    DM="$(set -- $STATE; echo "$1")"
    # an update may run without a terminal to ask for the password in: then only if sudo needs none
    ASK=; get_root || ASK=-n
    info "login screen (up to a minute)"
    if OUT="$(theme_py "print(t.login_theme_script(True, dm='$DM'))" | sudo $ASK bash 2>&1)"; then
      ok "Tapdeck login screen (off again: System > Startup > Advanced)"
    elif [ "$LOGIN_THEME" = 1 ] || [ -z "$ASK" ]; then
      fail "login screen: $(printf '%s' "$OUT" | tail -n 1)"
    else
      info "the login screen still has its old look: System > Startup > Advanced > Repair"
    fi ;;
  "1 "*) fail "the Tapdeck login screen needs SDDM or LightDM; GDM can't be themed (System > Startup > Advanced offers SDDM)" ;;
esac

# ---------------------------------------------------------------- final check
if (cd "$DEST" && python3 -m tapdeck --doctor >/dev/null 2>&1); then ok "self-check (tapdeck --doctor)"; else fail "self-check failed: run tapdeck --doctor"; fi
case ":$PATH:" in *":$BIN:"*) ;; *) info "$BIN is not in PATH yet; the menu, Desktop icon and autostart work anyway" ;; esac

echo
if [ "$FAILS" = 0 ]; then
  printf '%s[%s SUCCESS %s]%s Tapdeck is installed. Open it from the Desktop or the app menu.\n' "$W" "$G" "$W" "$N"
else
  printf '%s[%s DONE WITH %d PROBLEM(S) %s]%s see the [FAIL] lines above\n' "$W" "$R" "$FAILS" "$W" "$N"
fi
exit 0
