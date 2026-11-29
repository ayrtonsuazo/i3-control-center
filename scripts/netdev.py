"""Wi-Fi and Bluetooth helpers (nmcli and bluetoothctl), shared by the settings widget.

Same logic as the control centre's lists; kept separate so the settings widget can import it.
"""
import subprocess


def out(cmd, timeout=12):
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (res.stdout + res.stderr).strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def icon(glyph, css="icon"):
    lbl = Gtk.Label(label=glyph)
    lbl.get_style_context().add_class(css)
    return lbl


def sep():
    box = Gtk.Box()
    box.get_style_context().add_class("sep")
    return box


def btn(glyph, handler, css=None):
    b = Gtk.Button(label=glyph)
    if css:
        b.get_style_context().add_class(css)
    b.connect("clicked", handler)
    return b


# ---------------------------------------------------------------- Wi-Fi ---
def wifi_enabled():
    return out(["nmcli", "radio", "wifi"]) == "enabled"


def wifi_networks():
    """One entry per SSID (several bands/BSSIDs collapse); active wins, then best signal."""
    by_ssid = {}
    for line in out(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list", "--rescan", "auto"], 20).splitlines():
        parts = line.split(":")
        if len(parts) < 4:
            continue
        in_use, ssid, signal, security = parts[0], ":".join(parts[1:-2]), parts[-2], parts[-1]
        if not ssid:
            continue
        net = {"ssid": ssid, "signal": int(signal or 0), "secured": security not in ("", "--"), "active": in_use == "*"}
        cur = by_ssid.get(ssid)
        if cur is None or (net["active"], net["signal"]) > (cur["active"], cur["signal"]):
            by_ssid[ssid] = net
    nets = list(by_ssid.values())
    nets.sort(key=lambda n: (not n["active"], -n["signal"]))
    return nets


def saved_wifi():
    names = set()
    for line in out(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"]).splitlines():
        name, _, kind = line.rpartition(":")
        if kind == "802-11-wireless":
            names.add(name)
    return names


# ------------------------------------------------------------ Bluetooth ---
def bt_powered():
    return "Powered: yes" in out(["bluetoothctl", "show"])


def bt_devices():
    paired = set()
    for line in out(["bluetoothctl", "devices", "Paired"]).splitlines():
        parts = line.split(" ", 2)
        if len(parts) >= 2:
            paired.add(parts[1])
    devs = []
    for line in out(["bluetoothctl", "devices"]).splitlines():
        parts = line.split(" ", 2)
        if len(parts) < 3 or parts[0] != "Device":
            continue
        mac, name = parts[1], parts[2]
        connected = "Connected: yes" in out(["bluetoothctl", "info", mac], 5)
        devs.append({"mac": mac, "name": name, "paired": mac in paired, "connected": connected})
    devs.sort(key=lambda d: (not d["connected"], not d["paired"], d["name"].lower()))
    return devs


def bt_scan():
    out(["bluetoothctl", "--timeout", "8", "scan", "on"], 20)


def bt_pair(mac):
    script = f"agent NoInputNoOutput\ndefault-agent\npair {mac}\ntrust {mac}\nconnect {mac}\nquit\n"
    try:
        res = subprocess.run(["bluetoothctl"], input=script, capture_output=True, text=True, timeout=40)
        return res.stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


