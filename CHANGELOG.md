# Changelog

## 1.23.1
- Fixed: phones: pages could stop moving altogether when a dialog closed at the wrong moment.
- Added: phones: a tap on the terminal opens the keyboard.
- Fixed: phones: with the three buttons at the lower edge, swiping up from there or in from the side does nothing any more.

## 1.23.0
- Added: PocketTerm OS: what is open shows as cards with live pictures, also your terminals. Swipe up from the lower edge. Closing one asks first when something runs in it.
- Added: PocketTerm OS: Auto-rotate, and a brightness that follows the light.
- Improved: Wi-Fi, Bluetooth, Display and System monitor show at once what they knew the last time, then the new state.
- Improved: Look & feel stays where you were on the page after you pick another theme, colour or text size.
- Improved: text on a coloured button is black or white, whichever reads better, and coloured text can be read in every theme.
- Improved: a finger that slides off a button lets go of it at once.
- Improved: phones: a page comes in complete, Back brings back the finished page, and Home goes up with your finger.
- Improved: phones: drawers, dialogs, notices and a new theme move and fade softly. A notice can be swiped away.
- Improved: phones: less work while the screen is off, and the lock page has room for the keyboard when the phone lies on its side.
- Fixed: rotation: touchscreens that do not have "touch" in their name turn with the picture, and touchpads do not.

## 1.22.4
- Fixed: the terminal's menu did nothing when a tab ended while it was open.
- Fixed: a key pressed right after a new home page was chosen, and phones: quick settings after turning the phone.

## 1.22.3
- Improved: this window names what changed, the important things first, and leaves out what is only for other devices.

## 1.22.2
- Fixed: terminal: lines with tabs keep their end when the text gets bigger, and the prompt stays on a line of its own.
- Fixed: terminal: Find marks the right line while a program prints, and one endless line no longer holds everything up.
- Fixed: the corners of the groups in "All apps" of the home page "Cards".
- Improved: `tapdeck --doctor` names every way to dim the screen and what it says.

## 1.22.1
- Improved: the brightness slider says so when you have to log out and in once before it works.

## 1.22.0
- Improved: phones: pages, windows, notices and the lock page are finished before they move.
- Added: PocketTerm OS: what works in the background shows in the quick settings, with a notice when it ends.
- Added: PocketTerm OS: Power and Volume down take a picture of the screen, `tapdeck-ui show FILE` opens a file.
- Improved: a running command has the colour of your theme.
- Fixed: "Start at login" stays as it was when the storage is full, and Tapdeck says when settings could not be saved.
- Fixed: no offer to install what another computer lacks (ssh), or because an app says "Bluetooth is not available".
- Fixed: going back to an older Tapdeck and forth again keeps the newer settings.

## 1.21.5
- Added: ← and → go from letter to letter in every list of apps from A to Z.

## 1.21.4
- Added: the step by step form lets you go on without an answer, and run anyway, when a program's help was read wrongly.
- Fixed: Command forms: the lines for ip address, ip route and ip link have the right order.

## 1.21.3
- Fixed: Command forms: nmap has all its scan types and output formats, ssh a field for -D, chown the group.
- Fixed: Command forms: vim and perl no longer ask for words that only explain their usage.

## 1.21.2
- Fixed: apps whose menu entry names a folder to start in did not open, and those in subfolders (Wine) were missing.
- Fixed: Command forms: a password typed under "More arguments" is never stored or shown. A value that begins with a dash arrives.
- Fixed: brightness and rotation with two screens use the one that is on. Another brightness control no longer leaves the screen dark.
- Fixed: PCs: the temperature is the processor's own, and "Balanced" can be chosen with every processor driver.
- Fixed: the free storage is what programs really get. "Check keys & sound" counts on after 12 keys.

## 1.21.1
- Fixed: on the home page "List" the names ran into the clock, and on "Cards" the date and the battery lay on each other.
- Fixed: phones: Tapdeck could crash when two pages followed each other quickly.

## 1.21.0
- Fixed: the brightness slider works on GNOME again: log out and in once after this update. (The extension Soft Brightness Plus can be too old for a new GNOME: the slider moved, and the screen stayed as it was. Tapdeck dims it itself now.)
- Added: arrow keys on the home page "List": Down goes on with the next letter after the last name, ← and → go from letter to letter.
- Improved: phones: pages, panels and dialogs move at once with your finger, icons make room while you drag one, and an app's icon rises when you open it.
- Changed: each home page has its own colour, until you pick one.
- Fixed: Wi-Fi with two adapters showed the networks of both, and Disconnect could hit the wrong one.
- Fixed: Wi-Fi: a wrong or changed password is asked for again also when Tapdeck joined as root, and never over another page.
- Fixed: a fixed IP address without a DNS server left no name resolution: the router is used now.
- Fixed: a text file with one very long line froze Tapdeck, and a drive that does not answer froze the Files page.
- Fixed: files with odd bytes in their names keep them when you rename them; no Eject while something is still copied.
- Fixed: copying to drives that know no rights or dates. Text files from Windows show their umlauts and €.
- Fixed: Bluetooth headphones were announced as a keyboard. The QR code of a hidden network says that it is hidden.

