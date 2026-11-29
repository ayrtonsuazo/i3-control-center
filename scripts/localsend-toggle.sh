#!/usr/bin/env bash
# Bar icon: open the LocalSend panel, or close it if it is already open.
name="localsend-widget.py"
if pgrep -f "python3 .*$name\$" >/dev/null; then
  pkill -f "python3 .*$name\$"
else
  setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/$name" >/dev/null 2>&1
fi
