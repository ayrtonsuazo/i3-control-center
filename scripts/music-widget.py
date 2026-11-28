#!/usr/bin/env python3
"""Music widget for i3: a compact pill (title + prev/play/next) that expands
into a card with artwork, progress and controls. Uses playerctl (MPRIS)."""
import hashlib
import os
import signal
import subprocess
import threading
import urllib.request

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib, Gtk  # noqa: E402

GLib.set_prgname("widget-player")

W = 340
H_PILL = 40
H_CARD = 430
ART = 230
CACHE = os.path.expanduser("~/.cache/music-widget")

# Nerd Font glyphs (Font Awesome range)
I_PREV, I_PLAY, I_PAUSE, I_NEXT = chr(0xF048), chr(0xF04B), chr(0xF04C), chr(0xF051)
I_NOTE = chr(0xF001)

CSS = b"""
window { background-color: #2b2938; border: 1px solid #3a3750; }
label, button { font-family: "Iosevka Nerd Font"; color: #d6d3e4; }
.title { font-size: 11pt; font-weight: bold; }
.artist { font-size: 9pt; color: #8e89a8; }
.small { font-size: 8pt; color: #8e89a8; }
.cyan { color: #6fc3c8; }
.pink { color: #e5707a; }
.ctrl { font-size: 15pt; }
button { background: transparent; border: none; border-radius: 0; padding: 2px 8px; box-shadow: none; }
button:hover { background: #3a3750; }
scale trough { background: #3a3750; border-radius: 0; min-height: 4px; }
scale highlight { background: #9a8fd0; border-radius: 0; }
scale slider { background: #e5707a; border-radius: 0; min-width: 10px; min-height: 10px; }
"""


