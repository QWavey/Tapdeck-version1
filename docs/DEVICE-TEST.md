# Testing Tapdeck on the PocketTerm35

Preview mode on a PC checks the screens, but anything that touches hardware or the system has to be tried on the device. Go through this once after installing. Each line says what to do and what should happen. Note anything that doesn't match and send it back.

First run `tapdeck --doctor` and keep its output: it shows what Tapdeck found (terminal, Wi-Fi adapters and monitor support, Bluetooth, brightness, audio, missing tools).

Start it windowed first, so a problem can't trap you in full screen:

```bash
cd ~/Tapdeck-version1 && git pull && ./install.sh
tapdeck --windowed
```

## 1. Basics
- [ ] Home shows the tiles: All A–Z, Favourites, Wi-Fi, Bluetooth, Update, Monitor, Files, Command forms, one tile per Kali menu section, System.
- [ ] **All A–Z** opens straight away and fills in while you scroll; the list matches the Kali menu.
- [ ] Tap an app → **Open**: a terminal tab opens with the tool. **Hold the tab → Close tab**: the tool is gone (`ps aux | grep <tool>` in another terminal shows nothing).
- [ ] A tool that only prints help and exits (e.g. `nmap` from the menu) leaves the terminal open with a shell.
- [ ] Dragging a list scrolls it and doesn't open the row under your finger. A quick flick keeps it moving.
- [ ] Hold an app → the menu with **Add to favourites** appears; the Favourites tile lists it.
- [ ] Arrow keys move the white highlight, **Enter** opens, **Backspace** goes back, typing letters starts a search.

## 2. Quick settings (tap the status bar)
- [ ] The panel slides down. Wi-Fi and Bluetooth tiles show the real state.
- [ ] Tap **Wi-Fi** off and on again: the status bar SSID disappears and comes back. Hold it: a small Wi-Fi window opens; **More settings** opens the page.
- [ ] Brightness slider changes the screen (on the PocketTerm the DPI panel may have no backlight control; then the panel shows "–" and System → Display says "Not adjustable").
- [ ] Volume slider and the speaker (mute) work if audio is set up.
- [ ] **Screenshot** saves a file in `~/Pictures/Screenshots` and the toast shows its path.

## 3. Wi-Fi
- [ ] Status card shows the connected network, signal, channel, IP and **Adapter wlan0**.
- [ ] Network list fills after a few seconds; your network is on top and marked Connected.
- [ ] Connect to another known network, then back. Connect to a new WPA network: the password keyboard appears; a wrong password gives "Wrong password" and asks again.
- [ ] If Tapdeck asks for your **sudo password**, typing it once is enough for the session.
- [ ] **Monitor mode**: with the built-in Wi-Fi the switch is greyed out ("does not support monitor mode"). With a USB adapter that supports it: switch it on, the card says **Monitor mode**, `iw dev` shows `type monitor`; switch it off, the adapter reconnects to Wi-Fi.
- [ ] **Hotspot**: switch on, a phone sees the name and can join with the password. **Advanced → Show QR code to join**: the phone camera joins from the QR code. Switch off: the PocketTerm reconnects to its Wi-Fi.
- [ ] **Advanced → Test connection** shows "Everything works" and three ✓ when online.
- [ ] **Advanced → IP settings → Static address…** then back to **Automatic (DHCP)** keeps you connected.

## 4. Bluetooth
- [ ] Switch off and on; the status follows. If rfkill blocked it, turning it on unblocks it.
- [ ] **Scan** finds a phone in pairing mode; **Pair and connect** works (a keyboard or headphones is a good test).
- [ ] **Details** shows the battery level for devices that report it.

## 5. Update
- [ ] **Only check** asks for the sudo password, then lists upgradable packages (or "Everything is up to date").
- [ ] **Update now** shows steps 1–4 with a moving progress bar and no terminal; leaving the page and coming back shows the same progress; the status bar shows "updating N%".
- [ ] At the end: a summary like "12 packages upgraded". If the kernel was updated, a banner with **Reboot** appears.

