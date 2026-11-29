#!/usr/bin/env python3
"""Music widget for i3: a compact pill (title + controls) that expands into a
card with artwork, progress and controls. Uses playerctl (MPRIS)."""
import theme  # colours of the desktop theme (~/.config/theme)
import hashlib
import json
import os
import signal
import subprocess
import threading
import urllib.parse
import urllib.request

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

GLib.set_prgname("widget-player")

W = 340
H_PILL = 40
CARD_W = 440
CARD_H = 196
ART = 170  # square artwork on the left of the card
CACHE = os.path.expanduser("~/.cache/music-widget")
RUNTIME = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
CAVA_FIFO = os.path.join(RUNTIME, "music-widget-cava.fifo")
CAVA_CONF = os.path.join(RUNTIME, "music-widget-cava.conf")
NBARS = 32
_VIZ_FROM = tuple(int(theme.color("cyan")[i:i + 2], 16) / 255 for i in (1, 3, 5))
_VIZ_TO = tuple(int(theme.color("purple")[i:i + 2], 16) / 255 for i in (1, 3, 5))
FAVS = os.path.expanduser("~/.config/music-widget/favoritos.txt")

# Nerd Font glyphs (Font Awesome range)
I_PREV, I_PLAY, I_PAUSE, I_NEXT = chr(0xF048), chr(0xF04B), chr(0xF04C), chr(0xF051)
I_MENU, I_HEART = chr(0xF0C9), chr(0xF08A)
I_NOTE = chr(0xF001)

CSS = b"""
window { background-color: #272727; border: 1px solid #383838; }
label, button { font-family: "Iosevka Nerd Font"; color: #d6d3e4; }
.title { font-size: 11pt; font-weight: bold; }
.artist { font-size: 9pt; color: #8e89a8; }
.small { font-size: 8pt; color: #8e89a8; }
.head { font-size: 8pt; color: #8e89a8; }
.cyan { color: #6fc3c8; }
.pink { color: #e5707a; }
.ctrl { font-size: 14pt; }
.play { background-color: #d6d3e4; border-radius: 50%; min-width: 52px; min-height: 52px; padding: 0; }
.play label { color: #272727; font-size: 17pt; }
button { background: transparent; border: none; border-radius: 0; padding: 4px 10px; box-shadow: none; }
button:hover { background: #383838; }
scale trough { background: #383838; border-radius: 0; min-height: 4px; }
scale highlight { background: #9a8fd0; border-radius: 0; }
scale slider { background: #e5707a; border-radius: 0; min-width: 10px; min-height: 10px; }
"""


CURRENT_PLAYER = ""  # chosen by mpris-pick.sh (e.g. YouTube Music in Chrome, or SimpMusic)


def source_label(name):
    """Header text for the player: YouTube Music runs as a Chrome app or in Firefox."""
    if name.startswith(("chromium", "firefox")):
        return "YouTube Music"
    return name.capitalize()


def pick_player():
    global CURRENT_PLAYER
    try:
        res = subprocess.run([os.path.expanduser("~/.local/bin/mpris-pick.sh")],
                             capture_output=True, text=True, timeout=3)
        CURRENT_PLAYER = res.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        CURRENT_PLAYER = ""
    return CURRENT_PLAYER


