#!/usr/bin/env python3
"""Settings widget for i3: a movable panel with a list of sections on the left.

Opened and hidden with the gear icon in the bar (SIGUSR1). Drag it by the header;
the close button quits it. First section: wallpaper (thumbnails of ~/Imágenes/Wallpapers).
"""
import netdev  # Wi-Fi and Bluetooth helpers
import theme  # colours of the desktop theme (~/.config/theme)
import hashlib
import os
import re
import signal
import subprocess
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

GLib.set_prgname("widget-settings")

W = 640
THUMB = 180
WALL_DIR = os.path.expanduser("~/Imágenes/Wallpapers")
WALL_FILE = os.path.expanduser("~/.config/wallpaper.path")
CACHE = os.path.expanduser("~/.cache/settings-widget")
I_GEAR, I_CLOSE, I_WALL, I_MON, I_REFRESH = chr(0xF013), chr(0xF00D), chr(0xF03E), chr(0xF108), chr(0xF021)
I_THEME, I_WIFI, I_BT, I_SYNC = chr(0xF1FC), chr(0xF1EB), chr(0xF293), chr(0xF021)

CSS = b"""
window { background-color: #272727; border: 1px solid #383838; }
label, button { font-family: "Iosevka Nerd Font"; color: #d6d3e4; }
.icon { color: #6fc3c8; font-size: 12pt; }
.title { font-size: 11pt; font-weight: bold; }
.muted { color: #8e89a8; font-size: 9pt; }
.sep { background-color: #383838; min-height: 1px; }
button { background: transparent; border: 1px solid #383838; border-radius: 0; box-shadow: none; }
button:hover { background: #383838; }
button.close { color: #e5707a; border: none; padding: 0 6px; }
button.section { padding: 8px 10px; border: none; }
button.section.active { background: #383838; color: #6fc3c8; }
button.tile { padding: 3px; }
button.tile.sel { border-color: #6fc3c8; }
"""


def add_class(widget, name):
    widget.get_style_context().add_class(name)


def wallpapers():
    if not os.path.isdir(WALL_DIR):
        return []
    exts = (".png", ".jpg", ".jpeg", ".webp")
    return sorted(os.path.join(WALL_DIR, f) for f in os.listdir(WALL_DIR) if f.lower().endswith(exts))


def current_wallpaper():
    try:
        with open(WALL_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def thumb_for(path):
    """Small JPEG copy of a wallpaper, cached so the big image is decoded only once."""
    os.makedirs(CACHE, exist_ok=True)
    out = os.path.join(CACHE, hashlib.sha1(path.encode()).hexdigest() + ".jpg")
    if not os.path.exists(out):
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, THUMB, THUMB, True)
        pix.savev(out, "jpeg", [], [])
    return out


def xrandr_outputs():
    """Outputs from `xrandr --query`: name, primary, active, current size and unique modes."""
    text = subprocess.run(["xrandr", "--query"], capture_output=True, text=True).stdout
    outs, cur = [], None
    for line in text.splitlines():
        if line and not line.startswith(" "):
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "connected":
                geom = next((p for p in parts if re.match(r"\d+x\d+\+", p)), "")
                cur = {"name": parts[0], "primary": "primary" in parts, "active": bool(geom),
                       "size": geom.split("+")[0] if geom else "", "modes": []}
                outs.append(cur)
            else:
                cur = None
        elif cur is not None:
            fields = line.split()
            if fields and re.match(r"\d+x\d+$", fields[0]) and fields[0] not in cur["modes"]:
                cur["modes"].append(fields[0])
    return outs


