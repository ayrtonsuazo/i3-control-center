#!/usr/bin/env python3
"""Calendar with reminders for i3.

  calendar-widget.py            open the calendar (clicked from the bar icon)
  calendar-widget.py --notify   background daemon: shows due reminders with notify-send

Reminders live in ~/.config/calendar-reminders/reminders.json.
"""
import theme  # colours of the desktop theme (~/.config/theme)
import calendar
import datetime
import json
import os
import subprocess
import sys
import time

DATA_DIR = os.path.expanduser("~/.config/calendar-reminders")
DATA_FILE = os.path.join(DATA_DIR, "reminders.json")
GOOGLE_FILE = os.path.join(DATA_DIR, "google_events.json")  # written by gcal-sync.py
W = 500

I_PREV, I_NEXT, I_PLUS, I_TRASH = chr(0xF053), chr(0xF054), chr(0xF067), chr(0xF1F8)
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
          "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
COLORS = ["#6fc3c8", "#9a8fd0", "#e5707a", "#e0b872", "#a8d8a0"]  # one colour per reminder
WEEKDAYS = ["D", "L", "M", "X", "J", "V", "S"]  # week starts on Sunday


# ---------------------------------------------------------------- data ---
def load():
    try:
        with open(DATA_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return []


def save(items):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, DATA_FILE)


def load_google():
    try:
        with open(GOOGLE_FILE, encoding="utf-8") as fh:
            return json.load(fh).get("events", [])
    except (OSError, ValueError):
        return []


def due_at(item):
    try:
        return datetime.datetime.strptime(f"{item['date']} {item['time']}", "%Y-%m-%d %H:%M")
    except (KeyError, ValueError):
        return None


# ------------------------------------------------------------- notifier ---
SYNC_EVERY = 15 * 60          # seconds between Google syncs
LEAD = 10                     # minutes before a timed Google event
GCAL_SYNC = os.path.expanduser("~/.local/bin/gcal-sync.py")
NOTIFIED_GOOGLE = os.path.join(DATA_DIR, "google_notified.json")


def notify(title, body, urgency="normal"):
    subprocess.run(["notify-send", "-u", urgency, "-a", "Calendario", title, body],
                   capture_output=True)


def load_notified_google():
    try:
        with open(NOTIFIED_GOOGLE, encoding="utf-8") as fh:
            return set(json.load(fh))
    except (OSError, ValueError):
        return set()


def save_notified_google(keys):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(NOTIFIED_GOOGLE, "w", encoding="utf-8") as fh:
        json.dump(sorted(keys), fh)


def sync_google():
    """Run gcal-sync.py without browser. Returns its exit code."""
    try:
        res = subprocess.run([sys.executable, GCAL_SYNC, "--background"],
                             capture_output=True, text=True, timeout=240)
        return res.returncode
    except (OSError, subprocess.TimeoutExpired):
        return 1


def warn_google_events(keys):
    """Notify LEAD minutes before each timed Google event (once per event)."""
    now = datetime.datetime.now()
    changed = False
    for ev in load_google():
        if ev.get("all_day"):
            continue
        try:
            start = datetime.datetime.fromisoformat(ev["start"])
        except (KeyError, ValueError):
            continue
        key = f'{ev.get("id")}|{ev["start"]}'
        if key in keys:
            continue
        if start - datetime.timedelta(minutes=LEAD) <= now < start + datetime.timedelta(hours=1):
            notify(f"En {LEAD} min: {ev.get('summary', '')}",
                   f"{ev['start'][11:16]}  ·  {ev.get('calendar', '')}")
            keys.add(key)
            changed = True
    if changed:
        save_notified_google(keys)


