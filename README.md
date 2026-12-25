# Tapdeck version 1 (1.21)

Big-tile touch launcher for the **Waveshare PocketTerm35** (3.5", 640 × 480 touchscreen + keyboard).
Works on **KDE Plasma, GNOME and XFCE**, on X11 and Wayland.

![Tapdeck home screen](docs/home.png)

## What it does

- **Big square tiles** (the "BIG-6" layout, picked from [the concepts](concepts/variants.html)): one tile per menu category, plus **All A–Z** and **System**.
- **A–Z lists**: tap a category and its apps drop down alphabetically, with letter headers.
- **Opens in a terminal**: tap an app, then **Open**. Terminal programs run in a tab of Tapdeck's terminal; **close the tab and the program closes with it**. Apps with a window of their own open directly.
- **Nav bar on every screen**: Back · Home · Search · Terminal · System. `Esc` and a swipe in from the left or right edge go back too.
- **Search**: on-screen keyboard for touch-only use. Start typing on the real keyboard from any screen to jump straight into search. It finds **settings and actions** too: `hotspot`, `rotate`, `dns`, `eject`, `update`, `screenshot` … jump straight to the right page.
- **Status bar**: Wi-Fi name, IP, CPU temperature, battery (only if the hardware reports one; the stock PocketTerm35 has no fuel gauge) and the clock.
- **Drag to scroll** with fling, and taps that don't fire while you scroll.
- **Animations**: a page wipes over the last one from the side of its button (nothing half drawn in between), tiles and rows sink when pressed, switches slide, toasts rise from the bottom, sheets slide up. Turn them off in Look & feel if you want maximum speed.

### First start and updates
New users get a short **setup wizard**: look (theme, accent), tap sounds, the desktop's on-screen keyboard, and whether Tapdeck opens after login. Every step has **Skip wizard**. After an **update** the wizard never shows again; instead Tapdeck shows a short **What's new** list once (tap to close).

### Home pages to choose from
**System → Look & feel → Home page** shows them in pictures (they are in the setup wizard, too):
- **Tiles**: Tapdeck's big square tiles, the normal one.
- **Cards**: what is going on at a glance: clock, Wi-Fi, the last lines of your terminal, heat and updates, then your apps.
- **List**: a big clock and your favourites as large names. Slide the thumb along the letters at the edge to find any app.
- **Folders**: every group of apps is a folder on milky glass.
- **Dots**: black, a clock made of dots, round grey keys, your accent colour only where it counts.

![Cards, List, Folders and Dots on a phone](docs/launchers.png)

On the four new ones, **swipe up** for all apps and **down** for the quick settings (on a phone, up from the lowest edge: what is running); **Wallpaper** (Look & feel) takes one of your pictures. They show your favourites first. In Cards, List and Dots, **hold an icon and drag it** to its place; held without moving, it opens its menu. On an upright phone they have a dock instead of the bottom bar, System and Search look like them, and **Look & feel → Navigation at the lower edge** offers a line, three buttons or the bar.

### Simple first, Advanced when you need it
Every page shows the one or two things you usually want, as big buttons and switches. The deeper options sit in a collapsed **Advanced** drawer at the bottom of the page (tap it to slide it open). **Hold** a tile or an app for extra actions.

### Physical keyboard
**Ctrl+Alt+R** restarts Tapdeck, also when it hangs. **Arrow keys** move a white highlight between tiles, rows and buttons (lists scroll along), **Tab** / **Shift+Tab** step in reading order, **Enter** or **Space** presses, **Backspace** goes back, **Esc** closes dialogs, **PgUp** and **PgDn** scroll, **Ctrl+Enter** (or the Menu key) does what holding does. On a slider, **←** and **→** move it. In the terminal every key is for the program, only **Shift+Esc** leads out and **Ctrl+Shift+M** opens the menu. Typing letters anywhere jumps into search, which finds apps, settings **and files** in your home folder. In Files, typing filters the folder; in the text viewer it searches the text (Enter = next match). Esc clears a filter or search first, then goes back. **System → Shortcuts** lists them all. **↑** on the top row opens quick settings, **↓** closes them. After **Back**, the tile you came from stays marked.

### Running apps
**Swipe up from the bottom bar** or press **Shift+Enter**: every open window and every running terminal tab as a big card. Tap one to go there, **X** closes it (apps ask about unsaved work themselves, a terminal tab asks first), **Close all** asks once. With the keyboard: arrows, Enter, Delete closes, Esc.
- **GNOME**: works from inside other apps too, with Shift+Enter or a swipe up on the gold pill (through the *Tapdeck kiosk* extension, so after the next login). Some apps use Shift+Enter for a new line: **Startup → Advanced → Shift+Enter shows open windows** switches it off.
- **XFCE and other X11 desktops**: needs `wmctrl` (the installer adds it). **KDE on Wayland**: when KWin doesn't tell, the list shows only terminal tabs and says so.
- **Alt+Tab** does nothing while Tapdeck fills the screen (GNOME; XFCE in on-top mode). It is back when Tapdeck is closed, on XFCE also while an app is in front. On KDE and XFCE in on-top mode a small house at the right edge of an app leads back to Tapdeck (push it up or down when it covers something).

### On a phone
Tapdeck also runs on phones and other upright screens (made for *PocketTerm OS*: X11 with Openbox, `XDG_CURRENT_DESKTOP=PTOS`).
- **Full screen** by itself, higher keys and bottom bar, longer lists. Texts take their width from the window (540 px wide is enough).
- **Power button**: press it and the screen goes off and is locked, press it again to unlock. **Hold it** for Shut down / Sleep / Reboot. (A phone is a device with a battery and without a keyboard.)
- **Keyboard over other programs** (X11): a small button at the right edge opens Tapdeck's keyboard there. *Move* puts it to the other edge, the house leads back to Tapdeck. On by itself on PocketTerm OS, elsewhere in Look & feel. Needs `libxtst6`. On PocketTerm OS the button is always there: with the keyboard off or without the package it is the house itself.
- **Camera hole and round corners**: the status bar keeps clear of what `/etc/ptos/screen.json` names, in pixels: `{"top": 48, "corner": 40, "hole": [30, 8, 40, 40]}` (height of the bar, radius, and x, y, width, height).
- What the device doesn't have (fan, Raspberry Pi settings) is not shown.

### Sound, keyboard, power
- **Sounds**: a soft click on every tap and on Enter, a lighter tick for the arrow keys, and a short chime while you move the volume slider so you hear the new level (Look & feel → Tap sound: off / soft / medium / loud). **Typing sounds** for the real and the on-screen keyboard, different for letters, space, backspace, Enter and Caps Lock, have their own switch (they are as loud as the tap sound, so silent when that is off).
- **Power button**: press it and Tapdeck asks **Shut down / Sleep / Reboot**, with **Remember my decision** (System → Power changes it later). While the screen is off it only wakes it. The installer adds a small udev rule so the person at the screen may read that button; the desktop's own "powers off in 60 seconds" window comes back when Tapdeck is closed.
- **Screen saver and lock screen**: a big clock that moves every minute, then the screen turns off (System → Display: after 2–30 minutes or never, with or without password). **Power → Lock screen** always asks for your login password. It keeps other people off the device in daily life; it is no protection against someone who can restart it.
- The desktop's own **on-screen keyboard** can be turned off (wizard, or Look & feel) and back on. On GNOME it then doesn't open by itself after a touch either, as long as Tapdeck is in front.
- **Power → Advanced → Really power off (Pi 5)**: if Shut down only sleeps and wakes up again, this sets the Pi 5 firmware to cut power on shutdown. The first **Shut down** on a Pi 5 asks once whether to do that; it shuts down whatever you answer.
- **Low battery**: a notice at 15 %, and at 5 % one with a Shut down button (again after charging).
- **Missed a notice?** System → **Notices** lists the last ones with their times.
- **Stuck?** Quick settings → **Reload** (restarts Tapdeck), or Ctrl+Alt+R. Only one Tapdeck runs at a time. **System → Check keys & sound** shows whether key presses arrive, which keyboards the system sees, and tests the sound players.
- The mouse pointer is hidden in full screen (Look & feel has a switch for it), and full screen comes back by itself if a swipe drops it.

### Plug-in notices
If the **keyboard** disconnects, a notice says so right away and points to the reset button on its back. Plug in a USB drive, a Wi-Fi or Bluetooth adapter, an SDR (RTL-SDR, HackRF, Airspy, LimeSDR, PlutoSDR, bladeRF, SDRplay), a Flipper Zero or a serial/GPS adapter and a banner says what it is (Wi-Fi adapters: monitor mode yes/no); for Wi-Fi, Bluetooth and drives with a button to the matching page, for an SDR or a Flipper with one that opens a fitting app, if one is installed (found by what the apps' menu entries say). Removing it shows a short notice too.

### Desktop edge swipes
System → Startup → Advanced → **Block the desktop's edge swipes**: pulling down from the top then opens Tapdeck's panel instead of the desktop's bar. GNOME: installs a small bundled extension (*Tapdeck kiosk*, active after you log out and in); KDE: clears the top screen-edge action. Off again with the same switch.

### The desktop's own bars
The desktop keeps out of the way, and everything returns as soon as Tapdeck is closed (or crashes):
- **GNOME 45 and newer** (the *Tapdeck kiosk* extension, active after the next login): no top bar, dock, overview or window switcher over Tapdeck in full screen. Until that login only the dock is switched off while Tapdeck runs. With **Stay on top of everything** also no notification banners (they still land in the list), and with an app in front, a small **gold pill** at the bottom edge leads back: tap it, swipe up on it, or press the Super key. Prefer the bars there? **Startup → Advanced → Desktop bars while an app is open**.
- **KDE, XFCE**, with **Stay on top of everything**: the panels hide by themselves (auto-hide) while Tapdeck runs, and get their own setting back afterwards.

### Login screen
Optional login screen in Tapdeck's look, made for touch (big clock, its own on-screen keyboard, user list, desktop choice, **Reboot** and **Shut down**): System → Startup → Advanced → **Tapdeck login screen**, or `./install.sh --login-theme`. It still asks for user and password.
- **SDDM** gets the full theme. If another setting names a theme too (for example in `/etc/sddm.conf`), Tapdeck turns that one line off; switching the login screen off puts everything back as it was.
- **LightDM** gets Tapdeck's colours. **GDM** can't be themed: the page says so and offers to use SDDM instead.
- If it doesn't show, the same page says why and has a **Repair** button.

### Quick settings
**Drag down from the status bar** (the panel follows your finger) or **tap the status bar** (the ▾ on the right) and a panel slides down: big **Wi-Fi** and **Bluetooth** toggles (hold one for a small floating window to connect or switch, with **More settings** for the full page), **brightness** and **volume** sliders (tap the speaker to mute), **Power saver / Balanced / Performance**, and shortcuts to Update, Terminal, Display and Power. Tap outside it, the grip, or Back to close it.

### Wi-Fi tile
Hotel or café Wi-Fi with a login page is detected after you join it, with a **Log in** button that opens the network's login page.
Status first: **connected network, signal, channel, IP and adapter** (the mode only when it is not the normal one); switch between `wlan0`, `wlan1`, … when you have a USB adapter.
- **Wi-Fi on/off** switch
- **Monitor mode** switch. Tapdeck checks `iw phy` and greys the switch out when the adapter can't do it. (The Pi's built-in Wi-Fi usually can't; most USB adapters can.) Turning it off puts the interface back in normal mode and hands it back to NetworkManager.
- **Networks** list, strongest first: tap one to **Connect**, **Disconnect** or **Forget**. Secured networks ask for the password on a full on-screen keyboard (shift, numbers, symbols, Show/Hide). **Other network…** joins a hidden one.
- **Hotspot** switch: share this PocketTerm as a Wi-Fi network. First time it asks for a name and fills in a random 10-character password you can change.
- Each network's menu shows channel and band (2.4 / 5 / 6 GHz) and a **Details** view (BSSID, rate). Saved networks have **Share (QR code)**: a phone camera scans it and joins. The hotspot has **Show QR code to join** too. The QR encoder is built in (`tapdeck/qr.py`, no extra packages).
- Ethernet status underneath.
- **Advanced**: the interface's MAC address, driver, regulatory country and supported modes; for the connected network **connect automatically**, **random MAC address**, **IP settings** (DHCP, static address with gateway and DNS, or custom DNS only) and **show saved password**; a **saved networks** list (connect, join automatically on/off, share, forget); **test connection**; hotspot name and password.

### Bluetooth tile
Power **on/off** switch (unblocks rfkill if needed), the connected device, paired devices, **Scan** for new ones, and per device **Pair and connect**, **Connect**, **Disconnect**, **Remove device** or **Details** (type, battery level if the device reports it, Trust/Untrust).
**Advanced**: **visible to others** (discoverable), **accept pairing requests**, and rename the adapter.

### Update tile
One button runs `apt update && apt full-upgrade -y && apt autoremove -y && apt clean` in the background with a progress bar (step 1–4 and percent from apt itself), the current package, a **Show details** log, **Watch in terminal** (a Tapdeck terminal tab that shows it live; closing the tab stops nothing), and a summary at the end ("12 packages upgraded, 2 removed"). You can leave the page; the status bar shows "updating 45%". Configuration-file questions keep your current file, so nothing can hang waiting for input.
- **Packages**: every package with a newer version, installed → new, with its own **Install** button; search in it, tap one for its description and size.
- The page lists the commands behind **Update now** in order: `sudo apt update`, `sudo apt full-upgrade -y`, `sudo apt autoremove -y`, `sudo apt clean`, and a reboot only when the update needs one (it asks; **Advanced → Reboot by itself when needed** does it after 30 seconds). `dist-upgrade` is the same as `full-upgrade`, so it runs once.
- Offline? The page says **No internet connection** and offers Open Wi-Fi.
- **Check automatically** (Advanced, on by default): every 3 hours a notice when a new Tapdeck version or system updates are available. **Install Tapdeck updates automatically** (Advanced, off by default) installs new versions in the background and offers Restart. If the installer reported a problem or new packages are needed, the notice says so and offers the visible install.
- **Only check** only refreshes the package lists and shows what would be upgraded (old → new version).
- When an update needs a reboot, a banner with **Reboot** appears.
- **Advanced**: full upgrade or safe upgrade (never removes packages), autoremove on/off, cache cleaning on/off, and **Repair interrupted installs** (`dpkg --configure -a`, then `apt -f install`).

### Monitor tile
With a battery that reports it: battery %, charging state and time left / until full under the cards.
Four live cards with one-second graphs: **CPU**, **temperature**, **memory**, **storage**, coloured green / yellow / red. If a **fan** is found (Pi 5 fan): its speed and **Automatic / Quiet / Cool / Full speed** (written to `config.txt`, with a backup; fully active after a restart). Uptime and load underneath, and a warning when the Pi reports under-voltage or throttling (`vcgencmd`). **Keep cool** (on) pauses what the desktop does unseen while Tapdeck runs: on GNOME file indexing, animations and the app store's downloads, on KDE file indexing. **Advanced**: per-core load, network speed, and the busiest processes; tap one to end it (asks first; processes of other users need your password).

### Tapdeck terminal
**⋯ → Find in the output** (Ctrl+Shift+F) looks through everything still in the tab, ▲ ▼ go from hit to hit. **⋯ → Saved commands**: save long commands you use often; tap one to type it (Enter runs it). **⋯ → Save output to a file** keeps the whole scrollback as text in Documents; **System → Terminal settings → Save each tab's output when it closes** does that automatically into Documents/terminal-logs (handy for scan results). **Keep the screen on while an app runs** (same page) stops the screen from blanking during a long scan. **Hold a tab** to rename it, kill or restart its program, or close it. **Hold** on the text and drag to mark it, then tap **Copy** (also in the file viewer) or **Replace** (on the line you are typing: puts the copied text there instead). **Hold on empty space** for **Paste**. With the keyboard: Ctrl+Shift+C and Ctrl+Shift+V (or Shift+Insert) copy and paste, Shift+PgUp and Shift+PgDn scroll back. Grey background and yellow text ("Graphite Gold", picked from [the palette concepts](concepts/terminal-palettes.html)); while you type, a command the shell knows turns **blue** and an unknown one **red** (zsh syntax highlighting, installed automatically). A root session (`sudo -i`) shows `root` in green and `#` on its tab; `exit` closes the tab. ⋯ also has **Copy visible text**.
Terminal apps open in Tapdeck's own terminal page (and the nav-bar **Terminal** button opens a shell there): colours, full-screen apps, tabs for several sessions, a touch key row (Esc, Tab, Ctrl, Alt, arrows), the on-screen keyboard (⌨), drag to scroll back. When a program ends: **Restart** or **Close**. ⋯ → **Open this in the desktop's terminal** for a normal one; System → Terminal settings → *Apps open in* switches all apps to the desktop's terminal.

### Command forms
Any program by touch, without typing options. Tap **Command forms**, type a name (`tar`, `curl`, `ping` …): Tapdeck reads the program's own help and asks **one question at a time**. The answer is already filled in where there is one (what you used last time, or the program's usual value): **Next** (Enter) takes it, **Change** opens the control that fits (switch, list, number pad, files, network interfaces, keyboard), **Back** (Esc, Backspace) goes one question back. Then a card shows everything: tap a setting to change it, tap one with a **+** to add it, and **Run**. What you used before opens on that card right away. **All options** shows the whole form instead (remembered for that program), **Guided** goes back. The star keeps a form in **Favourites**.

**While it runs** a coloured bar says what is going on: gold = running (with the time and **Stop**), green = done, red = failed (with the reason when the program names a plain one, and **Run as root** when that is what it needs), grey = stopped. Leave the page if you like: the status bar shows "1 running", and a message with its own sound tells you how it ended. **Results** keeps the output of the last 30 runs in `~/.local/share/tapdeck/results`. Passwords you fill in are never kept: not in the results, not in the settings.

**Your own scripts** become forms too. Put them in `~/Tapdeck` (or `~/.local/share/tapdeck/scripts`), with a few lines at the top (**My scripts → Create an example** makes one to look at):

```bash
#!/bin/bash
# Title: Copy my photos
# Description: Copies new pictures to the USB stick
# Category: Backup
# Needs: rsync
# Ask: FOLDER | Which folder? | folder | ~/Pictures
# Ask: SIZE | How big may they be? | small, normal, all | normal
rsync -a "$FOLDER/" /media/usb/photos/
```

`# Ask: NAME | question | type | default`. Types: `text`, `number`, `yes/no`, `file`, `folder`, `interface`, `password`, or a list of words to choose from; with `optional` behind the type it may stay empty. The answers arrive as variables (`$FOLDER`) and as arguments (`$1`, `$2` …). A password only arrives as a variable, because every user of the device can read the arguments of running programs. Names the system uses itself (`PATH`, `HOME` …) only arrive as arguments.

A script can also ask while it runs, with **`tapdeck-ui`**. In Tapdeck's terminal a touch dialog opens; anywhere else the same question is asked as text:

```bash
NAME=$(tapdeck-ui ask-text "What is it called?" "photos") || exit 1     # exit code 1 = cancelled
N=$(tapdeck-ui ask-number "How many?" 10)
WHERE=$(tapdeck-ui pick "Where to?" "USB stick" "Server")
tapdeck-ui confirm "Delete the old copies?" && rm -r old
tapdeck-ui log "copying $NAME"             # shown in the coloured bar
tapdeck-ui alert "Finished"
```

### App page
**Open** runs the menu entry in Tapdeck's terminal (apps with a window of their own start directly). **Advanced** on the app page: **Open with arguments…** (runs the tool's own program with what you type and remembers it, e.g. a menu entry `sh -c "nmap;$SHELL"` becomes `nmap <your arguments>`), **Run as root (sudo)**, and **Keep terminal open** for that app.

