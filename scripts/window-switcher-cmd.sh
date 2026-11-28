#!/usr/bin/env bash
# Send next | prev | activate to the window switcher daemon (starts it if needed).
fifo="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/window-switcher.fifo"
if ! pgrep -f "[w]indow-switcher.py" >/dev/null; then
  setsid -f env -u WAYLAND_DISPLAY python3 "$HOME/.local/bin/window-switcher.py" >/dev/null 2>&1
  for _ in $(seq 1 30); do [ -p "$fifo" ] && break; sleep 0.1; done
fi
[ -p "$fifo" ] && echo "$1" > "$fifo"
