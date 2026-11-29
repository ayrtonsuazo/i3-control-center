#!/usr/bin/env bash
# Bar icon: show or hide the real LocalSend window (kept in the i3 scratchpad) under the icon.
cls='[class="^Org\.localsend\.localsend_app$"]'
if ! pgrep -x localsend >/dev/null; then
  setsid -f flatpak run org.localsend.localsend_app >/dev/null 2>&1
  sleep 3
fi
# x: centre the 520 px window under the pointer (the bar icon), clamped to the screen
x=$(python3 - <<'PY'
import gi
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk
_s, px, _p = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
sw = Gdk.Display.get_default().get_default_screen().get_width()
print(max(4, min(px - 260, sw - 520 - 4)))
PY
)
i3-msg "$cls scratchpad show, move position ${x}px 40px, resize set 520px 600px" >/dev/null 2>&1
