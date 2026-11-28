#!/usr/bin/env bash
# Click on the bar's battery/memory modules: show or hide the performance widget.
name="system-$(echo widget).py"
if pgrep -f "python3 .*$name" >/dev/null; then
  pkill -USR1 -f "python3 .*$name"
else
  setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/$name" >/dev/null 2>&1
fi
