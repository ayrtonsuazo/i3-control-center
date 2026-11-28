#!/usr/bin/env bash
# Click on the bar title: open the player if closed, otherwise expand/collapse it.
name="music-$(echo widget).py"
if pgrep -f "python3 .*$name" >/dev/null; then
  pkill -USR1 -f "python3 .*$name"
else
  exec "$HOME/.local/bin/music-widget-launch.sh"
fi
