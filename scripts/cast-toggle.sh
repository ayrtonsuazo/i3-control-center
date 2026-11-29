#!/usr/bin/env bash
# Control center cast button: show or hide the real "Pantallas en red" window (kept in the i3 scratchpad).
cls='[class="^gnome-network-displays$"]'
if ! pgrep -x gnome-network-displays >/dev/null; then
  setsid -f gnome-network-displays >/dev/null 2>&1
  sleep 3
fi
# x: centre the window under the pointer (the control center), clamped to the screen
x=$(python3 - <<'PY'
import gi
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk
_s, px, _p = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
sw = Gdk.Display.get_default().get_default_screen().get_width()
print(max(4, min(px - 190, sw - 380 - 4)))
PY
)
i3-msg "$cls scratchpad show, move position ${x}px 40px, resize set 380px 360px" >/dev/null 2>&1
