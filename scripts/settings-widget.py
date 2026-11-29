#!/usr/bin/env python3
"""Settings widget for i3: a movable panel with a list of sections on the left.

Opened and hidden with the gear icon in the bar (SIGUSR1). Drag it by the header;
the close button quits it. First section: wallpaper (thumbnails of ~/Imágenes/Wallpapers).
"""
import hashlib
import os
import re
import signal
import subprocess
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib, Gtk  # noqa: E402

GLib.set_prgname("widget-settings")

W = 640
THUMB = 180
WALL_DIR = os.path.expanduser("~/Imágenes/Wallpapers")
WALL_FILE = os.path.expanduser("~/.config/wallpaper.path")
CACHE = os.path.expanduser("~/.cache/settings-widget")
I_GEAR, I_CLOSE, I_WALL, I_MON, I_REFRESH = chr(0xF013), chr(0xF00D), chr(0xF03E), chr(0xF108), chr(0xF021)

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
        provider.load_from_data(CSS)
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
                    ("displays", I_MON, "Pantallas", self.build_displays())]
        for name, glyph, text, page in sections:
            self.stack.add_named(page, name)
            b = Gtk.Button(label=f"{glyph}  {text}")
            add_class(b, "section")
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