## 1.20.0
- Added: find in the terminal's output (⋯ or Ctrl+Shift+F), also in what has scrolled away.
- Improved: the terminal scrolls with your finger, line by line, and rolls on after a flick. A button leads to the newest line.
- Added: swipe through less, man and nano in the terminal.
- Fixed: "Bigger text" no longer cuts long lines in the terminal, they go on in the next row.
- Fixed: phones: the on-screen keyboard has the right size after turning the phone.
- Fixed: the preview left 4 MB of sample files behind each time.

## 1.19.0
- Added: phones: System and Search have their own look in each of the new home pages, straight on the wallpaper.
- Added: phones: choose what is at the lower edge in Look & feel: a line, three buttons in Tapdeck's style, or the bar.
- Changed: all pages and the terminal take the colours of the home page you chose (with the themes Dark and Graphite).
- Added: the tools of Kali's own menu get a group "Kali". On phones, links to web pages no longer lie among the apps.
- Improved: phones: the on-screen keyboard is there at once, and Home, System and Search open faster.
- Improved: PocketTerm OS: one wallpaper for Tapdeck and Kali's desktop.

## 1.18.2
- Fixed: the lock screen that comes after the device slept switches the display on, and never asks a second time where the desktop asks itself.
- Fixed: XFCE: Alt+F2 and Alt+Tab stay off when Tapdeck restarts while it is locked.

## 1.18.1
- Fixed: safer lock screen: the desktop's command window (Alt+F2; on XFCE Alt+Tab, too) is off while it is locked, every try of a password counts, nothing that started before can open over it, no notices show on it, and it comes after the device slept (lid).
- Added: hold a picture in Files and tap "Use as wallpaper" (with Cards, List, Folders or Dots).

## 1.18.0
- Added: Look & feel → Home page shows the five home pages in pictures: tap the one you like.
- Fixed: the arrow keys reach every row of a page, also from the left side. Ctrl+Enter, PgUp and PgDn work in Search and Command forms, too.
- Fixed: Backspace held down on a finished terminal tab closes that one, not the next as well.

## 1.17.1
- Added: with the keyboard alone: Shift+Esc leaves the terminal, Ctrl+Enter opens the menu that holding opens, PgUp and PgDn scroll everywhere, arrow keys scroll text files, and ← → move the brightness and volume sliders.
- Fixed: the arrow keys no longer jump over switches, and the marked place stays after a dialog or when a page is drawn anew.
- Fixed: in Files, Enter opens what your filter found, not the folder above. Back to Search keeps the whole word.
- Improved: less heat: the terminal draws less often while a program prints on and on, and not at all behind another app.
- Fixed: Ctrl+Alt+R does nothing on the lock screen.
- Fixed: Enter on the first page of the setup wizard goes on instead of skipping it.

## 1.17.0
- Changed: on phones and with a new home page everything is rounder, and the chosen button of the bottom bar lies on a pill. On phones the time stands at the top left.

## 1.16.1
- Added: move the icons of Cards, List and Dots: hold one and drag it to its place. Held without moving, it opens its menu (first, away, usual icons and order).
- Improved: on the new home pages the quick settings follow your finger wherever you pull down. On phones all apps rise from below and go down there again.
- Improved: List: a swipe from the edge leads from a letter back to your favourites, and "more" shows all apps with that letter. Choosing a wallpaper offers only what works.
- Fixed: after choosing another home page, the arrow keys could press invisible buttons of the quick settings.
- Fixed: a new favourite comes to the home page also after you arranged the icons.

## 1.16.0
- Added: four new home pages to choose from in Look & feel: Cards shows clock, Wi-Fi, terminal and heat at a glance, List has large names and letters for the thumb, Folders lies on milky glass, Dots is black with a clock of dots. Tiles stays as it is.
- Added: a wallpaper for them, their own or one of your pictures (Look & feel).
- Added: on these home pages, swipe up for all apps and down for the quick settings. On a phone they have a dock instead of the bottom bar.
- Added: hold an app and tap "First on the home page" to arrange the icons.
- Changed: on phones and with a new home page the quick settings are bigger and rounder, with thick sliders. On phones the last notices are there, too.
- Improved: the brightness of a built-in screen changes while you drag, without a password.
- Improved: on PocketTerm OS, Shut down and Reboot "by force" ask once more, in red.

