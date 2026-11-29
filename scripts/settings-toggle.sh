#!/usr/bin/env bash
# Bar gear icon: show or hide the settings widget (start it if it is not running).
name="settings-$(echo widget).py"
if pgrep -f "python3 .*$name" >/dev/null; then
  pkill -USR1 -f "python3 .*$name"
  sleep 0.2
  i3-msg '[title="^widget-settings$"] focus' >/dev/null 2>&1
else
  setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/$name" >/dev/null 2>&1
fi
