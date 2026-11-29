#!/usr/bin/env bash
# Bar icon: show or hide the Gemini app window (kept in the i3 scratchpad) under the icon.
inst='[instance="^crx_aenkghcjmafhmiloejakejkpbhaipmjc$"]'
if ! i3-msg -t get_tree | grep -q '"instance":"crx_aenkghcjmafhmiloejakejkpbhaipmjc"'; then
  setsid -f /opt/google/chrome/google-chrome --profile-directory=Default --app-id=aenkghcjmafhmiloejakejkpbhaipmjc >/dev/null 2>&1
  for _ in $(seq 1 40); do sleep 0.25; i3-msg -t get_tree | grep -q '"instance":"crx_aenkghcjmafhmiloejakejkpbhaipmjc"' && break; done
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
i3-msg "$inst scratchpad show, move position ${x}px 40px, resize set 480px 720px" >/dev/null 2>&1
