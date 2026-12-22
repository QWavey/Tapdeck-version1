"""Boot picture (Plymouth theme) instead of the text that scrolls by while the PocketTerm starts.

It changes the kernel's command line, one wrong character there and the device does not start. So: only
words are added or taken away, the line is checked before it is written, and a backup stays beside it.
"""
import os
import shlex

THEME = "/usr/share/plymouth/themes/tapdeck"
WORDS = "quiet splash plymouth.ignore-serial-consoles vt.global_cursor_default=0"
CMDLINES = ("/boot/firmware/cmdline.txt", "/boot/cmdline.txt")
EXTRA = "/etc/default/raspi-extra-cmdline"       # Debian and Kali write cmdline.txt anew with each kernel: from here


def source():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(here, "data", "plymouth-tapdeck")


def cmdline_file(root=""):
    return next((c for c in CMDLINES if os.path.isfile(root + c)), None)


def available():
    """Only on devices that start through the Raspberry Pi firmware."""
    return cmdline_file() is not None


def on():
    try:
        with open("/etc/plymouth/plymouthd.conf", encoding="utf-8", errors="replace") as fh:
            theme = any(line.strip() == "Theme=tapdeck" for line in fh)
        with open(cmdline_file() or "", encoding="utf-8", errors="replace") as fh:
            return theme and "splash" in fh.read().split()
    except OSError:
        return False


# $1 = file, $2 = add | remove. Keeps every other word and their order.
EDIT = r'''
edit_words() {
  f="$1"; new="$f.tapdeck-new"
  awk -v words="$WORDS" -v how="$2" '
    BEGIN { n = split(words, w, " "); for (i = 1; i <= n; i++) ours[w[i]] = 1 }
    NF && !line { line = 1; out = ""
      for (i = 1; i <= NF; i++) if (!($i in ours)) out = out (out == "" ? "" : " ") $i
      if (how == "add") for (i = 1; i <= n; i++) out = out (out == "" ? "" : " ") w[i]
      print out; next }
    NF { print }
    END { if (!line && how == "add") print words }' "$f" > "$new" || { rm -f "$new"; return 1; }
}
'''


def enable_script(src=None, root=""):
    """Root script. `root` is only for tests."""
    q = shlex.quote
    return f'''set -e
R={q(root)}; WORDS={q(WORDS)}
C=""; for f in {" ".join(CMDLINES)}; do [ -f "$R$f" ] && {{ C="$R$f"; break; }}; done
[ -n "$C" ] || {{ echo "no cmdline.txt found: this needs a Raspberry Pi"; exit 1; }}
[ "$(grep -c . "$C")" = 1 ] || {{ echo "$C has more than one line: not touched"; exit 1; }}
if [ -z "$R" ] && ! command -v plymouth-set-default-theme >/dev/null; then
  DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=60 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold install -y plymouth </dev/null || {{ echo "Plymouth could not be installed"; exit 1; }}
fi
mkdir -p "$R{THEME}"
cp {q((src or source()))}/* "$R{THEME}/"
chmod 755 "$R{THEME}"; chmod 644 "$R{THEME}"/*
{EDIT}
edit_words "$C" add
# written only when nothing else in it changed
was=$(tr -s ' \\n' '\\n\\n' < "$C" | grep -vxF -e "$(printf '%s\\n' $WORDS)" | tr '\\n' ' ')
now=$(tr -s ' \\n' '\\n\\n' < "$C.tapdeck-new" | grep -vxF -e "$(printf '%s\\n' $WORDS)" | tr '\\n' ' ')
[ -n "$now" ] && [ "$was" = "$now" ] && [ "$(grep -c . "$C.tapdeck-new")" = 1 ] || {{ rm -f "$C.tapdeck-new"; echo "check failed, nothing changed"; exit 1; }}
[ -e "$C.tapdeck-backup" ] || cp "$C" "$C.tapdeck-backup"
mv -f "$C.tapdeck-new" "$C"; sync
E="$R{EXTRA}"; mkdir -p "$(dirname "$E")"; [ -e "$E" ] || : > "$E"
edit_words "$E" add && cat "$E.tapdeck-new" > "$E"; rm -f "$E.tapdeck-new"
if [ -z "$R" ]; then
  old=$(plymouth-set-default-theme 2>/dev/null || true)
  [ "$old" = tapdeck ] || printf '%s\\n' "$old" > {THEME}/before
  plymouth-set-default-theme tapdeck
  # also right at the start, when the small start system has room to be written again
  if command -v update-initramfs >/dev/null; then
    free=$(df -Pk "$(dirname "$C")" | awk 'NR==2 {{print $4}}')
    if [ "${{free:-0}}" -gt 120000 ]; then update-initramfs -u || echo "the picture shows a little later (update-initramfs failed)"
    else echo "the picture shows a little later (boot partition nearly full)"; fi
  fi
fi
exit 0'''


def disable_script(root=""):
    q = shlex.quote
    return f'''R={q(root)}; WORDS={q(WORDS)}
{EDIT}
for f in {" ".join(CMDLINES)}; do
  C="$R$f"; [ -f "$C" ] || continue
  edit_words "$C" remove && [ -s "$C.tapdeck-new" ] && mv -f "$C.tapdeck-new" "$C"; rm -f "$C.tapdeck-new"; sync; break
done
E="$R{EXTRA}"
if [ -f "$E" ]; then edit_words "$E" remove && cat "$E.tapdeck-new" > "$E"; rm -f "$E.tapdeck-new"; grep -q . "$E" || rm -f "$E"; fi
if [ -z "$R" ] && command -v plymouth-set-default-theme >/dev/null; then
  old=$(cat {THEME}/before 2>/dev/null)
  [ -n "$old" ] && [ -d "/usr/share/plymouth/themes/$old" ] && plymouth-set-default-theme "$old" || plymouth-set-default-theme -r
  rm -rf {THEME}
  command -v update-initramfs >/dev/null && update-initramfs -u
fi
exit 0'''
