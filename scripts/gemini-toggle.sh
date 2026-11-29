#!/usr/bin/env bash
# Bar icon: show or hide the Gemini window (Firefox "gemini-widget" profile, page only) under the icon.
crit='[class="^firefox$" title="^Google Gemini"]'
has_window() { i3-msg -t get_tree | grep -q '"name":"Google Gemini'; }
if ! has_window; then
  setsid -f firefox -no-remote -P gemini-widget --new-instance https://gemini.google.com/app >/dev/null 2>&1
  for _ in $(seq 1 60); do sleep 0.25; has_window && break; done
  sleep 1
fi
x=$(python3 - <<'PY'
import gi
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk
_s, px, _p = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
sw = Gdk.Display.get_default().get_default_screen().get_width()
print(max(4, min(px - 240, sw - 480 - 4)))
PY
)
i3-msg "$crit floating enable, scratchpad show, move position ${x}px 40px, resize set 480px 720px" >/dev/null 2>&1
