#!/usr/bin/env python3
"""App menu for i3 (opened from the bar's menu icon).

Left: a 4x5 grid of installed apps with a search box (Enter launches the first match).
Right: the 9 workspaces with the windows open in each; click a window to focus it,
click a workspace number to switch to it. Closes when you click elsewhere.
"""
import theme  # colours of the desktop theme (~/.config/theme)
import json
import os
import socket
import struct
import subprocess

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

GLib.set_prgname("widget-appmenu")

COLS, ROWS = 4, 5
PAGE = COLS * ROWS
I_PREV, I_NEXT = chr(0xF053), chr(0xF054)
TILE_W, TILE_H = 104, 92
ICON = 40
RIGHT_W = 340
APP_DIRS = ["/usr/share/applications", os.path.expanduser("~/.local/share/applications"),
            "/var/lib/flatpak/exports/share/applications",
            os.path.expanduser("~/.local/share/flatpak/exports/share/applications")]
IGNORE_CLASSES = {"Polybar", "i3bar"}

PALETTE = {"bg": "#272727", "border": "#383838", "sel": "#383838", "cyan": "#6fc3c8",
           "fg": "#d6d3e4", "muted": "#8e89a8", "pink": "#e5707a"}
CSS = f"""
window {{ background-color: {PALETTE['bg']}; border: 1px solid {PALETTE['border']}; }}
label, button, entry {{ font-family: "Iosevka Nerd Font"; color: {PALETTE['fg']}; font-size: 9pt; }}
entry {{ background: {PALETTE['sel']}; border: none; border-radius: 0; padding: 4px 8px; }}
.tile {{ background: transparent; border: 1px solid transparent; border-radius: 0; padding: 6px; }}
.tile:hover {{ background: {PALETTE['sel']}; border-color: {PALETTE['cyan']}; }}
.tile-name {{ color: {PALETTE['muted']}; font-size: 8pt; }}
.ws-head {{ color: {PALETTE['cyan']}; font-weight: bold; font-size: 10pt; }}
.ws-head.current {{ color: {PALETTE['pink']}; }}
.ws-empty {{ color: {PALETTE['muted']}; font-size: 8pt; }}
.win {{ background: transparent; border: none; padding: 4px 6px; }}
.win:hover {{ background: {PALETTE['sel']}; }}
.win-cls {{ color: {PALETTE['cyan']}; }}
.win-title {{ color: {PALETTE['muted']}; font-size: 8pt; }}
.sep {{ background-color: {PALETTE['border']}; min-height: 1px; }}
.card, .card-current {{ background-color: {PALETTE['bg']}; border-radius: 0; box-shadow: none; padding: 4px; }}
.card {{ border: 1px solid {PALETTE['border']}; }}
.card-current {{ border: 1px solid {PALETTE['cyan']}; }}
.card button, .card-current button {{ background: transparent; border: none; border-radius: 0; box-shadow: none; }}
.card button:hover, .card-current button:hover {{ background: {PALETTE['sel']}; }}
.card-count {{ color: {PALETTE['muted']}; font-size: 8pt; }}
.dot {{ color: {PALETTE['muted']}; padding: 0 2px; }}
.dot-on {{ color: {PALETTE['cyan']}; padding: 0 2px; }}
button {{ background: transparent; border: none; border-radius: 0; padding: 0; box-shadow: none; }}
scrolledwindow {{ background: transparent; }}
"""


