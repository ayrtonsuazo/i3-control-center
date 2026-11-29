#!/usr/bin/env python3
"""LocalSend panel for i3 (opened from the bar icon at the right).

- Status and open/close of the LocalSend app (kept open by keepalive.py).
- Nearby devices, found from LocalSend's multicast announcements.
- Send files: click a device and choose files, or drag files onto the panel.
- Received: how many files arrived in the last 24 h, and a button to open the folder.
"""
import theme  # colours of the desktop theme (~/.config/theme)
import hashlib
import http.client
import json
import mimetypes
import os
import socket
import ssl
import struct
import subprocess
import threading
import time
import uuid

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

GLib.set_prgname("widget-localsend")

APP_ID = "org.localsend.localsend_app"
PORT = 53317
MCAST = "224.0.0.167"
PREFS = os.path.expanduser(f"~/.var/app/{APP_ID}/data/{APP_ID}/shared_preferences.json")
DEVICE_TTL = 30  # seconds a device stays listed after its last announcement
W = 520
I_OPEN, I_CLOSE, I_SEND, I_UP, I_FOLDER = chr(0xF04B), chr(0xF00D), chr(0xF1D8), chr(0xF093), chr(0xF07C)
I_DESK, I_PHONE = chr(0xF108), chr(0xF10B)

PALETTE = {"bg": "#272727", "border": "#383838", "sel": "#383838", "cyan": "#6fc3c8",
           "fg": "#d6d3e4", "muted": "#8e89a8", "pink": "#e5707a"}
CSS = f"""
window {{ background-color: {PALETTE['bg']}; border: 1px solid {PALETTE['border']}; }}
label, button {{ font-family: "Iosevka Nerd Font"; color: {PALETTE['fg']}; font-size: 10pt; }}
.title {{ color: {PALETTE['cyan']}; font-weight: bold; font-size: 11pt; }}
.muted {{ color: {PALETTE['muted']}; font-size: 8pt; }}
.on {{ color: {PALETTE['cyan']}; }}
.off {{ color: {PALETTE['muted']}; }}
.sep {{ background-color: {PALETTE['border']}; min-height: 1px; }}
.row {{ background: transparent; border: none; border-radius: 0; padding: 4px 6px; }}
.row:hover {{ background-color: {PALETTE['sel']}; }}
.drop {{ background-color: {PALETTE['sel']}; border: 1px solid {PALETTE['border']}; padding: 10px; }}
.drop-hot {{ background-color: {PALETTE['sel']}; border: 1px solid {PALETTE['cyan']}; padding: 10px; }}
button {{ background: transparent; border: none; border-radius: 0; padding: 2px 8px; box-shadow: none; }}
button:hover {{ background: {PALETTE['sel']}; }}
"""


# ------------------------------------------------------------- settings ---
def alias():
    try:
        with open(PREFS, encoding="utf-8") as fh:
            return json.load(fh).get("flutter.ls_alias", "ayrton")
    except (OSError, ValueError):
        return "ayrton"


ALIAS = alias()
FINGERPRINT = hashlib.sha256(("i3-localsend-widget-" + ALIAS).encode()).hexdigest()


def app_running():
    return subprocess.run(["pgrep", "-x", "localsend"], capture_output=True).returncode == 0


def download_dir():
    return subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True).stdout.strip() \
        or os.path.expanduser("~/Descargas")


