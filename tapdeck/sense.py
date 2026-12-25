"""The picture turns with the phone, and the brightness follows the light. PocketTerm OS has a program for both, ptos-sense: here are only its switches. On every other computer there
is no such program, then nothing of this shows up and everything is as it always was."""
import json
import os
import shutil

from .device import ptos
from .privileged import run_user


def there():
    return ptos() and bool(shutil.which("ptos-sense"))


def status():
    """{"turn", "light": is it on, "can_turn", "can_light": has the phone a sensor for it}, None: there is nothing of it"""
    if not there():
        return None
    try:
        with open(os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "ptos-sense.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        return {k: d.get(k) is True for k in ("turn", "light", "can_turn", "can_light")}
    except (OSError, ValueError, AttributeError):
        return None                      # it does not run (yet)


def switch(what, on):
    """what: "turn" or "light". (ok, message)"""
    rc, out = run_user(["ptos-sense", what, "on" if on else "off"], timeout=12)
    return rc == 0, out


def turn(value):
    """The picture, now, also for the touchscreen. (ok, message)"""
    rc, out = run_user(["ptos-sense", "to", value], timeout=15)
    return rc == 0, out


def keep():
    """It stays the way it stands, also after a restart"""
    return run_user(["ptos-sense", "keep"], timeout=12)[0] == 0
