#!/usr/bin/env bash
# Bar icon: show or hide the Gemini window (Firefox "gemini-widget" profile, page only) under the icon.
crit='[class="^org\.mozilla\.firefox$" title="Google Gemini — Mozilla Firefox$"]'
find_state() {  # prints "scratch" if the window is in the scratchpad, "shown" if visible, "" if absent
  i3-msg -t get_tree | python3 -c '
import json,sys
def walk(n,ws):
    if n.get("type")=="workspace": ws=n.get("name","")
    if (n.get("name") or "").endswith("Google Gemini — Mozilla Firefox"):
        print("scratch" if ws=="__i3_scratch" else "shown"); sys.exit(0)
    for k in ("nodes","floating_nodes"):
        for c in n.get(k,[]): walk(c,ws)
walk(json.load(sys.stdin),"")
print("")'
}
state=$(find_state)
if [ -z "$state" ]; then
  setsid -f firefox -no-remote -P gemini-widget --new-instance https://gemini.google.com/app >/dev/null 2>&1
  for _ in $(seq 1 60); do sleep 0.25; state=$(find_state); [ -n "$state" ] && break; done
  sleep 1
  state=$(find_state)
fi
if [ "$state" = "shown" ]; then
  i3-msg "$crit move scratchpad" >/dev/null 2>&1   # hide
  exit 0
fi
x=$(python3 - <<'PY'
import gi
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk
_s, px, _p = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
sw = Gdk.Display.get_default().get_default_screen().get_width()
sh = Gdk.Display.get_default().get_default_screen().get_height()
print(max(4, min(px - 240, sw - 480 - 4)), sh)
PY
)
read -r x sh <<< "$x"
h=$(( sh - 40 - 6 ))
i3-msg "$crit floating enable, scratchpad show, move position ${x}px 40px, resize set 480px ${h}px" >/dev/null 2>&1