def playerctl(*args, timeout=3):
    try:
        res = subprocess.run(["playerctl", *args], capture_output=True, text=True, timeout=timeout)
        return res.stdout.strip() if res.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def fmt_time(us):
    secs = max(0, int(us // 1_000_000))
    return f"{secs // 60:02d}:{secs % 60:02d}"


def fetch_art(url):
    """Return a local file path for the artwork URL (downloads http(s) into the cache)."""
    if url.startswith("file://"):
        return url[len("file://"):]
    if url.startswith("file:"):
        return url[len("file:"):]
    if url.startswith(("http://", "https://")):
        os.makedirs(CACHE, exist_ok=True)
        path = os.path.join(CACHE, hashlib.sha1(url.encode()).hexdigest() + ".img")
        if not os.path.exists(path):
            try:
                urllib.request.urlretrieve(url, path)
            except OSError:
                return ""
        return path
    return ""


def label(text="", css=None, xalign=0.5):
    lbl = Gtk.Label(label=text, xalign=xalign)
    if css:
        lbl.get_style_context().add_class(css)
    return lbl


class Player(Gtk.Window):
    def __init__(self):
        super().__init__(title="widget-player")
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_default_size(W, H_PILL)
        self.connect("destroy", Gtk.main_quit)
        self.connect("key-press-event", lambda _w, e: self.destroy() if e.keyval == 0xFF1B else None)

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.expanded = False
        self.seeking = False
        self.current_art = None
        self.length_us = 0
        self.art_pending = None

        self.stack = Gtk.Stack()
        self.stack.set_homogeneous(False)
        self.add(self.stack)
        self.stack.add_named(self.build_pill(), "pill")
        self.stack.add_named(self.build_card(), "card")
        self.stack.set_visible_child_name("pill")

        self.refresh()
        GLib.timeout_add(1000, self.refresh)
        # SIGUSR1 (sent by music-widget-open.sh) expands/collapses the card
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, self.on_usr1)

    # ---- layouts -----------------------------------------------------------
    def build_pill(self):
        box = Gtk.EventBox()
        row = Gtk.Box(spacing=6)
        row.set_margin_start(10)
        row.set_margin_end(4)
        row.set_valign(Gtk.Align.CENTER)
        self.pill_icon = label(I_NOTE, "cyan")
        self.pill_title = label("", "title", 0.0)
        self.pill_title.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
        self.pill_title.set_max_width_chars(28)
        self.pill_title.set_hexpand(True)
        row.pack_start(self.pill_icon, False, False, 0)
        row.pack_start(self.pill_title, True, True, 0)
        self.pill_btns = self.ctrl_buttons(small=True)
        for b in self.pill_btns:
            row.pack_end(b, False, False, 0)
        box.add(row)
        box.connect("button-press-event", self.on_pill_click)
        return box

    def build_card(self):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for side in ("top", "bottom", "start", "end"):
            getattr(card, f"set_margin_{side}")(14)
        head = label("", "small")
        self.card_head = head
        card.pack_start(head, False, False, 0)
        self.art = Gtk.Image()
        self.art.set_size_request(ART, ART)
        card.pack_start(self.art, False, False, 0)
        self.card_title = label("", "title")
        self.card_title.set_ellipsize(3)
        self.card_artist = label("", "artist")
        self.card_artist.set_ellipsize(3)
        card.pack_start(self.card_title, False, False, 0)
        card.pack_start(self.card_artist, False, False, 0)

        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 1)
        self.scale.set_draw_value(False)
        self.scale.connect("button-press-event", lambda *_a: setattr(self, "seeking", True) or False)
        self.scale.connect("button-release-event", self.on_seek_release)
        card.pack_start(self.scale, False, False, 0)
        times = Gtk.Box()
        self.t_now = label("00:00", "small", 0.0)
        self.t_len = label("00:00", "small", 1.0)
        times.pack_start(self.t_now, True, True, 0)
        times.pack_end(self.t_len, False, False, 0)
        card.pack_start(times, False, False, 0)

        controls = Gtk.Box(spacing=6, homogeneous=True)
        self.card_btns = self.ctrl_buttons(small=False)
        for b in self.card_btns:
            controls.pack_start(b, True, True, 0)
        card.pack_start(controls, False, False, 0)
        return card

    def ctrl_buttons(self, small):
        prev = Gtk.Button(label=I_PREV)
        self.play_btn = Gtk.Button(label=I_PLAY)
        nxt = Gtk.Button(label=I_NEXT)
        prev.connect("clicked", lambda _b: self.ctl("previous"))
        self.play_btn.connect("clicked", lambda _b: self.ctl("play-pause"))
        nxt.connect("clicked", lambda _b: self.ctl("next"))
        for b in (prev, self.play_btn, nxt):
            b.get_child().get_style_context().add_class("ctrl" if not small else "small")
        # keep both sets of play buttons in sync
        self.play_btns = getattr(self, "play_btns", []) + [self.play_btn]
        return [prev, self.play_btn, nxt]

    # ---- actions -----------------------------------------------------------
    def ctl(self, action):
        threading.Thread(target=playerctl, args=(action,), daemon=True).start()
        GLib.timeout_add(250, self.refresh)

    def on_pill_click(self, _w, event):
        if event.button == 1:
            self.set_expanded(not self.expanded)
        return False

    def set_expanded(self, on):
        self.expanded = on
        self.stack.set_visible_child_name("card" if on else "pill")
        self.resize(W, H_CARD if on else H_PILL)

    def on_usr1(self):
        self.set_expanded(not self.expanded)
        return True

    def on_seek_release(self, _w, _e):
        self.seeking = False
        target = self.scale.get_value()
        threading.Thread(target=playerctl, args=("position", f"{target:.3f}"), daemon=True).start()
        return False

    # ---- state -------------------------------------------------------------
    def refresh(self):
        fmt = "{{playerName}}|{{status}}|{{artist}}|{{title}}|{{mpris:artUrl}}|{{mpris:length}}"
        data = playerctl("metadata", "--format", fmt)
        if not data:
            self.pill_title.set_text("sin reproducción")
            self.pill_icon.set_text(I_NOTE)
            self.card_title.set_text("sin reproducción")
            self.card_artist.set_text("")
            self.card_head.set_text("")
            self.play_btn.get_child().set_text(I_PLAY)
            return True

        name, status, artist, title, art_url, length = (data.split("|") + [""] * 6)[:6]
        text = f"{artist} - {title}" if artist else title
        self.pill_title.set_text(text)
        self.card_title.set_text(title)
        self.card_artist.set_text(artist)
        self.card_head.set_text(name.capitalize())
        playing = status == "Playing"
        for b in self.play_btns:
            b.get_child().set_text(I_PAUSE if playing else I_PLAY)
            b.get_child().get_style_context().remove_class("pink")
        self.pill_icon.set_text(I_PAUSE if playing else I_PLAY)
        self.pill_icon.get_style_context().add_class("cyan")

        try:
            self.length_us = int(length or 0)
        except ValueError:
            self.length_us = 0
        if self.expanded:
            pos = playerctl("position")
            try:
                pos_us = float(pos) * 1_000_000
            except ValueError:
                pos_us = 0
            if self.length_us:
                self.scale.set_range(0, self.length_us / 1_000_000)
            if not self.seeking:
                self.scale.set_value(pos_us / 1_000_000)
            self.t_now.set_text(fmt_time(pos_us))
            self.t_len.set_text(fmt_time(self.length_us) if self.length_us else "--:--")
            self.load_art(art_url)
        return True

    def load_art(self, url):
        if url == self.current_art:
            return
        self.current_art = url
        if url.startswith(("http://", "https://")):
            self.art.clear()
            self.art_pending = url
            threading.Thread(target=self._download_art, args=(url,), daemon=True).start()
        else:
            self.show_art(fetch_art(url))

    def _download_art(self, url):
        path = fetch_art(url)
        GLib.idle_add(self._art_ready, url, path)

    def _art_ready(self, url, path):
        if url == self.current_art:
            self.show_art(path)
        return False

    def show_art(self, path):
        if path and os.path.exists(path):
            try:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_size(path, ART, ART)
                self.art.set_from_pixbuf(pix)
                return
            except GLib.Error:
                pass
        self.art.set_from_icon_name("audio-x-generic", Gtk.IconSize.DIALOG)


if __name__ == "__main__":
    win = Player()
    win.show_all()
    win.stack.set_visible_child_name("pill")
    win.resize(W, H_PILL)
    Gtk.main()
