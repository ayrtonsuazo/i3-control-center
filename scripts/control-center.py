#!/usr/bin/env python3
"""Control center for i3: Wi-Fi and Bluetooth (on/off, pick network or device),
volume, brightness, cast and power. Icon-first, styled like the purple polybar."""
import theme  # colours of the desktop theme (~/.config/theme)
import os
import shutil
import subprocess
import threading

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

# Nerd Font glyphs (Font Awesome range)
I_WIFI, I_BT, I_LOCK, I_OK = chr(0xF1EB), chr(0xF293), chr(0xF023), chr(0xF00C)
I_SYNC, I_LINK, I_UNLINK, I_ADD = chr(0xF021), chr(0xF0C1), chr(0xF127), chr(0xF055)
I_DOWN, I_UP = chr(0xF078), chr(0xF077)  # chevrons to fold/unfold a list
I_VOL, I_MUTE, I_SUN, I_TV = chr(0xF028), chr(0xF026), chr(0xF185), chr(0xF26C)
I_MOON, I_REBOOT, I_OFF = chr(0xF186), chr(0xF2F1), chr(0xF011)
I_BELL_OFF, I_GEAR = chr(0xF1F6), chr(0xF013)

CSS = b"""
window { background-color: #272727; color: #d6d3e4; }
label, button { font-family: "Iosevka Nerd Font"; font-size: 12pt; color: #d6d3e4; }
.icon { color: #6fc3c8; font-size: 14pt; }
.dim { color: #8e89a8; }
.cyan { color: #6fc3c8; }
.pink { color: #e5707a; }
.sep { background-color: #383838; min-height: 1px; }
button { background: transparent; border: none; border-radius: 0; padding: 4px 10px; box-shadow: none; }
button:hover { background: #383838; }
row { background: transparent; padding: 4px 6px; }
row:hover { background-color: #383838; }
list, listbox { background: transparent; }
switch { background: #383838; border-radius: 0; border: none; min-height: 16px; min-width: 36px; }
switch:checked { background: #6fc3c8; }
switch slider { background: #d6d3e4; border-radius: 0; min-width: 14px; min-height: 14px; }
scale trough { background: #383838; border-radius: 0; min-height: 4px; }
scale highlight { background: #9a8fd0; border-radius: 0; }
scale slider { background: #e5707a; border-radius: 0; min-width: 12px; min-height: 12px; }
entry { background: #383838; color: #d6d3e4; border: none; border-radius: 0; }
"""


TILE_CSS = b"""
button.dnd:checked { background: #6fc3c8; border-color: #6fc3c8; }
button.dnd:checked label { color: #272727; }

.tile { background-color: #383838; border-radius: 0; padding: 12px; }
.tile-icon { font-size: 16pt; color: #6fc3c8; }
.tile-title { font-weight: bold; font-size: 11pt; }
.tile-status { color: #8e89a8; font-size: 8pt; }
button.active { background-color: #6fc3c8; color: #272727; }
button.active label { color: #272727; }
"""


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


