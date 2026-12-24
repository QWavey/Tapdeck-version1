"""Wi-Fi backend: NetworkManager (nmcli) for connections, iw for interface mode.

All functions block, so the UI calls them from worker threads. Each returns plain data.
"""
import os
import re
import shutil
import subprocess

from .privileged import PARSE_ENV, looks_like_auth_error, run_user

IFACE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,15}$")


def split_terse(line):
    """Split one line of `nmcli -t` output: ':' separates fields, '\\:' is a literal colon."""
    out, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def last_line(text, strip=True):
    """The value line of a one-value command; sudo or locale warnings can come before it.
    strip=False keeps spaces around it (they can belong to a password)."""
    lines = [l for l in (text or "").splitlines() if (l.strip() if strip else l)]
    if not lines:
        return ""
    return lines[-1].strip() if strip else lines[-1]


def read_nm(argv, timeout=20):
    """An nmcli call that reads something: (rc, exactly what it printed), or the error text when it failed.
    Warnings are left out: after an update of NetworkManager every nmcli call prints one until the reboot.
    Spaces stay, they can belong to a name or password."""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, errors="replace",
                           encoding="utf-8", env=dict(os.environ, **PARSE_ENV))
    except subprocess.TimeoutExpired:
        return 124, f"{argv[0]} timed out"
    except OSError as exc:
        return 127, str(exc)
    return r.returncode, r.stdout if r.returncode == 0 else (r.stdout + r.stderr).strip()


def have_nm():
    return shutil.which("nmcli") is not None


def _iw_dev():
    """{iface: {"phy": "phy0", "mode": "managed", "ssid": ...}} from `iw dev`."""
    rc, out = run_user(["iw", "dev"])
    res, phy, cur = {}, None, None
    if rc != 0:
        return res
    for raw in out.splitlines():
        line = raw.strip()
        if line.startswith("phy#"):
            phy, cur = "phy" + line[4:], None
        elif line.startswith("Unnamed"):
            cur = None                   # a P2P device without a name: its lines belong to no interface
        elif line.startswith("Interface "):
            cur = line.split()[1]
            res[cur] = {"phy": phy, "mode": "unknown", "ssid": None, "channel": None}
        elif cur and line.startswith("type "):
            res[cur]["mode"] = line.split()[1]
        elif cur and line.startswith("ssid "):
            res[cur]["ssid"] = _iw_unescape(line[5:])
        elif cur and line.startswith("channel "):
            res[cur]["channel"] = line.split()[1]
    return res


def _iw_unescape(text):
    """iw writes non-ASCII SSID bytes as \\xNN ("Caf\\xc3\\xa9"): turn that back into the real name."""
    if "\\x" not in text:
        return text
    raw = re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), text)
    try:
        return raw.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def _modes(phy):
    rc, out = run_user(["iw", "phy", phy, "info"])
    if rc != 0:
        return []
    modes, inside = [], False
    for raw in out.splitlines():
        if "Supported interface modes" in raw:
            inside = True
            continue
        if inside:
            s = raw.strip()
            if s.startswith("* "):
                modes.append(s[2:].strip().lower())
            elif s:
                break
    return modes


def _ipv4(iface):
    rc, out = run_user(["ip", "-4", "-o", "addr", "show", "dev", iface])
    m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", out) if rc == 0 else None
    return m.group(1) if m else None


