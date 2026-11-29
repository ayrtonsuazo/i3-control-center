#!/usr/bin/env python3
"""Window switcher for i3 (Mod+Tab), in the style of the other widgets.

Hold Mod and press Tab to move through the open windows (most recently used first);
releasing Mod focuses the selected one and closes the panel. Each row has a button
that closes that program. Commands arrive through a FIFO written by
window-switcher-cmd.sh:  next | prev | activate
"""
import theme  # colours of the desktop theme (~/.config/theme)
import json
import os
import socket
import struct
import subprocess
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

GLib.set_prgname("widget-switcher")

W = 620
TILE = 118
ICON = 56
COLS = 5
MAX_ROWS = 15
RUNTIME = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
FIFO = os.path.join(RUNTIME, "window-switcher.fifo")
IGNORE_CLASSES = {"Polybar", "i3bar"}
PALETTE = {"bg": "#272727", "border": "#383838", "sel": "#383838", "cyan": "#6fc3c8",
           "fg": "#d6d3e4", "muted": "#8e89a8", "pink": "#e5707a"}
I_CLOSE = chr(0xF00D)

CSS = f"""
window {{ background-color: {PALETTE['bg']}; border: 1px solid {PALETTE['border']}; }}
label {{ font-family: "Iosevka Nerd Font"; color: {PALETTE['fg']}; font-size: 9pt; }}
.tile {{ background: transparent; border: 1px solid transparent; border-radius: 0; padding: 8px 4px 4px 4px; }}
.tile.sel {{ background-color: {PALETTE['sel']}; border-color: {PALETTE['cyan']}; }}
.name {{ color: {PALETTE['muted']}; }}
.close {{ color: {PALETTE['pink']}; background: transparent; border: none; padding: 0 4px; font-family: "Iosevka Nerd Font"; }}
.close:hover {{ background: #4a4a4a; }}
"""


# ---------------------------------------------------------------- i3 IPC ---
def i3_socket_path():
    return subprocess.run(["i3", "--get-socketpath"], capture_output=True, text=True).stdout.strip()