# ------------------------------------------------------------ discovery ---
class Discovery:
    """Listens for LocalSend announcements on the multicast group and keeps a device list."""

    def __init__(self):
        self.lock = threading.Lock()
        self.devices = {}  # fingerprint -> dict
        threading.Thread(target=self.listen, daemon=True).start()

    def listen(self):
        while True:
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
                sock.bind(("", PORT))
                mreq = struct.pack("4sl", socket.inet_aton(MCAST), socket.INADDR_ANY)
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
                while True:
                    data, addr = sock.recvfrom(65535)
                    self.handle(data, addr[0])
            except OSError:
                time.sleep(3)

    def handle(self, data, ip):
        try:
            info = json.loads(data.decode("utf-8", errors="ignore"))
        except ValueError:
            return
        fp = info.get("fingerprint", "")
        if not fp or info.get("alias") == ALIAS or fp == FINGERPRINT:
            return
        with self.lock:
            self.devices[fp] = {
                "alias": info.get("alias", "?"),
                "model": info.get("deviceModel", ""),
                "type": info.get("deviceType", "desktop"),
                "ip": ip,
                "port": int(info.get("port", PORT) or PORT),
                "protocol": info.get("protocol", "https"),
                "seen": time.time(),
            }

    def nearby(self):
        now = time.time()
        with self.lock:
            live = [d for d in self.devices.values() if now - d["seen"] < DEVICE_TTL]
        return sorted(live, key=lambda d: d["alias"].lower())


# ------------------------------------------------------------- sending ---
def send_files(device, paths):
    """LocalSend protocol v2: prepare-upload, then one upload per file. Returns (ok, message)."""
    files, meta = {}, {}
    for p in paths:
        fid = str(uuid.uuid4())
        size = os.path.getsize(p)
        files[fid] = {"id": fid, "fileName": os.path.basename(p), "size": size,
                      "fileType": mimetypes.guess_type(p)[0] or "application/octet-stream"}
        meta[fid] = p
    body = json.dumps({"info": {"alias": ALIAS, "version": "2.0", "deviceModel": "Linux",
                                "deviceType": "desktop", "fingerprint": FINGERPRINT, "download": False},
                       "files": files}).encode()
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # LocalSend uses self-signed certificates on the LAN
    host, port = device["ip"], device["port"]
    try:
        conn = http.client.HTTPSConnection(host, port, context=ctx, timeout=30)
        conn.request("POST", "/api/localsend/v2/prepare-upload", body=body,
                     headers={"Content-Type": "application/json"})
        res = conn.getresponse()
        payload = res.read()
        if res.status == 204:
            return True, "enviado"
        if res.status != 200:
            return False, f"rechazado ({res.status})"
        reply = json.loads(payload)
        session, tokens = reply["sessionId"], reply.get("files", {})
        for fid, token in tokens.items():
            path = meta.get(fid)
            if not path:
                continue
            with open(path, "rb") as fh:
                up = http.client.HTTPSConnection(host, port, context=ctx, timeout=600)
                url = (f"/api/localsend/v2/upload?sessionId={session}"
                       f"&fileId={fid}&token={token}")
                up.request("POST", url, body=fh,
                           headers={"Content-Type": "application/octet-stream",
                                    "Content-Length": str(files[fid]["size"])})
                r = up.getresponse()
                r.read()
                up.close()
                if r.status != 200:
                    return False, f"error al subir ({r.status})"
        return True, f"{len(tokens)} archivo(s) enviados"
    except (OSError, ValueError, KeyError) as exc:
        return False, f"sin conexión ({exc.__class__.__name__})"


# ------------------------------------------------------------- received ---
def received_last_day():
    folder = download_dir()
    cutoff = time.time() - 24 * 3600
    try:
        names = [n for n in os.listdir(folder)
                 if os.path.getmtime(os.path.join(folder, n)) >= cutoff and not n.startswith(".")]
    except OSError:
        return 0, ""
    last = max(names, key=lambda n: os.path.getmtime(os.path.join(folder, n))) if names else ""
    return len(names), last


# ------------------------------------------------------------------ UI ----
def label(text, css=None, xalign=0.0):
    lbl = Gtk.Label(label=text, xalign=xalign)
    if css:
        lbl.get_style_context().add_class(css)
    return lbl


