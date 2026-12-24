"""tapdeck-ui: lets a shell script ask with Tapdeck's touch dialogs while it runs in Tapdeck's terminal.

    NAME=$(tapdeck-ui ask-text "What is your name?" "Kali") || exit 1
    N=$(tapdeck-ui ask-number "How many?" 10)
    COLOUR=$(tapdeck-ui pick "Which one?" red green blue)
    tapdeck-ui confirm "Delete the old copies?" && rm old-*
    tapdeck-ui alert "The backup is finished"
    tapdeck-ui log "copying pictures"          (shown in the coloured bar while the script runs)
    tapdeck-ui show /home/kali/picture.png     (opens a file in Tapdeck's viewer; from every program, not only in Tapdeck's terminal)

The answer is printed. Exit code 0 = answered / yes, 1 = cancelled / no, 2 = wrong use.
pick takes up to 199 choices. Outside of Tapdeck the same questions are asked as plain text in the terminal."""
import json
import os
import sys

LIMIT = 64 * 1024                  # bytes of one message
KINDS = {"ask-text": (1, 2), "ask-number": (1, 2), "pick": (2, 200), "confirm": (1, 1), "alert": (1, 1), "log": (1, 1), "show": (1, 1)}


def socket_paths():
    """Where a running Tapdeck listens. (sudo clears the environment: then the folder of who called it.)"""
    dirs = [os.environ.get("XDG_RUNTIME_DIR")]
    uid = os.environ.get("SUDO_UID") or (str(os.getuid()) if hasattr(os, "getuid") else "")
    if uid.isdigit():
        dirs.append(f"/run/user/{uid}")
    return [os.path.join(d, "tapdeck-ui.sock") for d in dict.fromkeys(dirs) if d]


def request(argv):
    """The question as a dict, or None when the command is used wrongly."""
    kind, args = (argv[0], argv[1:]) if argv else ("", [])
    if kind not in KINDS or not KINDS[kind][0] <= len(args) <= KINDS[kind][1]:
        return None
    req = {"kind": kind, "text": args[0]}
    if kind == "pick":
        req["choices"] = args[1:]
    elif len(args) > 1:
        req["default"] = args[1]
    return req


def connect():
    import socket
    if not hasattr(socket, "AF_UNIX"):
        return None
    for path in socket_paths():
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.connect(path)
            return s
        except OSError:
            s.close()
    return None


def exchange(sock, req):
    """Send the question, wait for the answer. None: Tapdeck does not want it (or went away)."""
    try:
        sock.sendall(json.dumps(req).encode("utf-8") + b"\n")
        got = b""
        while not got.endswith(b"\n") and len(got) < LIMIT:
            data = sock.recv(4096)
            if not data:
                return None
            got += data
        res = json.loads(got)
        return res if isinstance(res, dict) and "ok" in res else None
    except (OSError, ValueError):
        return None
    finally:
        sock.close()


def plain(req, ask=input, out=sys.stderr):
    """The same question as text in the terminal. (On stderr: stdout is the answer.)"""
    kind, text, default = req["kind"], req["text"], req.get("default", "")

    def say(line, end="\n"):
        out.write(line + end)
        out.flush()
    try:
        if kind == "show":
            say("Tapdeck can't show this now: " + text)
            return {"ok": False}
        if kind == "log":
            say(text)
            return {"ok": True}
        if kind == "alert":
            say(text + "  [Enter] ", "")
            ask()
            return {"ok": True}
        if kind == "confirm":
            say(text + " [y/N] ", "")
            return {"ok": ask().strip().lower() in ("y", "yes", "j", "ja")}
        if kind == "pick":
            say(text)
            for i, c in enumerate(req["choices"], 1):
                say(f"  {i}) {c}")
            while True:
                say(f"Number (1-{len(req['choices'])}), empty = cancel: ", "")
                got = ask().strip()
                if not got:
                    return {"ok": False}
                if got.isdigit() and 1 <= int(got) <= len(req["choices"]):
                    return {"ok": True, "value": req["choices"][int(got) - 1]}
        while True:
            say(text + (f" [{default}]" if default else "") + ": ", "")
            got = ask().strip() or default
            if kind == "ask-text" or is_number(got):
                return {"ok": True, "value": got}
            say("That is not a number.")
    except (EOFError, KeyboardInterrupt):
        say("")
        return {"ok": False}


def is_number(text):
    try:
        float(text)
    except ValueError:
        return False
    return text.strip().lower().lstrip("+-")[:3] not in ("nan", "inf")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    req = request(argv)
    if req is None and argv[:1] == ["pick"] and len(argv) - 1 > KINDS["pick"][1]:
        print(f"tapdeck-ui pick: at most {KINDS['pick'][1] - 1} choices, these are {len(argv) - 2}", file=sys.stderr)
        return 2
    if req is None:
        print(__doc__, file=sys.stderr)
        return 2
    sock = connect()
    try:
        res = exchange(sock, req) if sock else None
    except KeyboardInterrupt:
        return 1
    if res is None:
        res = plain(req)
    elif req["kind"] == "log":
        print(req["text"], file=sys.stderr)      # also in the output, so that it is in the saved result
    if res["ok"] and "value" in res:
        print(res["value"])
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
