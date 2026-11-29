#!/usr/bin/env bash
# Bar menu icon: open the app menu, or close it if it is already open.
name="app-menu.py"
if pgrep -f "python3 .*$name\$" >/dev/null; then
  pkill -f "python3 .*$name\$"
else
  setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/$name" >/dev/null 2>&1
fi
