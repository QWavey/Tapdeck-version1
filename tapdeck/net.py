"""Wi-Fi backend: NetworkManager (nmcli) for connections, iw for interface mode.

All functions block, so the UI calls them from worker threads. Each returns plain data.
"""
import re
import shutil

from .privileged import looks_like_auth_error, run_user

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
            phy = "phy" + line[4:]
        elif line.startswith("Interface "):
            cur = line.split()[1]
            res[cur] = {"phy": phy, "mode": "unknown", "ssid": None, "channel": None}
        elif cur and line.startswith("type "):
            res[cur]["mode"] = line.split()[1]
        elif cur and line.startswith("ssid "):
            res[cur]["ssid"] = line[5:]
        elif cur and line.startswith("channel "):
            res[cur]["channel"] = line.split()[1]
    return res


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
        rc, out = run_user(["nmcli", "radio", "wifi"])
        if rc == 0:
            st["radio"] = out.strip() == "enabled"
        rc, out = run_user(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"])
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
        for n in scan(st["wifi"][0]["name"], rescan=False):
            if n["in_use"]:
                for w in st["wifi"]:
                    if w["ssid"] == n["ssid"] or w["connection"] == n["ssid"]:
                        w["signal"] = n["signal"]
    return st


def scan(iface=None, rescan=True):
    argv = ["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list",
            "--rescan", "yes" if rescan else "no"]
    if iface:
        argv += ["ifname", iface]
    rc, out = run_user(argv, timeout=30)
    nets = {}
    for line in out.splitlines() if rc == 0 else []:
        f = split_terse(line)
        if len(f) < 4 or not f[1]:
            continue  # hidden networks have no SSID
        ssid = f[1]
        n = {"ssid": ssid, "in_use": f[0].strip() == "*", "signal": int(f[2]) if f[2].isdigit() else 0,
             "security": f[3].strip() if f[3].strip() not in ("", "--") else ""}
        old = nets.get(ssid)
        if not old or n["in_use"] or (n["signal"] > old["signal"] and not old["in_use"]):
            nets[ssid] = n
    known = known_networks()
    res = sorted(nets.values(), key=lambda n: (not n["in_use"], -n["signal"]))
    for n in res:
        n["known"] = n["ssid"] in known
    return res


def known_networks():
    rc, out = run_user(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"])
    names = set()
    for line in out.splitlines() if rc == 0 else []:
        f = split_terse(line)
        if len(f) >= 2 and f[1] in ("802-11-wireless", "wifi"):
            names.add(f[0])
    return names


# ------------------------------------------------------------ actions -> (ok, message, needs_root)
def _act(argv, timeout=45):
    rc, out = run_user(argv, timeout=timeout)
    if rc == 0:
        return True, out, False
    return False, out or f"failed ({rc})", looks_like_auth_error(out)


def set_radio(on):
    return _act(["nmcli", "radio", "wifi", "on" if on else "off"])


def connect(ssid, password=None, iface=None, hidden=False):
    if ssid in known_networks() and not password:
        return _act(["nmcli", "connection", "up", "id", ssid], timeout=60)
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


def forget(ssid):
    return _act(["nmcli", "connection", "delete", "id", ssid])


def nm_cli_argv(argv):
    """The same nmcli command as a root shell line, for the retry through sudo."""
    import shlex
    return " ".join(shlex.quote(a) for a in argv)


def monitor_script(iface, on):
    """Root script that switches `iface` between monitor and managed (normal) mode."""
    if not IFACE_RE.match(iface):
        raise ValueError("bad interface name")
    if on:
        return (f"set -e\n"
                f"nmcli device set {iface} managed no 2>/dev/null || true\n"
                f"ip link set {iface} down\n"
                f"iw dev {iface} set type monitor\n"
                f"ip link set {iface} up\n"
                f"iw dev {iface} info | grep -q 'type monitor'\n"
                f"echo '{iface} is in monitor mode'\n")
    return (f"set -e\n"
            f"ip link set {iface} down\n"
            f"iw dev {iface} set type managed\n"
            f"ip link set {iface} up\n"
            f"nmcli device set {iface} managed yes 2>/dev/null || true\n"
            f"echo '{iface} is back in normal mode'\n")