## 1.15.0
- Added: everything that runs at a glance: swipe up from the bottom bar or press Shift+Enter, then tap to go there or X to close. On GNOME also from inside other apps (after the next login).
- Improved: Tapdeck starts faster, taps answer at once, and big folders, long lists and photos no longer hold up the screen.
- Fixed: GNOME's dock no longer lies over Tapdeck, at once and also without "Stay on top".
- Fixed: the terminal no longer prints the window title as text (`]0;kali@…`) after every prompt.
- Added: Command forms ask one question at a time, with the answer already filled in. What you used before needs only one tap on Run.
- Added: a coloured bar shows whether a program is running, done, failed or stopped, with a big Stop button. A banner and a sound tell you when it ends.
- Added: Results keeps the output of your last 30 runs, without the passwords you filled in.
- Added: your own scripts in the Tapdeck folder become forms, and can ask you things while they run (`tapdeck-ui`).
- Added: when an app says that it needs other programs, Tapdeck offers to install them: tick what you want, tap Install, then start the app again with one tap. An app's page shows which recommended extras are missing.
- Added: Files and the text viewer have a magnifier to find a name or a word without a real keyboard, and questions have a Paste button.
- Changed: a tile with only one app opens that app's page at once, without a list.
- Changed: Alt+Tab no longer switches away from Tapdeck (GNOME; XFCE in on-top mode).
- Added: Update → Watch in terminal shows a running system update live. Closing the tab stops nothing.
- Added: Pi 5: the first Shut down asks once whether it shall really cut the power from now on. It shuts down whatever you answer.
- Added: plug in an SDR or a Flipper and the notice opens a fitting app, if one is installed.
- Added: programs that your own script needs, or that you type in Command forms, can be installed right there.
- Added: KDE and XFCE with "Stay on top": a small house at the right edge of an app leads back to Tapdeck.
- Improved: a terminal tab that runs something as root is green.
- Improved: after an automatic Tapdeck update the notice says when something is missing, and offers the visible install.
- Fixed: GNOME's keyboard no longer opens by itself over Tapdeck after a touch when you switched it off (after the next login).
- Improved: every page was checked in pictures, at every text size: no cut or overlapping text, plain words, switches that can be seen when off.
- Added: swipe in from the left or right edge to go back.
- Added: Ctrl with + and - makes the letters in the terminal bigger and smaller, without a flicker.
- Added: Display shows how many pictures per second the screen makes, when it has a choice.
- Added: in the terminal, Ctrl+Shift+C and Ctrl+Shift+V copy and paste, Shift+PgUp scrolls back, and Shift or Ctrl with arrows, Delete and F keys reach the program.
- Fixed: in the terminal, the line you type on stays visible above the on-screen keyboard at every text size; Kill also stops what runs in the background of the tab; text after emoji and Chinese letters stays in its column.
- Improved: search shows the best match first, and Open takes the first result in the list.
- Improved: single packages and extras are installed safely in the background: closing Tapdeck or logging out no longer stops them halfway, and the power button asks first.
- Improved: after a new kernel Tapdeck says that a reboot is needed.
- Improved: the installer shows OK only for what really worked, waits visibly while another installer is busy, and copes with a space in the home path. The uninstaller gives everything back: system keyboard, fan, panels.
- Improved: after a power cut the desktop gets its own settings back at the next login, also when Tapdeck does not start.
- Improved: every switch was checked: it shows the real state, goes back when something failed, and says what it does not do.
- Added: a switch for the mouse pointer in full screen (Look & feel).
- Fixed: the hotspot is shown only on its own Wi-Fi adapter; Sleep keeps the screen-off timer; Tapdeck updates install by themselves also with "Check automatically" off.
- Improved: safer lock screen and updates: a password is asked after a long sleep, Ctrl+Alt+R no longer opens the lock, and only Kali's own signing key is ever installed.
- Improved: less heat: nothing moves or redraws any more while the screen is off or another app is in front.
- Fixed: the lock screen could be left on GNOME with a workspace key.
- Fixed: arrow keys no longer reach the closed quick settings; sheets no longer flash before they slide in.
- Fixed: the battery of a connected keyboard or mouse is no longer shown as the device's own.
- Fixed: a second press of the power button while files are copied no longer leaves a window that can't be closed.
- Added: Tapdeck runs on phones and other upright screens: full screen by itself, texts and keys that fit, and room for camera hole and round corners.
- Added: on a phone, press the power button for screen off and lock, hold it for shut down, sleep and reboot.
- Added: on X11, Tapdeck's keyboard can type into other programs, too: a small button at the right edge opens it (Look & feel; needs `libxtst6`).
- Added: phones: swipe sideways to turn the page, a tap starts an app, short vibration, panels that move in one piece, everything fits from 411 px width on.
- Added: a small volume bar for volume keys that no desktop catches.
- Added: without a real keyboard, Tapdeck's own has a page with äöü, ß, € and accents, also on the lock screen.

## 1.14.0
New things you asked for, and two big bug hunts with about 220 bugs fixed.
- Added: Update → Packages: installed and new version of every package, with an Install button beside each. The Update page shows the commands it runs, in order; a restart comes only when it is needed (by itself, if you switch that on).
- Added: Bluetooth devices show what they are: headset, earbuds, speaker, phone, keyboard, mouse, gamepad and more.
- Added: Wi-Fi networks show their strength and a lock, files show what they are (music, film, archive, code and more).
- Added: Enter and Space on buttons have their sounds, and Backspace rattles along while you hold it.
- Changed: the System page is sorted anew: four groups of big squares.
- Changed: pages change with a clean wipe. Buttons no longer vanish or show half painted while you switch.
- Changed: the pull-down panel opens like a curtain and covers the rest of the page.
- Fixed: GNOME no longer shines through after you close the panel.
- Fixed: after the screen saver, the lock or the power window, opened apps stayed hidden behind Tapdeck.
- Fixed: nano, vim, less and htop no longer erase what was on the terminal. Frames, emoji, progress bars and scrolling in tmux, mc, apt and similar programs are drawn correctly.
- Added: scroll back, mark and copy in the terminal while a program keeps printing. Shells and apps start in your home folder.
- Fixed: closing or killing a tab also reaches programs started with sudo, and closing a tab no longer switches you to another terminal.
- Fixed: "No internet" is never shown as "Up to date" any more, and an update survives a lost connection, a logout and a closed Tapdeck.
- Fixed: a Tapdeck update that fails keeps the version you had, and no longer switches "Start Tapdeck at login" back on.
- Fixed: a copy or move that fails no longer leaves half a file that looks finished, and the original stays. Move to trash runs in the background.
- Fixed: Bluetooth pairing with a code: Tapdeck shows the code or asks for it, and explains problems properly.
- Fixed: Wi-Fi: Forget, Share and Connect work for every saved network, a wrong password is said clearly, and pages no longer show an old state.
- Fixed: Command forms: many programs show the right fields now, more passwords are hidden, nothing looks empty after a search, and the physical keyboard works everywhere.
- Fixed: the lock screen can't be closed with Alt+F4 or skipped by a restart.
- Fixed: a question that opens under your finger is no longer answered by a double tap.
- Fixed: Search opens settings and files with Enter, and the arrow keys walk through the results.
- Fixed: a question or the quick panel over the terminal or Search gets the keys, not what lies under it.
- Fixed: Power off and Reboot warn while a system update or a copy is running.
- Fixed: the installer finishes a cut-off package install by itself.

