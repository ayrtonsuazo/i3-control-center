#!/usr/bin/env python3
"""System status widget for i3: CPU, temperature, memory, swap, GPU and
power profile (power-saver / balanced / performance) switch."""
import theme  # colours of the desktop theme (~/.config/theme)
import os
import re
import signal
import subprocess

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

GLib.set_prgname("widget-system")

W = 300
PROFILES = [
    ("power-saver", chr(0xF06C), "Ahorro"),    # leaf
    ("balanced", chr(0xF24E), "Normal"),       # balance scale
    ("performance", chr(0xF0E7), "Potencia"),  # bolt
]
I_CPU, I_MEM, I_GPU, I_TEMP = chr(0xF2DB), chr(0xF0E4), chr(0xF26C), chr(0xF2C9)

CSS = b"""
window { background-color: #272727; border: 1px solid #383838; }
label, button { font-family: "Iosevka Nerd Font"; color: #d6d3e4; }
.head { font-size: 11pt; font-weight: bold; }
.sub { font-size: 8pt; color: #8e89a8; }
.key { font-size: 9pt; color: #8e89a8; }
.val { font-size: 10pt; font-weight: bold; }
.big { font-size: 20pt; font-weight: bold; }
.cyan { color: #6fc3c8; }
.pink { color: #e5707a; }
.purple { color: #9a8fd0; }
.icon { font-size: 12pt; color: #6fc3c8; }
.sep { background-color: #383838; min-height: 1px; }
button { background: transparent; border: 1px solid #383838; border-radius: 0; padding: 8px 4px; box-shadow: none; }
button:hover { background: #383838; }
button.active { background: #6fc3c8; border-color: #6fc3c8; }
button.active label { color: #272727; }
button label { font-size: 13pt; }
progressbar trough { background: #383838; border-radius: 0; min-height: 4px; }
progressbar progress { background: #9a8fd0; border-radius: 0; min-height: 4px; }
progressbar.pink progress { background: #e5707a; }
progressbar.cyan progress { background: #6fc3c8; }
"""


def read(path, default=""):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return default