# ----------------------------------------------------------------- apps ---
def list_apps():
    seen, apps = set(), []
    for d in APP_DIRS:
        if not os.path.isdir(d):
            continue
        for fname in sorted(os.listdir(d)):
            if not fname.endswith(".desktop"):
                continue
            path = os.path.join(d, fname)
            entry = {}
            try:
                with open(path, encoding="utf-8", errors="ignore") as fh:
                    in_main = False
                    for line in fh:
                        line = line.strip()
                        if line == "[Desktop Entry]":
                            in_main = True
                        elif line.startswith("["):
                            in_main = False
                        elif in_main and "=" in line:
                            k, v = line.split("=", 1)
                            if k in ("Name", "Icon", "Type", "NoDisplay", "Hidden") and k not in entry:
                                entry[k] = v
            except OSError:
                continue
            if entry.get("Type", "Application") != "Application":
                continue
            if entry.get("NoDisplay") == "true" or entry.get("Hidden") == "true":
                continue
            name = entry.get("Name", fname[:-8])
            if name in seen:
                continue
            seen.add(name)
            apps.append({"name": name, "icon": entry.get("Icon", "application-x-executable"), "path": path})
    apps.sort(key=lambda a: a["name"].lower())
    return apps


def icon_widget(icon_name, size=ICON):
    if icon_name.startswith("/") and os.path.exists(icon_name):
        try:
            pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(icon_name, size, size, True)
            return Gtk.Image.new_from_pixbuf(pix)
        except GLib.Error:
            pass
    img = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.DIALOG)
    img.set_pixel_size(size)
    return img


# ------------------------------------------------------------------ i3 ----
def i3_request(msg_type):
    path = subprocess.run(["i3", "--get-socketpath"], capture_output=True, text=True).stdout.strip()
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(path)
    sock.sendall(b"i3-ipc" + struct.pack("<II", 0, msg_type))
    hdr = b""
    while len(hdr) < 14:
        hdr += sock.recv(14 - len(hdr))
    n = struct.unpack("<I", hdr[6:10])[0]
    body = b""
    while len(body) < n:
        body += sock.recv(n - len(body))
    sock.close()
    return json.loads(body)


def workspaces_with_windows():
    """{workspace name: [window dicts]} for workspaces 1..9, plus the focused workspace name."""
    ws_info = i3_request(1)
    current = next((w["name"] for w in ws_info if w.get("focused")), "")
    buckets = {str(n): [] for n in range(1, 10)}

    def walk(node, ws):
        if node.get("type") == "workspace":
            ws = node.get("name", "")
        props = node.get("window_properties") or {}
        if node.get("window") is not None or props:
            cls = props.get("class", "")
            if cls and cls not in IGNORE_CLASSES and not cls.startswith("widget-") and ws in buckets:
                buckets[ws].append({"id": node["id"], "cls": cls,
                                    "title": node.get("name", "") or "", "focused": bool(node.get("focused"))})
        for key in ("nodes", "floating_nodes"):
            for child in node.get(key, []):
                walk(child, ws)

    walk(i3_request(4), "")
    return buckets, current


_ICON_CACHE = {}


def window_icon_name(cls):
    """Icon for a window class, from its .desktop file if there is one."""
    if cls in _ICON_CACHE:
        return _ICON_CACHE[cls]
    name = None
    low = cls.lower()
    for d in APP_DIRS:
        if not os.path.isdir(d):
            continue
        for fname in os.listdir(d):
            if not fname.endswith(".desktop"):
                continue
            try:
                with open(os.path.join(d, fname), encoding="utf-8", errors="ignore") as fh:
                    text = fh.read()
            except OSError:
                continue
            wm = next((l.split("=", 1)[1].strip() for l in text.splitlines() if l.startswith("StartupWMClass=")), "")
            if wm.lower() == low or fname[:-8].lower().endswith(low):
                name = next((l.split("=", 1)[1].strip() for l in text.splitlines() if l.startswith("Icon=")), None)
                if name:
                    break
        if name:
            break
    theme = Gtk.IconTheme.get_default()
    if not name or not (name.startswith("/") or theme.has_icon(name)):
        name = low if theme.has_icon(low) else "application-x-executable"
    _ICON_CACHE[cls] = name
    return name


# ------------------------------------------------------------------- UI ----
def label(text, css=None, xalign=0.0):
    lbl = Gtk.Label(label=text, xalign=xalign)
    if css:
        lbl.get_style_context().add_class(css)
    return lbl


