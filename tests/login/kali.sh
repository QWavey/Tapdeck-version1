#!/usr/bin/env bash
# The Tapdeck login screen on a real Kali with the real SDDM (root, in CI's container):
# install.sh with a setting that wins over ours, the page as SDDM shows it, update, undo, uninstall.
# Screenshots end up in $1.
set -uo pipefail
cd "$(dirname "$0")/../.."
OUT=${1:-/tmp/login-shots}
mkdir -p "$OUT"
export DISPLAY=:8 QT_FORCE_STDERR_LOGGING=1
step() { printf '\n=== %s\n' "$*"; }
die() { echo "FAILED: $*"; exit 1; }
py() { python3 -c "from tapdeck import logintheme as t; $1"; }
check() { py 'import json; print(json.dumps(t.login_theme_check(), ensure_ascii=False))'; }
qml_errors() { grep -nE 'sddm.*tapdeck/[A-Za-z]+\.qml:[0-9]+|Fallback to embedded' "$1"; }     # not those of Qt's own keyboard

step "the system"
dpkg-query -W sddm kali-themes qml6-module-qtquick; ls /usr/bin/sddm-greeter*
grep -r . /etc/sddm.conf.d /usr/lib/sddm 2>/dev/null
printf '[General]\nNumlock=on\n\n[Theme]\nCurrent=breeze\nCursorTheme=Adwaita' > /etc/sddm.conf       # no newline at the end
cp /etc/sddm.conf /tmp/sddm.conf.before
cp -r /etc/sddm.conf.d /tmp/sddm.conf.d.before
useradd -m -c "Kali User" kali 2>/dev/null
echo 'kali ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/login-test
mkdir -p /usr/share/xsessions
for s in "gnome-xorg:GNOME on Xorg" "plasmax11:Plasma (X11)"; do
    printf '[Desktop Entry]\nName=%s\nExec=/bin/true\nType=Application\n' "${s#*:}" > "/usr/share/xsessions/${s%%:*}.desktop"
done
ln -sf /usr/lib/systemd/system/sddm.service /etc/systemd/system/display-manager.service
Xvfb :8 -screen 0 640x480x24 >/dev/null 2>&1 &
sleep 2