## 6. Monitor, Display, Files, Power
- [ ] Monitor: CPU and temperature move every second. If the power supply is too weak, the under-voltage warning appears (good to know on battery).
- [ ] Display → Advanced → Rotation **Left**: the picture turns and touch still hits the right place; wait 12 s without tapping **Keep**: it turns back by itself.
- [ ] Files: open Downloads, rename a file, move it to the trash; the desktop's Trash shows it and can restore it.
- [ ] Power → **Lock screen** locks; **Log out** logs out (after asking).
- [ ] System → Startup → **Start at login and stay on top**, then reboot: the login screen still asks for user and password; right after logging in, Tapdeck opens full screen.
- [ ] With on-top mode: open an app with its own window (e.g. Wireshark) → it is in front; close it → Tapdeck is back on top. Other windows (e.g. the desktop's own menu) stay behind Tapdeck until you open them from Tapdeck.
- [ ] Swipe up from the bottom bar, or Shift+Enter: all open windows and terminal tabs. Tap one: it comes to the front and stays there. X closes it.
- [ ] GNOME, after the next login: Shift+Enter or a swipe up on the gold pill inside an app opens the same list. Alt+Tab does nothing. No dock over Tapdeck, also with on-top mode off; close Tapdeck: dock and Alt+Tab are back.
- [ ] System → Startup → off again: after the next login Tapdeck doesn't start.

## 7. New in 1.6 / 1.7
- [ ] Update → **Check for new Tapdeck updates** → Install: the update runs in the Tapdeck terminal with green `[ OK ]` / red `[FAIL]` lines and asks to restart at the end.
- [ ] Nav bar **Terminal**: grey/yellow terminal opens. `ls` turns blue while typing, a typo turns red. `htop` fills the screen and reacts to the arrow keys. `exit` closes the tab.
- [ ] `sudo -i` in the terminal: `root` and the tab turn green and the tab shows `#`; after `exit` it is as before. The same for an app started with **Root**.
- [ ] An app from the menu (e.g. nmap) opens in a new terminal tab; Wireshark opens directly as a window.
- [ ] Tap sounds: soft clicks; Look & feel → Tap sound changes the level or turns them off.
- [ ] Quick settings: Power saver / Balanced / Performance switch without errors (`powerprofilesctl get` shows the mode).
- [ ] The mouse pointer is invisible in full screen; a swipe that shows the panel is undone within ~2 s.
- [ ] Battery icon and percent in the top-right corner (only if the system reports a battery).
- [ ] If the desktop's on-screen keyboard is on, the second start after the update asks once whether to turn it off.
- [ ] Power → Advanced → **Really power off (Pi 5)**, reboot once, then Shut down: the device stays off until the power button.

## 8. New in 1.8 / 1.9
- [ ] Plug in a USB stick, a USB Wi-Fi adapter, an SDR or a Flipper: a banner names it within ~2 s (Wi-Fi also says monitor mode yes/no); unplug: a "removed" banner.
- [ ] Drag down from the status bar: the panel follows the finger; let go halfway → opens; small slow drag → slides back.
- [ ] Wi-Fi off → Update page says "No internet connection" with Open Wi-Fi.
- [ ] Update → Advanced → Check automatically is on; a notice appears when a new Tapdeck release exists (within 3 h, first check ~90 s after start).
- [ ] System → Startup → Advanced → Tapdeck login screen on: no orange text under the switch (if there is, it says what is wrong; tap Repair). Log out: big clock, gold **Log in** button, user and password are asked for. Tap the password: the keyboard slides in under the fields. Log in with it.
- [ ] On the login screen: the ▾ in the user field lists the users, the desktop button lists GNOME / Plasma / Xfce, the power button offers **Reboot** and **Shut down** and asks again before it does it.
- [ ] Switch it off, log out: the login screen from before is back.

## 9. New in 1.10
- [ ] Update from 1.9: after the restart a "Updated to Tapdeck 1.10.0" list appears; tap closes it. No setup wizard.
- [ ] Quick settings brightness slider moves the Soft Brightness Plus dimming.
- [ ] Monitor page shows the fan (rpm) and its profile buttons; Cool makes it spin up earlier (fully after a restart).
- [ ] Wi-Fi off → Update → Check for new Tapdeck updates: "No internet connection" with the crossed-out Wi-Fi icon.
- [ ] Arrow keys tick, Enter clicks; the volume slider plays a chime at the new volume.
- [ ] ↑ on the top row of Home opens quick settings, ↓ closes them.
- [ ] vim / nano in the Tapdeck terminal: the cursor moves straight down with j / ↓.

## 10. New in 1.10.5 – 1.11
- [x] Typing in the Tapdeck terminal reaches the shell (confirmed by you on 1.11.0).
- [ ] Files: tap a .txt / log → it opens inside Tapdeck and scrolls with the finger; a picture fits the screen; a video plays inside Tapdeck with mpv (Install mpv button if missing). Hold a file → menu.
- [ ] Quick settings → Screenshot saves to Pictures/Screenshots (GNOME may ask once to allow it); if not, the sheet names the missing tool with an Install button.
- [ ] System → Startup → Advanced → Block the desktop's edge swipes, log out and in: pulling down from the top opens only Tapdeck's panel. Switch it off again to get the desktop swipes back.
- [ ] On-top mode: if the desktop bar appears, it disappears again within a moment.
- [ ] Update with Wi-Fi off: the system update says "No internet connection" with Open Wi-Fi.

## 11. New in 1.12
- [ ] Ctrl+Alt+R restarts Tapdeck (also when it hangs); quick settings → **Reload** asks first, then restarts.
- [ ] Unplug / reset the keyboard: a notice "Keyboard disconnected … reset button" appears within ~4 s, with Check.
- [ ] Files: hold a file → Copy → open USB-STICK → Paste here; a second paste gives "name (2)". Move removes the original.
- [ ] Battery under 15 % (unplugged): one notice; under 5 %: notice with Shut down.
- [ ] System → Check keys & sound: keys you type appear; Test sound shows which player works.
- [ ] Terminal: hold on a word → it's marked, drag to extend, Copy.

## 12. New in 1.12.1 – 1.12.7
- [ ] Hold a terminal tab: Rename / Kill / Restart / Close work.
- [ ] Files: typing filters the folder; Backspace / Esc clear it; Space still presses the marked row. The magnifier does the same by touch, also in a text file.
- [ ] Phone: open a program, then get back with the button at the right edge, with "Keyboard over other programs" on and off. Type ä and € there and on the lock screen.
- [ ] Text viewer: typing searches (Enter = next), A− / A+ change the size; picture viewer: ‹ › go through the folder.
- [ ] Search "notes" finds a file in your home folder and opens it.
- [ ] Join a hotel/café Wi-Fi with a login page: a notice offers Log in.
- [ ] Terminal ⋯ → Save output to a file; System → Terminal settings → Save each tab's output when it closes: closing a tab writes Documents/terminal-logs/….
- [ ] Start an app in a tab (e.g. a scan), close the tab: the program stops.
- [ ] System → **Notices** lists the last banners.
- [ ] Update → Advanced → Install Tapdeck updates automatically: after the next release a "installed, Restart" notice appears (only once).

## 13. New in 1.12.8 – 1.12.11
- [ ] Picture viewer: tap → full size (drag to move), tap → fit; a 20+ MP photo opens without a long freeze.
- [ ] Update page shows "Install Tapdeck X" after the background check found a new version.
- [ ] `tapdeck --doctor` lists term engine, Pillow, mpv, screenshot tools.
- [ ] System → Terminal settings → Keep the screen on while an app runs: start a long command in a tab, the screen doesn't blank; after it ends it blanks normally again.

## 14. New in 1.12.12 – 1.12.16
- [ ] Bluetooth: pair a phone and a BT keyboard (put them in pairing mode first): "Paired with …" and connected; a wrong PIN shows a clear failure.
- [ ] Wi-Fi Advanced: "Custom DNS only…" then "Automatic (DHCP)": web pages load again (DNS works).
- [ ] A saved network whose router password changed asks for the new password.
- [ ] With a second adapter (wlan1): pick it, the list refreshes for wlan1; joining a saved network uses wlan1.
- [ ] Monitor mode with Wi-Fi switched off: a clear message, and the adapter works normally afterwards.
- [ ] Terminal ⋯ → Saved commands: save one, tap it: it's typed, not run.

## 15. The way back, power, missing programs
- [ ] Pi 5, the first Shut down: "Really off from now on?". Yes: start it, shut it down again: it stays off until the power button. It never asks again.
- [ ] KDE and XFCE, Stay on top: open an app. A small house at the right edge leads back; on XFCE Alt+Tab does, too, and does nothing in front of Tapdeck.
- [ ] GNOME, Look & feel → System on-screen keyboard off, log out and in: tap a text field in Tapdeck: only Tapdeck's keyboard. In another app GNOME's still comes.
- [ ] While a system update runs: Update → Watch in terminal shows it live; closing the tab stops nothing.
- [ ] Plug in an SDR or a Flipper: **Open** starts a fitting app if one is installed.
- [ ] Command forms: type a program that is not installed: **Install …** finds its package.

## New in 1.16
- [ ] Look & feel → Home page: every one of the five looks right and opens quickly; Back and Home lead there again.
- [ ] Cards: the terminal card shows the last lines, a tap goes on in that tab; the heat curve moves.
- [ ] List: slide along the letters; Folders: open one, close it with a tap beside it.
- [ ] Swipe up and down on the home page; Wallpaper: one of your photos, then the theme's own again.

## 16. Each desktop
Repeat section 1 and the quick panel once on each desktop you use. The terminal Tapdeck picks is shown under System → Terminal settings.

| Desktop | Terminal it should pick | Rotation | Screen-off timer (with the screen saver on Never) |
|---|---|---|---|
| KDE Plasma (X11) | konsole | xrandr | yes |
| KDE Plasma (Wayland) | konsole | kscreen-doctor | not available |
| GNOME (Wayland) | ptyxis, kgx or gnome-terminal | not available | not available |
| XFCE | xfce4-terminal | xrandr | yes |

## New in 1.17 and 1.18
- [ ] Lock screen, with the keyboard: Alt+F2, Alt+Tab, the Super key and Ctrl+Alt+R do nothing; the password field keeps the keyboard. After unlocking, Alt+F2 works again.
- [ ] Close the lid or suspend from the desktop's menu: the password question comes after waking (with "Ask for the password afterwards" on).
- [ ] Keyboard only: Shift+Esc leaves the terminal, Ctrl+Enter opens an icon's menu, ← and → move the brightness slider.
- [ ] Look & feel → Home page: the five pictures; a photo from Files as wallpaper.

## New in 1.21
- [ ] After the update log out and in once. Brightness slider: the screen gets darker and brighter, in the quick panel and in System → Display. If not: Display → Advanced → Brightness control → Tapdeck.
- [ ] Home page "List", keyboard only: Down runs from the favourites through all letters, ← and → go from letter to letter.

## New in 1.19 and 1.20
- [ ] Terminal: run `dmesg`, drag: the lines stay under the finger; flick: it rolls on, a touch stops it; **Newest** leads back.
- [ ] Terminal: `man ls`, swipe up and down: it scrolls. ⋯ → Bigger text: long lines go on in the next row.
- [ ] Terminal: ⋯ → Find in the output, then ▲ and ▼.
- [ ] Look & feel → a home page such as List or Folders: the other pages and the terminal have its colours.
