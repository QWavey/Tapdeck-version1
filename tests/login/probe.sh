# temporary: what the old theme did on Kali with only what sddm itself depends on; and LightDM's colours
export DISPLAY=:8 QT_FORCE_STDERR_LOGGING=1
mkdir -p probe-shots
Xvfb :8 -screen 0 640x480x24 >/dev/null 2>&1 & sleep 2
shot() { sddm-greeter-qt6 --test-mode --theme "$1" > /tmp/l 2>&1 & sleep 5; import -window root probe-shots/$2.png; kill $!; echo "== $2"; cat /tmp/l; }
strings /usr/bin/sddm 2>/dev/null | grep -E "sddm.conf|debian-theme" ; grep -aoE "/[a-z/]*sddm[a-z./]*conf[a-z.]*|debian-theme" /usr/bin/sddm | sort -u
dpkg -l | grep -i qml6
shot $PWD/tests/login/probe old-without-controls
apt-get install -y --no-install-recommends qml6-module-qtquick-controls >/dev/null 2>&1
shot $PWD/tests/login/probe old-with-controls
apt-get install -y --no-install-recommends qt6-virtualkeyboard-plugin >/dev/null 2>&1
sddm-greeter-qt6 --test-mode --theme $PWD/tests/login/probe > /tmp/l 2>&1 & sleep 5; xdotool mousemove 300 250 click 1; sleep 3; import -window root probe-shots/old-qt-keyboard.png; kill $!
# breeze as Kali shows it is too big to install here
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends lightdm lightdm-gtk-greeter >/dev/null 2>&1
useradd -m kali; mkdir -p /usr/share/xsessions; printf '[Desktop Entry]\nName=Xfce\nExec=/bin/true\nType=Application\n' > /usr/share/xsessions/xfce.desktop
cat /etc/lightdm/lightdm-gtk-greeter.conf
python3 -c "from tapdeck import logintheme as t; print(t.login_theme_script(True, dm='lightdm'))" | bash
cat /etc/lightdm/lightdm-gtk-greeter.conf
chmod -R a+rwX . ; su kali -c "cd /tmp; export DISPLAY=:8; timeout 20 dbus-run-session lightdm --test-mode --debug > /tmp/lightdm.log 2>&1" & sleep 12; import -window root probe-shots/lightdm.png; tail -40 /tmp/lightdm.log; cat /home/kali/.cache/lightdm/log/*greeter* | tail -20
true