class I3Conn:
    def __init__(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(i3_socket_path())

    def send(self, msg_type, payload=b""):
        self.sock.sendall(b"i3-ipc" + struct.pack("<II", len(payload), msg_type) + payload)

    def recv(self):
        hdr = self._read(14)
        n, t = struct.unpack("<II", hdr[6:14])
        return t, json.loads(self._read(n))

    def _read(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("i3 closed the socket")
            buf += chunk
        return buf


def request(msg_type, payload=b""):
    conn = I3Conn()
    conn.send(msg_type, payload)
    return conn.recv()[1]


def list_windows():
    """All real windows in the tree, with class, title and workspace."""
    tree = request(4)
    found = []

    def walk(node, ws):
        if node.get("type") == "workspace":
            ws = node.get("name", "")
        props = node.get("window_properties") or {}
        if node.get("window") is not None or props:
            cls = props.get("class", "")
            if cls and cls not in IGNORE_CLASSES and not cls.startswith("widget-") \
                    and not (props.get("title", "") or node.get("name", "")).startswith("widget-"):
                found.append({"id": node["id"], "cls": cls,
                              "title": node.get("name", "") or "", "ws": ws})
        for key in ("nodes", "floating_nodes"):
            for child in node.get(key, []):
                walk(child, ws)

    walk(tree, "")
    return found


_ICON_CACHE = {}


def app_icon_name(cls):
    """Icon name for a window class: from its .desktop file, else a generic icon."""
    if cls in _ICON_CACHE:
        return _ICON_CACHE[cls]
    name = None
    theme = Gtk.IconTheme.get_default()
    dirs = ["/usr/share/applications", os.path.expanduser("~/.local/share/applications"),
            "/var/lib/flatpak/exports/share/applications",
            os.path.expanduser("~/.local/share/flatpak/exports/share/applications")]
    low = cls.lower()
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for fname in os.listdir(d):
            if not fname.endswith(".desktop"):
                continue
            path = os.path.join(d, fname)
            try:
                with open(path, encoding="utf-8", errors="ignore") as fh:
                    text = fh.read()
            except OSError:
                continue
            wm = next((l.split("=", 1)[1].strip() for l in text.splitlines()
                       if l.startswith("StartupWMClass=")), "")
            if wm.lower() == low or fname[:-8].lower().endswith(low):
                icon = next((l.split("=", 1)[1].strip() for l in text.splitlines()
                             if l.startswith("Icon=")), "")
                if icon:
                    name = icon
                    break
        if name:
            break
    if not name or not theme.has_icon(name):
        name = low if theme.has_icon(low) else "application-x-executable"
    _ICON_CACHE[cls] = name
    return name


# ------------------------------------------------------------------- UI ----
class Switcher(Gtk.Window):
    def __init__(self):
        super().__init__(title="widget-switcher")
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_accept_focus(False)  # the focused app keeps focus until we activate
        self.set_default_size(W, -1)
        self.connect("destroy", Gtk.main_quit)

        provider = Gtk.CssProvider()
        provider.load_from_data(theme.recolor(CSS).encode())
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.mru = []          # window ids, most recently focused first
        self.entries = []      # rows currently shown
        self.index = 0
        self.visible_now = False

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        for side in ("top", "bottom", "start", "end"):
            getattr(self.root, f"set_margin_{side}")(12)
        self.add(self.root)
        self.grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)
        self.root.pack_start(self.grid, True, True, 0)
        self.tiles = []

        self.mod_seen = False
        GLib.timeout_add(60, self.watch_mod)
        self.seed_mru()
        threading.Thread(target=self.event_loop, daemon=True).start()
        threading.Thread(target=self.command_loop, daemon=True).start()
        self.hide()

    # ---- focus history from i3 events -------------------------------------
    def seed_mru(self):
        self.mru = [w["id"] for w in list_windows()]

    def event_loop(self):
        while True:
            try:
                conn = I3Conn()
                conn.send(2, b'["window"]')
                conn.recv()
                while True:
                    t, ev = conn.recv()
                    if t != 0x80000003:
                        continue
                    con = ev.get("container", {})
                    cid = con.get("id")
                    if ev.get("change") == "focus" and cid is not None:
                        self.mru = [cid] + [w for w in self.mru if w != cid]
                    elif ev.get("change") == "close" and cid is not None:
                        self.mru = [w for w in self.mru if w != cid]
            except (OSError, ConnectionError, ValueError):
                pass
            threading.Event().wait(1)

    # ---- commands from the FIFO --------------------------------------------
    def command_loop(self):
        if not os.path.exists(FIFO):
            os.mkfifo(FIFO, 0o600)
        while True:
            with open(FIFO, encoding="utf-8") as fh:
                for line in fh:
                    cmd = line.strip()
                    if cmd in ("next", "prev", "activate"):
                        GLib.idle_add(self.handle, cmd)

    def handle(self, cmd):
        if cmd == "activate":
            self.activate()
        elif self.visible_now:
            step = 1 if cmd == "next" else -1
            self.move_selection(step)
        else:
            self.open_panel()
            self.move_selection(1 if cmd == "next" else -1)
        return False

    # ---- panel --------------------------------------------------------------
    def build_rows(self):
        wins = {w["id"]: w for w in list_windows()}
        order = [wid for wid in self.mru if wid in wins]
        order += [wid for wid in wins if wid not in order]
        self.entries = [wins[wid] for wid in order][:MAX_ROWS]
        for child in self.grid.get_children():
            self.grid.remove(child)
        self.tiles = []
        for n, entry in enumerate(self.entries):
            tile = self.make_tile(entry, n)
            self.tiles.append(tile)
            self.grid.attach(tile, n % COLS, n // COLS, 1, 1)
        self.grid.show_all()
        self.index = 1 if len(self.entries) > 1 else 0
        self.highlight()

    def make_tile(self, entry, n):
        box = Gtk.EventBox()
        box.set_visible_window(False)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        inner.get_style_context().add_class("tile")
        inner.set_size_request(TILE, TILE)
        head = Gtk.Box()
        head.pack_start(Gtk.Box(), True, True, 0)
        close = Gtk.Button(label=I_CLOSE)
        close.get_style_context().add_class("close")
        close.connect("clicked", self.on_close_clicked, entry["id"])
        head.pack_end(close, False, False, 0)
        image = Gtk.Image.new_from_icon_name(app_icon_name(entry["cls"]), Gtk.IconSize.DIALOG)
        image.set_pixel_size(ICON)
        name = Gtk.Label(label=entry["cls"])
        name.get_style_context().add_class("name")
        name.set_ellipsize(3)
        name.set_max_width_chars(12)
        inner.pack_start(head, False, False, 0)
        inner.pack_start(image, False, False, 0)
        inner.pack_start(name, False, False, 0)
        box.add(inner)
        box.connect("button-press-event", self.on_tile_pressed, n)
        return box

    def highlight(self):
        for i, tile in enumerate(self.tiles):
            ctx = tile.get_child().get_style_context()
            if i == self.index:
                ctx.add_class("sel")
            else:
                ctx.remove_class("sel")

    def move_selection(self, step):
        if self.entries:
            self.index = (self.index + step) % len(self.entries)
            self.highlight()

    def mod_down(self):
        """True while the Super (Mod4) key is held, read from the pointer device state."""
        display = Gdk.Display.get_default()
        root = Gdk.get_default_root_window()
        _win, _x, _y, mask = root.get_device_position(display.get_default_seat().get_pointer())
        return bool(mask & Gdk.ModifierType.MOD4_MASK)

    def watch_mod(self):
        """Closing the panel when Mod is released: works even if i3 misses the release binding."""
        if self.visible_now:
            down = self.mod_down()
            if down:
                self.mod_seen = True
            elif self.mod_seen:
                self.activate()
        return True

    def open_panel(self):
        self.mod_seen = False
        self.build_rows()
        screen = self.get_screen()
        cols = max(1, min(len(self.entries), COLS))
        rows = max(1, -(-len(self.entries) // COLS))
        width = cols * TILE + (cols - 1) * 8 + 24
        height = rows * (TILE + 8) + 24
        self.set_default_size(width, height)
        x = max(0, (screen.get_width() - width) // 2)
        y = max(0, (screen.get_height() - height) // 2)
        self.move(x, y)
        self.show_all()
        self.visible_now = True

    def close_panel(self):
        self.hide()
        self.visible_now = False

    def activate(self):
        if self.visible_now and self.entries:
            target = self.entries[self.index]["id"]
            subprocess.run(["i3-msg", f"[con_id={target}] focus"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.close_panel()

    def on_tile_pressed(self, _box, event, n):
        if event.button == 1:
            self.index = n
            self.activate()
        return True

    def on_close_clicked(self, _btn, con_id):
        subprocess.run(["i3-msg", f"[con_id={con_id}] kill"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.mru = [w for w in self.mru if w != con_id]
        GLib.timeout_add(400, self.refresh_after_close)

    def refresh_after_close(self):
        if self.visible_now:
            self.build_rows()
            if not self.entries:
                self.close_panel()
        return False


if __name__ == "__main__":
    win = Switcher()
    Gtk.main()
