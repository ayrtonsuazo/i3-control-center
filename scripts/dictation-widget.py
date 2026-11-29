#!/usr/bin/env python3
"""Voxtype dictation widget for i3.

Shows at the bottom centre of the screen while voxtype records or transcribes:
live waveform (from voxtype-audio-bridge), state icon, send and cancel buttons.
It never takes keyboard focus, so the text keeps going to the window you were in.
Started once at login; it follows the state file written by the voxtype daemon.
"""
import collections
import json
import os
import subprocess
import threading
import time

import theme  # colours of the desktop theme (~/.config/theme)
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

RUNTIME = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
STATE_FILE = os.path.join(RUNTIME, "voxtype", "state")
BRIDGE = "/usr/bin/voxtype-audio-bridge"
W, H = 420, 60
BARS = 48
BOTTOM_GAP = 60

# palette from the purple bar
BG, CYAN, PINK, PURPLE, MUTED, FG = (theme.color(k) for k in ("bg", "cyan", "pink", "purple", "muted", "fg"))
I_SEND, I_CANCEL, I_REC, I_BUSY = chr(0xF1D8), chr(0xF00D), chr(0xF111), chr(0xF110)

CSS = f"""
window {{ background-color: {BG}; border: 1px solid #383838; }}
label, button {{ font-family: "Iosevka Nerd Font"; color: {FG}; font-size: 12pt; }}
.rec {{ color: {PINK}; }}
.busy {{ color: {PURPLE}; }}
.send {{ color: {CYAN}; }}
.cancel {{ color: {PINK}; }}
button {{ background: transparent; border: none; border-radius: 0; padding: 4px 10px; box-shadow: none; }}
button:hover {{ background: #383838; }}
"""


def rgb(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


class Dictation(Gtk.Window):
    def __init__(self):
        super().__init__(title="widget-dictation")
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_accept_focus(False)  # never steal focus from the text target
        self.set_default_size(W, H)
        self.set_resizable(False)

        provider = Gtk.CssProvider()
        provider.load_from_data(theme.recolor(CSS).encode())
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.levels = collections.deque([0.0] * BARS, maxlen=BARS)
        self.state = "idle"

        row = Gtk.Box(spacing=8)
        row.set_margin_start(12)
        row.set_margin_end(8)
        row.set_valign(Gtk.Align.CENTER)
        self.wave = Gtk.DrawingArea()
        self.wave.set_size_request(260, 40)
        self.wave.set_hexpand(True)
        self.wave.connect("draw", self.on_draw)
        self.icon = Gtk.Label(label=I_REC)
        send = Gtk.Button(label=I_SEND)
        send.get_child().get_style_context().add_class("send")
        send.connect("clicked", lambda _b: subprocess.run(["voxtype", "record", "stop"]))
        cancel = Gtk.Button(label=I_CANCEL)
        cancel.get_child().get_style_context().add_class("cancel")
        cancel.connect("clicked", self.on_cancel)
        row.pack_start(self.wave, True, True, 0)
        row.pack_start(self.icon, False, False, 0)
        row.pack_start(send, False, False, 0)
        row.pack_start(cancel, False, False, 0)
        self.add(row)

        threading.Thread(target=self.bridge_loop, daemon=True).start()
        GLib.timeout_add(200, self.poll_state)
        GLib.timeout_add(70, self.redraw)
        self.hide()

    # ---- state -------------------------------------------------------------
    def read_state(self):
        try:
            with open(STATE_FILE, encoding="utf-8") as fh:
                return fh.read().strip() or "idle"
        except OSError:
            return "idle"

    def poll_state(self):
        st = self.read_state()
        if st != self.state:
            self.state = st
            if st == "idle":
                self.hide()
            else:
                ctx = self.icon.get_style_context()
                for cls in ("rec", "busy"):
                    ctx.remove_class(cls)
                if st == "recording":
                    self.icon.set_text(I_REC)
                    ctx.add_class("rec")
                else:
                    self.icon.set_text(I_BUSY)
                    ctx.add_class("busy")
                self.place_and_show()
        return True

    def on_cancel(self, _b):
        subprocess.run(["voxtype", "record", "cancel"])
        self.hide()

    # ---- position: bottom centre, placed before showing (no jump) ----------
    def place_and_show(self):
        screen = self.get_screen()
        x = max(0, (screen.get_width() - W) // 2)
        y = max(0, screen.get_height() - H - BOTTOM_GAP)
        self.move(x, y)
        self.show_all()

    # ---- waveform -----------------------------------------------------------
    def bridge_loop(self):
        while True:
            try:
                proc = subprocess.Popen([BRIDGE], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        text=True)
                for line in proc.stdout:
                    try:
                        frame = json.loads(line)
                    except ValueError:
                        continue
                    if "peak" in frame:
                        self.levels.append(min(1.0, float(frame["peak"]) * 8))
                proc.wait()
            except OSError:
                pass
            time.sleep(1)

    def redraw(self):
        if self.state != "idle" and self.get_visible():
            self.wave.queue_draw()
        return True

    def on_draw(self, _widget, cr):
        alloc = self.wave.get_allocation()
        width, height = alloc.width, alloc.height
        recording = self.state == "recording"
        color = CYAN if recording else PURPLE
        cr.set_source_rgb(*rgb(color))
        step = width / BARS
        bar_w = max(2.0, step * 0.55)
        for i, level in enumerate(self.levels):
            # while transcribing the bars settle to a flat line
            value = level if recording else 0.05
            h = max(2.0, value * height)
            x = i * step
            cr.rectangle(x, (height - h) / 2, bar_w, h)
        cr.fill()
        return False

    def on_draw_done(self):
        return False


if __name__ == "__main__":
    win = Dictation()
    win.connect("destroy", Gtk.main_quit)
    Gtk.main()