def status():
    st = {"nm": have_nm(), "radio": None, "wifi": [], "ethernet": []}
    iw = _iw_dev()
    nm_devs = {}
    if st["nm"]:
        rc, out = read_nm(["nmcli", "radio", "wifi"])
        if rc == 0:
            st["radio"] = out.strip() == "enabled"
        rc, out = read_nm(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"])
        for line in out.splitlines() if rc == 0 else []:
            f = split_terse(line)
            if len(f) >= 4:
                nm_devs[f[0]] = {"type": f[1], "state": f[2], "connection": f[3]}
    names = set(iw) | {d for d, v in nm_devs.items() if v["type"] == "wifi"}
    for name in sorted(names):
        info = iw.get(name, {})
        nm = nm_devs.get(name, {})
        phy = info.get("phy")
        modes = _modes(phy) if phy else []
        st["wifi"].append({
            "name": name,
            "mode": info.get("mode", "unknown"),
            "monitor_ok": "monitor" in modes if modes else None,
            "state": nm.get("state", "not managed by NetworkManager" if st["nm"] else "unknown"),
            "connection": nm.get("connection") or None,
            "ssid": info.get("ssid"),
            "channel": info.get("channel"),
            "ip": _ipv4(name),
            "signal": None,
        })
    for name, v in nm_devs.items():
        if v["type"] == "ethernet":
            st["ethernet"].append({"name": name, "state": v["state"], "ip": _ipv4(name)})
    if st["wifi"] and st["nm"]:
        for w in st["wifi"]:
            if w["ssid"] or w["connection"] and w["connection"] != HOTSPOT:
                w["signal"] = next((n["signal"] for n in scan(w["name"], rescan=False, known=False) if n["in_use"]), None)
    return st


def main_adapter(wifi):
    """The adapter to show first: the one that is connected, else the first (of status()["wifi"])"""
    return next((w for w in wifi if w["connection"]), wifi[0])


def scan(iface=None, rescan=True, known=True):
    """Networks in range. known=False leaves out which ones are saved (that costs one nmcli per profile)."""
    argv = ["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,BSSID,CHAN,FREQ,RATE", "device", "wifi", "list",
            "--rescan", "yes" if rescan else "no"]
    if iface:
        argv += ["ifname", iface]
    rc, out = read_nm(argv, timeout=30)
    nets = {}
    for line in out.splitlines() if rc == 0 else []:
        f = split_terse(line)
        if len(f) < 4 or not f[1]:
            continue  # hidden networks have no SSID
        ssid = f[1]
        n = {"ssid": ssid, "in_use": f[0].strip() == "*", "signal": int(f[2]) if f[2].isdigit() else 0,
             "security": f[3].strip() if f[3].strip() not in ("", "--") else "",
             "bssid": f[4] if len(f) > 4 else "", "chan": f[5] if len(f) > 5 else "",
             "freq": f[6] if len(f) > 6 else "", "rate": f[7] if len(f) > 7 else ""}
        old = nets.get(ssid)
        if not old or n["in_use"] or (n["signal"] > old["signal"] and not old["in_use"]):
            nets[ssid] = n
    prof = profiles_by_ssid() if known else {}
    res = sorted(nets.values(), key=lambda n: (not n["in_use"], -n["signal"]))
    for n in res:
        n["profiles"] = prof.get(n["ssid"], [])
        n["known"] = bool(n["profiles"])
    return res


def profiles_by_ssid():
    """{ssid: [profile names]} for saved Wi-Fi profiles (the own hotspot excluded). The profile name often
    equals the SSID, but not always ("MyNet 1"), so the SSID is read from each profile."""
    rc, out = read_nm(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"])
    profiles = {}
    for line in out.splitlines() if rc == 0 else []:
        f = split_terse(line)
        if len(f) >= 2 and f[1] in ("802-11-wireless", "wifi") and f[0] != HOTSPOT:
            rc2, ssid = read_nm(["nmcli", "--escape", "no", "-g", "802-11-wireless.ssid", "connection", "show",
                                 "id", f[0]], timeout=8)
            ssid = ssid.rstrip("\r\n")
            profiles.setdefault(ssid if rc2 == 0 and ssid.strip() else f[0], []).append(f[0])
    return profiles


def saved_profiles():
    """{ssid: profile name}, the first one when a network was saved more than once."""
    return {ssid: names[0] for ssid, names in profiles_by_ssid().items()}


def profile_info(name):
    """{"ssid", "security"} of a saved profile, or None when it can't be read. security is NetworkManager's
    key-mgmt: "" = open, "wpa-psk", "sae", "wpa-eap", ... No secrets are read, so this needs no sudo."""
    rc, out = read_nm(["nmcli", "--escape", "no", "-g", "802-11-wireless.ssid,802-11-wireless-security.key-mgmt",
                       "connection", "show", "id", name])
    if rc != 0 or not out.strip():
        return None
    vals = out.splitlines() + [""]       # an open network has no second line
    return {"ssid": vals[0], "security": vals[1].strip()}


def is_hidden(name):
    """Was this network saved as one that does not show its name? (Who scans the code has to look for it by name.)"""
    rc, out = read_nm(["nmcli", "-g", "802-11-wireless.hidden", "connection", "show", "id", name])
    return rc == 0 and out.strip() == "yes"


# ------------------------------------------------------------ actions -> (ok, message, needs_root)
def connectivity():
    """NetworkManager's own check: "full", "portal" (a login page is in the way), "limited",
    "none" or None when it can't tell."""
    if not shutil.which("nmcli"):
        return None
    rc, out = read_nm(["nmcli", "networking", "connectivity", "check"], timeout=20)
    word = out.strip().splitlines()[-1].strip().lower() if rc == 0 and out.strip() else ""
    return word if word in ("full", "portal", "limited", "none") else None


def _act(argv, timeout=45):
    rc, out = run_user(argv, timeout=timeout)
    if rc == 0:
        return True, out, False
    return False, out or f"failed ({rc})", looks_like_auth_error(out)


def set_radio(on):
    return _act(["nmcli", "radio", "wifi", "on" if on else "off"])


NM_PROBLEMS = [
    (("no network with ssid",), "That network is not in range any more. Refresh the list and try again."),
    (("wi-fi is disabled", "radio is disabled", "wireless is disabled"), "Wi-Fi is switched off. Turn it on first."),
    (("ip configuration could not be reserved", "no ip", "dhcp"),
     "Joined the network, but it gave no IP address. The router may be full or need a login page."),
    (("timeout", "timed out"), "The network did not answer. Move closer to the router and try again."),
    (("802.1x", "supplicant"), "The network refused the login (wrong password or an enterprise network)."),
    (("not authorized", "insufficient privileges"), "Your user may not change Wi-Fi without the sudo password."),
    (("no suitable device", "device not managed", "is not available"),
     "This Wi-Fi adapter is busy or not managed (monitor mode?). Switch it back to managed mode."),
    (("networkmanager is not running", "could not create nmclient"), "NetworkManager is not running."),
]


def explain_nmcli(out):
    """Plain-language reason for an nmcli failure, or None."""
    low = (out or "").lower()
    for pats, msg in NM_PROBLEMS:
        if any(p in low for p in pats):
            return msg
    return None


# company and university networks (802.1X): Tapdeck has no form for user name and certificate
NEEDS_USER = "This network needs a login with a user name. Set it up in the desktop's network settings first."


def up_argv(profile, iface=None):
    # ifname: the adapter you chose, not whichever NetworkManager picks
    return ["nmcli", "connection", "up", "id", profile] + (["ifname", iface] if iface else [])


# nmcli has two texts for "this profile belongs to another adapter"; both contain this
OTHER_ADAPTER = "interface name"


def _free_argv(profile):
    return modify_argv(profile, {"connection.interface-name": ""})


def up(profile, iface=None):
    """Start a saved profile on this adapter. NetworkManager ties a profile to the adapter it was made on:
    only when it fails because of that, free it and try again (a tie made on purpose stays)."""
    res = _act(up_argv(profile, iface), timeout=60)
    if res[0] or not iface or OTHER_ADAPTER not in res[1].lower():
        return res
    free = _act(_free_argv(profile))
    return _act(up_argv(profile, iface), timeout=60) if free[0] else free


def up_script(profile, iface=None):
    """up() for the retry as root."""
    start, free = nm_cli_argv(up_argv(profile, iface)), nm_cli_argv(_free_argv(profile))
    if not iface:
        return start
    return (f'{{ out=$({start} 2>&1); rc=$?; case "$out" in *"{OTHER_ADAPTER}"*) '
            f'{free} && out=$({start} 2>&1); rc=$?;; esac; printf \'%s\\n\' "$out"; (exit $rc); }}')


def connect(ssid, password=None, iface=None, hidden=False, profile=None):
    """Join a network. profile: the saved profile to use; a password given with it replaces the saved one."""
    if not profile and not password:
        profile = saved_profiles().get(ssid)
    if profile:
        if password:
            res = _act(modify_argv(profile, {"802-11-wireless-security.psk": password}))
            if not res[0]:
                return res
        res = up(profile, iface)
        if not res[0] and "secrets" in res[1].lower() and "eap" in (profile_info(profile) or {}).get("security", ""):
            return False, NEEDS_USER, False          # don't let the caller ask for a Wi-Fi password
        return res
    argv = ["nmcli", "device", "wifi", "connect", ssid]
    if password:
        argv += ["password", password]
    if iface:
        argv += ["ifname", iface]
    if hidden:
        argv += ["hidden", "yes"]
    return _act(argv, timeout=60)


def disconnect(iface):
    return _act(["nmcli", "device", "disconnect", iface])


def forget_argv(names):
    """Deletes all these profiles (a network can be saved more than once)."""
    return ["nmcli", "connection", "delete"] + [a for n in names for a in ("id", n)]


def forget(names):
    return _act(forget_argv(names))


def nm_cli_argv(argv):
    """The same nmcli command as a root shell line, for the retry through sudo."""
    import shlex
    return " ".join(shlex.quote(a) for a in argv)


def monitor_script(iface, on):
    """Root script that switches `iface` between monitor and managed (normal) mode."""
    if not IFACE_RE.match(iface):
        raise ValueError("bad interface name")
    # if any step fails: really go back to normal (managed) mode, interface up, NetworkManager in charge
    restore = (f"trap 'iw dev {iface} set type managed 2>/dev/null; ip link set {iface} up 2>/dev/null; "
               f"nmcli device set {iface} managed yes 2>/dev/null; "
               f"echo \"could not switch {iface}; it was put back in normal mode (is Wi-Fi switched off?)\"' ERR\n")
    if on:
        return (f"set -e\n" + restore +
                f"nmcli device set {iface} managed no 2>/dev/null || true\n"
                f"ip link set {iface} down\n"
                f"iw dev {iface} set type monitor\n"
                f"ip link set {iface} up\n"
                f"iw dev {iface} info | grep -q 'type monitor'\n"
                f"echo '{iface} is in monitor mode'\n")
    return (f"set -e\n" + restore +
            f"ip link set {iface} down\n"
            f"iw dev {iface} set type managed\n"
            f"ip link set {iface} up\n"
            f"nmcli device set {iface} managed yes 2>/dev/null || true\n"
            f"echo '{iface} is back in normal mode'\n")


# ------------------------------------------------------------ advanced
HOTSPOT = "Tapdeck-Hotspot"


def band(freq):
    m = re.match(r"(\d+)", freq or "")
    if not m:
        return ""
    mhz = int(m.group(1))
    return "2.4 GHz" if mhz < 3000 else ("5 GHz" if mhz < 5925 else "6 GHz")


def iface_details(iface):
    d = {"mac": None, "driver": None, "country": None, "modes": []}
    try:
        with open(f"/sys/class/net/{iface}/address") as fh:
            d["mac"] = fh.read().strip()
    except OSError:
        pass
    link = f"/sys/class/net/{iface}/device/driver"
    if os.path.islink(link):
        d["driver"] = os.path.basename(os.readlink(link))
    rc, out = run_user(["iw", "reg", "get"])
    m = re.search(r"country (\w\w)", out) if rc == 0 else None
    d["country"] = m.group(1) if m else None
    info = _iw_dev().get(iface, {})
    if info.get("phy"):
        d["modes"] = _modes(info["phy"])
    return d


CONN_FIELDS = ["connection.autoconnect", "802-11-wireless.cloned-mac-address", "ipv4.method",
               "ipv4.addresses", "ipv4.gateway", "ipv4.dns"]


def connection_settings(name):
    rc, out = read_nm(["nmcli", "--escape", "no", "-g", ",".join(CONN_FIELDS), "connection", "show", "id", name])
    if rc != 0:
        return None
    vals = out.splitlines()
    vals += [""] * (len(CONN_FIELDS) - len(vals))
    return dict(zip(CONN_FIELDS, vals))


def modify_argv(name, props, reapply=True):
    """nmcli argv that changes `props` on connection `name`."""
    argv = ["nmcli", "connection", "modify", "id", name]
    for k, v in props.items():
        argv += [k, v]
    return argv


def modify(name, props, reapply=True):
    ok, out, root = _act(modify_argv(name, props))
    if ok and reapply:
        ok, out, root = _act(["nmcli", "connection", "up", "id", name], timeout=60)
    return ok, out, root


def saved_password(name):
    rc, out = read_nm(["nmcli", "--escape", "no", "-s", "-g", "802-11-wireless-security.psk", "connection", "show",
                       "id", name])
    out = out.rstrip("\r\n")
    if rc == 0 and out:
        return True, out, False
    return False, out or "no saved password", looks_like_auth_error(out) or rc == 0


def hotspot_state():
    """{"exists": bool, "active": bool, "ssid": str|None}"""
    rc, out = read_nm(["nmcli", "-t", "-f", "NAME", "connection", "show", "--active"])
    active = rc == 0 and HOTSPOT in out.splitlines()
    rc2, ssid = read_nm(["nmcli", "--escape", "no", "-g", "802-11-wireless.ssid", "connection", "show", "id", HOTSPOT])
    return {"exists": rc2 == 0, "active": active, "ssid": ssid.rstrip("\r\n") if rc2 == 0 else None}


def hotspot_argv(iface, ssid, password):
    return ["nmcli", "device", "wifi", "hotspot", "ifname", iface, "con-name", HOTSPOT,
            "ssid", ssid, "password", password]


def hotspot_change_argv(ssid, password):
    # no fixed adapter in the profile: "up ... ifname" says which one. "shared" gives the phones their
    # addresses: set again in case it was changed. The password stays last (hotspot_script needs that)
    return modify_argv(HOTSPOT, {"802-11-wireless.ssid": ssid, "connection.interface-name": "",
                                 "ipv4.method": "shared", "ipv4.addresses": "", "ipv4.gateway": "", "ipv4.dns": "",
                                 "802-11-wireless-security.psk": password})


def hotspot_on(iface, ssid=None, password=None):
    if ssid and password:
        if run_user(["nmcli", "connection", "show", "id", HOTSPOT])[0] != 0:
            return _act(hotspot_argv(iface, ssid, password), timeout=60)
        # changed in place: when NetworkManager refuses the new values, the old hotspot is still there
        res = _act(hotspot_change_argv(ssid, password))
        if not res[0]:
            return res
    return up(HOTSPOT, iface)


def hotspot_script(iface, ssid=None):
    """hotspot_on() as a root script. With an ssid it reads the new password from stdin."""
    import shlex
    line = lambda argv: " ".join(shlex.quote(a) for a in argv)
    start = up_script(HOTSPOT, iface)
    if not ssid:
        return start
    # the password comes last in both commands
    return ("IFS= read -r PW\n"
            f"if nmcli connection show id {HOTSPOT} >/dev/null 2>&1; then\n"
            f"  {line(hotspot_change_argv(ssid, '')[:-1])} \"$PW\" && {start}\n"
            "else\n"
            f"  {line(hotspot_argv(iface, ssid, '')[:-1])} \"$PW\"\n"
            "fi")


def hotspot_name_error(name):
    return "Too long (at most 32 letters; ä or emoji count more)" if len(name.strip().encode()) > 32 else None


def hotspot_password_error(pw):
    """What WPA allows: 8 to 63 characters from the plain keyboard set."""
    if 8 <= len(pw) <= 63 and all(" " <= c <= "~" for c in pw):
        return None
    return "8 to 63 characters, no umlauts or emoji"


def hotspot_off():
    return _act(["nmcli", "connection", "down", "id", HOTSPOT])


def saved_networks():
    """[{"name", "autoconnect", "active"}] for saved Wi-Fi profiles (the hotspot excluded)."""
    rc, out = read_nm(["nmcli", "-t", "-f", "NAME,TYPE,AUTOCONNECT,ACTIVE", "connection", "show"])
    res = []
    for line in out.splitlines() if rc == 0 else []:
        f = split_terse(line)
        if len(f) >= 4 and f[1] in ("802-11-wireless", "wifi") and f[0] != HOTSPOT:
            res.append({"name": f[0], "autoconnect": f[2] == "yes", "active": f[3] == "yes"})
    return sorted(res, key=lambda n: (not n["active"], n["name"].lower()))