step "what an older Tapdeck did: only its own file in sddm.conf.d"
mkdir -p /usr/share/sddm/themes/tapdeck && cp data/sddm-tapdeck/* /usr/share/sddm/themes/tapdeck/
printf '[Theme]\nCurrent=tapdeck\n' > /etc/sddm.conf.d/zz-tapdeck-theme.conf
check | tee /tmp/check; grep -q 'another setting wins: /etc/sddm.conf' /tmp/check || die "the check does not see /etc/sddm.conf"

step "install.sh as the user, with a strict umask: repairs it"
cp -r . /home/kali/src && chown -R kali /home/kali/src
as_kali() { su kali -c "umask 077; cd ~/src && env -u DISPLAY $*" </dev/null; }
as_kali ./install.sh --no-deps | tee /tmp/install.log
grep -q 'OK.*login screen' /tmp/install.log || die "install.sh did not repair the login screen"
check | tee /tmp/check; grep -q '"ok": true' /tmp/check || die "still not right"
cat /etc/sddm.conf; echo; ls -la /usr/share/sddm/themes/tapdeck
su -s /bin/sh sddm -c 'cat /usr/share/sddm/themes/tapdeck/*' >/dev/null || die "the sddm user can't read the theme"

step "SDDM itself picks it (sddm --test-mode reads the real configuration)"
timeout 12 sddm --test-mode > /tmp/daemon.log 2>&1 &
for _ in $(seq 40); do pgrep -af 'sddm-greeter' && break; sleep 0.25; done | tee /tmp/greeter
pkill -x sddm; sleep 1
grep -q -- '--theme /usr/share/sddm/themes/tapdeck' /tmp/greeter || die "SDDM starts another theme"

step "the page, 640x480, with Qt's own keyboard installed too (SDDM's default input method)"
sddm-greeter-qt6 --test-mode --theme /usr/share/sddm/themes/tapdeck > /tmp/page.log 2>&1 &
PAGE=$!
sleep 5; import -window root "$OUT/greeter.png"
xdotool mousemove 200 184 click 1; sleep 1.5
import -window root "$OUT/greeter-keyboard.png"
xdotool type --delay 80 'kali'; sleep 0.5
xdotool mousemove 200 135 click 1; sleep 0.5                    # the password field, now further up
xdotool mousemove 40 265 click 1 mousemove 100 265 click 1; sleep 0.8
import -window root "$OUT/greeter-typed.png"
xdotool search --onlyvisible --name '' 2>/dev/null | while read -r w; do xdotool getwindowname "$w"; done | sort | uniq -c
kill $PAGE; cat /tmp/page.log
qml_errors /tmp/page.log && die "errors in the login screen"

step "using it by touch"
export QT_QUICK_BACKEND=software
runner=$(ls /usr/lib/qt6/bin/qmltestrunner /usr/bin/qmltestrunner* 2>/dev/null | head -n 1)
here=$PWD
(cd "$OUT" && "$runner" -input "$here/tests/login/tst_login.qml") > /tmp/qmltest.log 2>&1; rc=$?
cat /tmp/qmltest.log
[ $rc = 0 ] || die "tst_login.qml"
grep -E 'data/sddm-tapdeck/.*(Error|Unable|Cannot|loop|deprecated)' /tmp/qmltest.log && die "warnings in the login screen"

step "a broken theme is taken back, not left behind"
cp -r data /tmp/broken && echo 'import Not.There 1.0' | cat - data/sddm-tapdeck/Main.qml > /tmp/broken/sddm-tapdeck/Main.qml
py 'print(t.login_theme_script(True, "/tmp/broken"))' | bash && die "a broken theme was accepted"
cmp /etc/sddm.conf /tmp/sddm.conf.before || die "/etc/sddm.conf not restored"

step "update: an installed theme is refreshed; uninstall.sh puts everything back"
as_kali ./install.sh --no-deps --login-theme | grep -i 'login screen'
echo '// old' >> /usr/share/sddm/themes/tapdeck/Main.qml
as_kali ./install.sh --no-deps | grep -i 'login screen'
cmp data/sddm-tapdeck/Main.qml /usr/share/sddm/themes/tapdeck/Main.qml || die "not refreshed"
as_kali ./uninstall.sh || die "uninstall.sh"
cmp /etc/sddm.conf /tmp/sddm.conf.before && diff -r /etc/sddm.conf.d /tmp/sddm.conf.d.before || die "not as before"
[ ! -e /usr/share/sddm/themes/tapdeck ] && [ ! -e /var/lib/tapdeck/login-theme ] || die "files left behind"

step "from GDM to SDDM, with SDDM's real service file"
ln -sfn /usr/lib/systemd/system/gdm.service /etc/systemd/system/display-manager.service
echo /usr/sbin/gdm3 > /etc/X11/default-display-manager
py 'print(t.switch_to_sddm_script("data"))' | bash || die "the switch to SDDM"
readlink /etc/systemd/system/display-manager.service | grep -q '/sddm.service$' || die "SDDM does not start"
grep -qx /usr/bin/sddm /etc/X11/default-display-manager || die "SDDM is not the default"
py 'print(t.login_theme_script(False))' | bash

step "LightDM's login screen gets the colours"
cp /etc/lightdm/lightdm-gtk-greeter.conf /tmp/lightdm.before
py 'print(t.login_theme_script(True, dm="lightdm"))' | bash || die "LightDM"
mkdir -p /run/dbus && dbus-daemon --system --fork
Xvfb :9 -screen 0 800x600x24 >/dev/null 2>&1 &         # as big as LightDM's test window
sleep 2
su kali -c 'cd /tmp && DISPLAY=:9 timeout 15 dbus-run-session lightdm --test-mode --debug > /tmp/lightdm.log 2>&1' &
sleep 10; DISPLAY=:9 import -window root "$OUT/lightdm.png"
tail -n 5 /tmp/lightdm.log; cat /home/kali/.cache/lightdm/log/*greeter.log
grep -h 'Theme parsing error' /home/kali/.cache/lightdm/log/*greeter.log && die "the colours have a mistake"
py 'print(t.login_theme_script(False))' | bash
cmp /etc/lightdm/lightdm-gtk-greeter.conf /tmp/lightdm.before || die "LightDM's file not as before"
echo; echo "ALL GOOD"
