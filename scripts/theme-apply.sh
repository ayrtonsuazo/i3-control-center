#!/usr/bin/env bash
# Apply the saved palette: regenerate the colour files, reload i3 and polybar, and restart the widgets
# (the settings widget stays open). Widgets that open on demand pick the colours the next time they open.
python3 "$HOME/.local/bin/theme.py" write
i3-msg reload >/dev/null 2>&1
bar=$(pgrep -x polybar | head -1)
[ -n "$bar" ] && polybar-msg -p "$bar" cmd restart >/dev/null 2>&1
pkill -f "[w]indow-switcher.py" 2>/dev/null
pkill -f "[d]ictation-widget.py" 2>/dev/null
pkill -f "[c]alendar-widget.py --notify" 2>/dev/null
pkill -f "[s]ystem-widget.py" 2>/dev/null
pkill -f "[c]ontrol-center.py" 2>/dev/null
sleep 2
setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/window-switcher.py" >/dev/null 2>&1
setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/dictation-widget.py" >/dev/null 2>&1
setsid -f python3 "$HOME/.local/bin/calendar-widget.py" --notify >/dev/null 2>&1
setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/system-widget.py" >/dev/null 2>&1
