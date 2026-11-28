#!/usr/bin/env bash
# Click on the bar title: open the player card, or close it if it is already open.
name="music-$(echo widget).py"
if pgrep -f "python3 .*$name" >/dev/null; then
  pkill -f "python3 .*$name"
else
  exec "$HOME/.local/bin/music-widget-launch.sh"
fi