class LocalSendPanel(Gtk.Window):
    def __init__(self):
        super().__init__(title="widget-localsend")
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_default_size(W, -1)
        self.connect("destroy", Gtk.main_quit)
        self.connect("key-press-event", lambda _w, e: self.close_panel() if e.keyval == 0xFF1B else None)
        self.connect("focus-in-event", lambda *_a: setattr(self, "had_focus", True) or False)
        self.connect("focus-out-event", self.on_focus_out)
        self.had_focus = False

        provider = Gtk.CssProvider()
        provider.load_from_data(theme.recolor(CSS).encode())
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.discovery = Discovery()
        self.sending = False

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        for side in ("top", "bottom", "start", "end"):
            getattr(root, f"set_margin_{side}")(12)
        self.add(root)

        # left column: status, drop zone, received
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_size_request(240, -1)
        head = Gtk.Box(spacing=8)
        head.pack_start(label(chr(0xF1D8) + "  LocalSend", "title"), False, False, 0)
        self.toggle_btn = Gtk.Button()
        self.toggle_btn.connect("clicked", self.on_toggle_app)
        head.pack_end(self.toggle_btn, False, False, 0)
        left.pack_start(head, False, False, 0)
        self.status = label("", "muted")
        left.pack_start(self.status, False, False, 0)
        left.pack_start(label(f"tu nombre: {ALIAS}", "muted"), False, False, 0)

        self.drop = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.drop.get_style_context().add_class("drop")
        self.drop.pack_start(label(I_UP + "   arrastra aquí", None, 0.5), False, False, 0)
        self.drop.pack_start(label("y elige el equipo", "muted", 0.5), False, False, 0)
        left.pack_start(self.drop, True, True, 0)
        self.drop.drag_dest_set(Gtk.DestDefaults.ALL,
                                [Gtk.TargetEntry.new("text/uri-list", 0, 0)], Gdk.DragAction.COPY)
        self.drop.connect("drag-data-received", self.on_drop)
        self.drop.connect("drag-motion", self.on_drag_motion)
        self.drop.connect("drag-leave", lambda *_a: self.set_drop_style(False))

        left.pack_start(self.separator(), False, False, 2)
        self.recv_label = label("", None)
        self.recv_label.set_line_wrap(True)
        left.pack_start(self.recv_label, False, False, 0)
        open_dir = Gtk.Button(label=I_FOLDER + "  carpeta")
        open_dir.connect("clicked", lambda _b: subprocess.Popen(["xdg-open", download_dir()],
                                                               stdout=subprocess.DEVNULL,
                                                               stderr=subprocess.DEVNULL))
        left.pack_start(open_dir, False, False, 0)
        root.pack_start(left, False, False, 0)

        # right column: nearby devices (scrolls when there are many)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        right.pack_start(label("cerca de ti", "muted"), False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_size_request(200, -1)
        scroll.set_max_content_height(300)
        scroll.set_propagate_natural_height(True)
        self.devices_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        scroll.add(self.devices_box)
        right.pack_start(scroll, True, True, 0)
        root.pack_start(right, True, True, 0)

        self.msg = label("", "muted")
        self.msg.set_line_wrap(True)
        left.pack_start(self.msg, False, False, 0)

        self.refresh()
        GLib.timeout_add(2000, self.refresh)

    @staticmethod
    def separator():
        box = Gtk.Box()
        box.get_style_context().add_class("sep")
        return box

    # ---- status and app -----------------------------------------------
    def refresh(self):
        running = app_running()
        self.status.set_text("abierto" if running else "cerrado")
        ctx = self.status.get_style_context()
        ctx.remove_class("on")
        ctx.remove_class("off")
        ctx.add_class("on" if running else "off")
        self.toggle_btn.set_label(I_CLOSE if running else I_OPEN)
        self.refresh_devices()
        n, last = received_last_day()
        self.recv_label.set_text(f"recibidos (24 h): {n}" + (f"  ·  último: {last}" if last else ""))
        return True

    def on_toggle_app(self, _b):
        if app_running():
            # keepalive.py reopens it 10 s later, as requested
            subprocess.Popen(["flatpak", "kill", APP_ID], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.set_msg("cerrado (se volverá a abrir en 10 s)")
        else:
            subprocess.Popen(["flatpak", "run", APP_ID], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.set_msg("abriendo LocalSend…")
        GLib.timeout_add(800, self.refresh)

    # ---- devices ------------------------------------------------------
    def refresh_devices(self):
        for child in self.devices_box.get_children():
            self.devices_box.remove(child)
        devs = self.discovery.nearby()[:6]
        if not devs:
            self.devices_box.pack_start(label("nadie visible todavía", "muted"), False, False, 0)
        for d in devs:
            row = Gtk.Button()
            row.get_style_context().add_class("row")
            rb = Gtk.Box(spacing=10)
            rb.pack_start(label(I_PHONE if d["type"] == "mobile" else I_DESK, "muted"), False, False, 0)
            rb.pack_start(label(d["alias"]), True, True, 0)
            rb.pack_end(label(d["ip"], "muted", 1.0), False, False, 0)
            row.add(rb)
            row.connect("clicked", self.on_device_pick, d)
            self.devices_box.pack_start(row, False, False, 0)
        self.devices_box.show_all()

    def on_device_pick(self, _b, device):
        dialog = Gtk.FileChooserDialog(title=f"Enviar a {device['alias']}", transient_for=self,
                                       action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Enviar", Gtk.ResponseType.OK)
        dialog.set_select_multiple(True)
        res = dialog.run()
        paths = dialog.get_filenames() if res == Gtk.ResponseType.OK else []
        dialog.destroy()
        if paths:
            self.send_async(device, paths)

    # ---- drag and drop ------------------------------------------------
    def on_drag_motion(self, *_a):
        self.set_drop_style(True)
        return True

    def set_drop_style(self, hot):
        ctx = self.drop.get_style_context()
        ctx.remove_class("drop-hot" if not hot else "drop")
        ctx.add_class("drop-hot" if hot else "drop")

    def on_drop(self, _w, _ctx, _x, _y, data, _info, time_):
        self.set_drop_style(False)
        paths = [GLib.filename_from_uri(u)[0] for u in data.get_uris() if u.startswith("file://")]
        devs = self.discovery.nearby()
        if not paths:
            return
        if not devs:
            self.set_msg("no hay equipos cerca para enviar")
            return
        menu = Gtk.Menu()
        for d in devs:
            item = Gtk.MenuItem(label=f"enviar a {d['alias']}")
            item.connect("activate", lambda _i, dev=d: self.send_async(dev, paths))
            menu.append(item)
        menu.show_all()
        menu.popup_at_pointer(None)

    # ---- sending (in a thread so the panel does not freeze) ------------
    def send_async(self, device, paths):
        if self.sending:
            self.set_msg("ya hay un envío en curso")
            return
        self.sending = True
        self.set_msg(f"enviando a {device['alias']}…")

        def work():
            ok, text = send_files(device, paths)
            GLib.idle_add(self.on_sent, ok, f"{device['alias']}: {text}")

        threading.Thread(target=work, daemon=True).start()

    def on_sent(self, ok, text):
        self.sending = False
        self.set_msg(("✔ " if ok else "✖ ") + text)
        return False

    def set_msg(self, text):
        self.msg.set_text(text)

    # ---- window behaviour (same as the other panels) -------------------
    def close_panel(self):
        Gtk.main_quit()

    def on_focus_out(self, *_a):
        if self.had_focus:
            GLib.timeout_add(250, self.maybe_close)
        return False

    def maybe_close(self):
        if not any(w.is_active() for w in Gtk.Window.list_toplevels()):
            self.close_panel()
        return False

    def pointer_x(self):
        _screen, px, _py = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
        screen_w = self.get_screen().get_width()
        return max(4, min(px - W // 2, screen_w - W - 4))


if __name__ == "__main__":
    panel = LocalSendPanel()
    panel.move(panel.pointer_x(), 40)  # placed before showing
    panel.show_all()
    panel.present()
    Gtk.main()