# ------------------------------------------------------------------ UI ----
class ControlCenter(Gtk.Window):
    def __init__(self):
        super().__init__(title="Control Center")
        self.set_default_size(380, -1)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_resizable(False)
        self.connect("destroy", Gtk.main_quit)
        self.connect("key-press-event", self.on_key)
        self.connect("focus-in-event", self.on_focus_in)
        self.connect("focus-out-event", self.on_focus_out)
        self.had_focus = False
        self.guard = True  # ignore switch/slider signals while syncing with the system

        provider = Gtk.CssProvider()
        provider.load_from_data(theme.recolor(CSS))
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        extra = Gtk.CssProvider()
        extra.load_from_data(theme.recolor(TILE_CSS))
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), extra, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for side in ("top", "bottom", "start", "end"):
            getattr(root, f"set_margin_{side}")(14)
        self.add(root)

        # --- header: title and the settings gear (opens the settings widget)
        head = Gtk.Box(spacing=8)
        title = Gtk.Label(label="Control", xalign=0)
        title.get_style_context().add_class("tile-title")
        head.pack_start(title, True, True, 0)
        head.pack_end(btn(I_GEAR, self.on_settings), False, False, 0)
        root.pack_start(head, False, False, 0)

        # --- Wi-Fi and Bluetooth tiles, side by side
        tiles = Gtk.Box(spacing=10, homogeneous=True)
        self.wifi_tile, self.wifi_switch, self.wifi_status, self.wifi_fold = self.make_tile(
            I_WIFI, "Wi-Fi", self.on_wifi_switch,
            lambda _b: self.toggle_fold(self.wifi_rev, self.wifi_fold), lambda _b: self.load_wifi())
        self.bt_tile, self.bt_switch, self.bt_status, self.bt_fold = self.make_tile(
            I_BT, "Bluetooth", self.on_bt_switch,
            lambda _b: self.toggle_fold(self.bt_rev, self.bt_fold), lambda _b: self.load_bt())
        tiles.pack_start(self.wifi_tile, True, True, 0)
        tiles.pack_start(self.bt_tile, True, True, 0)
        root.pack_start(tiles, False, False, 0)

        # expandable lists under the tiles (folded by default)
        self.wifi_list = self.make_list(self.on_wifi_row)
        self.wifi_rev = Gtk.Revealer(reveal_child=False)
        self.wifi_rev.add(self.wifi_list.scroll)
        root.pack_start(self.wifi_rev, False, False, 0)
        self.bt_list = self.make_list(self.on_bt_row)
        self.bt_rev = Gtk.Revealer(reveal_child=False)
        self.bt_rev.add(self.bt_list.scroll)
        root.pack_start(self.bt_rev, False, False, 0)

        # --- do not disturb: dunst pauses notifications
        self.dnd = Gtk.ToggleButton(label=f"{I_BELL_OFF}  No molestar")
        self.dnd.get_style_context().add_class("dnd")
        self.dnd.connect("toggled", self.on_dnd)
        root.pack_start(self.dnd, False, False, 0)

        # --- power profile
        prof = Gtk.Box(spacing=6, homogeneous=True)
        self.prof_btns = {}
        for key, glyph, name in (("power-saver", chr(0xF06C), "Ahorro"),
                                 ("balanced", chr(0xF24E), "Normal"),
                                 ("performance", chr(0xF0E7), "Potencia")):
            b = Gtk.Button(label=glyph)
            b.set_tooltip_text(name)
            b.connect("clicked", lambda _b, k=key: (run_quiet(["powerprofilesctl", "set", k]), self.refresh_fast()))
            self.prof_btns[key] = b
            prof.pack_start(b, True, True, 0)
        root.pack_start(prof, False, False, 0)

        root.pack_start(sep(), False, False, 2)

        # --- volume and brightness
        vol = Gtk.Box(spacing=10)
        self.mute_btn = btn(I_VOL, self.on_mute)
        self.vol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 150, 1)
        self.vol.set_draw_value(False)
        self.vol.set_hexpand(True)
        self.vol.connect("value-changed", self.on_volume)
        vol.pack_start(self.mute_btn, False, False, 0)
        vol.pack_start(self.vol, True, True, 0)
        root.pack_start(vol, False, False, 0)

        bri = Gtk.Box(spacing=10)
        bri.pack_start(icon(I_SUN), False, False, 0)
        self.bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 100, 1)
        self.bright.set_draw_value(False)
        self.bright.set_hexpand(True)
        self.bright.connect("value-changed", self.on_brightness)
        bri.pack_start(self.bright, True, True, 0)
        root.pack_start(bri, False, False, 0)

        root.pack_start(sep(), False, False, 2)

        # --- cast and power
        bottom = Gtk.Box(spacing=8, homogeneous=True)
        bottom.pack_start(btn(I_TV, self.on_cast), True, True, 0)
        bottom.pack_start(btn(I_MOON, lambda _b: run_quiet(["systemctl", "suspend"])), True, True, 0)
        bottom.pack_start(btn(I_REBOOT, self.on_reboot, "pink"), True, True, 0)
        bottom.pack_start(btn(I_OFF, self.on_poweroff, "pink"), True, True, 0)
        root.pack_start(bottom, False, False, 0)

        self.guard = False
        self.refresh_fast()
        self.load_wifi()
        self.load_bt()
        GLib.timeout_add_seconds(5, self.refresh_fast)

    # ---- lists -----------------------------------------------------------
    def make_tile(self, glyph, title, on_switch, on_fold, on_sync):
        """A rounded-square tile: icon, switch, status line and a fold chevron."""
        tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        tile.get_style_context().add_class("tile")
        top = Gtk.Box(spacing=8)
        ic = Gtk.Label(label=glyph)
        ic.get_style_context().add_class("tile-icon")
        sw = Gtk.Switch()
        sw.connect("notify::active", on_switch)
        top.pack_start(ic, False, False, 0)
        top.pack_end(sw, False, False, 0)
        name = Gtk.Label(label=title, xalign=0)
        name.get_style_context().add_class("tile-title")
        status = Gtk.Label(label="", xalign=0)
        status.get_style_context().add_class("tile-status")
        status.set_ellipsize(3)
        foot = Gtk.Box(spacing=4)
        foot.pack_start(status, True, True, 0)
        fold = btn(I_DOWN, on_fold)
        foot.pack_end(fold, False, False, 0)
        foot.pack_end(btn(I_SYNC, on_sync), False, False, 0)
        tile.pack_start(top, False, False, 0)
        tile.pack_start(name, False, False, 0)
        tile.pack_start(foot, False, False, 0)
        return tile, sw, status, fold

    @staticmethod
    def toggle_fold(revealer, button):
        """Fold or unfold a device/network list and flip the chevron."""
        on = not revealer.get_reveal_child()
        revealer.set_reveal_child(on)
        button.get_child().set_text(I_UP if on else I_DOWN)

    def make_list(self, handler):
        lb = Gtk.ListBox()
        lb.set_selection_mode(Gtk.SelectionMode.NONE)
        lb.connect("row-activated", handler)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_max_content_height(200)
        scroll.set_propagate_natural_height(True)
        scroll.add(lb)
        lb.scroll = scroll
        return lb

    @staticmethod
    def fill(lb, items):
        for child in lb.get_children():
            lb.remove(child)
        for item in items:
            row = Gtk.ListBoxRow()
            row.payload = item["payload"]
            box = Gtk.Box(spacing=8)
            box.pack_start(icon(item["glyph"], "cyan" if item.get("on") else "dim"), False, False, 0)
            name = Gtk.Label(label=item["name"], xalign=0)
            name.set_hexpand(True)
            if item.get("on"):
                name.get_style_context().add_class("cyan")
            box.pack_start(name, True, True, 0)
            if item.get("extra"):
                box.pack_end(icon(item["extra"], "dim"), False, False, 0)
            row.add(box)
            lb.add(row)
        lb.show_all()

    def on_focus_in(self, *_a):
        self.had_focus = True
        return False

    def on_focus_out(self, *_a):
        if not self.had_focus:
            return False
        # Close when the user clicks elsewhere; wait a moment so that opening a
        # dialog (password, confirmation) does not count as leaving the panel.
        GLib.timeout_add(250, self.maybe_close)
        return False

    def maybe_close(self):
        if not any(w.is_active() for w in Gtk.Window.list_toplevels()):
            Gtk.main_quit()
        return False

    def on_key(self, _w, event):
        if event.keyval == 0xFF1B:
            self.destroy()

    # ---- Wi-Fi -----------------------------------------------------------
    def load_wifi(self):
        self.in_thread(wifi_networks, self.apply_wifi)

    def apply_wifi(self, nets):
        items = []
        for n in nets:
            glyph = I_OK if n["active"] else I_WIFI
            extra = I_LOCK if n["secured"] else None
            items.append({"name": f"{n['ssid']}  {n['signal']}", "glyph": glyph,
                          "on": n["active"], "extra": extra, "payload": n})
        self.fill(self.wifi_list, items)
        active = next((n["ssid"] for n in nets if n["active"]), "")
        self.wifi_status.set_text(active or "sin conexión")
        return False

    def on_wifi_row(self, _lb, row):
        net = row.payload
        ssid = net["ssid"]
        if net["active"]:
            self.in_thread(lambda: out(["nmcli", "connection", "down", "id", ssid]), lambda _r: self.load_wifi())
        elif ssid in saved_wifi():
            self.in_thread(lambda: out(["nmcli", "connection", "up", "id", ssid], 30), lambda _r: self.load_wifi())
        elif net["secured"]:
            pwd = self.ask_password()
            if pwd:
                self.in_thread(lambda: out(["nmcli", "dev", "wifi", "connect", ssid, "password", pwd], 40),
                               lambda _r: self.load_wifi())
        else:
            self.in_thread(lambda: out(["nmcli", "dev", "wifi", "connect", ssid], 40), lambda _r: self.load_wifi())

    def on_wifi_switch(self, sw, _p):
        if not self.guard:
            on = sw.get_active()
            self.in_thread(lambda: out(["nmcli", "radio", "wifi", "on" if on else "off"]),
                           lambda _r: (self.load_wifi(), self.refresh_fast(), False)[-1])

    def ask_password(self):
        dlg = Gtk.Dialog(transient_for=self, modal=True)
        dlg.add_buttons(I_LINK, Gtk.ResponseType.OK)
        entry = Gtk.Entry()
        entry.set_visibility(False)
        entry.set_placeholder_text(I_LOCK)
        entry.set_activates_default(True)
        dlg.set_default_response(Gtk.ResponseType.OK)
        area = dlg.get_content_area()
        area.set_spacing(8)
        for side in ("top", "bottom", "start", "end"):
            getattr(area, f"set_margin_{side}")(12)
        area.pack_start(entry, False, False, 0)
        dlg.show_all()
        res = dlg.run()
        pwd = entry.get_text() if res == Gtk.ResponseType.OK else ""
        dlg.destroy()
        return pwd

    # ---- Bluetooth -------------------------------------------------------
    def load_bt(self):
        self.in_thread(bt_devices, self.apply_bt)

    def apply_bt(self, devs):
        items = []
        for d in devs:
            glyph = I_OK if d["connected"] else (I_LINK if d["paired"] else I_ADD)
            items.append({"name": d["name"], "glyph": glyph, "on": d["connected"], "payload": d})
        self.fill(self.bt_list, items)
        connected = next((d["name"] for d in devs if d["connected"]), "")
        self.bt_status.set_text(connected or "sin conexión")
        return False

    def scan_bt(self):
        if bt_powered():
            self.in_thread(bt_scan, lambda _r: self.load_bt())

    def on_bt_row(self, _lb, row):
        d = row.payload
        mac = d["mac"]
        if d["connected"]:
            self.in_thread(lambda: out(["bluetoothctl", "disconnect", mac], 15), lambda _r: self.load_bt())
        elif d["paired"]:
            self.in_thread(lambda: out(["bluetoothctl", "connect", mac], 25), lambda _r: self.load_bt())
        else:
            self.in_thread(lambda: bt_pair(mac), lambda _r: self.load_bt())

    def on_bt_switch(self, sw, _p):
        if not self.guard:
            on = sw.get_active()
            self.in_thread(lambda: out(["bluetoothctl", "power", "on" if on else "off"]),
                           lambda _r: (self.load_bt(), self.refresh_fast(), False)[-1])

    # ---- audio / brightness / cast / power -------------------------------
    def on_settings(self, _b):
        subprocess.Popen([os.path.expanduser("~/.local/bin/settings-toggle.sh")],
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def on_dnd(self, button):
        if self.guard:
            return
        run_quiet(["dunstctl", "set-paused", "true" if button.get_active() else "false"])
        self.set_dnd_label(button.get_active())

    def set_dnd_label(self, on):
        self.dnd.set_label(f"{I_BELL_OFF}  No molestar: activo" if on else f"{I_BELL_OFF}  No molestar")

    def refresh_fast(self):
        self.guard = True
        try:
            paused = out(["dunstctl", "is-paused"]) == "true"
            self.dnd.set_active(paused)
            self.set_dnd_label(paused)
            self.wifi_switch.set_active(wifi_enabled())
            self.bt_switch.set_active(bt_powered())
            current = out(["powerprofilesctl", "get"])
            for key, b in self.prof_btns.items():
                if key == current:
                    b.get_style_context().add_class("active")
                else:
                    b.get_style_context().remove_class("active")
            vol_txt = out(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
            pct = next((int(p.rstrip("%")) for p in vol_txt.split() if p.endswith("%") and p.rstrip("%").isdigit()), None)
            if pct is not None:
                self.vol.set_value(pct)
            muted = out(["pactl", "get-sink-mute", "@DEFAULT_SINK@"]).endswith("yes")
            self.mute_btn.get_child().set_text(I_MUTE if muted else I_VOL)
            cur, mx = out(["brightnessctl", "get"]), out(["brightnessctl", "max"])
            if cur.isdigit() and mx.isdigit() and int(mx):
                self.bright.set_value(round(int(cur) * 100 / int(mx)))
        finally:
            self.guard = False
        return True

    def on_volume(self, scale):
        if not self.guard:
            run_quiet(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{int(scale.get_value())}%"])

    def on_mute(self, _b):
        run_quiet(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"])
        self.refresh_fast()

    def on_brightness(self, scale):
        if not self.guard:
            run_quiet(["brightnessctl", "set", f"{int(scale.get_value())}%"])

    def on_cast(self, _b):
        subprocess.Popen([os.path.expanduser("~/.local/bin/cast-toggle.sh")], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def on_reboot(self, _b):
        if self.confirm():
            run_quiet(["systemctl", "reboot"])

    def on_poweroff(self, _b):
        if self.confirm():
            run_quiet(["systemctl", "poweroff"])

    def confirm(self):
        dlg = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.YES_NO, text=I_OFF)
        ok = dlg.run() == Gtk.ResponseType.YES
        dlg.destroy()
        return ok

    # ---- threading -------------------------------------------------------
    def in_thread(self, work, done):
        """Run work() off the UI thread and call done(result) on the UI thread."""
        def target():
            result = work()
            GLib.idle_add(lambda: done(result))
        threading.Thread(target=target, daemon=True).start()


def run_quiet(cmd):
    subprocess.run(cmd, capture_output=True, timeout=12)


if __name__ == "__main__":
    win = ControlCenter()
    win.show_all()
    win.present()
    Gtk.main()