## 1.13.1
- Fixed: the update hung at "asks for your sudo password". Tapdeck itself is installed first now, you see what is being installed, and hidden questions of the system no longer stop it.

## 1.13.0
- Added: press the power button and Tapdeck asks "Shut down, Sleep or Reboot?" with "Remember my decision" (change it later under System → Power). The button also wakes the screen.
- Added: Tapdeck's own screen saver (a big clock, then the screen turns off) and lock screen with your login password. The desktop's broken one stays off while Tapdeck runs. System → Display.
- Added: hold on empty space in the terminal for Paste. Marked text shows Copy and Replace; Replace changes the line you are typing.
- Added: hold Wi-Fi or Bluetooth in the pull-down panel for a floating window to connect or switch, with "More settings".
- Added: typing sounds for the real and the on-screen keyboard, different for space, backspace, Enter and Caps Lock (Look & feel → Typing sounds).
- Added: each app shows its own icon beside its name; apps without one keep the terminal icon.
- Added: "Keep cool" (System → Monitor, on): the desktop's file indexing and animations pause while Tapdeck runs.
- Added: Command forms: any command-line program as a touch form with switches and fields, made from its own help text (Home → Command forms, or "Open as form" on an app).
- Added: PocketTerm boot picture instead of the scrolling text at start (System → Startup → Advanced, off).
- Added: on GNOME a gold pill at the bottom edge leads back to Tapdeck from any app: tap it, swipe up on it, or press the Super key.
- Changed: new touch login screen with its own keyboard, user list and restart/power off. It still asks for user and password.
- Changed: the pull-down panel is new: it slides over the page, no cut-off buttons and no black gaps.
- Fixed: Kali's top bar, dock and notifications no longer show over Tapdeck when it stays on top. The old extension did not know GNOME 51, which Kali ships now. Active after the next login.
- Fixed: the Tapdeck login screen also shows when another setting names a different one; Startup says why it doesn't show and repairs it.
- Fixed: a USB stick that the desktop does not open by itself is opened by Tapdeck.
- Fixed: the on-screen keyboard types where the cursor is, not always at the end.
- Fixed: buttons that stayed dead after a password question was closed in an unusual way.
- Fixed: Power saver did nothing on the Raspberry Pi. It now slows the processor down, also after a restart.
- Fixed: Tapdeck itself uses almost no processor time when idle, so the device stays cooler.
- Fixed: a failed system update ("dpkg returned an error code (1)") is repaired and continued by itself, also when you leave the page or Tapdeck closes.
- Fixed: closing an "Advanced" part left garbled text behind.
- Fixed: hidden marks in copied text could run a pasted command before you pressed Enter.

## 1.12.17
- Changed: while pairing, Tapdeck reminds you to confirm on the device if it asks.

## 1.12.16
- Fixed: Wi-Fi networks with umlauts or emoji in their name showed no signal strength for the connected adapter.

## 1.12.15
- Fixed: a saved Wi-Fi network whose profile has a different name (e.g. "MyNet 1") wasn't recognised, so its password was asked again; saved networks now join on the adapter you chose.

## 1.12.14
- Fixed: Wi-Fi password entry refused 5- and 13-character WEP keys.
- Changed: "Hotspot name & password" asks first when the hotspot is off, because saving starts it and stops the Wi-Fi connection.

## 1.12.13
- Fixed: Bluetooth pairing failed for phones and keyboards (no pairing agent), and devices found by a scan could vanish before Pair; pairing now runs as one session that scans, pairs, trusts and connects.
- Fixed: switching an interface back to "Automatic (DHCP)" after "Custom DNS only" left it without DNS.
- Fixed: a saved Wi-Fi network whose password changed now asks for the new password.
- Fixed: choosing another Wi-Fi adapter now refreshes the list for that adapter.
- Fixed: if switching monitor mode failed (e.g. Wi-Fi off), the adapter could stay down or ignored by NetworkManager; it is now always put back.

