"""Open commands in a terminal window on KDE Plasma, GNOME, XFCE and others.

Each launch writes a small script and runs it as the terminal's command. The app is
the terminal's foreground job, so closing the terminal window hangs it up and it exits.
"""
import os
import shlex
import shutil
import subprocess
import time

# terminal -> argv prefix; the script path is appended
TERMINALS = {
    "konsole": ["konsole", "-e"],
    "gnome-terminal": ["gnome-terminal", "--"],
    "ptyxis": ["ptyxis", "--new-window", "-x"],
    "kgx": ["kgx", "--"],
    "xfce4-terminal": ["xfce4-terminal", "-x"],
    "qterminal": ["qterminal", "-e"],
    "mate-terminal": ["mate-terminal", "-x"],
    "lxterminal": ["lxterminal", "-e"],
    "terminator": ["terminator", "-x"],
    "tilix": ["tilix", "-e"],
    "alacritty": ["alacritty", "-e"],
    "kitty": ["kitty"],
    "foot": ["foot"],
    "wezterm": ["wezterm", "start", "--"],
    "x-terminal-emulator": ["x-terminal-emulator", "-e"],
    "xterm": ["xterm", "-e"],
}

DESKTOP_PREFS = {
    "KDE": ["konsole", "qterminal"],
    "GNOME": ["ptyxis", "kgx", "gnome-terminal"],
    "XFCE": ["xfce4-terminal", "qterminal"],
    "MATE": ["mate-terminal"],
    "LXQT": ["qterminal"],
    "LXDE": ["lxterminal"],
}
FALLBACK = ["x-terminal-emulator", "qterminal", "konsole", "xfce4-terminal", "gnome-terminal",
            "ptyxis", "kgx", "mate-terminal", "lxterminal", "terminator", "tilix",
            "alacritty", "kitty", "foot", "wezterm", "xterm"]

HOLD_MODES = ("auto", "close", "wait")

# called after anything was launched (Tapdeck steps aside in on-top mode)
LAUNCH_HOOKS = []


def notify_launch():
    for fn in list(LAUNCH_HOOKS):
        try:
            fn()
        except Exception:
            pass


RUN_DIR = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or os.path.expanduser("~/.cache"), "tapdeck")


def home_folder():
    """Where programs start. Tapdeck itself runs in its program folder: files a program saves must not land
    there (an update or uninstall would delete them). None when there is no home folder."""
    home = os.path.expanduser("~")
    return home if os.path.isdir(home) else None


def installed_terminals():
    return [t for t in TERMINALS if shutil.which(t)]


def pick_terminal(preferred="auto"):
    if preferred and preferred != "auto" and shutil.which(preferred):
        return preferred
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
    order = []
    for d in desktop:
        order += DESKTOP_PREFS.get(d, [])
    for t in order + FALLBACK:
        if shutil.which(t):
            return t
    return None


def build_script(title, command, hold="auto"):
    """Shell script that runs `command` in the terminal and handles how it ends.

    hold: auto  = close on a clean exit, wait if it failed or ended within 3 s
                  (so an error or a usage message stays readable)
          close = always close when the app ends
          wait  = always wait for Enter
    """
    q_title = shlex.quote(title)
    lines = [
        "#!/usr/bin/env bash",
        # first, not last: a command with `exec` or a closed window never gets to the end (bash keeps the
        # open file, so it can go already)
        'rm -f -- "$0"',
        # home, also in a terminal that is running already and opens the window in a folder of its own
        "cd 2>/dev/null",
        f"printf '\\033]0;%s\\007' {q_title}",
        "start=$SECONDS",
        command,
        "rc=$?",
    ]
    msg = 'echo; printf "[tapdeck] %s ended (exit %s). Press Enter to close." ' + q_title + ' "$rc"; read -r _'
    if hold == "wait":
        lines.append(msg)
    elif hold == "auto":
        lines.append(f'if [ "$rc" -ne 0 ] || [ $((SECONDS-start)) -lt 3 ]; then {msg}; fi')
    return "\n".join(lines) + "\n"


def syntax_error(command):
    """bash's own syntax check, so an unbalanced quote (e.g. typed arguments like don't)
    is reported instead of the terminal flashing shut. None when fine or bash is missing."""
    if not shutil.which("bash"):
        return None
    try:
        r = subprocess.run(["bash", "-n", "-c", command], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode == 0:
        return None
    msg = (r.stderr or "").strip().splitlines()
    return msg[-1].split(": ", 1)[-1] if msg else "syntax error"


def write_script(title, command, hold="auto"):
    os.makedirs(RUN_DIR, mode=0o700, exist_ok=True)
    safe = "".join(c if c.isalnum() else "-" for c in title)[:40] or "app"
    path = os.path.join(RUN_DIR, f"{safe}-{int(time.time() * 1000)}.sh")
    with open(path, "w", encoding="utf-8", errors="surrogateescape") as fh:        # (a file name from an old stick)
        fh.write(build_script(title, command, hold))
    os.chmod(path, 0o700)
    return path


def open_in_terminal(title, command, preferred="auto", hold="auto"):
    """Returns (ok, message)."""
    term = pick_terminal(preferred)
    if not term:
        return False, "No terminal found. Install konsole, gnome-terminal, xfce4-terminal or xterm."
    err = syntax_error(command)
    if err:
        return False, "The command has a quoting mistake: " + err
    script = write_script(title, command, hold)
    argv = TERMINALS[term] + [script]
    try:
        subprocess.Popen(argv, start_new_session=True, cwd=home_folder(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        return False, f"Could not start {term}: {exc}"
    notify_launch()
    return True, f"Opened in {term}"


def open_shell(preferred="auto"):
    return open_in_terminal("Terminal", 'exec "${SHELL:-bash}" -l', preferred, hold="close")


def run_detached(argv):
    """Start a program without a terminal (apps with a window of their own)."""
    try:
        subprocess.Popen(argv, start_new_session=True, cwd=home_folder(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False
