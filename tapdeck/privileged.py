"""Run commands as root in the background, without a terminal.

The sudo password is typed into Tapdeck once, checked with `sudo -v`, and kept in memory
for this session only (never written to disk). It is handed to sudo on stdin (`sudo -S`).
"""
import os
import re
import subprocess
import threading

AUTH_ERRORS = ("not authorized", "insufficient privileges", "permission denied", "operation not permitted",
               "not permitted", "access denied")


REJECTED = re.compile(r"^sudo: .*incorrect password attempt")


def _is_root():
    return hasattr(os, "geteuid") and os.geteuid() == 0


class Root:
    def __init__(self, tk_root):
        self.tk = tk_root
        self.password = None

    # ------------------------------------------------------------ password state
    def needs_password(self):
        if _is_root() or self.password is not None:
            return False
        try:
            return subprocess.run(["sudo", "-n", "true"], capture_output=True, timeout=5).returncode != 0
        except (OSError, subprocess.TimeoutExpired):
            return True

    def check_password(self, pw, done):
        """Calls done(ok) on the Tk thread."""
        def work():
            try:
                r = subprocess.run(["sudo", "-S", "-k", "-p", "", "-v"], input=pw + "\n",
                                   capture_output=True, text=True, timeout=15)
                ok = r.returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                ok = False
            if ok:
                self.password = pw
            _safe_after(self.tk, done, ok)
        threading.Thread(target=work, daemon=True).start()

    def forget(self):
        self.password = None
        try:   # also drop sudo's cached ticket, so nothing keeps running as root without asking
            subprocess.run(["sudo", "-k"], capture_output=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass

    # ------------------------------------------------------------ running
    def _argv(self, script):
        if _is_root():
            return ["bash", "-c", script], None
        if self.password is None:
            return ["sudo", "-n", "--", "bash", "-c", script], None
        # -k: ignore sudo's cached ticket so sudo ALWAYS reads the password line from stdin.
        # Without it a cached ticket skips the prompt and the password line would reach the
        # script's own stdin (where `read` expects e.g. a Wi-Fi password).
        return ["sudo", "-S", "-k", "-p", "", "--", "bash", "-c", script], self.password + "\n"

    def run(self, script, on_line=None, on_done=None, env=None, stdin_text=None):
        """Run `script` (bash) as root. on_line(text) for each output line, on_done(rc, output).
        stdin_text reaches the script's stdin (after sudo has read the password line), so
        secrets can be passed with `read -r VAR` instead of on a command line."""
        argv, stdin = self._argv(script)
        used = self.password if stdin else None
        if stdin_text:
            stdin = (stdin or "") + stdin_text
        full_env = dict(os.environ, **PARSE_ENV, **(env or {}))

        def work():
            lines = []
            try:
                proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, bufsize=1, env=full_env,
                                        errors="replace", encoding="utf-8")
                if stdin:
                    proc.stdin.write(stdin)
                proc.stdin.close()
                for line in proc.stdout:
                    line = line.rstrip("\n")
                    lines.append(line)
                    if on_line:
                        _safe_after(self.tk, on_line, line)
                rc = proc.wait()
            except OSError as exc:
                lines.append(str(exc))
                rc = 127
            if used is not None and rc == 1 and any(REJECTED.match(line) for line in lines):
                if self.password == used:
                    self.password = None            # it was changed: ask again next time
                lines = ["Your password was changed. Try again, Tapdeck asks for the new one."]
            if on_done:
                _safe_after(self.tk, on_done, rc, "\n".join(lines))
        threading.Thread(target=work, daemon=True).start()


def _safe_after(tk_root, fn, *args):
    try:
        tk_root.after(0, fn, *args)
    except Exception:   # window already closed
        pass


# Tools must print untranslated messages for the parsers (e.g. nmcli says "aktiviert" on a
# German system). C.UTF-8 keeps English text but still passes UTF-8 names (SSIDs, files).
PARSE_ENV = {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "LANGUAGE": ""}


def run_user(argv, timeout=20):
    """Run a command as the user. Returns (rc, output)."""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, errors="replace",
                           encoding="utf-8", env=dict(os.environ, **PARSE_ENV))
        return r.returncode, (r.stdout + r.stderr).strip()
    except FileNotFoundError:
        return 127, f"{argv[0]} is not installed"
    except subprocess.TimeoutExpired:
        return 124, f"{argv[0]} timed out"
    except OSError as exc:
        return 126, str(exc)


def looks_like_auth_error(text):
    t = text.lower()
    return any(e in t for e in AUTH_ERRORS)
