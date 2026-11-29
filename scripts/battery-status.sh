#!/usr/bin/env bash
# Battery for the bar: bolt while charging, leaf in power-saver mode, otherwise the level.
BAT=/sys/class/power_supply/BAT0
cap=$(cat "$BAT/capacity" 2>/dev/null || echo 0)
state=$(cat "$BAT/status" 2>/dev/null)
profile=$(powerprofilesctl get 2>/dev/null)
green=$(python3 ~/.local/bin/theme.py get green); cyan=$(python3 ~/.local/bin/theme.py get cyan); fg=$(python3 ~/.local/bin/theme.py get fg); pink=$(python3 ~/.local/bin/theme.py get pink)
if [ "$state" = "Charging" ]; then
  glyph=$(printf ''); color=$green
elif [ "$profile" = "power-saver" ]; then
  glyph=$(printf ''); color=$cyan
elif [ "$cap" -ge 90 ]; then
  glyph=$(printf ''); color=$green
elif [ "$cap" -ge 60 ]; then
  glyph=$(printf ''); color=$fg
elif [ "$cap" -ge 35 ]; then
  glyph=$(printf ''); color=$fg
elif [ "$cap" -ge 15 ]; then
  glyph=$(printf ''); color=$pink
else
  glyph=$(printf ''); color=$pink
fi
echo "%{F${color}}${glyph}%{F-} ${cap}%"
