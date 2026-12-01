#!/usr/bin/env python3
"""Control center for i3: Wi-Fi and Bluetooth (on/off, pick network or device),
volume, brightness, cast and power. Icon-first, styled like the purple polybar."""
import theme  # colours of the desktop theme (~/.config/theme)
import json
import os
import re
import shutil
import subprocess
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gio, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

# Nerd Font glyphs (Font Awesome range)
I_WIFI, I_BT, I_LOCK, I_OK = chr(0xF1EB), chr(0xF293), chr(0xF023), chr(0xF00C)
I_SYNC, I_LINK, I_UNLINK, I_ADD = chr(0xF021), chr(0xF0C1), chr(0xF127), chr(0xF055)
I_DOWN, I_UP = chr(0xF078), chr(0xF077)  # chevrons to fold/unfold a list
I_VOL, I_MUTE, I_SUN, I_TV = chr(0xF028), chr(0xF026), chr(0xF185), chr(0xF26C)
I_MOON, I_REBOOT, I_OFF = chr(0xF186), chr(0xF2F1), chr(0xF011)
I_BELL_OFF, I_GEAR = chr(0xF1F6), chr(0xF013)
I_MIC = chr(0xF130)
I_MOBILE = chr(0xF10B)
AIRPLAY = os.path.expanduser("~/.local/bin/airplay-mirror.sh")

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
combobox button { background: #383838; border: none; border-radius: 0; padding: 4px 8px; }
combobox button:hover { background: #454545; }
combobox button label { font-size: 10pt; }
menu { background-color: #272727; border: 1px solid #383838; padding: 0; }
menu menuitem { padding: 6px 10px; min-height: 0; }
menu menuitem:hover { background-color: #383838; }
menu menuitem label { font-size: 10pt; color: #d6d3e4; }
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
button.tg, button.act, button.pf { background: #383838; border: none; border-radius: 0; min-height: 52px; padding: 0; box-shadow: none; }
button.pf { background: transparent; border: 1px solid #383838; min-height: 48px; }
button.tg:checked { background: #6fc3c8; }
button.pf.active { background: #6fc3c8; border-color: #6fc3c8; }
.devtile { background-color: #383838; padding: 8px 10px; }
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


# SVG drawings of the mockup: the same shapes, rendered in the colour we need.
CYAN, FG, PINK, DARK = "#6fc3c8", "#d6d3e4", "#e5707a", "#272727"
ICON_PATHS = {
    "speaker": '<path d="M3 9h4l5-4v14l-5-4H3z"/><path d="M16 8.5a5 5 0 0 1 0 7"/><path d="M19 5.5a9 9 0 0 1 0 13"/>',
    "mute": '<path d="M3 9h4l5-4v14l-5-4H3z"/><path d="M16 9l5 6M21 9l-5 6"/>',
    "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3M8 21h8"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "wifi": '<path d="M2 9a15 15 0 0 1 20 0"/><path d="M5 12.5a10 10 0 0 1 14 0"/><path d="M8.5 16a5 5 0 0 1 7 0"/><circle cx="12" cy="19.5" r="1"/>',
    "bluetooth": '<path d="M7 7l10 10-5 5V2l5 5L7 17"/>',
    "phone": '<rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/>',
    "minus": '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
    "leaf": '<path d="M5 19C5 10 10 5 19 5c0 9-5 14-14 14z"/><path d="M5 19l8-8"/>',
    "balance": '<path d="M12 3v18M5 7h14M7 7l-3 6a3 3 0 0 0 6 0zM17 7l-3 6a3 3 0 0 0 6 0z"/>',
    "bolt": '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    "monitor": '<rect x="2" y="4" width="20" height="13" rx="1"/><path d="M8 21h8M12 17v4"/>',
    "moon": '<path d="M21 13A9 9 0 1 1 11 3a7 7 0 0 0 10 10z"/>',
    "reboot": '<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/>',
    "power": '<path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.8 0"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
}


def icon_pixbuf(name, color, size=22):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="{size}" height="{size}" '
           f'fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
           f'{ICON_PATHS[name]}</svg>').encode()
    stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(svg))
    return GdkPixbuf.Pixbuf.new_from_stream_at_scale(stream, size, size, True, None)


def icon_image(name, color=CYAN, size=22):
    return Gtk.Image.new_from_pixbuf(icon_pixbuf(name, color, size))


def paint_button(button, name, color, size=22):
    """Give a button its drawn icon, in the given colour (the colour changes with state)."""
    button.set_image(icon_image(name, color, size))
    button.set_always_show_image(True)


def icon_button(name, color, handler, css):
    b = Gtk.Button()
    paint_button(b, name, color)
    b.get_style_context().add_class(css)
    b.connect("clicked", handler)
    return b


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


# ----------------------------------------------------------------- Audio ---
def pactl_text(cmd):
    """stdout only: pactl also writes warnings to stderr, which would break JSON."""
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=12)
        return res.stdout.decode("utf-8", "replace").strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def audio_devices(kind):
    """kind: 'sinks' (outputs) or 'sources' (inputs). Returns (name, label, is_default)."""
    default = pactl_text(["pactl", "get-default-" + ("sink" if kind == "sinks" else "source")])
    try:
        data = json.loads(pactl_text(["pactl", "-f", "json", "list", kind]) or "[]")
    except ValueError:
        return []
    items = []
    for dev in data:
        name = dev.get("name", "")
        if not name or (kind == "sources" and name.endswith(".monitor")):
            continue  # monitors only mirror the output; they are not microphones
        items.append((name, short_audio_label(dev.get("description") or name), name == default))
    return items


def short_audio_label(desc):
    """'Core Ultra 200H/200V Series Processors HD Audio HDMI / DisplayPort 3 Output (Stereo)'
    -> 'HDMI / DisplayPort 3'. Keeps the names distinguishable in the dropdown."""
    short = re.sub(r"^.*?HD Audio\s*", "", desc)
    short = re.sub(r"\s*\((Stereo|Mono)\)$", "", short)
    short = re.sub(r"\s+Output$", "", short)
    return short or desc


def audio_state():
    return audio_devices("sinks"), audio_devices("sources")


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

        # --- header: only the settings gear, top right (the mockup has no title)
        head = Gtk.Box()
        head.pack_end(btn(I_GEAR, self.on_settings), False, False, 0)
        root.pack_start(head, False, False, 0)

        # --- 1. volume, and audio output and input as tiles
        vol = Gtk.Box(spacing=12)
        self.mute_btn = Gtk.Button()
        paint_button(self.mute_btn, "speaker", CYAN)
        self.mute_btn.connect("clicked", self.on_mute)
        self.vol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 150, 1)
        self.vol.set_draw_value(False)
        self.vol.set_hexpand(True)
        self.vol.connect("value-changed", self.on_volume)
        vol.pack_start(self.mute_btn, False, False, 0)
        vol.pack_start(self.vol, True, True, 0)
        root.pack_start(vol, False, False, 0)

        devs = Gtk.Box(spacing=10, homogeneous=True)
        self.out_row, self.out_combo = self.make_audio_combo("speaker", self.on_sink_changed)
        self.in_row, self.in_combo = self.make_audio_combo("mic", self.on_source_changed)
        devs.pack_start(self.out_row, True, True, 0)
        devs.pack_start(self.in_row, True, True, 0)
        root.pack_start(devs, False, False, 0)

        # --- 2. brightness
        bri = Gtk.Box(spacing=12)
        bri.pack_start(icon_image("sun"), False, False, 0)
        self.bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 100, 1)
        self.bright.set_draw_value(False)
        self.bright.set_hexpand(True)
        self.bright.connect("value-changed", self.on_brightness)
        bri.pack_start(self.bright, True, True, 0)
        root.pack_start(bri, False, False, 0)

        # --- 3. Wi-Fi and Bluetooth tiles; clicking a tile's name opens its list
        tiles = Gtk.Box(spacing=10, homogeneous=True)
        self.wifi_tile, self.wifi_switch, self.wifi_status, _ = self.make_tile(
            "wifi", "Wi-Fi", self.on_wifi_switch, lambda: self.toggle_fold(self.wifi_rev, self.load_wifi))
        self.bt_tile, self.bt_switch, self.bt_status, _ = self.make_tile(
            "bluetooth", "Bluetooth", self.on_bt_switch, lambda: self.toggle_fold(self.bt_rev, self.load_bt))
        tiles.pack_start(self.wifi_tile, True, True, 0)
        tiles.pack_start(self.bt_tile, True, True, 0)
        root.pack_start(tiles, False, False, 0)

        self.wifi_list = self.make_list(self.on_wifi_row)
        self.wifi_rev = Gtk.Revealer(reveal_child=False)
        self.wifi_rev.add(self.wifi_list.scroll)
        root.pack_start(self.wifi_rev, False, False, 0)
        self.bt_list = self.make_list(self.on_bt_row)
        self.bt_rev = Gtk.Revealer(reveal_child=False)
        self.bt_rev.add(self.bt_list.scroll)
        root.pack_start(self.bt_rev, False, False, 0)

        # --- 4 and 5. AirPlay mirror and do not disturb: big toggles side by side
        toggles = Gtk.Box(spacing=10, homogeneous=True)
        self.airplay = Gtk.ToggleButton()
        self.airplay.set_tooltip_text("Espejo iPhone / iPad")
        self.airplay.get_style_context().add_class("tg")
        self.airplay.connect("toggled", self.on_airplay)
        self.dnd = Gtk.ToggleButton()
        self.dnd.set_tooltip_text("No molestar")
        self.dnd.get_style_context().add_class("tg")
        self.dnd.connect("toggled", self.on_dnd)
        toggles.pack_start(self.airplay, True, True, 0)
        toggles.pack_start(self.dnd, True, True, 0)
        root.pack_start(toggles, False, False, 0)

        # --- 6. power profile
        prof = Gtk.Box(spacing=8, homogeneous=True)
        self.prof_btns = {}
        self.prof_icons = {}
        for key, name, icon_name in (("power-saver", "Ahorro", "leaf"),
                                     ("balanced", "Normal", "balance"),
                                     ("performance", "Potencia", "bolt")):
            b = Gtk.Button()
            b.set_tooltip_text(name)
            b.get_style_context().add_class("pf")
            paint_button(b, icon_name, FG)
            b.connect("clicked", lambda _b, k=key: (run_quiet(["powerprofilesctl", "set", k]), self.refresh_fast()))
            self.prof_btns[key] = b
            self.prof_icons[key] = icon_name
            prof.pack_start(b, True, True, 0)
        root.pack_start(prof, False, False, 0)

        # --- 7. cast and power, always at the bottom
        bottom = Gtk.Box(spacing=8, homogeneous=True)
        bottom.pack_start(icon_button("monitor", FG, self.on_cast, "act"), True, True, 0)
        bottom.pack_start(icon_button("moon", FG, lambda _b: run_quiet(["systemctl", "suspend"]), "act"), True, True, 0)
        bottom.pack_start(icon_button("reboot", PINK, self.on_reboot, "act"), True, True, 0)
        bottom.pack_start(icon_button("power", PINK, self.on_poweroff, "act"), True, True, 0)
        root.pack_start(bottom, False, False, 0)

        self.guard = False
        self.refresh_fast()
        self.load_wifi()
        self.load_bt()
        GLib.timeout_add_seconds(5, self.refresh_fast)

    # ---- lists -----------------------------------------------------------
    def make_tile(self, icon_name, title, on_switch, on_open):
        """Tile: drawn icon, state (device name) and title, switch on the right.
        Clicking the text part calls on_open (it opens the list)."""
        tile = Gtk.Box(spacing=10)
        tile.get_style_context().add_class("tile")
        info = Gtk.EventBox()
        info.connect("button-press-event", lambda _w, _e: on_open())
        inner = Gtk.Box(spacing=10)
        inner.pack_start(icon_image(icon_name, CYAN, 22), False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        status = Gtk.Label(label="", xalign=0)
        status.get_style_context().add_class("tile-title")
        status.set_ellipsize(Pango.EllipsizeMode.END)
        status.set_max_width_chars(12)
        name = Gtk.Label(label=title, xalign=0)
        name.get_style_context().add_class("tile-status")
        text.pack_start(status, False, False, 0)
        text.pack_start(name, False, False, 0)
        inner.pack_start(text, True, True, 0)
        info.add(inner)
        sw = Gtk.Switch()
        sw.connect("notify::active", on_switch)
        tile.pack_start(info, True, True, 0)
        tile.pack_end(sw, False, False, 0)
        return tile, sw, status, None

    @staticmethod
    def toggle_fold(revealer, loader=None):
        """Open or close a device/network list; opening it also refreshes the list."""
        on = not revealer.get_reveal_child()
        revealer.set_reveal_child(on)
        if on and loader:
            loader()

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

    def on_airplay(self, button):
        if self.guard:
            return
        action = "start" if button.get_active() else "stop"
        self.in_thread(lambda: run_quiet([AIRPLAY, action]), lambda _r: (self.refresh_fast(), False)[1])

    def set_dnd_label(self, on):
        self.dnd.set_tooltip_text("No molestar: activo" if on else "No molestar")
        paint_button(self.dnd, "minus", DARK if on else FG)

    def refresh_fast(self):
        self.guard = True
        try:
            paused = out(["dunstctl", "is-paused"]) == "true"
            self.dnd.set_active(paused)
            self.set_dnd_label(paused)
            on_air = out([AIRPLAY, "status"]) == "on"
            self.airplay.set_active(on_air)
            paint_button(self.airplay, "phone", DARK if on_air else FG)
            self.wifi_switch.set_active(wifi_enabled())
            self.bt_switch.set_active(bt_powered())
            current = out(["powerprofilesctl", "get"])
            for key, b in self.prof_btns.items():
                on = key == current
                if on:
                    b.get_style_context().add_class("active")
                else:
                    b.get_style_context().remove_class("active")
                paint_button(b, self.prof_icons[key], DARK if on else FG)
            vol_txt = out(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
            pct = next((int(p.rstrip("%")) for p in vol_txt.split() if p.endswith("%") and p.rstrip("%").isdigit()), None)
            if pct is not None:
                self.vol.set_value(pct)
            muted = out(["pactl", "get-sink-mute", "@DEFAULT_SINK@"]).endswith("yes")
            paint_button(self.mute_btn, "mute" if muted else "speaker", PINK if muted else CYAN)
            cur, mx = out(["brightnessctl", "get"]), out(["brightnessctl", "max"])
            if cur.isdigit() and mx.isdigit() and int(mx):
                self.bright.set_value(round(int(cur) * 100 / int(mx)))
        finally:
            self.guard = False
        self.load_audio()
        return True

    def on_volume(self, scale):
        if not self.guard:
            run_quiet(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{int(scale.get_value())}%"])

    def on_mute(self, _b):
        run_quiet(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"])
        self.refresh_fast()

    def make_audio_combo(self, glyph, handler):
        """A row with an icon and a dropdown of devices (model: id, label)."""
        row = Gtk.Box(spacing=8)
        row.get_style_context().add_class("devtile")
        row.pack_start(icon_image(glyph, CYAN, 18), False, False, 0)
        combo = Gtk.ComboBox.new_with_model(Gtk.ListStore(str, str))
        cell = Gtk.CellRendererText()
        cell.set_property("ellipsize", Pango.EllipsizeMode.END)
        # fixed width: otherwise the longest device name widens the whole panel
        cell.set_property("width-chars", 10)
        cell.set_property("max-width-chars", 10)
        combo.pack_start(cell, True)
        combo.add_attribute(cell, "text", 1)
        combo.set_hexpand(True)
        combo.connect("changed", handler)
        row.pack_start(combo, True, True, 0)
        return row, combo

    def load_audio(self):
        self.in_thread(audio_state, self.apply_audio)

    def apply_audio(self, state):
        sinks, sources = state
        self.fill_audio_combo(self.out_combo, sinks)
        self.fill_audio_combo(self.in_combo, sources)
        return False

    def fill_audio_combo(self, combo, items):
        """Rebuilds the list only when the devices change, so an open dropdown is not reset."""
        store = combo.get_model()
        if [row[0] for row in store] != [name for name, _l, _d in items]:
            self.guard = True
            store.clear()
            for name, label_, _d in items:
                store.append([name, label_])
            self.guard = False
        for idx, (_name, _l, is_default) in enumerate(items):
            if is_default:
                self.guard = True
                combo.set_active(idx)
                self.guard = False
                break

    def on_sink_changed(self, combo):
        if self.guard or combo.get_active_iter() is None:
            return
        name = combo.get_model()[combo.get_active_iter()][0]
        self.in_thread(lambda: run_quiet(["pactl", "set-default-sink", name]), lambda _r: self.load_audio())

    def on_source_changed(self, combo):
        if self.guard or combo.get_active_iter() is None:
            return
        name = combo.get_model()[combo.get_active_iter()][0]
        self.in_thread(lambda: run_quiet(["pactl", "set-default-source", name]), lambda _r: self.load_audio())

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
