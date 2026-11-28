#!/usr/bin/env bash
# Open the control center, or close it if it is already open.
if pgrep -f 'control-center.py' >/dev/null; then
  pkill -f 'control-center.py'
else
  setsid -f ~/.local/bin/control-center.py >/dev/null 2>&1
fi