class AppMenu(Gtk.Window):
    def __init__(self):
        super().__init__(title="widget-appmenu")
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_default_size(COLS * (TILE_W + 6) + RIGHT_W + 60, ROWS * (TILE_H + 6) + 60)
        self.connect("destroy", Gtk.main_quit)
        self.connect("key-press-event", self.on_key)
        self.connect("focus-in-event", self.on_focus_in)
        self.connect("focus-out-event", self.on_focus_out)
        self.had_focus = False

        provider = Gtk.CssProvider()
        provider.load_from_data(theme.recolor(CSS).encode())
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.apps = list_apps()

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        for side in ("top", "bottom", "start", "end"):
            getattr(root, f"set_margin_{side}")(12)
        self.add(root)

        # left: search and the 4x5 grid of apps
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.search = Gtk.Entry()
        self.search.set_placeholder_text("buscar app")
        self.search.connect("changed", lambda _e: (setattr(self, "page", 0), self.build_grid()))
        self.search.connect("activate", lambda _e: self.launch_first())
        left.pack_start(self.search, False, False, 0)
        self.grid = Gtk.Grid(column_spacing=6, row_spacing=6, column_homogeneous=True)
        left.pack_start(self.grid, False, False, 0)
        # pager: arrows and one dot per page
        self.page = 0
        pager = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        self.prev_btn = Gtk.Button(label=I_PREV)
        self.prev_btn.connect("clicked", lambda _b: self.go_page(self.page - 1))
        self.next_btn = Gtk.Button(label=I_NEXT)
        self.next_btn.connect("clicked", lambda _b: self.go_page(self.page + 1))
        self.dots = Gtk.Box(spacing=4)
        pager.pack_start(self.prev_btn, False, False, 0)
        pager.pack_start(self.dots, False, False, 0)
        pager.pack_start(self.next_btn, False, False, 0)
        left.pack_start(pager, False, False, 0)
        root.pack_start(left, False, False, 0)

        sep = Gtk.Box()
        sep.get_style_context().add_class("sep")
        sep.set_size_request(1, -1)
        root.pack_start(sep, False, False, 12)

        # right: the 9 workspaces with their windows
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_size_request(RIGHT_W, -1)
        scroll.set_max_content_height(ROWS * (TILE_H + 6))  # same height as the 4x5 grid
        scroll.set_propagate_natural_height(True)
        self.wsbox = Gtk.Grid(column_spacing=6, row_spacing=6, column_homogeneous=True)
        scroll.add(self.wsbox)
        root.pack_start(scroll, False, False, 0)  # fixed width column on the right

    # ---- grid -----------------------------------------------------------
    def all_filtered(self):
        text = self.search.get_text().strip().lower()
        return [a for a in self.apps if text in a["name"].lower()] if text else self.apps

    def page_count(self):
        return max(1, -(-len(self.all_filtered()) // PAGE))

    def go_page(self, page):
        self.page = max(0, min(page, self.page_count() - 1))
        self.build_grid()

    def filtered_apps(self):
        apps = self.all_filtered()
        return apps[self.page * PAGE:(self.page + 1) * PAGE]

    def update_pager(self):
        total = self.page_count()
        for child in self.dots.get_children():
            self.dots.remove(child)
        for i in range(total):
            dot = Gtk.Button(label="●" if i == self.page else "○")
            dot.get_style_context().add_class("dot-on" if i == self.page else "dot")
            dot.connect("clicked", lambda _b, n=i: self.go_page(n))
            self.dots.pack_start(dot, False, False, 0)
        self.prev_btn.set_sensitive(self.page > 0)
        self.next_btn.set_sensitive(self.page < total - 1)
        self.dots.show_all()

    def build_grid(self):
        for child in self.grid.get_children():
            self.grid.remove(child)
        self.update_pager()
        for n, app in enumerate(self.filtered_apps()):
            tile = Gtk.Button()
            tile.get_style_context().add_class("tile")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            box.set_size_request(TILE_W - 12, TILE_H - 12)
            box.pack_start(icon_widget(app["icon"]), False, False, 0)
            name = label(app["name"], "tile-name", 0.5)
            name.set_ellipsize(3)
            name.set_max_width_chars(12)
            box.pack_start(name, False, False, 0)
            tile.add(box)
            tile.connect("clicked", lambda _b, p=app["path"]: self.launch(p))
            self.grid.attach(tile, n % COLS, n // COLS, 1, 1)
        self.grid.show_all()

    def launch_first(self):
        apps = self.filtered_apps()
        if apps:
            self.launch(apps[0]["path"])

    def launch(self, desktop_path):
        subprocess.Popen(["gio", "launch", desktop_path], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.hide_menu()

    # ---- workspaces -----------------------------------------------------
    def build_workspaces(self):
        for child in self.wsbox.get_children():
            self.wsbox.remove(child)
        buckets, current = workspaces_with_windows()
        for n, name in enumerate(sorted(buckets, key=int)):
            self.wsbox.attach(self.make_card(name, buckets[name], name == current), n % 2, n // 2, 1, 1)
        self.wsbox.show_all()

    def make_card(self, name, wins, is_current):
        """One workspace as a bordered rectangle: number + count, then its windows."""
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        card.get_style_context().add_class("card-current" if is_current else "card")
        head = Gtk.Button()
        head.connect("clicked", self.on_workspace, name)
        hb = Gtk.Box(spacing=6)
        num = label(name, "ws-head")
        if is_current:
            num.get_style_context().add_class("current")
        cnt = label(f"{len(wins)} ventana{'s' if len(wins) != 1 else ''}" if wins else "vacío",
                    "card-count", 1.0)
        hb.pack_start(num, False, False, 0)
        hb.pack_start(cnt, True, True, 0)
        head.add(hb)
        card.pack_start(head, False, False, 0)
        for w in wins[:6]:
            row = Gtk.Button()
            row.get_style_context().add_class("win")
            rb = Gtk.Box(spacing=6)
            rb.pack_start(icon_widget(window_icon_name(w["cls"]), 18), False, False, 0)
            title = label(w["cls"], "win-cls")
            title.set_ellipsize(3)
            title.set_hexpand(True)
            rb.pack_start(title, True, True, 0)
            row.add(rb)
            row.connect("clicked", self.on_window, w["id"])
            card.pack_start(row, False, False, 0)
        if len(wins) > 6:
            card.pack_start(label(f"+{len(wins) - 6} más", "card-count"), False, False, 0)
        return card

    def on_workspace(self, _b, name):
        subprocess.run(["i3-msg", f"workspace number {name}"], capture_output=True)
        self.hide_menu()

    def on_window(self, _b, con_id):
        subprocess.run(["i3-msg", f"[con_id={con_id}] focus"], capture_output=True)
        self.hide_menu()

    # ---- show / hide ----------------------------------------------------
    def pointer_x(self):
        _screen, px, _py = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
        width = self.get_preferred_width()[1] or 700
        screen_w = self.get_screen().get_width()
        return max(4, min(px - width // 2, screen_w - width - 4))

    def open_menu(self):
        self.search.set_text("")
        self.page = 0
        self.build_grid()
        self.build_workspaces()
        self.move(self.pointer_x(), 40)  # placed before showing
        self.show_all()
        self.present()
        self.search.grab_focus()

    def hide_menu(self):
        self.hide()
        GLib.timeout_add(50, self.quit_if_hidden)

    def quit_if_hidden(self):
        Gtk.main_quit()
        return False

    def on_key(self, _w, event):
        if event.keyval == 0xFF1B:
            self.hide_menu()

    def on_focus_in(self, *_a):
        self.had_focus = True
        return False

    def on_focus_out(self, *_a):
        # clicking elsewhere closes the menu (a dialog or the search box is not "elsewhere")
        if self.had_focus:
            GLib.timeout_add(250, self.maybe_close)
        return False

    def maybe_close(self):
        if not any(w.is_active() for w in Gtk.Window.list_toplevels()):
            self.hide_menu()
        return False


if __name__ == "__main__":
    win = AppMenu()
    win.open_menu()
    Gtk.main()
