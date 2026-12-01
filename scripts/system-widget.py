#!/usr/bin/env python3
"""System status widget for i3: CPU, memory, swap, GPU, per-application RAM
usage and power profile (power-saver / balanced / performance) switch."""
import theme  # colours of the desktop theme (~/.config/theme)
import os
import re
import signal
import subprocess

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

GLib.set_prgname("widget-system")

W = 560
COL_LEFT, COL_RIGHT = 230, 280  # widths of the indicators and applications columns
LIST_H = 300       # height of the applications list (scrolls when it is longer)
ROWS = 25          # entries in the list: "Sistema" + applications
PROFILES = [
    ("power-saver", chr(0xF06C), "Ahorro"),    # leaf
    ("balanced", chr(0xF24E), "Normal"),       # balance scale
    ("performance", chr(0xF0E7), "Potencia"),  # bolt
]
I_CPU, I_MEM, I_GPU, I_TEMP = chr(0xF2DB), chr(0xF0E4), chr(0xF26C), chr(0xF2C9)
I_TRASH = chr(0xF1F8)
CONFIRM_LABEL = "¿cerrar?"
SYSTEM_LABEL = "Sistema"   # the total of the other users' processes: cannot be closed
# Firefox child processes have their own names; group them under "firefox".
FIREFOX_CHILDREN = {"Web Content": "firefox", "WebExtensions": "firefox",
                    "Isolated Web Co": "firefox", "RDD Process": "firefox",
                    "Socket Process": "firefox", "Privileged Cont": "firefox"}