def sh(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def cpu_times():
    parts = read("/proc/stat").splitlines()[0].split()[1:]
    vals = [int(x) for x in parts]
    idle = vals[3] + vals[4]
    return sum(vals), idle


def cpu_temp():
    """Package temperature (x86_pkg_temp, falls back to any thermal zone)."""
    for z in os.listdir("/sys/class/thermal"):
        if z.startswith("thermal_zone") and read(f"/sys/class/thermal/{z}/type") == "x86_pkg_temp":
            return int(read(f"/sys/class/thermal/{z}/temp", "0")) // 1000
    return None


def cpu_freq_ghz():
    freqs = []
    for line in read("/proc/cpuinfo").splitlines():
        if line.startswith("cpu MHz"):
            freqs.append(float(line.split(":")[1]))
    return sum(freqs) / len(freqs) / 1000 if freqs else 0.0


def meminfo():
    info = {}
    for line in read("/proc/meminfo").splitlines():
        m = re.match(r"(\w+):\s+(\d+)", line)
        if m:
            info[m.group(1)] = int(m.group(2))
    total = info.get("MemTotal", 0)
    avail = info.get("MemAvailable", 0)
    swap_t, swap_f = info.get("SwapTotal", 0), info.get("SwapFree", 0)
    return total, total - avail, swap_t, swap_t - swap_f


def gpu_freq_mhz():
    for card in sorted(os.listdir("/sys/class/drm")):
        if re.match(r"card\d+$", card):
            val = read(f"/sys/class/drm/{card}/gt_cur_freq_mhz")
            if val.isdigit():
                return int(val)
    return None


def cpu_model():
    m = re.search(r"model name\s*:\s*(.*)", read("/proc/cpuinfo"))
    return m.group(1).replace("(R)", "").replace("(TM)", "") if m else "CPU"


def gib(kb):
    return f"{kb / 1048576:.1f} GB"


def mib(kb):
    return f"{kb / 1024:.0f} MB"


def label(text="", css=None, xalign=0.0):
    lbl = Gtk.Label(label=text, xalign=xalign)
    if css:
        lbl.get_style_context().add_class(css)
    return lbl


def icon(glyph):
    return label(glyph, "icon")


def bar(css=None):
    pb = Gtk.ProgressBar()
    if css:
        pb.get_style_context().add_class(css)
    return pb


class Widget(Gtk.Window):
    def __init__(self):
        super().__init__(title="widget-system")
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_default_size(W, -1)
        self.set_resizable(False)
        self.connect("destroy", Gtk.main_quit)
        self.connect("key-press-event", lambda _w, e: self.destroy() if e.keyval == 0xFF1B else None)

        provider = Gtk.CssProvider()
        provider.load_from_data(theme.recolor(CSS))
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.prev_cpu = cpu_times()
        self.profile_btns = {}

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for side in ("top", "bottom", "start", "end"):
            getattr(root, f"set_margin_{side}")(14)
        self.add(root)

        # --- performance ---
        head = Gtk.Box(spacing=8)
        head.pack_start(icon(I_CPU), False, False, 0)
        head.pack_start(label("Rendimiento", "head"), False, False, 0)
        root.pack_start(head, False, False, 0)
        self.model = label(cpu_model().upper(), "sub")
        root.pack_start(self.model, False, False, 0)

        cpu_row = Gtk.Box(spacing=10)
        self.cpu_pct = label("0%", "big")
        self.cpu_temp = label("", "key", 1.0)
        self.cpu_temp.set_hexpand(True)
        cpu_row.pack_start(self.cpu_pct, False, False, 0)
        cpu_row.pack_start(self.cpu_temp, True, True, 0)
        root.pack_start(cpu_row, False, False, 0)
        self.cpu_bar = bar("cyan")
        root.pack_start(self.cpu_bar, False, False, 0)
        self.cpu_info = label("", "sub")
        root.pack_start(self.cpu_info, False, False, 0)

        self.mem_val, self.mem_bar = self.stat_row("memoria", I_MEM, "pink")
        self.swap_val, self.swap_bar = self.stat_row("swap", I_MEM, "purple")
        self.gpu_val = self.plain_row("GPU")

        root.pack_start(self.sep(), False, False, 4)

        # --- power profile ---
        ph = Gtk.Box(spacing=8)
        ph.pack_start(icon(chr(0xF0E7)), False, False, 0)
        ph.pack_start(label("Energía", "head"), False, False, 0)
        self.bat = label("", "sub", 1.0)
        self.bat.set_hexpand(True)
        ph.pack_end(self.bat, False, False, 0)
        root.pack_start(ph, False, False, 0)

        btns = Gtk.Box(spacing=6, homogeneous=True)
        for key, glyph, tip in PROFILES:
            b = Gtk.Button(label=glyph)
            b.set_tooltip_text(tip)
            b.connect("clicked", self.on_profile, key)
            self.profile_btns[key] = b
            btns.pack_start(b, True, True, 0)
        root.pack_start(btns, False, False, 0)
        self.profile_name = label("", "sub", 0.5)
        root.pack_start(self.profile_name, False, False, 0)

        self.connect("focus-out-event", self.on_focus_out)
        self.refresh()
        GLib.timeout_add(2000, self.refresh)
        # SIGUSR1 (sent by system-widget-toggle.sh) shows/hides the widget
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, self.on_toggle)

    @staticmethod
    def sep():
        box = Gtk.Box()
        box.get_style_context().add_class("sep")
        return box

    def stat_row(self, name, glyph, css):
        row = Gtk.Box(spacing=8)
        row.pack_start(label(name.upper(), "key"), False, False, 0)
        val = label("", "val", 1.0)
        val.set_hexpand(True)
        row.pack_end(val, False, False, 0)
        pb = bar(css)
        return self._append(row, val, pb)

    def plain_row(self, name):
        row = Gtk.Box(spacing=8)
        row.pack_start(label(name, "key"), False, False, 0)
        val = label("", "val", 1.0)
        val.set_hexpand(True)
        row.pack_end(val, False, False, 0)
        self._root().pack_start(row, False, False, 0)
        return val

    def _root(self):
        return self.get_child()

    def _append(self, row, val, pb):
        root = self._root()
        root.pack_start(row, False, False, 0)
        root.pack_start(pb, False, False, 0)
        return val, pb

    # ---- actions ----------------------------------------------------------
    def on_focus_out(self, *_a):
        # Clicking anywhere else hides the widget
        self.hide()
        return False

    def on_toggle(self):
        if self.get_visible():
            self.hide()
        else:
            self.show_all()
            self.present()
        return True

    def on_profile(self, _b, key):
        sh(["powerprofilesctl", "set", key])
        self.refresh()

    # ---- refresh ----------------------------------------------------------
    def refresh(self):
        total, idle = cpu_times()
        d_total = total - self.prev_cpu[0]
        d_idle = idle - self.prev_cpu[1]
        self.prev_cpu = (total, idle)
        pct = 100.0 * (d_total - d_idle) / d_total if d_total > 0 else 0.0
        self.cpu_pct.set_text(f"{pct:.0f}%")
        self.cpu_bar.set_fraction(max(0.0, min(1.0, pct / 100)))
        t = cpu_temp()
        self.cpu_temp.set_text(f"{t}°C" if t is not None else "")
        load = read("/proc/loadavg").split()[:1]
        self.cpu_info.set_text(f"{cpu_freq_ghz():.1f} GHz · carga {load[0] if load else '-'}")

        mt, mu, st, su = meminfo()
        if mt:
            self.mem_val.set_text(f"{gib(mu)} / {gib(mt)}  {100 * mu / mt:.0f}%")
            self.mem_bar.set_fraction(mu / mt)
        if st:
            self.swap_val.set_text(f"{mib(su)}  {100 * su / st:.0f}%")
            self.swap_bar.set_fraction(su / st)
        else:
            self.swap_val.set_text("sin swap")
            self.swap_bar.set_fraction(0)
        g = gpu_freq_mhz()
        self.gpu_val.set_text(f"{g / 1000:.1f} GHz" if g else "-")

        current = sh(["powerprofilesctl", "get"])
        for key, btn in self.profile_btns.items():
            ctx = btn.get_style_context()
            if key == current:
                ctx.add_class("active")
            else:
                ctx.remove_class("active")
        name = dict((k, t) for k, _g, t in PROFILES).get(current, current)
        self.profile_name.set_text(name)
        bat = read("/sys/class/power_supply/BAT0/status", "")
        cap = read("/sys/class/power_supply/BAT0/capacity", "")
        self.bat.set_text(f"{bat} {cap}%" if bat else "")
        return True


if __name__ == "__main__":
    win = Widget()
    win.show_all()
    Gtk.main()
