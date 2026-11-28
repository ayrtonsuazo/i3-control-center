#!/usr/bin/env bash
# Click on the calendar icon in the bar: open the calendar, or close it if open.
# The pattern ends in "$" so it matches the window only, not the --notify daemon.
name="calendar-$(echo widget).py"
if pgrep -f "python3 .*$name\$" >/dev/null; then
  pkill -f "python3 .*$name\$"
else
  setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/$name" >/dev/null 2>&1
fi
