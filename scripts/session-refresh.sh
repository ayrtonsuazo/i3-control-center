#!/usr/bin/env bash
# Refresh the session (Mod+r): restart i3 in place and bring the widgets back.
# Runs detached (setsid) so it survives the i3 restart.
setsid -f sh -c '
  pgrep -f "[w]indow-switcher.py" >/dev/null && pkill -f "[w]indow-switcher.py"
  pgrep -f "[d]ictation-widget.py" >/dev/null && pkill -f "[d]ictation-widget.py"
  pgrep -f "[c]alendar-widget.py --notify" >/dev/null && pkill -f "[c]alendar-widget.py --notify"
  pgrep -f "[s]ystem-widget.py" >/dev/null && pkill -f "[s]ystem-widget.py"
  i3-msg restart >/dev/null 2>&1
  sleep 3
  setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/window-switcher.py" >/dev/null 2>&1
  setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/dictation-widget.py" >/dev/null 2>&1
  setsid -f python3 "$HOME/.local/bin/calendar-widget.py" --notify >/dev/null 2>&1
  setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/system-widget.py" >/dev/null 2>&1
  "$HOME/.config/polybar/purple/launch.sh" >/dev/null 2>&1
'