def notifier_loop():
    last_sync = 0.0
    token_warned = False
    keys = load_notified_google()
    while True:
        now = datetime.datetime.now()
        # 1) personal reminders
        items = load()
        changed = False
        for item in items:
            when = due_at(item)
            if when and not item.get("notified") and when <= now:
                notify("Recordatorio", f"{item['time']}  {item['text']}", "critical")
                item["notified"] = True
                changed = True
        if changed:
            save(items)
        # 2) Google Calendar: sync every SYNC_EVERY seconds, then warn about timed events
        if time.time() - last_sync >= SYNC_EVERY:
            rc = sync_google()
            last_sync = time.time()
            if rc == 3 and not token_warned:
                notify("Google Calendar", "Hay que volver a autorizar: ejecuta gcal-auth.py", "critical")
                token_warned = True
            elif rc == 0:
                token_warned = False
        warn_google_events(keys)
        time.sleep(20)


# ----------------------------------------------------------------- UI ----
def run_window():
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    GLib.set_prgname("widget-calendar")

    CSS = b"""
    window { background-color: #272727; border: 1px solid #383838; }
    label, button, entry { font-family: "Iosevka Nerd Font"; color: #d6d3e4; font-size: 10pt; }
    .head { color: #6fc3c8; font-weight: bold; font-size: 11pt; }
    .dow { color: #e5707a; font-weight: bold; font-size: 9pt; }
    .big { font-size: 44pt; }
    .muted { color: #8e89a8; font-size: 8pt; }
    .wk { color: #8e89a8; font-size: 8pt; }
    .today { color: #6fc3c8; font-weight: bold; }
    .dot { color: #e5707a; font-size: 6pt; }
    .sel { background-color: #e5707a; }
    .sel label { color: #272727; }
    .sep { background-color: #383838; min-height: 1px; }
    button { background: transparent; border: none; border-radius: 0; padding: 2px 6px; box-shadow: none; }
    button:hover { background: #383838; }
    button.day { min-width: 34px; min-height: 26px; padding: 0; }
    entry { background: #383838; border: none; border-radius: 0; padding: 4px 6px; }
    .danger { color: #e5707a; }
    list, listbox, row { background-color: #272727; border: none; border-radius: 0; box-shadow: none; }
    row:focus, row:hover { background-color: #272727; }
    """

    class Calendar(Gtk.Window):
        def __init__(self):
            super().__init__(title="widget-calendar")
            self.set_decorated(False)
            self.set_keep_above(True)
            self.set_skip_taskbar_hint(True)
            self.set_default_size(W, -1)
            self.connect("destroy", Gtk.main_quit)
            self.connect("key-press-event", self.on_key)
            self.connect("focus-in-event", self.on_focus_in)
            self.connect("focus-out-event", self.on_focus_out)
            self.had_focus = False

            provider = Gtk.CssProvider()
            provider.load_from_data(theme.recolor(CSS))
            Gtk.StyleContext.add_provider_for_screen(self.get_screen(), provider,
                                                     Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            today = datetime.date.today()
            self.year, self.month, self.selected = today.year, today.month, today

            root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
            for side in ("top", "bottom", "start", "end"):
                getattr(root, f"set_margin_{side}")(14)
            self.add(root)

            # left: selected day, its weekday and reminders
            left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            left.set_size_request(190, -1)
            self.dow = Gtk.Label(xalign=0)
            self.dow.get_style_context().add_class("dow")
            self.big = Gtk.Label(xalign=0)
            self.big.get_style_context().add_class("big")
            self.day_title = Gtk.Label(xalign=0)
            self.day_title.get_style_context().add_class("muted")
            left.pack_start(self.dow, False, False, 0)
            left.pack_start(self.big, False, False, 0)
            left.pack_start(self.day_title, False, False, 0)
            self.list = Gtk.ListBox()
            self.list.set_selection_mode(Gtk.SelectionMode.NONE)
            left.pack_start(self.list, True, True, 0)
            add = Gtk.Box(spacing=4)
            self.time_entry = Gtk.Entry()
            self.time_entry.set_placeholder_text("HH:MM")
            self.time_entry.set_width_chars(5)
            self.text_entry = Gtk.Entry()
            self.text_entry.set_placeholder_text("recordatorio")
            self.text_entry.set_hexpand(True)
            self.text_entry.connect("activate", lambda _e: self.add_reminder())
            plus = Gtk.Button(label=I_PLUS)
            plus.connect("clicked", lambda _b: self.add_reminder())
            add.pack_start(self.time_entry, False, False, 0)
            add.pack_start(self.text_entry, True, True, 0)
            add.pack_start(plus, False, False, 0)
            left.pack_start(add, False, False, 0)
            root.pack_start(left, False, False, 0)

            # right: month header and grid
            right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            head = Gtk.Box(spacing=4)
            prev = Gtk.Button(label=I_PREV)
            nxt = Gtk.Button(label=I_NEXT)
            prev.connect("clicked", lambda _b: self.shift_month(-1))
            nxt.connect("clicked", lambda _b: self.shift_month(1))
            self.title = Gtk.Label(xalign=0.5)
            self.title.get_style_context().add_class("head")
            self.title.set_hexpand(True)
            head.pack_start(prev, False, False, 0)
            head.pack_start(self.title, True, True, 0)
            head.pack_end(nxt, False, False, 0)
            right.pack_start(head, False, False, 0)
            self.grid = Gtk.Grid(column_homogeneous=True, row_spacing=2, column_spacing=2)
            for i, d in enumerate(WEEKDAYS):
                lbl = Gtk.Label(label=d)
                lbl.get_style_context().add_class("wk")
                self.grid.attach(lbl, i, 0, 1, 1)
            right.pack_start(self.grid, False, False, 0)
            root.pack_start(right, True, True, 0)

            self.refresh()

        @staticmethod
        def sep():
            box = Gtk.Box()
            box.get_style_context().add_class("sep")
            return box

        # ---- calendar ------------------------------------------------------
        def shift_month(self, step):
            m = self.month + step
            self.year += (m - 1) // 12
            self.month = (m - 1) % 12 + 1
            self.refresh()

        def refresh(self):
            self.title.set_text(f"{MONTHS[self.month - 1]} {self.year}")
            for child in self.grid.get_children():
                if self.grid.child_get_property(child, "top-attach") > 0:
                    self.grid.remove(child)
            items = load()
            day_color = {}
            for it in items:
                if it.get("date"):
                    day_color.setdefault(it["date"], it.get("color", COLORS[0]))
            for ev in load_google():
                day_color.setdefault(ev["start"][:10], ev.get("color") or COLORS[0])
            today = datetime.date.today()
            cal = calendar.Calendar(firstweekday=6)
            for row, week in enumerate(cal.monthdayscalendar(self.year, self.month), start=1):
                for col, day in enumerate(week):
                    if not day:
                        self.grid.attach(Gtk.Label(label=""), col, row, 1, 1)
                        continue
                    date = datetime.date(self.year, self.month, day)
                    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                    btn = Gtk.Button(label=str(day))
                    btn.get_style_context().add_class("day")
                    if date == today:
                        btn.get_child().get_style_context().add_class("today")
                    if date == self.selected:
                        btn.get_style_context().add_class("sel")
                    btn.connect("clicked", self.on_day, date)
                    box.pack_start(btn, True, True, 0)
                    iso = date.isoformat()
                    dot = Gtk.Label(label=" ")
                    if iso in day_color:
                        dot.set_markup(f'<span foreground="{day_color[iso]}">●</span>')
                    dot.get_style_context().add_class("dot")
                    box.pack_start(dot, False, False, 0)
                    self.grid.attach(box, col, row, 1, 1)
            self.grid.show_all()
            self.refresh_day()

        def on_day(self, _b, date):
            self.selected = date
            self.refresh()

        # ---- reminders -----------------------------------------------------
        def refresh_day(self):
            self.dow.set_text(self.selected.strftime("%A").upper())
            self.big.set_text(str(self.selected.day))
            self.day_title.set_text(self.selected.strftime("%B %Y").lower())
            for child in self.list.get_children():
                self.list.remove(child)
            iso = self.selected.isoformat()
            rows = []
            for ev in load_google():
                if ev["start"][:10] == iso:
                    key = "00:00" if ev.get("all_day") else ev["start"][11:16]
                    rows.append((key, "google", ev))
            for it in load():
                if it.get("date") == iso:
                    rows.append((it.get("time", ""), "reminder", it))
            rows.sort(key=lambda r: r[0])
            for key, kind, it in rows:
                row = Gtk.ListBoxRow()
                box = Gtk.Box(spacing=8)
                if kind == "google":
                    label_time = "todo el día" if it.get("all_day") else key
                    text = it.get("summary", "")
                    color = it.get("color") or COLORS[0]
                else:
                    label_time = it.get("time", "")
                    text = it.get("text", "")
                    color = it.get("color", COLORS[0])
                t = Gtk.Label(xalign=0)
                t.set_markup(f'<span foreground="{color}" weight="bold">{label_time}</span>')
                txt = Gtk.Label(label=text, xalign=0)
                txt.set_ellipsize(3)
                txt.set_hexpand(True)
                box.pack_start(t, False, False, 0)
                box.pack_start(txt, True, True, 0)
                if kind == "google":
                    tag = Gtk.Label(label="G")
                    tag.get_style_context().add_class("muted")
                    box.pack_end(tag, False, False, 0)
                else:
                    if it.get("notified"):
                        txt.get_style_context().add_class("muted")
                    trash = Gtk.Button(label=I_TRASH)
                    trash.get_child().get_style_context().add_class("danger")
                    trash.connect("clicked", lambda _b, iid=it.get("id"): self.delete_reminder(iid))
                    box.pack_end(trash, False, False, 0)
                row.add(box)
                self.list.add(row)
            if not rows:
                row = Gtk.ListBoxRow()
                lbl = Gtk.Label(label="Sin eventos", xalign=0)
                lbl.get_style_context().add_class("muted")
                row.add(lbl)
                self.list.add(row)
            self.list.show_all()

        def add_reminder(self):
            text = self.text_entry.get_text().strip()
            when = self.time_entry.get_text().strip()
            try:
                datetime.datetime.strptime(when, "%H:%M")
            except ValueError:
                return
            if not text:
                return
            items = load()
            new_id = max([it.get("id", 0) for it in items] + [0]) + 1
            color = COLORS[len(items) % len(COLORS)]
            items.append({"id": new_id, "date": self.selected.isoformat(), "time": when, "color": color,
                          "text": text, "notified": False})
            save(items)
            self.text_entry.set_text("")
            self.time_entry.set_text("")
            self.refresh()

        def delete_reminder(self, item_id):
            save([it for it in load() if it.get("id") != item_id])
            self.refresh()

        # ---- window behaviour ---------------------------------------------
        def on_key(self, _w, event):
            if event.keyval == 0xFF1B:
                Gtk.main_quit()

        def on_focus_in(self, *_a):
            self.had_focus = True
            return False

        def on_focus_out(self, *_a):
            # Leaving the calendar (click elsewhere or switching workspace) closes it.
            if self.had_focus:
                GLib.timeout_add(250, self.maybe_close)
            return False

        def maybe_close(self):
            if not any(w.is_active() for w in Gtk.Window.list_toplevels()):
                Gtk.main_quit()
            return False

        def pointer_x(self):
            _screen, px, _py = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
            screen_w = self.get_screen().get_width()
            return max(4, min(px - W // 2, screen_w - W - 4))

    win = Calendar()
    win.move(win.pointer_x(), 40)  # placed before mapping: no jump from the centre
    win.show_all()
    win.present()
    Gtk.main()


if __name__ == "__main__":
    if "--notify" in sys.argv:
        notifier_loop()
    else:
        run_window()
