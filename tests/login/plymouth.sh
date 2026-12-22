#!/bin/bash
# Kali, as root: shows the boot picture with the real Plymouth on a virtual screen. $1 = folder for pictures.
set -e
out="$1"; mkdir -p "$out"
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends plymouth plymouth-label plymouth-x11
mkdir -p /usr/share/plymouth/themes/tapdeck && cp data/plymouth-tapdeck/* /usr/share/plymouth/themes/tapdeck/
plymouth-set-default-theme tapdeck; plymouth-set-default-theme | grep -qx tapdeck
Xvfb :9 -screen 0 640x480x24 >/dev/null 2>&1 & sleep 2
export DISPLAY=:9
plymouthd --no-daemon --mode=boot --debug --debug-file="$out/plymouth.log" --kernel-command-line="quiet splash" &
sleep 3; plymouth show-splash; sleep 3
import -window root "$out/boot.png"
plymouth display-message --text="Checking the disk: 40 %"; sleep 1; import -window root "$out/boot-message.png"
(plymouth ask-for-password --prompt="Password for the disk" >/dev/null &) ; sleep 2; import -window root "$out/boot-password.png"
plymouth quit || true
! grep -iE "parse error|script.*error" "$out/plymouth.log"
# not just black: the logo's yellow is there
convert "$out/boot.png" -fuzz 12% -fill white -opaque "#f2c200" -fill black +opaque white -format '%[fx:mean*w*h]' info: | awk '{ exit !($1 > 200) }'
