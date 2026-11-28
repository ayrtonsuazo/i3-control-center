#!/usr/bin/env python3
"""Window switcher for i3 (Mod+Tab), in the style of the other widgets.

Hold Mod and press Tab to move through the open windows (most recently used first);
releasing Mod focuses the selected one and closes the panel. Each row has a button
that closes that program. Commands arrive through a FIFO written by
window-switcher-cmd.sh:  next | prev | activate
"""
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

W = 600
ROW_H = 40
MAX_ROWS = 10
RUNTIME = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
FIFO = os.path.join(RUNTIME, "window-switcher.fifo")
IGNORE_CLASSES = {"Polybar", "i3bar"}
PALETTE = {"bg": "#2b2938", "border": "#3a3750", "sel": "#3a3750", "cyan": "#6fc3c8",
           "fg": "#d6d3e4", "muted": "#8e89a8", "pink": "#e5707a"}
I_CLOSE = chr(0xF00D)

CSS = f"""
window {{ background-color: {PALETTE['bg']}; border: 1px solid {PALETTE['border']}; }}
label, button {{ font-family: "Iosevka Nerd Font"; color: {PALETTE['fg']}; font-size: 11pt; }}
.cls {{ color: {PALETTE['cyan']}; font-weight: bold; }}
.title {{ color: {PALETTE['muted']}; font-size: 9pt; }}
.ws {{ color: {PALETTE['muted']}; font-size: 9pt; }}
.close {{ color: {PALETTE['pink']}; }}
.sel {{ background-color: {PALETTE['sel']}; }}
row {{ background: transparent; padding: 4px 8px; }}
row:hover {{ background-color: {PALETTE['sel']}; }}
list, listbox {{ background: transparent; }}
button {{ background: transparent; border: none; border-radius: 0; padding: 2px 8px; box-shadow: none; }}
button:hover {{ background: #4a4766; }}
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
        provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.mru = []          # window ids, most recently focused first
        self.entries = []      # rows currently shown
        self.index = 0
        self.visible_now = False

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        for side in ("top", "bottom", "start", "end"):
            getattr(root, f"set_margin_{side}")(10)
        self.add(root)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.listbox.connect("row-activated", self.on_row_clicked)
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll.add(self.listbox)
        root.pack_start(self.scroll, True, True, 0)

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
        for child in self.listbox.get_children():
            self.listbox.remove(child)
        for entry in self.entries:
            row = Gtk.ListBoxRow()
            row.entry_id = entry["id"]
            box = Gtk.Box(spacing=10)
            cls = Gtk.Label(label=entry["cls"], xalign=0)
            cls.get_style_context().add_class("cls")
            cls.set_size_request(150, -1)
            title = Gtk.Label(label=entry["title"], xalign=0)
            title.get_style_context().add_class("title")
            title.set_ellipsize(3)
            title.set_hexpand(True)
            ws = Gtk.Label(label=entry["ws"])
            ws.get_style_context().add_class("ws")
            close = Gtk.Button(label=I_CLOSE)
            close.get_child().get_style_context().add_class("close")
            close.connect("clicked", self.on_close_clicked, entry["id"])
            box.pack_start(cls, False, False, 0)
            box.pack_start(title, True, True, 0)
            box.pack_start(ws, False, False, 0)
            box.pack_end(close, False, False, 0)
            row.add(box)
            self.listbox.add(row)
        self.listbox.show_all()
        rows = max(1, min(len(self.entries), MAX_ROWS))
        self.scroll.set_size_request(-1, rows * ROW_H)
        self.index = 1 if len(self.entries) > 1 else 0
        self.highlight()

    def highlight(self):
        for i, row in enumerate(self.listbox.get_children()):
            ctx = row.get_style_context()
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
        self.set_default_size(W, -1)
        x = max(0, (screen.get_width() - W) // 2)
        rows = max(1, min(len(self.entries), MAX_ROWS))
        y = max(0, (screen.get_height() - (rows * ROW_H + 40)) // 2)
        self.move(x, y)
        self.show_all()
        self.visible_now = True

    def close_panel(self):
        self.hide()
        self.visible_now = False

    def activate(self):
        if self.visible_now and self.entries:
            target = self.entries[self.index]["id"]
            subprocess.Popen(["i3-msg", f"[con_id={target}] focus"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.close_panel()

    def on_row_clicked(self, _lb, row):
        self.index = self.listbox.get_children().index(row)
        self.activate()

    def on_close_clicked(self, _btn, con_id):
        subprocess.Popen(["i3-msg", f"[con_id={con_id}] kill"],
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