def mix(hex_a, hex_b, t):
    """Blend two colours: t=0 gives hex_a, t=1 gives hex_b."""
    a = [int(hex_a.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    b = [int(hex_b.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join("%02x" % round(x + (y - x) * t) for x, y in zip(a, b))


def set_wallpaper(path):
    os.makedirs(os.path.dirname(WALL_FILE), exist_ok=True)
    with open(WALL_FILE, "w", encoding="utf-8") as fh:
        fh.write(path)
    subprocess.run(["feh", "--bg-fill", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Settings(Gtk.Window):
    def __init__(self):
        super().__init__(title="widget-settings")
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_default_size(W, -1)
        self.set_resizable(False)
        self.connect("destroy", Gtk.main_quit)
        self.connect("key-press-event", lambda _w, e: self.destroy() if e.keyval == 0xFF1B else None)

        provider = Gtk.CssProvider()
        provider.load_from_data(theme.recolor(CSS))
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(root)

        # header: drag handle, title and close button
        handle = Gtk.EventBox()
        head = Gtk.Box(spacing=10)
        for side in ("top", "bottom", "start", "end"):
            getattr(head, f"set_margin_{side}")(10)
        gear = Gtk.Label(label=I_GEAR)
        add_class(gear, "icon")
        title = Gtk.Label(label="Configuración", xalign=0)
        add_class(title, "title")
        close = Gtk.Button(label=I_CLOSE)
        add_class(close, "close")
        close.connect("clicked", lambda _b: self.destroy())
        head.pack_start(gear, False, False, 0)
        head.pack_start(title, True, True, 0)
        head.pack_end(close, False, False, 0)
        handle.add(head)
        handle.connect("button-press-event", self.on_drag)
        root.pack_start(handle, False, False, 0)
        root.pack_start(self.sep(), False, False, 0)

        # body: sections on the left, the chosen section on the right
        body = Gtk.Box(spacing=0)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        side.set_size_request(170, -1)
        self.stack = Gtk.Stack()
        self.stack.set_hexpand(True)
        self.section_btns = {}
        sections = [("wallpaper", I_WALL, "Fondo de pantalla", self.build_wallpaper()),
                    ("displays", I_MON, "Pantallas", self.build_displays()),
                    ("theme", I_THEME, "Tema", self.build_theme()),
                    ("wifi", I_WIFI, "Wi-Fi", self.build_wifi()),
                    ("bluetooth", I_BT, "Bluetooth", self.build_bluetooth())]
        for name, glyph, text, page in sections:
            self.stack.add_named(page, name)
            b = Gtk.Button()
            add_class(b, "section")
            row = Gtk.Box(spacing=10)
            row.pack_start(Gtk.Label(label=glyph), False, False, 0)
            row.pack_start(Gtk.Label(label=text, xalign=0), True, True, 0)
            b.add(row)
            b.connect("clicked", self.show_section, name)
            self.section_btns[name] = b
            side.pack_start(b, False, False, 0)
        self.show_section(None, "wallpaper")
        for side_name in ("top", "bottom", "start", "end"):
            getattr(self.stack, f"set_margin_{side_name}")(12)
        body.pack_start(side, False, False, 0)
        body.pack_start(self.stack, True, True, 0)
        root.pack_start(body, True, True, 0)

        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, self.on_toggle)

    @staticmethod
    def sep():
        box = Gtk.Box()
        add_class(box, "sep")
        return box

    def show_section(self, _b, name):
        self.stack.set_visible_child_name(name)
        for key, b in self.section_btns.items():
            if key == name:
                add_class(b, "active")
            else:
                b.get_style_context().remove_class("active")

    # ---- wallpaper section -------------------------------------------------
    def build_wallpaper(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        heading = Gtk.Label(label="Fondo de pantalla", xalign=0)
        add_class(heading, "title")
        box.pack_start(heading, False, False, 0)
        hint = Gtk.Label(label="Elige una imagen; se aplica al momento y queda guardada.", xalign=0)
        add_class(hint, "muted")
        box.pack_start(hint, False, False, 0)

        self.grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_max_content_height(380)
        scroll.set_propagate_natural_height(True)
        scroll.add(self.grid)
        box.pack_start(scroll, True, True, 0)

        self.tiles = {}
        threading.Thread(target=self.load_thumbs, args=(wallpapers(),), daemon=True).start()
        return box

    def load_thumbs(self, paths):
        for n, path in enumerate(paths):
            try:
                thumb = thumb_for(path)
            except Exception:  # unreadable image: skip it
                continue
            GLib.idle_add(self.add_tile, path, thumb, n)

    def add_tile(self, path, thumb, n):
        btn = Gtk.Button()
        add_class(btn, "tile")
        btn.set_tooltip_text(os.path.basename(path))
        btn.add(Gtk.Image.new_from_file(thumb))
        btn.connect("clicked", self.on_pick, path)
        self.tiles[path] = btn
        self.grid.attach(btn, n % 3, n // 3, 1, 1)
        self.grid.show_all()
        self.mark_current()
        return False

    def on_pick(self, _b, path):
        set_wallpaper(path)
        self.mark_current()

    def mark_current(self):
        cur = current_wallpaper()
        for path, btn in self.tiles.items():
            if path == cur:
                add_class(btn, "sel")
            else:
                btn.get_style_context().remove_class("sel")

    # ---- displays section --------------------------------------------------
    def build_displays(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        head = Gtk.Box(spacing=8)
        heading = Gtk.Label(label="Pantallas", xalign=0)
        add_class(heading, "title")
        head.pack_start(heading, True, True, 0)
        refresh = Gtk.Button(label=I_REFRESH)
        refresh.connect("clicked", lambda _b: self.refresh_displays())
        head.pack_end(refresh, False, False, 0)
        box.pack_start(head, False, False, 0)
        hint = Gtk.Label(label="Resolución, pantalla principal y encender o apagar. Los cambios valen hasta reiniciar.",
                         xalign=0)
        hint.set_line_wrap(True)
        add_class(hint, "muted")
        box.pack_start(hint, False, False, 0)
        self.disp_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.pack_start(self.disp_box, False, False, 0)
        self.refresh_displays()
        return box

    def refresh_displays(self):
        for child in self.disp_box.get_children():
            self.disp_box.remove(child)
        outs = xrandr_outputs()
        active = [o for o in outs if o["active"]]
        if not outs:
            self.disp_box.pack_start(Gtk.Label(label="No se detectaron pantallas (xrandr).", xalign=0), False, False, 0)
        for out in outs:
            self.disp_box.pack_start(self.display_row(out, len(active)), False, False, 0)
        self.disp_box.show_all()

    def display_row(self, out, n_active):
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        add_class(frame, "tile")
        top = Gtk.Box(spacing=8)
        name = Gtk.Label(label=out["name"] + ("  · principal" if out["primary"] else ""), xalign=0)
        add_class(name, "title")
        top.pack_start(name, True, True, 0)
        state = Gtk.Button(label="Apagar" if out["active"] else "Encender")
        if out["active"] and n_active <= 1:
            state.set_sensitive(False)  # never switch off the last active screen
            state.set_tooltip_text("Es la única pantalla activa")
        state.connect("clicked", lambda _b: self.run_xrandr(
            ["--output", out["name"], "--off"] if out["active"] else ["--output", out["name"], "--auto"]))
        top.pack_end(state, False, False, 0)
        frame.pack_start(top, False, False, 0)

        if out["active"]:
            row = Gtk.Box(spacing=8)
            combo = Gtk.ComboBoxText()
            for mode in out["modes"]:
                combo.append_text(mode)
            if out["size"] in out["modes"]:
                combo.set_active(out["modes"].index(out["size"]))
            apply_btn = Gtk.Button(label="Aplicar resolución")
            apply_btn.connect("clicked", lambda _b: self.run_xrandr(
                ["--output", out["name"], "--mode", combo.get_active_text() or out["size"]]))
            row.pack_start(combo, True, True, 0)
            row.pack_start(apply_btn, False, False, 0)
            frame.pack_start(row, False, False, 0)
            if not out["primary"]:
                prim = Gtk.Button(label="Hacer principal")
                prim.connect("clicked", lambda _b: self.run_xrandr(["--output", out["name"], "--primary"]))
                frame.pack_start(prim, False, False, 0)
        return frame

    def run_xrandr(self, args):
        def work():
            subprocess.run(["xrandr"] + args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run([os.path.expanduser("~/.local/bin/wallpaper-restore.sh")],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            GLib.idle_add(self.refresh_displays)
        threading.Thread(target=work, daemon=True).start()

    # ---- theme section -----------------------------------------------------
    def build_theme(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        heading = Gtk.Label(label="Tema", xalign=0)
        add_class(heading, "title")
        box.pack_start(heading, False, False, 0)
        hint = Gtk.Label(label="Elige un tema o personaliza los colores. Se aplica a la barra, a i3 y a los widgets.",
                         xalign=0)
        hint.set_line_wrap(True)
        add_class(hint, "muted")
        box.pack_start(hint, False, False, 0)

        self.preset_btns = {}
        presets = Gtk.Box(spacing=8, homogeneous=True)
        for name, preset in theme.PRESETS.items():
            b = Gtk.Button()
            add_class(b, "tile")
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            swatches = Gtk.Box(spacing=2)
            for key in ("bg", "cyan", "purple", "pink"):
                swatches.pack_start(self.swatch(preset["widgets"][key]), False, False, 0)
            col.pack_start(swatches, False, False, 0)
            col.pack_start(Gtk.Label(label=name), False, False, 0)
            b.add(col)
            b.connect("clicked", self.on_preset, name)
            self.preset_btns[name] = b
            presets.pack_start(b, True, True, 0)
        box.pack_start(presets, False, False, 0)
        self.mark_preset()

        custom = Gtk.Grid(column_spacing=10, row_spacing=6)
        custom.set_column_homogeneous(False)
        cur = theme.load()
        self.color_btns = {}
        rows = [("bg", "Fondo de los widgets", cur["widgets"]["bg"]),
                ("cyan", "Color de acento", cur["widgets"]["cyan"]),
                ("purple", "Color secundario", cur["widgets"]["purple"]),
                ("bar_bg", "Fondo de la barra", cur["bar"]["bg"]),
                ("bar_fg", "Texto de la barra", cur["bar"]["fg"])]
        for n, (key, text, value) in enumerate(rows):
            custom.attach(Gtk.Label(label=text, xalign=0), 0, n, 1, 1)
            cb = Gtk.ColorButton()
            rgba = Gdk.RGBA()
            rgba.parse(value)
            cb.set_rgba(rgba)
            self.color_btns[key] = cb
            custom.attach(cb, 1, n, 1, 1)
        box.pack_start(custom, False, False, 4)
        apply_btn = Gtk.Button(label="Aplicar colores personalizados")
        apply_btn.connect("clicked", self.on_custom)
        box.pack_start(apply_btn, False, False, 0)
        return box

    @staticmethod
    def swatch(hex_color):
        area = Gtk.DrawingArea()
        area.set_size_request(20, 20)

        def draw(_w, cr):
            h = hex_color.lstrip("#")
            cr.set_source_rgb(*(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))
            cr.paint()
            return False
        area.connect("draw", draw)
        return area

    def mark_preset(self):
        current = theme.load()["name"]
        for name, b in self.preset_btns.items():
            if name == current:
                add_class(b, "sel")
            else:
                b.get_style_context().remove_class("sel")

    def on_preset(self, _b, name):
        preset = theme.PRESETS[name]
        theme.save(name, dict(preset["widgets"]), dict(preset["bar"]))
        self.apply_theme()
        self.mark_preset()

    def on_custom(self, _b):
        def hexof(key):
            c = self.color_btns[key].get_rgba()
            return "#%02x%02x%02x" % (round(c.red * 255), round(c.green * 255), round(c.blue * 255))
        bg, accent, purple = hexof("bg"), hexof("cyan"), hexof("purple")
        fg = theme.PRESETS["Morado"]["widgets"]["fg"]
        widgets = dict(theme.PRESETS["Morado"]["widgets"])
        widgets.update({"bg": bg, "cyan": accent, "purple": purple,
                        "border": mix(bg, fg, 0.10), "sel": mix(bg, fg, 0.18)})
        bar = dict(theme.PRESETS["Morado"]["bar"])
        bar.update({"bg": hexof("bar_bg"), "fg": hexof("bar_fg")})
        theme.save("Personalizado", widgets, bar)
        self.apply_theme()
        self.mark_preset()

    def apply_theme(self):
        threading.Thread(target=lambda: subprocess.run(
            [os.path.expanduser("~/.local/bin/theme-apply.sh")],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL), daemon=True).start()

    # ---- helpers for network sections ---------------------------------------
    @staticmethod
    def background(task, done=None):
        """Run a blocking task in a thread; call done(result) on the GTK thread."""
        def work():
            result = task()
            if done is not None:
                GLib.idle_add(done, result)
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def section_head(title_text, switch_handler=None):
        head = Gtk.Box(spacing=8)
        title = Gtk.Label(label=title_text, xalign=0)
        add_class(title, "title")
        head.pack_start(title, True, True, 0)
        sw = Gtk.Switch()
        sw.set_valign(Gtk.Align.CENTER)
        if switch_handler:
            sw.connect("notify::active", switch_handler)
        head.pack_end(sw, False, False, 0)
        return head, sw

    @staticmethod
    def net_row(title_text, subtitle, button_text, handler, data):
        row = Gtk.Box(spacing=10)
        add_class(row, "tile")
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        name = Gtk.Label(label=title_text, xalign=0)
        name.set_ellipsize(3)
        sub = Gtk.Label(label=subtitle, xalign=0)
        add_class(sub, "muted")
        texts.pack_start(name, False, False, 0)
        texts.pack_start(sub, False, False, 0)
        row.pack_start(texts, True, True, 0)
        btn = Gtk.Button(label=button_text)
        btn.connect("clicked", handler, data)
        row.pack_end(btn, False, False, 0)
        return row

    # ---- Wi-Fi section ------------------------------------------------------
    def build_wifi(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        head, self.wifi_sw = self.section_head("Wi-Fi", self.on_wifi_switch)
        refresh = Gtk.Button(label=I_REFRESH)
        refresh.connect("clicked", lambda _b: self.load_wifi())
        head.pack_end(refresh, False, False, 0)
        box.pack_start(head, False, False, 0)
        self.wifi_status = Gtk.Label(label="", xalign=0)
        add_class(self.wifi_status, "muted")
        box.pack_start(self.wifi_status, False, False, 0)
        self.wifi_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_max_content_height(380)
        scroll.set_propagate_natural_height(True)
        scroll.add(self.wifi_list)
        box.pack_start(scroll, True, True, 0)
        self.load_wifi()
        return box

    def load_wifi(self):
        self.wifi_status.set_text("Buscando redes…")
        def task():
            enabled = netdev.wifi_enabled()
            nets = netdev.wifi_networks() if enabled else []
            return enabled, nets, netdev.saved_wifi()
        self.background(task, self.fill_wifi)

    def fill_wifi(self, data):
        enabled, nets, saved = data
        self.wifi_sw.handler_block_by_func(self.on_wifi_switch)
        self.wifi_sw.set_active(enabled)
        self.wifi_sw.handler_unblock_by_func(self.on_wifi_switch)
        for child in self.wifi_list.get_children():
            self.wifi_list.remove(child)
        if not enabled:
            self.wifi_status.set_text("Wi-Fi desactivado")
        elif not nets:
            self.wifi_status.set_text("No se encontraron redes")
        else:
            self.wifi_status.set_text("")
        for net in nets:
            if net["active"]:
                sub, label = f"Conectada · {net['signal']}%", "Desconectar"
            elif net["ssid"] in saved:
                sub, label = f"Guardada · {net['signal']}%", "Conectar"
            else:
                kind = "con clave" if net["secured"] else "abierta"
                sub, label = f"{kind} · {net['signal']}%", "Conectar"
            self.wifi_list.pack_start(self.net_row(net["ssid"], sub, label, self.on_wifi_click, net), False, False, 0)
        self.wifi_list.show_all()
        return False

    def on_wifi_click(self, _b, net):
        ssid = net["ssid"]
        if net["active"]:
            self.background(lambda: netdev.out(["nmcli", "connection", "down", "id", ssid]),
                            lambda _r: self.load_wifi())
        elif ssid in netdev.saved_wifi():
            self.background(lambda: netdev.out(["nmcli", "connection", "up", "id", ssid], 30),
                            lambda _r: self.load_wifi())
        elif net["secured"]:
            pwd = self.ask_wifi_password(ssid)
            if pwd:
                self.background(lambda: netdev.out(["nmcli", "dev", "wifi", "connect", ssid, "password", pwd], 40),
                                lambda _r: self.load_wifi())
        else:
            self.background(lambda: netdev.out(["nmcli", "dev", "wifi", "connect", ssid], 40),
                            lambda _r: self.load_wifi())

    def ask_wifi_password(self, ssid):
        dlg = Gtk.Dialog(title=f"Clave de {ssid}", transient_for=self, modal=True)
        dlg.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dlg.add_button("Conectar", Gtk.ResponseType.OK)
        entry = Gtk.Entry()
        entry.set_visibility(False)
        entry.set_activates_default(True)
        dlg.set_default_response(Gtk.ResponseType.OK)
        dlg.get_content_area().pack_start(entry, True, True, 10)
        dlg.show_all()
        resp = dlg.run()
        pwd = entry.get_text() if resp == Gtk.ResponseType.OK else ""
        dlg.destroy()
        return pwd

    def on_wifi_switch(self, sw, _p):
        on = sw.get_active()
        self.background(lambda: netdev.out(["nmcli", "radio", "wifi", "on" if on else "off"]),
                        lambda _r: self.load_wifi())

    # ---- Bluetooth section --------------------------------------------------
    def build_bluetooth(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        head, self.bt_sw = self.section_head("Bluetooth", self.on_bt_switch)
        scan = Gtk.Button(label=I_SYNC)
        scan.connect("clicked", lambda _b: self.scan_bt())
        head.pack_end(scan, False, False, 0)
        box.pack_start(head, False, False, 0)
        self.bt_status = Gtk.Label(label="", xalign=0)
        add_class(self.bt_status, "muted")
        box.pack_start(self.bt_status, False, False, 0)
        self.bt_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_max_content_height(380)
        scroll.set_propagate_natural_height(True)
        scroll.add(self.bt_list)
        box.pack_start(scroll, True, True, 0)
        self.load_bt()
        return box

    def load_bt(self):
        self.bt_status.set_text("Buscando dispositivos…")
        def task():
            powered = netdev.bt_powered()
            return powered, (netdev.bt_devices() if powered else [])
        self.background(task, self.fill_bt)

    def fill_bt(self, data):
        powered, devs = data
        self.bt_sw.handler_block_by_func(self.on_bt_switch)
        self.bt_sw.set_active(powered)
        self.bt_sw.handler_unblock_by_func(self.on_bt_switch)
        for child in self.bt_list.get_children():
            self.bt_list.remove(child)
        if not powered:
            self.bt_status.set_text("Bluetooth desactivado")
        elif not devs:
            self.bt_status.set_text("No hay dispositivos; pulsa el icono para buscar")
        else:
            self.bt_status.set_text("")
        for dev in devs:
            if dev["connected"]:
                sub = "Conectado"
            elif dev["paired"]:
                sub = "Emparejado"
            else:
                sub = "Disponible"
            if not dev["paired"]:
                label, handler = "Emparejar", self.on_bt_pair
            elif dev["connected"]:
                label, handler = "Desconectar", self.on_bt_click
            else:
                label, handler = "Conectar", self.on_bt_click
            self.bt_list.pack_start(self.net_row(dev["name"], sub, label, handler, dev), False, False, 0)
        self.bt_list.show_all()
        return False

    def on_bt_click(self, _b, dev):
        verb = "disconnect" if dev["connected"] else "connect"
        self.background(lambda: netdev.out(["bluetoothctl", verb, dev["mac"]], 25), lambda _r: self.load_bt())

    def on_bt_pair(self, _b, dev):
        self.background(lambda: netdev.bt_pair(dev["mac"]), lambda _r: self.load_bt())

    def scan_bt(self):
        self.bt_status.set_text("Buscando dispositivos cercanos…")
        self.background(netdev.bt_scan, lambda _r: self.load_bt())

    def on_bt_switch(self, sw, _p):
        on = sw.get_active()
        self.background(lambda: netdev.out(["bluetoothctl", "power", "on" if on else "off"]),
                        lambda _r: self.load_bt())

    # ---- window behaviour --------------------------------------------------
    def on_drag(self, _w, event):
        if event.button == 1:
            self.begin_move_drag(1, int(event.x_root), int(event.y_root), event.time)
        return False

    def on_toggle(self):
        if self.get_visible():
            self.hide()
        else:
            self.show_all()
            self.present()
        return True


if __name__ == "__main__":
    win = Settings()
    screen = win.get_screen()
    win.move(max(0, (screen.get_width() - W) // 2), 60)
    win.show_all()
    Gtk.main()
