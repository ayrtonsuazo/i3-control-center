#!/usr/bin/env bash
# Body of Mod+r: restart the widgets, restart i3 in place, start the widgets again.
# Kept in its own file so pkill patterns never match this script's own command line.
pkill -f "[w]indow-switcher.py" 2>/dev/null
pkill -f "[d]ictation-widget.py" 2>/dev/null
pkill -f "[c]alendar-widget.py --notify" 2>/dev/null
pkill -f "[s]ystem-widget.py" 2>/dev/null
i3-msg restart >/dev/null 2>&1
sleep 3
setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/window-switcher.py" >/dev/null 2>&1
setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/dictation-widget.py" >/dev/null 2>&1
setsid -f python3 "$HOME/.local/bin/calendar-widget.py" --notify >/dev/null 2>&1
setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/system-widget.py" >/dev/null 2>&1
"$HOME/.config/polybar/purple/launch.sh" >/dev/null 2>&1
