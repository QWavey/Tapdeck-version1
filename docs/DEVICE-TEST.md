# Testing Tapdeck on the PocketTerm35

Preview mode on a PC checks the screens, but anything that touches hardware or the system has to be tried on the device. Go through this once after installing. Each line says what to do and what should happen. Note anything that doesn't match and send it back.

First run `tapdeck --doctor` and keep its output: it shows what Tapdeck found (terminal, Wi-Fi adapters and monitor support, Bluetooth, brightness, audio, missing tools).

Start it windowed first, so a problem can't trap you in full screen:

```bash
cd ~/Tapdeck-version1 && git pull && ./install.sh
tapdeck --windowed
```

## 1. Basics
- [ ] Home shows the tiles: All A–Z, Favourites, Wi-Fi, Bluetooth, Update, Monitor, Files, one tile per Kali menu section, System.
- [ ] **All A–Z** opens straight away and fills in while you scroll; the list matches the Kali menu.
- [ ] Tap an app → **Open**: a terminal opens with the tool. **Close the terminal window**: the tool is gone (`ps aux | grep <tool>` in another terminal shows nothing).
- [ ] A tool that only prints help and exits (e.g. `nmap` from the menu) leaves the terminal open with a shell.
- [ ] Dragging a list scrolls it and doesn't open the row under your finger. A quick flick keeps it moving.
- [ ] Hold an app → the menu with **Add to favourites** appears; the Favourites tile lists it.
- [ ] Arrow keys move the white highlight, **Enter** opens, **Backspace** goes back, typing letters starts a search.

## 2. Quick settings (tap the status bar)
- [ ] The panel slides down. Wi-Fi and Bluetooth tiles show the real state.
- [ ] Tap **Wi-Fi** off and on again: the status bar SSID disappears and comes back. Hold it: the Wi-Fi page opens.
- [ ] Brightness slider changes the screen (on the PocketTerm the DPI panel may have no backlight control; then the panel says so).
- [ ] Volume slider and the speaker (mute) work if audio is set up.
- [ ] **Screenshot** saves a file in `~/Pictures/Screenshots` and the toast shows its path.

## 3. Wi-Fi
- [ ] Status card shows the connected network, mode **Normal (managed)**, signal, IP.
- [ ] Network list fills after a few seconds; your network is on top and marked Connected.
- [ ] Connect to another known network, then back. Connect to a new WPA network: the password keyboard appears; a wrong password gives "Wrong password" and asks again.
- [ ] If Tapdeck asks for your **sudo password**, typing it once is enough for the session.
- [ ] **Monitor mode**: with the built-in Wi-Fi the switch is greyed out ("does not support monitor mode"). With a USB adapter that supports it: switch it on, the card says **Monitor mode**, `iw dev` shows `type monitor`; switch it off, the adapter reconnects to Wi-Fi.
- [ ] **Hotspot**: switch on, a phone sees the name and can join with the password. **Advanced → Show QR code to join**: the phone camera joins from the QR code. Switch off: the PocketTerm reconnects to its Wi-Fi.
- [ ] **Advanced → Test connection** shows three green checks when online.
- [ ] **Advanced → IP settings → Static…** then back to **Automatic (DHCP)** keeps you connected.

## 4. Bluetooth
- [ ] Switch off and on; the status follows. If rfkill blocked it, turning it on unblocks it.
- [ ] **Scan** finds a phone in pairing mode; **Pair and connect** works (a keyboard or headphones is a good test).
- [ ] **Details** shows the battery level for devices that report it.

## 5. Update
- [ ] **Check for updates** asks for the sudo password, then lists upgradable packages (or "Everything is up to date").
- [ ] **Update now** shows steps 1–4 with a moving progress bar and no terminal; leaving the page and coming back shows the same progress; the status bar shows "updating N%".
- [ ] At the end: a summary like "12 packages upgraded". If the kernel was updated, the **restart needed** banner appears.

## 6. Monitor, Display, Files, Power
- [ ] Monitor: CPU and temperature move every second. If the power supply is too weak, the under-voltage warning appears (good to know on battery).
- [ ] Display → Advanced → Rotation **Left**: the picture turns and touch still hits the right place; wait 12 s without tapping **Keep**: it turns back by itself.
- [ ] Files: open Downloads, rename a file, move it to the trash; the desktop's Trash shows it and can restore it.
- [ ] Power → **Lock screen** locks; **Log out** logs out (after asking).
- [ ] System → Startup → **Open Tapdeck after login**, then reboot: the login screen still asks for user and password; right after logging in, Tapdeck opens full screen.
- [ ] With on-top mode: open an app from Tapdeck → its terminal is in front; close it → Tapdeck is back on top. Other windows (e.g. the desktop's own menu) stay behind Tapdeck until you open them from Tapdeck.
- [ ] System → Startup → off again: after the next login Tapdeck doesn't start.

## 7. Tapdeck Link (PC app)
- [ ] On the PocketTerm (X11 session): System → **Share screen** on (install x11vnc when asked). A password appears.
- [ ] On the PC (same Wi-Fi): double-click `TapdeckLink.bat`. The PocketTerm shows up in the list within a few seconds. If not, type its address (shown on the Share page).
- [ ] Connect with the password: the screen appears; clicking and typing on the PC act on the PocketTerm; **Screenshot** saves a PNG.
- [ ] No router: PocketTerm hotspot on, PC joins it, connect again.
- [ ] Share screen off: the PC shows "Connection ended".

## 8. Each desktop
Repeat section 1 and the quick panel once on each desktop you use. The terminal Tapdeck picks is shown under System → Terminal.

| Desktop | Terminal it should pick | Rotation | Screen-off timer |
|---|---|---|---|
| KDE Plasma (X11) | konsole | xrandr | yes |
| KDE Plasma (Wayland) | konsole | kscreen-doctor | not available |
| GNOME (Wayland) | ptyxis, kgx or gnome-terminal | not available | not available |
| XFCE | xfce4-terminal | xrandr | yes |