CSS = b"""
window { background-color: #272727; border: 1px solid #383838; }
label, button { font-family: "Iosevka Nerd Font"; color: #d6d3e4; }
.head { font-size: 11pt; font-weight: bold; }
.sub { font-size: 8pt; color: #8e89a8; }
.key { font-size: 9pt; color: #8e89a8; }
.val { font-size: 10pt; font-weight: bold; }
.big { font-size: 18pt; font-weight: bold; }
.cyan { color: #6fc3c8; }
.pink { color: #e5707a; }
.purple { color: #9a8fd0; }
.icon { font-size: 12pt; color: #6fc3c8; }
.sep { background-color: #383838; min-height: 1px; }
.card { background-color: #2e2e2e; border: 1px solid #383838; padding: 8px 10px; }
.proc-name { font-size: 9pt; color: #d6d3e4; }
.proc-val { font-size: 9pt; color: #8e89a8; }
button.kill { padding: 0 6px; min-height: 0; }
button.kill label { font-size: 9pt; color: #8e89a8; }
button.kill:hover label { color: #e5707a; }
button { background: transparent; border: 1px solid #383838; border-radius: 0; padding: 8px 4px; box-shadow: none; }
button:hover { background: #383838; }
button.active { background: #6fc3c8; border-color: #6fc3c8; }
button.active label { color: #272727; }
button label { font-size: 13pt; }
progressbar trough { background: #383838; border-radius: 0; min-height: 4px; }
progressbar progress { background: #9a8fd0; border-radius: 0; min-height: 4px; }
progressbar.pink progress { background: #e5707a; }
progressbar.cyan progress { background: #6fc3c8; }
scrolledwindow { background: transparent; }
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


def kill_program(name):
    """SIGTERM to every process of this user that belongs to the program `name`
    (same grouping as scan_processes). The widget itself is never killed."""
    me, own = os.getuid(), os.getpid()
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == own:
            continue
        status = read(f"/proc/{pid}/status")
        proc_name, uid = "", None
        for line in status.splitlines():
            if line.startswith("Name:"):
                proc_name = line.split(":", 1)[1].strip()
            elif line.startswith("Uid:"):
                uid = int(line.split()[1])
        if uid == me and FIREFOX_CHILDREN.get(proc_name, proc_name) == name:
            try:
                os.kill(int(pid), signal.SIGTERM)
            except OSError:
                pass  # already gone


def scan_processes():
    """Returns (apps, system).

    apps: resident RAM (bytes) of this user's processes, summed per program name.
    system: resident RAM (bytes) of every process owned by other users
    (root, services...), summed in one number.
    RSS counts shared libraries in each process that maps them, so the totals
    can be higher than the real RAM in use.
    """
    me = os.getuid()
    apps, system = {}, 0
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        status = read(f"/proc/{pid}/status")
        name, rss_kb, uid = "", 0, None
        for line in status.splitlines():
            if line.startswith("Name:"):
                name = line.split(":", 1)[1].strip()
            elif line.startswith("VmRSS:"):
                rss_kb = int(line.split()[1])
            elif line.startswith("Uid:"):
                uid = int(line.split()[1])
        if not rss_kb or uid is None or not name:
            continue  # gone, or kernel thread (no resident memory)
        if uid != me:
            system += rss_kb * 1024
            continue
        name = FIREFOX_CHILDREN.get(name, name)
        apps[name] = apps.get(name, 0) + rss_kb * 1024
    return apps, system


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


def fmt_bytes(n):
    return f"{n / 1073741824:.1f} GB" if n >= 1073741824 else f"{n / 1048576:.0f} MB"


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


def box(vertical=False, spacing=0, homogeneous=False):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                   spacing=spacing, homogeneous=homogeneous)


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
        self.armed = None  # program whose close button waits for a second click
        self.last_total = self.last_used = 0

        root = box(vertical=True, spacing=10)
        for side in ("top", "bottom", "start", "end"):
            getattr(root, f"set_margin_{side}")(14)
        self.add(root)

        # --- header ---
        head = box(spacing=8)
        head.pack_start(icon(I_CPU), False, False, 0)
        head.pack_start(label("Rendimiento", "head"), False, False, 0)
        root.pack_start(head, False, False, 0)
        root.pack_start(label(cpu_model().upper(), "sub"), False, False, 0)

        # --- two columns: indicators on the left, the whole applications list on the right
        cols = box(spacing=14)

        left = box(vertical=True, spacing=8)
        left.set_size_request(COL_LEFT, -1)
        self.cpu = self.gauge(left, "CPU", "cyan")
        self.ram = self.gauge(left, "RAM", "pink")
        grid = Gtk.Grid(column_spacing=12, row_spacing=6, column_homogeneous=True)
        self.swap_val = self.stat(grid, 0, 0, "SWAP")
        self.gpu_val = self.stat(grid, 1, 0, "GPU")
        self.load_val = self.stat(grid, 0, 1, "CARGA (1 MIN)")
        self.count_val = self.stat(grid, 1, 1, "PROGRAMAS")
        left.pack_start(grid, False, False, 0)
        cols.pack_start(left, False, False, 0)

        right = box(vertical=True, spacing=6)
        right.set_size_request(COL_RIGHT, -1)
        ph = box(spacing=8)
        ph.pack_start(icon(I_MEM), False, False, 0)
        ph.pack_start(label("Aplicaciones", "head"), False, False, 0)
        self.proc_total = label("", "sub", 1.0)
        self.proc_total.set_hexpand(True)
        ph.pack_end(self.proc_total, False, False, 0)
        right.pack_start(ph, False, False, 0)
        self.proc_summary = label("", "sub")
        right.pack_start(self.proc_summary, False, False, 0)

        self.proc_rows = []
        plist = box(vertical=True, spacing=8)
        for _ in range(ROWS):
            plist.pack_start(self.proc_cell(), False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_propagate_natural_height(False)
        scroll.set_min_content_height(LIST_H)
        scroll.set_max_content_height(LIST_H)
        scroll.add(plist)
        right.pack_start(scroll, True, True, 0)
        cols.pack_start(right, True, True, 0)
        root.pack_start(cols, False, False, 0)

        # --- power profile ---
        root.pack_start(self.sep(), False, False, 2)
        ep = box(spacing=8)
        ep.pack_start(icon(chr(0xF0E7)), False, False, 0)
        ep.pack_start(label("Energía", "head"), False, False, 0)
        self.bat = label("", "sub", 1.0)
        self.bat.set_hexpand(True)
        ep.pack_end(self.bat, False, False, 0)
        root.pack_start(ep, False, False, 0)

        btns = box(spacing=6, homogeneous=True)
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
        s = box()
        s.get_style_context().add_class("sep")
        return s

    def gauge(self, parent, name, css):
        """Card with a big percentage, a bar and a detail line."""
        card = box(vertical=True, spacing=4)
        card.get_style_context().add_class("card")
        card.pack_start(label(name, "key"), False, False, 0)
        pct = label("0%", "big")
        card.pack_start(pct, False, False, 0)
        pb = bar(css)
        card.pack_start(pb, False, False, 2)
        detail = label("", "sub")
        card.pack_start(detail, False, False, 0)
        parent.pack_start(card, True, True, 0)
        return {"pct": pct, "bar": pb, "detail": detail}

    def stat(self, grid, col, row, name):
        cell = box(vertical=True, spacing=2)
        cell.pack_start(label(name, "key"), False, False, 0)
        val = label("", "val")
        cell.pack_start(val, False, False, 0)
        grid.attach(cell, col, row, 1, 1)
        return val

    def proc_cell(self):
        """One entry of the process list: name and amount on top, bar below."""
        cell = box(vertical=True, spacing=3)
        top = box(spacing=6)
        name = label("", "proc-name")
        name.set_width_chars(8)
        name.set_ellipsize(Pango.EllipsizeMode.END)
        top.pack_start(name, True, True, 0)
        kill = Gtk.Button(label=I_TRASH)
        kill.get_style_context().add_class("kill")
        kill.set_tooltip_text("Cerrar aplicación")
        kill.connect("clicked", self.on_kill_clicked, len(self.proc_rows))
        top.pack_end(kill, False, False, 0)
        val = label("", "proc-val", 1.0)
        top.pack_end(val, False, False, 0)
        cell.pack_start(top, False, False, 0)
        pb = bar("purple")
        cell.pack_start(pb, False, False, 0)
        self.proc_rows.append((cell, name, pb, val, kill))
        return cell

    def on_kill_clicked(self, _btn, idx):
        """Two clicks: the first arms the button, the second closes the program."""
        name = self.proc_rows[idx][1].get_text()
        if name == SYSTEM_LABEL:
            return
        if self.armed != name:
            self.armed = name
            self.refresh_processes_last()
            GLib.timeout_add_seconds(4, self.disarm, name)
            return
        self.armed = None
        kill_program(name)
        GLib.timeout_add(500, self.refresh_once)  # show the program's new RAM soon

    def refresh_once(self):
        self.refresh()
        return False  # one-shot: refresh() itself returns True for the periodic timer

    def disarm(self, name):
        if self.armed == name:
            self.armed = None
            self.refresh_processes_last()
        return False

    def refresh_processes_last(self):
        self.refresh_processes(self.last_total, self.last_used)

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
            self.refresh()  # fill the rows now, show_all() made them all visible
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
        self.cpu["pct"].set_text(f"{pct:.0f}%")
        self.cpu["bar"].set_fraction(max(0.0, min(1.0, pct / 100)))
        t = cpu_temp()
        temp = f"{t}°C · " if t is not None else ""
        self.cpu["detail"].set_text(f"{temp}{cpu_freq_ghz():.1f} GHz")

        mt, mu, st, su = meminfo()
        if mt:
            self.ram["pct"].set_text(f"{100 * mu / mt:.0f}%")
            self.ram["bar"].set_fraction(mu / mt)
            self.ram["detail"].set_text(f"{gib(mu)} / {gib(mt)}")
        if st:
            self.swap_val.set_text(f"{mib(su)}  {100 * su / st:.0f}%")
        else:
            self.swap_val.set_text("sin swap")
        g = gpu_freq_mhz()
        self.gpu_val.set_text(f"{g / 1000:.1f} GHz" if g else "-")
        load = read("/proc/loadavg").split()[:1]
        self.load_val.set_text(load[0] if load else "-")

        self.refresh_processes(mt * 1024, mu * 1024)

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

    def refresh_processes(self, total_bytes, used_bytes):
        self.last_total, self.last_used = total_bytes, used_bytes
        apps, system = scan_processes()
        ranked = [(SYSTEM_LABEL, system)] + sorted(apps.items(), key=lambda kv: kv[1], reverse=True)
        apps_sum = sum(apps.values())
        self.count_val.set_text(str(len(apps)))
        self.proc_total.set_text(f"{fmt_bytes(used_bytes)} usados")
        # RSS counts shared memory once per process, so these can exceed "usados".
        self.proc_summary.set_text(f"apps {fmt_bytes(apps_sum)} · sistema {fmt_bytes(system)} (RSS)")

        for i, (cell, name_lbl, pb, val_lbl, kill) in enumerate(self.proc_rows):
            if i < len(ranked):
                name, rss = ranked[i]
                share = rss / total_bytes if total_bytes else 0.0
                cell.show()
                name_lbl.set_text(name)
                name_lbl.set_tooltip_text(name)
                ctx = name_lbl.get_style_context()
                if i == 0:
                    ctx.add_class("cyan")  # the system total stands out
                else:
                    ctx.remove_class("cyan")
                pb.set_fraction(min(1.0, share))
                val_lbl.set_text(f"{fmt_bytes(rss)}  {100 * share:.0f}%")
                # the system entry has no close button: it is not one program
                kill.set_visible(i > 0)
                kill.set_label(CONFIRM_LABEL if name == self.armed else I_TRASH)
            else:
                cell.hide()


if __name__ == "__main__":
    win = Widget()
    win.show_all()
    win.refresh()
    Gtk.main()