def playerctl(*args, timeout=3):
    cmd = ["playerctl"] + (["-p", CURRENT_PLAYER] if CURRENT_PLAYER else []) + list(args)
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return res.stdout.strip() if res.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def fmt_time(us):
    secs = max(0, int(us // 1_000_000))
    return f"{secs // 60:02d}:{secs % 60:02d}"


def itunes_cover(artist, title):
    """Large cover from the iTunes catalogue (no key needed). Cached per track; "" if not found."""
    if not (artist or title):
        return ""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, hashlib.sha1(f"{artist}|{title}".encode()).hexdigest() + ".cover")
    if os.path.exists(path):
        return path
    query = urllib.parse.urlencode({"term": f"{artist} {title}", "entity": "song", "limit": 1})
    try:
        with urllib.request.urlopen(f"https://itunes.apple.com/search?{query}", timeout=6) as resp:
            results = json.load(resp).get("results", [])
        if not results:
            return ""
        art = results[0]["artworkUrl100"].replace("100x100bb", "1200x1200bb")
        with urllib.request.urlopen(art, timeout=10) as resp, open(path, "wb") as out:
            out.write(resp.read())
        return path
    except (OSError, KeyError, ValueError, IndexError):
        return ""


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


def save_favorite(line):
    os.makedirs(os.path.dirname(FAVS), exist_ok=True)
    with open(FAVS, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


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
        self.connect("destroy", self.on_destroy)
        self.connect("key-press-event", lambda _w, e: self.destroy() if e.keyval == 0xFF1B else None)

        provider = Gtk.CssProvider()
        provider.load_from_data(theme.recolor(CSS))
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.expanded = False
        self.seeking = False
        self.current_art = None
        self.length_us = 0
        self.last_track = ""

        self.stack = Gtk.Stack()
        self.stack.set_homogeneous(False)
        self.add(self.stack)
        self.stack.add_named(self.build_pill(), "pill")
        self.stack.add_named(self.build_card(), "card")
        self.stack.set_visible_child_name("pill")

        self.bars = [0] * NBARS
        self.cava = None
        self.start_cava()
        self.refresh()
        GLib.timeout_add(1000, self.refresh)
        # SIGUSR1 (sent by music-widget-open.sh) expands/collapses the card
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, self.on_usr1)
        self.had_focus = False
        self.connect("focus-in-event", self.on_focus_in)
        self.connect("focus-out-event", self.on_focus_out)

    # ---- layouts -----------------------------------------------------------
    def build_pill(self):
        box = Gtk.EventBox()
        row = Gtk.Box(spacing=6)
        row.set_margin_start(10)
        row.set_margin_end(4)
        row.set_valign(Gtk.Align.CENTER)
        self.pill_icon = label(I_PLAY, "cyan")
        self.pill_title = label("", "title", 0.0)
        self.pill_title.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
        self.pill_title.set_max_width_chars(28)
        self.pill_title.set_hexpand(True)
        row.pack_start(self.pill_icon, False, False, 0)
        row.pack_start(self.pill_title, True, True, 0)
        prev, self.pill_play, nxt = self.transport(small=True)
        for b in (prev, self.pill_play, nxt):
            row.pack_end(b, False, False, 0)
        box.add(row)
        box.connect("button-press-event", self.on_pill_click)
        return box

    def build_card(self):
        """Horizontal card: artwork on the left; title, artist, progress and controls on the right."""
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        for side in ("top", "bottom", "start", "end"):
            getattr(card, f"set_margin_{side}")(12)

        self.art = Gtk.Image()
        self.art.set_size_request(ART, ART)
        self.art.set_valign(Gtk.Align.CENTER)
        card.pack_start(self.art, False, False, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        right.set_hexpand(True)
        right.set_valign(Gtk.Align.CENTER)
        self.card_head = label("", "head", 1.0)
        right.pack_start(self.card_head, False, False, 0)
        self.card_title = label("", "title", 0.0)
        self.card_title.set_ellipsize(3)
        self.card_artist = label("", "artist", 0.0)
        self.card_artist.set_ellipsize(3)
        right.pack_start(self.card_title, False, False, 0)
        right.pack_start(self.card_artist, False, False, 0)

        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 1)
        self.scale.set_draw_value(False)
        self.scale.connect("button-press-event", self.on_seek_press)
        self.scale.connect("button-release-event", self.on_seek_release)
        right.pack_start(self.scale, False, False, 2)

        # mirrored spectrum, in the place of the progress bar
        self.viz = Gtk.DrawingArea()
        self.viz.set_size_request(-1, 56)
        self.viz.connect("draw", self.on_draw_viz)
        right.pack_start(self.viz, False, False, 2)

        times = Gtk.Box()
        self.t_now = label("00:00", "small", 0.0)
        self.t_len = label("--:--", "small", 1.0)
        times.pack_start(self.t_now, True, True, 0)
        times.pack_end(self.t_len, False, False, 0)
        right.pack_start(times, False, False, 0)

        controls = Gtk.Box(spacing=6)
        prev, self.card_play, nxt = self.transport(small=False)
        heart = Gtk.Button(label=I_HEART)
        heart.get_child().get_style_context().add_class("ctrl")
        heart.connect("clicked", self.on_heart)
        for w in (prev, self.card_play, nxt):
            controls.pack_start(w, False, False, 0)
        controls.pack_end(heart, False, False, 0)
        right.pack_start(controls, False, False, 2)

        card.pack_start(right, True, True, 0)
        return card

    def transport(self, small):
        prev = Gtk.Button(label=I_PREV)
        play = Gtk.Button(label=I_PLAY)
        nxt = Gtk.Button(label=I_NEXT)
        prev.connect("clicked", lambda _b: self.ctl("previous"))
        play.connect("clicked", lambda _b: self.ctl("play-pause"))
        nxt.connect("clicked", lambda _b: self.ctl("next"))
        for b in (prev, nxt):
            b.get_child().get_style_context().add_class("small" if small else "ctrl")
        if small:
            play.get_child().get_style_context().add_class("cyan")
        else:
            play.get_child().get_style_context().add_class("ctrl")
        return prev, play, nxt

    # ---- actions -----------------------------------------------------------
    def start_cava(self):
        """Spectrum from cava (raw ASCII over a FIFO) for the bars over the artwork."""
        try:
            with open(CAVA_CONF, "w", encoding="utf-8") as fh:
                fh.write(f"""[general]
bars = {NBARS}
framerate = 30

[input]
method = pulse
source = auto

[output]
method = raw
raw_target = {CAVA_FIFO}
data_format = ascii
ascii_max_range = 100
bar_delimiter = 59
""")
            if os.path.exists(CAVA_FIFO):
                os.remove(CAVA_FIFO)
            os.mkfifo(CAVA_FIFO, 0o600)
            self.cava = subprocess.Popen(["cava", "-p", CAVA_CONF], stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
            threading.Thread(target=self.read_cava, daemon=True).start()
        except OSError:
            self.cava = None

    def read_cava(self):
        try:
            with open(CAVA_FIFO, encoding="utf-8") as fh:
                for line in fh:
                    vals = [int(v) for v in line.strip().strip(";").split(";") if v.strip().isdigit()]
                    if len(vals) >= NBARS:
                        self.bars = vals[:NBARS]
                        GLib.idle_add(self.viz.queue_draw)
        except (OSError, ValueError):
            pass

    def stop_cava(self):
        if self.cava and self.cava.poll() is None:
            self.cava.terminate()

    def on_draw_viz(self, _widget, cr):
        """Mirrored bars: each one grows up and down from the centre line."""
        alloc = self.viz.get_allocation()
        w, h = alloc.width, alloc.height
        mid = h / 2
        step = w / NBARS
        bar_w = max(2.0, step * 0.6)
        for i, v in enumerate(self.bars):
            ratio = i / max(1, NBARS - 1)
            c1, c2 = _VIZ_FROM, _VIZ_TO
            r = c1[0] + (c2[0] - c1[0]) * ratio   # accent -> secondary colour of the theme
            g = c1[1] + (c2[1] - c1[1]) * ratio
            b = c1[2] + (c2[2] - c1[2]) * ratio
            cr.set_source_rgba(r, g, b, 0.9)
            half = max(1.0, (v / 100.0) * mid * 0.95)
            cr.rectangle(i * step, mid - half, bar_w, 2 * half)
        cr.fill()
        return False

    def ctl(self, action):
        threading.Thread(target=playerctl, args=(action,), daemon=True).start()
        GLib.timeout_add(250, self.refresh)

    def on_menu(self, _b):
        subprocess.Popen(["alacritty", "--class", "widget-music", "-e", "ncmpcpp"],
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def on_heart(self, _b):
        if self.last_track:
            threading.Thread(target=save_favorite, args=(self.last_track,), daemon=True).start()

    def on_pill_click(self, _w, event):
        if event.button == 1:
            self.set_expanded(not self.expanded)
        return False

    def pointer_x(self):
        """Left edge that centres the card under the pointer (the bar title click)."""
        _screen, px, _py = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
        screen_w = self.get_screen().get_width()
        width = CARD_W if self.expanded else W
        return max(4, min(px - width // 2, screen_w - width - 4))

    def place_under_pointer(self):
        """Centre the card under the pointer (where the bar title was clicked)."""
        display = Gdk.Display.get_default()
        _screen, px, _py = display.get_default_seat().get_pointer().get_position()
        screen_w = self.get_screen().get_width()
        x = max(4, min(px - W // 2, screen_w - W - 4))
        subprocess.run(["i3-msg", f'[title="^widget-player$"] move absolute position {x}px 40px'],
                       capture_output=True)
        return False

    def on_focus_in(self, *_a):
        self.had_focus = True
        return False

    def on_destroy(self, *_a):
        self.stop_cava()
        Gtk.main_quit()

    def on_focus_out(self, *_a):
        # Leaving the widget (click elsewhere or switching workspace) closes it.
        if self.had_focus:
            GLib.timeout_add(250, self.maybe_close)
        return False

    def maybe_close(self):
        if not any(w.is_active() for w in Gtk.Window.list_toplevels()):
            Gtk.main_quit()
        return False

    def on_usr1(self):
        self.set_expanded(not self.expanded)
        return True

    def set_expanded(self, on):
        self.expanded = on
        self.stack.set_visible_child_name("card" if on else "pill")
        self.resize(CARD_W if on else W, CARD_H if on else H_PILL)
        if on:
            self.present()

    def on_seek_press(self, *_a):
        self.seeking = True
        return False

    def on_seek_release(self, _w, _e):
        self.seeking = False
        target = self.scale.get_value()
        threading.Thread(target=playerctl, args=("position", f"{target:.3f}"), daemon=True).start()
        return False

    # ---- state -------------------------------------------------------------
    def refresh(self):
        global CURRENT_PLAYER
        fmt = "{{playerName}}|{{status}}|{{artist}}|{{title}}|{{mpris:artUrl}}|{{mpris:length}}"
        # choosing a player spawns several processes: do it only every 5 ticks or when none is set
        self.ticks = getattr(self, "ticks", 0) + 1
        if not CURRENT_PLAYER or self.ticks % 5 == 0:
            pick_player()
        data = playerctl("metadata", "--format", fmt)
        if not data:
            CURRENT_PLAYER = ""  # pick again on the next tick
            self.pill_title.set_text("sin reproducción")
            self.card_title.set_text("sin reproducción")
            self.card_artist.set_text("")
            self.card_head.set_text("")
            self.pill_play.get_child().set_text(I_PLAY)
            self.card_play.get_child().set_text(I_PLAY)
            return True

        name, status, artist, title, art_url, length = (data.split("|") + [""] * 6)[:6]
        self.last_track = f"{artist} - {title}" if artist else title
        self.pill_title.set_text(self.last_track)
        self.card_head.set_text(source_label(name))
        self.card_title.set_text(title)
        self.card_artist.set_text(artist)
        icon = I_PAUSE if status == "Playing" else I_PLAY
        self.pill_play.get_child().set_text(icon)
        self.card_play.get_child().set_text(icon)
        self.pill_icon.set_text(icon)

        try:
            self.length_us = int(length or 0)
        except ValueError:
            self.length_us = 0
        if self.expanded:
            try:
                pos_us = float(playerctl("position")) * 1_000_000
            except ValueError:
                pos_us = 0
            # Firefox does not report duration or position: hide the timeline when unknown
            has_time = bool(self.length_us)
            for w in (self.scale, self.t_now, self.t_len):
                w.set_visible(has_time)
            if self.length_us:
                self.scale.set_range(0, self.length_us / 1_000_000)
            if not self.seeking:
                self.scale.set_value(pos_us / 1_000_000)
            self.t_now.set_text(fmt_time(pos_us))
            self.t_len.set_text(fmt_time(self.length_us) if self.length_us else "--:--")
            self.load_art(art_url, artist, title)
        return True

    def load_art(self, url, artist="", title=""):
        key = f"{artist}|{title}|{url}"
        if key == self.current_art:
            return
        self.current_art = key
        if url.startswith(("http://", "https://")):
            threading.Thread(target=lambda: GLib.idle_add(self._art_ready, key, fetch_art(url)), daemon=True).start()
        else:
            self.show_art(fetch_art(url))
        # the player's own cover is small (Firefox sends 60 px): try the large one from the catalogue
        threading.Thread(target=lambda: GLib.idle_add(self._art_ready, key, itunes_cover(artist, title)),
                         daemon=True).start()

    def _art_ready(self, key, path):
        if key == self.current_art and path:
            self.show_art(path)
        return False

    def show_art(self, path):
        if path and os.path.exists(path):
            try:
                src = GdkPixbuf.Pixbuf.new_from_file(path)
                # small covers (Firefox sends 60 px) are scaled with the highest-quality filter
                pix = src.scale_simple(ART, ART, GdkPixbuf.InterpType.HYPER)
                self.art.set_from_pixbuf(pix)
                return
            except GLib.Error:
                pass
        self.art.set_from_icon_name("audio-x-generic", Gtk.IconSize.DIALOG)


if __name__ == "__main__":
    win = Player()
    win.set_expanded(True)  # opened from the bar title as a card
    win.move(win.pointer_x(), 40)  # position before mapping: no jump from the centre
    win.show_all()
    win.stack.set_visible_child_name("card" if win.expanded else "pill")  # show the card, not the pill
    win.present()
    Gtk.main()
    win.stop_cava()  # also when the card closes by losing focus