**Missing programs**: when an app prints that it needs something that is not installed ("Recommended app x was not found", "command not found", "No module named …"), a banner offers to **Install** it. The app page also shows a button when the app's package recommends or suggests extras you don't have. The same page opens when your own script names a program under `# Needs:` that is not here, and when you type a program in Command forms that is not installed. You tick what you want; the names come from the package lists of your system, never from a list in Tapdeck. Off: **System → Terminal settings → Offer missing programs**, or per app on that page.

### Favourites
**Hold** any app in a list or in search: Open, **Add to favourites**, Details. The app page has a ☆ button too. The **Favourites** tile shows your starred apps and the last 8 you opened. Look & feel → **Home screen tiles** hides tiles you don't use. **Hold a home tile** to move it (to the front, left, right) or hide it.

### Files tile
Big rows, folders first, with shortcuts to Home, Downloads, Documents, Pictures and USB drives. **Tap a file to look at it inside Tapdeck**: text files (also logs and configs without an extension) scroll with your finger, pictures fit the screen (tap for full size and drag to move; ‹ › go through the folder), songs and videos play with **mpv** inside Tapdeck's window (an Install mpv button appears if it's missing). **Hold** a file for the menu: **Copy** / **Move** (then open another folder, e.g. the USB stick, and tap **Paste … here** or **Move … here**; nothing is ever overwritten), **Open with app** (default app), **Edit in terminal** (nano, for text files), **Rename**, **Details**, **Move to trash** (the desktop's Trash, so you can restore it). **Advanced**: hidden files, sort by name / newest / largest, new folder, terminal here. On a USB drive an **Eject** button unmounts it and powers it down so it can be pulled safely.

### Quick extras
Quick settings has a **Screenshot** button (saved to `~/Pictures/Screenshots`). Wi-Fi → Advanced has **Test connection** (router, DNS, internet). The first start shows a short setup wizard; Look & feel → Advanced brings it back and has **Reset all settings**.

### Display (System → Display)
**Brightness**: the GNOME extension **Soft Brightness Plus** when GNOME really runs it, else a real backlight via `brightnessctl` or sysfs, else on GNOME a dark layer of Tapdeck's own extension, `kscreen-doctor` on KDE Wayland, DDC/CI monitors via `ddcutil`, or `xrandr` software dimming. With the screen saver on **Never** (X11 only, `xset`) there are also **Keep screen on** and, under Advanced, **Turn the screen off after** 1–30 min; both count until you log out. **Advanced**: **rotation** (normal, left, right, upside down; the touchscreen is turned with it) with a 12-second **Keep / turn back** countdown so a wrong choice fixes itself. Rotation uses `xrandr` on X11 and `kscreen-doctor` on KDE Wayland.

### The sudo password
Anything that needs root asks for your password **inside Tapdeck** (with the on-screen keyboard). It is checked with `sudo -v`, kept **in memory only** until you quit (System → Power → Forget sudo password clears it), and passed to `sudo` on stdin. Wi-Fi changes are tried as your user first; Tapdeck only asks when NetworkManager refuses.

The app list is **not hardcoded**. Tapdeck reads the standard desktop menu entries (`.desktop` files) that KDE, GNOME and XFCE all use, so it shows exactly what is installed. Distro menu sections such as Kali's numbered ones become their own tiles. Install a tool, then press **System → Reload app list**. Each app shows its own icon from the desktop's icon theme (kept ready-made in `~/.cache/tapdeck/icons`); apps without one get the terminal icon. After switching the desktop's icon theme, press **Reload app list** too.

![All screens](docs/screens.png)

## System menu

Four groups of big squares:

| Group | Squares |
|---|---|
| **Connect and look** | Wi-Fi, Bluetooth, Display (brightness, screen saver, rotation), Look & feel (theme, colours, text size, tiles, sounds) |
| **Device** | Update, Monitor, Power (shut down, sleep, lock, what the power button does), Startup (after login, on top, login screen, boot picture) |
| **Apps and tools** | Terminal settings, Command forms, Reload app list, PocketTerm setup ([`setup.sh`](https://github.com/QWavey/Unofficial-Setup-Waveshare-PocketTerm35) with switches and a live check list) |
| **Help** | Notices, Shortcuts, Check keys & sound, About |

**Smart** closes the terminal when the app ends normally, and keeps it open when the app failed or ended within 3 seconds, so you can read the error or usage text.

## Try it on your PC first (preview mode)

```bash
python -m tapdeck --preview --windowed      # or double-click preview.bat on Windows, ./preview.sh on Linux
```

Preview mode runs the real interface with **sample** apps, Wi-Fi networks, Bluetooth devices and a simulated update, and shows a **PREVIEW** badge. It changes nothing on your PC: no Wi-Fi, Bluetooth, apt or sudo calls. Any password of 4+ characters is accepted, Wi-Fi passwords need 8+, and `wlan0` refuses monitor mode while `wlan1` accepts it, so you can see both cases. Windows and macOS Python include Tk already.

## Testing on the device
Preview mode checks the screens; hardware has to be tried on the PocketTerm. [docs/DEVICE-TEST.md](docs/DEVICE-TEST.md) is a step-by-step checklist (Wi-Fi, monitor mode, hotspot, Bluetooth, update, rotation, each desktop).

## Install

On the PocketTerm35, as your normal user (not root). The [repository](https://github.com/QWavey/Tapdeck-version1) is public: you need no GitHub login and no token, also not for later updates. (A token only helps when GitHub limits the update checks: Update → Advanced → **GitHub token for Tapdeck updates**.)

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/QWavey/Tapdeck-version1 ~/Tapdeck-version1
cd ~/Tapdeck-version1
./install.sh                  # app menu entry, starts after you log in
./install.sh --boot           # the same, plus full screen on top of everything
./install.sh --no-deps        # don't install system packages (no sudo)
```

**At boot** the login screen asks for your user and password as usual; right after you log in, Tapdeck opens. With `--boot` (or System → Startup → **Start at login and stay on top**) it opens full screen and stays on top; it steps aside while an app you opened is in front and comes back after. Automatic login (no password) exists only as an opt-in under System → Startup → Advanced and is off unless you turn it on.

Test it in a window first: `~/.local/bin/tapdeck --windowed`. If something is off, `~/.local/bin/tapdeck --doctor` prints what it detected.

It needs `python3-tk`. The installer asks for sudo to add that and the helpers that are missing (`python3-wcwidth`, NetworkManager, `iw`, `bluez`, `brightnessctl`, `udisks2`, a screenshot tool, …) and a small udev rule for the power button. Tapdeck itself goes into your home folder:

| Path | What |
|---|---|
| `~/.local/share/tapdeck/` | the app |
| `~/.local/bin/tapdeck` | launcher |
| `~/.local/bin/tapdeck-ui` | lets your own scripts ask with touch dialogs |
| `~/.local/share/applications/tapdeck.desktop` | menu entry |
| `~/Desktop/tapdeck.desktop` | Desktop icon |
| `~/.config/autostart/tapdeck.desktop` | start at login (skip with `--no-autostart`) |
| `~/.config/tapdeck/settings.json` | your settings |

Update: in Tapdeck, Update → **Check for new Tapdeck updates**, or `cd ~/Tapdeck-version1 && git pull && ./install.sh`.
Remove it with `./uninstall.sh`. `--purge` also deletes the settings, the kept results and the scripts in `~/.local/share/tapdeck/scripts` (`~/Tapdeck` always stays).

Run without installing: `python3 -m tapdeck` from this folder. Options: `--fullscreen`, `--windowed`, `--preview`, and `--doctor`, which prints what Tapdeck detects (desktop, terminal, Wi-Fi and monitor support, Bluetooth, brightness, audio, missing tools) without opening a window. Paste that output when reporting a problem.
Full screen is automatic on screens up to 800 × 600 and on phones, so it fills the PocketTerm35 and opens as a 640 × 480 window on a bigger monitor.

## How "close the terminal, close the app" works

In Tapdeck's terminal each program runs in its own tab; closing the tab hangs it up and it exits. In the desktop's terminal each launch writes a tiny script to `$XDG_RUNTIME_DIR/tapdeck/` (it deletes itself when done) and runs it as the terminal's command. The app is the terminal's foreground job, so closing the window sends it a hang-up and it exits. Apps that need root ask for your password in that terminal.

What changed between versions: [CHANGELOG.md](CHANGELOG.md).

## Files

```
tapdeck/
  app.py        window, status bar, nav bar, page changes, dialogs, background work
  ui.py         touch widgets: tiles, rows, buttons, line icons, drag/fling scrolling
  catalog.py    reads .desktop menu entries, builds categories, search
  terminal.py   picks a terminal per desktop, launches apps in it
  missing.py    finds out which programs an app lacks and which packages have them
  settings.py   settings file, themes, accent colours
  sysinfo.py    status bar readings
  device.py     PocketTerm, phone or something else; its name; camera hole
  floatkeys.py  the on-screen keyboard over other programs (X11, XTEST)
  volume.py     volume keys and their small bar
  setupwrap.py  PocketTerm setup page and checks
  pages_main.py home, lists, search, System pages
  pages_conn.py Wi-Fi, Bluetooth and Update pages
  net.py        Wi-Fi backend (nmcli, iw), monitor mode
  bt.py         Bluetooth backend (bluetoothctl, rfkill)
  updater.py    the apt sequence and its progress parser
  privileged.py root jobs in the background, in-app sudo password
  anim.py       animation timing and easing
  preview.py    sample data for --preview
  quick.py      quick settings panel
  keynav.py     arrow-key / Tab navigation for the physical keyboard
  qr.py         QR code encoder for sharing Wi-Fi
  files.py      file listing, rename, trash (freedesktop spec)
  pages_files.py Files page
  cliform.py    help text of a program -> description of a form
  pages_form.py Command forms: the full form, the start page
  pages_guide.py the same form as one question at a time, and the card with Run
  formstart.py  opening forms, starting runs, keeping results (what the rest of Tapdeck uses)
  pages_run.py  the run screen
  pages_formlists.py favourites, used lately, own scripts, results
  runs.py       state of a run, why it failed, kept results
  scripts.py    own scripts: reads the lines at their top
  uicli.py      the command tapdeck-ui; uiserver.py: its other end in Tapdeck
  numberpad.py  numbers by touch
  audio.py      volume and mute (wpctl, pactl, amixer)
  session.py    lock, log out, screenshot, connection test
  autostart.py  start at login
  screen.py     brightness, rotation, screen blanking
  sense.py      PocketTerm OS: switches for auto-rotate and the brightness that follows the light
  smooth.py     phones: pages and windows move as finished pictures
  monitor.py    CPU, memory, disk, network readings, processes
  pages_extra.py Monitor and Display pages
  pages_term.py the Terminal page; term.py: the terminal behind it
  pages_viewer.py text, pictures, songs and videos inside Tapdeck
  pages_pkgs.py Update → Packages
  pages_missing.py offers the programs an app lacks
  pages_diag.py Check keys & sound
  popup.py      floating Wi-Fi and Bluetooth windows
  switcher.py   list of open windows and tabs; windows.py: asks the desktop for them
  recents.py    PocketTerm OS: the same as cards with live pictures (a program of the system shows them)
  cover.py      screen saver, lock screen, power button window
  idle.py       how long nobody touched the device
  pam.py        checks the login password
  powerbutton.py the device's power button
  guard.py      desktop settings changed only while Tapdeck runs
  bars.py       hides the KDE and XFCE panels
  cool.py       Keep cool
  fan.py        fan speed and profiles
  perf.py       Power saver / Balanced / Performance
  hotplug.py    plug-in notices
  sound.py      tap and typing sounds
  osk.py        the desktop's own on-screen keyboard on/off
  appicons.py   app pictures from the icon theme
  startup.py    automatic login, edge swipes, GNOME extension
  logintheme.py the Tapdeck login screen
  bootsplash.py the boot picture
  rescue.py     Ctrl+Alt+R and the watchdog
  selfupdate.py updates of Tapdeck itself
  whatsnew.py   What's new after an update
  wizard.py     setup wizard
  doctor.py     tapdeck --doctor
  preview_apps/, preview_help/ sample data for --preview
  _vendor/      bundled pyte
tests/          all tests: python tests/run_all.py
data/           menu entry, icon, login screens, boot picture, GNOME extension
concepts/       layout concepts (variants.html) and terminal colours (terminal-palettes.html)
```

## Requirements

Python 3.9+, Tk 8.6 (`python3-tk`), any of the supported terminals. NetworkManager (`nmcli`) and `iw` for the Wi-Fi page, `bluez` (`bluetoothctl`) and `rfkill` for Bluetooth, `sudo` for updates and monitor mode. All of them are on a stock Kali image.

## Credits
Tapdeck ships [pyte](https://github.com/selectel/pyte) 0.8.2 (LGPL-3.0) for its built-in terminal, unmodified, in `tapdeck/_vendor/` with its license.