## 1.12.12
- Added Terminal ⋯ → Saved commands: save commands you type often and tap one to type it into the shell (it isn't run until you press Enter).

## 1.12.11
- Added System → Terminal → Keep the screen on while an app runs (off by default): the screen doesn't blank during a long scan in a terminal tab.

## 1.12.10
- Fixed: tapping a very large photo to zoom could freeze the Pi or run out of memory: full size is capped at 4096 px and kept after the first tap.
- Fixed: two terminal logs saved in the same second could overwrite each other; a tab dropped when more than 6 were open is now logged too.
- Fixed: saved terminal text kept only part of older wide lines after the terminal got narrower.
- Fixed: one big folder could keep Search from finding files elsewhere in your home folder.
- Fixed: "Open" on a plug-in notice could jump to Files seconds later even after you went elsewhere.
- Fixed: Search results jumped to the top when the file list finished loading.

## 1.12.9
- Added: when a newer Tapdeck is known, the Update page shows an "Install Tapdeck X" button right away.
- Added: the setup wizard offers "Install Tapdeck updates automatically".
- Changed: updates also install Pillow, so JPEG and WebP pictures open in the viewer.
- Changed: tapdeck --doctor also reports the terminal engine, Pillow, mpv and screenshot tools.

## 1.12.8
- Added: tap a picture in the viewer to see it at full size (drag to move), tap again to fit.

## 1.12.7
- Improved: big folders open about 4× faster in Files (the first 80 items, then "Show more").
- Improved: large photos open faster in the picture viewer.

## 1.12.6
- Fixed: since 1.12.3, programs started in a terminal tab (apps, scans) could keep running after the tab was closed, because they ignored the hang-up signal Tapdeck sends.

## 1.12.5
- Added Terminal ⋯ → Save output to a file: the whole scrollback and screen as text in Documents.
- Added System → Terminal → Save each tab's output when it closes (off by default): logs go to Documents/terminal-logs, also when Tapdeck restarts.

## 1.12.4
- Added: Search also finds files in your home folder; tap one to open it in the viewer.
- Added: the Monitor shows the battery with charging state and time left (when the battery reports it).

## 1.12.3
- Fixed: with automatic updates on, the same update was installed again every 3 hours, and installing could disturb the running Tapdeck until its restart.
- Fixed: Space on the Files page started a filter instead of pressing the marked row.
- Fixed: Tapdeck started from a Tapdeck terminal ended together with the old one.
- Fixed: Ctrl+Alt+R checks more strictly that it only ever ends Tapdeck itself.
- Fixed: tapping Move twice could start two moves; a failed move can be tried again.
- Fixed: a small leak when a terminal couldn't start (e.g. its folder was on an unplugged USB stick).

## 1.12.2
- Added System → Recent notices: the last banners with their times, in case you missed one.
- Added search in the text viewer: just type (Enter = next match, Esc clears), plus A− / A+ text size.
- Added ‹ › in the picture viewer to go through the pictures in the folder.
- Added: hotel / café Wi-Fi with a login page is detected after joining, with a Log in button (also on the Update page).
- Changed: Open on a "USB drive connected" notice goes straight to the drive's folder.
- Changed: Esc first clears a filter or search on the page, then goes back.

## 1.12.1
- Added: hold a terminal tab to rename it, kill or restart its program, or close it.
- Added: in Files, typing filters the folder (Backspace deletes, Esc clears).
- Added Update → Advanced → Install Tapdeck updates automatically (off by default): new versions install in the background, then Tapdeck offers Restart.

## 1.12.0
- Added a notice when the keyboard disconnects, pointing to the reset button on its back.
- Added Copy / Move and "Paste here" in Files (e.g. onto the USB stick); nothing is ever overwritten.
- Added low-battery warnings at 15 % and 5 % (with Power off).
- Added Restart Tapdeck in quick settings, and System → Keyboard shortcuts.
- Changed: only one Tapdeck runs at a time; a new start replaces an older one.
- Changed: Ctrl+Alt+R only ever ends Tapdeck itself (never another program), and works from any folder; KDE gets a real global shortcut.
- Fixed: the terminal starts shells in a safer way that can't get stuck before the shell starts.
- Fixed: the text viewer could keep scrolling and marking by itself after a drag slid off its edge.
- Fixed: tap sounds stayed off for good if the sound server wasn't ready at start; they now try again.
- Fixed: a terminal marking is cleared when you switch tabs; the terminal log can't grow past 1 MB.
- Improved: a damaged settings file falls back to a backup instead of resetting everything.

## 1.11.6
- Changed: Check keys & sound lists the keyboards the system sees, and points to the reset button on the back of the PocketTerm keyboard when none is detected.

## 1.11.5
- Added System → Check keys & sound: shows live whether Tapdeck receives your key presses and where they go, what the terminal is doing, and tests every sound player with its exact error.
- Fixed: the terminal can no longer freeze Tapdeck: keys are sent to the shell in the background, and output the terminal engine can't show is skipped (and logged) instead of stopping the terminal.
- Fixed: tap sounds use a sound player that really works on this system (checked once), instead of the first one found.

## 1.11.4
- Added Ctrl+Alt+R: restarts Tapdeck, even when it hangs (a desktop shortcut, so it works while Tapdeck is frozen). Tapdeck also restarts by itself if its window stops responding for 30 s.
- Fixed: typing in the terminal could stop working because the keyboard focus moved to the desktop: tapping the terminal now always takes the keyboard back, and on-top mode no longer moves the focus away.
- Fixed: marking text by touch in the terminal: holding marks the whole word under your finger (a small wobble no longer cancels it), dragging grows the marking, then tap Copy.

## 1.11.3
- Added copying in the Tapdeck terminal: hold on the text, drag to mark, tap Copy (a normal drag still scrolls).

## 1.11.2
- Added copying in the text viewer: hold on the text to mark a word, drag to mark more, then tap Copy.

## 1.11.1
- Fixed: a song or video kept playing after you left the file viewer.
- Improved: the terminal is now also tested with a real shell on Linux, so a problem like the typing bug is caught before a release.

## 1.11.0
- Fixed: typing in the Tapdeck terminal did nothing and opened Search instead. A wrong check inside the terminal crashed on every key in a real shell; keys now always stay in the terminal.
- Added a file viewer: tap a text file, picture, song or video in Files to see or play it inside Tapdeck (hold for the menu).
- Changed: while an app you opened is in front, typing never jumps to Search.

## 1.10.10
- Fixed: the Tapdeck terminal works right after the update: Tapdeck now ships its terminal engine (pyte), so it no longer depends on a system package that updates could not install. Typing goes to the shell instead of Search.
- Added "Block the desktop's edge swipes" (System → Startup → Advanced): pulling down from the top opens Tapdeck's panel, not the desktop bar (GNOME: a small extension, active after logging in again; KDE: the top screen edge).
- Fixed: in on-top mode Tapdeck takes the focus back within a moment when the desktop grabs it, so the desktop bar disappears again.
- Fixed: the search keyboard could look cut off while the page slid in; it now appears once the page stands still.

## 1.10.9
- Fixed: typing in the Tapdeck terminal could open Search instead (and Backspace could go back): on the Terminal page every key now goes to the shell.
- Fixed: when Tapdeck takes the focus back, it returns to the terminal or text field you were in.

## 1.10.8
- Fixed: the desktop's top bar could show over Tapdeck: full screen is put back again (broken in 1.10.6), and in on-top mode Tapdeck takes the focus back after ~3 s, which hides the bar (not while an app you opened is in front).
- Changed: Wi-Fi join failures are explained in plain words (out of range, Wi-Fi off, no IP address, no answer, adapter busy).

## 1.10.7
- Changed: a failed system update says what went wrong in plain words (no internet, another installer running, interrupted install, storage full, wrong clock, expired signing key, mirror busy), with a button that fixes it where possible.

## 1.10.6
- Changed: a failed screenshot shows the whole reason, with a button to install the missing tool.
- Changed: the Update page's "No internet connection" card shows the crossed-out Wi-Fi icon.
- Improved: closing Tapdeck stops every pending timer.

## 1.10.5
- Fixed: Screenshot said "no suitable tool found": it now also uses the desktop's own screenshot service (GNOME/KDE Wayland; GNOME may ask once to allow it), and updates install the right screenshot tool.
- Fixed: Wi-Fi plug-in notices show "monitor mode: yes/no" again.
- Fixed: after Back, the marked tile is the one you tapped, even in a scrolled list.
- Fixed: a fan profile is no longer added to the end of the last config.txt line.
- Fixed: the volume chime stays silent when sounds are off.
- Fixed: the fan buttons go back to the real profile when the change fails or is cancelled.
- Fixed: plugging something in no longer closes a dialog you just opened.
- Improved: "Try again" after a failed install retries the install; the download is removed after installing.

## 1.10.4
- Added a brightness control chooser in Display → Advanced (Automatic, Soft Brightness Plus, backlight, xrandr, KDE, DDC/CI) for screens where the automatic pick has no effect.

## 1.10.3
- Added "What's new" and "Setup wizard" buttons on System → About.
- Added Fan, Setup wizard, Tap sounds and What's new to Search.
- Changed: the Monitor's Temperature card shows the fan speed.
- Improved: "What's new" lines end on a whole word.

## 1.10.2
- Fixed: a fast tap on the search keyboard while the page changed could crash that screen.
- Changed: the Display page names the brightness method in use (Soft Brightness Plus, backlight, …).

## 1.10.1
- Fixed: "What's new" did not appear when updating from 1.9.
- Fixed: the colour dots in the setup wizard sat on a darker strip.
- Improved: the fan profile keeps a backup of config.txt the first time.

## 1.10.0
- Added a setup wizard for new users (look, sounds, keyboard, startup) with Skip wizard; updates never show it.
- Added "What's new" after an update: a short list like this one, tap to close.
- Added fan controls on the Monitor page: speed, plus Automatic / Quiet / Cool / Full speed.
- Added brightness support for the GNOME extension Soft Brightness Plus: the slider now moves it.
- Added sounds for Enter and the arrow keys, and a chime while you change the volume.
- Added ↑ on the top row to open quick settings, ↓ to close them.
- Changed: clear messages when the update check fails (no internet, DNS, timeout, blocked, clock wrong), with a crossed-out Wi-Fi icon and an Open Wi-Fi button.
- Changed: each category has its own icon (Settings, System tools, System, Utilities, Other).
- Changed: removed "Install missing Tapdeck parts": the update installs them itself.
- Improved: quick settings slide smoothly (they fill in after the slide).
- Improved: the nav bar no longer redraws on every tap; Terminal is highlighted when open.
- Improved: pages slide in from the side of the nav button you tap; after Back the tile you came from stays marked.
- Improved: plug-in notices wait for the device to settle, combine several devices, and ignore renames (wlan0 → wlan0mon).
- Fixed: vim and nano drew in the wrong place in the Tapdeck terminal.
- Fixed: pasting into a password prompt added stray characters.
- Fixed: Kill now also stops the program running in a shell tab, and the tab stays.
- Fixed: tabs 5 and 6 in the terminal could not be reached.
- Fixed: the keyboard and login-screen switches now flip back when the change fails or is cancelled.
- Fixed: the update count on the home tile could stay after everything was updated.

## 1.9.0
- **Quick settings follow your finger**: drag down from the status bar and the panel moves with it; let go past a third (or flick) to open, otherwise it slides back. A tap still opens it.
- **Update page: "No internet connection"** card with an Open Wi-Fi button instead of "Ready to update" when offline.
- **Check automatically** (Update → Advanced, on by default): every 3 hours a notice when a new Tapdeck version or system updates are available (no password needed).
- **Tapdeck login screen** (opt-in, untested on a device yet): an SDDM theme in Tapdeck's look, still asks for user and password. System → Startup → Advanced, or `./install.sh --login-theme`. Undo: switch it off, or `sudo rm /etc/sddm.conf.d/zz-tapdeck-theme.conf`.
- Fixed: parts of the screen could stay blank after a dialog closed until touched; Tapdeck now repaints right away.

## 1.8.0
- **Plug-in notices**: a banner tells you when a Wi-Fi adapter (with monitor-mode support yes/no), Bluetooth adapter, USB drive, SDR (RTL-SDR, HackRF, Airspy, LimeSDR, PlutoSDR, bladeRF, SDRplay), Flipper Zero, Ubertooth, GPS or serial adapter is connected or removed, with a button to the matching page. Reads /sys every 2 s, no extra packages.

## 1.7.3
- Fixed: Tapdeck updates went to the desktop's terminal when *Apps open in* was set to it, so the Restart prompt never came; updates now always run in the Tapdeck terminal.
- Fixed: in the terminal, NumLock counted as Alt on Windows (preview), adding Esc to every key. Alt is now read per platform.

## 1.7.2
- **System on-screen keyboard on/off** switch in Look & feel. Turning it back on restores exactly the keyboard Tapdeck turned off (GNOME, KDE/Maliit, onboard, squeekboard).
- Terminal top bar: **Root** (a shell becomes root with `sudo -i`, the password is asked in the terminal; an app reopens with sudo in a new tab) and **Kill** (asks, then force-stops everything in that tab).
- Terminal ⋯: Paste and Copy visible text. zsh-syntax-highlighting installed when zsh is present.

## 1.7.1
- Root marker also works with Kali's zsh prompt (`┌──(root㉿kali)`), not only `root@host`.
- Tests for `exit` closing the tab and for both root prompts.

## 1.7.0
- **Terminal look**: concept #1 "Graphite Gold" (grey background, yellow text; recognized commands blue, unknown red, underlined), smoother drawing (only changed rows).
- **`exit` closes the tab** (and the terminal page when it was the last one). **Root sessions** show `root` in green and a `#` on the tab.
- **Tap sounds**: a soft synthesized click on every tap (Look & feel → Tap sound: off / soft / medium / loud).
- **Performance modes** in quick settings: Power saver / Balanced / Performance (power-profiles-daemon, or the CPU governor).
- **System on-screen keyboard**: on first start Tapdeck asks once whether to turn off GNOME's / KDE's / onboard / squeekboard (Tapdeck has its own).
- **Brightness** also via DDC/CI (`ddcutil`) and KDE Wayland (`kscreen-doctor`).
- **Power → Advanced → Really power off (Pi 5)**: sets the firmware so shutdown cuts power instead of halting and waking up again.

## 1.6.0
- **Tapdeck terminal**: a built-in terminal page (pty + pyte: colours, full-screen apps like htop/nano, scrollback by dragging). Session tabs, touch key row (Esc, Tab, Ctrl, Alt, arrows), on-screen keyboard, Restart/Close when a program ends. Terminal apps from the menu open here; graphical apps start directly. ⋯ → open the session in the desktop's normal terminal. The nav-bar Terminal button opens it.
- **Tapdeck updates run in the Tapdeck terminal**, showing every `[ OK ]` / `[FAIL]` check; sudo can ask for the password there.
- **Installer installs everything automatically** (only what's missing): Tk, the DejaVu font, the terminal, Wi-Fi/Bluetooth/brightness/eject/audio/power-profile helpers. Green `[ OK ]`, red `[FAIL]`, white brackets, green `[ SUCCESS ]` at the end. Puts a **Tapdeck icon on the Desktop**.
- Update page: **Install missing Tapdeck parts** when something is missing (for installs from older versions).
- **Mouse pointer hidden** while full screen. **Full screen comes back by itself** if a swipe or the window manager drops it. **Battery** (icon + %) in the right corner of the status bar when the system reports one.
- Tapdeck Link (PC screen sharing) removed: a plain USB cable can't work on the PocketTerm (its USB-C port is used).

## 1.5.0
- **Tapdeck Link**: a PC app (`TapdeckLink.bat` / `link/tapdeck_link.py`, pure Python + Tk) that finds PocketTerms on the network, shows the screen live and controls it with mouse, wheel and keyboard, with screenshots. Built-in VNC client (RFB 3.8, VNC password auth with its own DES, raw + CopyRect), tested against a fake server and the DES reference vector.
- **Share screen** page on the PocketTerm (System → Share screen): x11vnc with a fresh password per share (0600 file, not on a command line), discovery beacon, watch-only option, one-tap x11vnc install.
- Why not USB: documented (the PocketTerm runs the Pi 5's only device-capable port in host mode).

## 1.4.1
- **Login keeps its password.** "Open Tapdeck after login" (System → Startup) and `install.sh --boot` now only start Tapdeck after you log in and keep it on top; they no longer turn on automatic login. Automatic login is an opt-in under Startup → Advanced, off by default, with a warning.
- Autostart entry waits until the desktop is ready (KDE phase 2 after the panel, GNOME 3 s delay). Verified on Linux with GLib's launcher for both the installer entry and the in-app switch.
- Test for on-top mode stepping aside for opened apps and coming back.

## 1.4.0
- **Check for new Tapdeck updates** (Update page): finds the newest GitHub release, shows its notes, installs it and restarts. Uses `gh` when logged in, or a GitHub token (Update → Advanced) while the repository is private.
- **Startup** page (System): **Boot straight into Tapdeck** = start at login + log in automatically at boot (SDDM, LightDM or GDM) + **stay on top of everything**. Tapdeck steps aside while an app you opened is in front and comes back after.
- `install.sh` now starts Tapdeck at login by default (`--no-autostart` to skip); `install.sh --boot` also sets automatic login and on-top mode.
- Clearer Update page: **Update now** runs apt update itself; **Only check** just lists what would change.

## 1.3.0
New
- **Quick settings**: tap the status bar for Wi-Fi and Bluetooth toggles, brightness, volume and mute, shortcuts and a screenshot button.
- **Advanced drawers** on Wi-Fi, Bluetooth, Update, Monitor, Display, Files, Look & feel and every app page; pages stay simple until you open them.
- **Wi-Fi**: hotspot switch, channel and band, network details, MAC, driver, country, random MAC, auto-connect, DHCP / static IP / custom DNS, saved password, saved networks list, connection test, **share by QR code** (built-in encoder).
- **Bluetooth**: visible-to-others and pairing switches, adapter rename, device details with battery level and trust.
- **Update**: check for updates (with old → new versions), full or safe upgrade, autoremove and clean switches, repair interrupted installs, restart-needed banner.
- **Monitor** tile: live CPU, temperature, memory and storage graphs, Pi throttling warnings, per-core load, network rate, top processes with End.
- **Display**: brightness, keep screen on, rotation with an automatic turn-back, screen-off timer.
- **Files** tile: touch file browser with places, open, edit in nano, rename, trash (restorable), hidden files, sorting, new folder, terminal here, safe USB eject.
- **Favourites** and recent apps; hold an app for its menu. Hold a home tile to move or hide it.
- **App page Advanced**: open with arguments, run as root, keep terminal open.
- **Search** finds settings and actions too (hotspot, rotate, dns, eject, …).
- **Physical keyboard**: arrow keys, Tab, Enter, Backspace.
- Power: lock screen and log out. System: start Tapdeck at login. Welcome tour; reset all settings.
- `install.sh --extras` installs missing optional helpers. `docs/DEVICE-TEST.md` checklist for the PocketTerm.

Fixed
- "can't delete Tcl command" errors when a tap rebuilt the screen (timers now live on the root window).
- Mouse-wheel handlers leaked on every page.
- Long lists (600 menu entries) took 1.7 s to open; now 80 ms to first paint, the rest fills in.
- Search redraw after leaving the page; duplicate sliders in quick settings.
- Worker threads touching a closed window on quit; settings path fixed at import time.
- From an independent code review: the sudo password could reach a root script as the Wi-Fi/hotspot password when sudo had a cached ticket (now `sudo -k`, `IFS= read`); tools ran translated, so "aktiviert" read as Wi-Fi off on German systems (now `C.UTF-8`); a failed monitor-mode switch left the adapter down (now restored by a trap); password dialog double taps and Cancel during the check; `nmcli -g` escapes in passwords and QR codes; unbalanced quotes made the terminal vanish (now reported); "Forget sudo password" also drops sudo's ticket; eject, slide and monitor-loop races; status bar no longer triggers Wi-Fi rescans; autostart Exec quoting; power actions fall back to sudo when polkit refuses.

## 1.1.0
- Wi-Fi page (status, monitor mode, networks, password keyboard), Bluetooth page, terminal-free system update, in-app sudo password, switches, animations, preview mode.

## 1.0.0
- BIG-6 tile launcher: A–Z lists from the desktop menu, apps open in a terminal that ends them when closed, nav bar, search with on-screen keyboard, System menu with look & feel, terminal choice, PocketTerm35 setup wrapper, power.
