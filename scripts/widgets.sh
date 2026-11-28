#!/usr/bin/env bash
# Floating desktop widgets for i3 (placed by for_window rules in ~/.config/i3/config).
# setsid -f detaches each window so it survives the launcher shell.
i3-msg '[class="widget-test"] kill' >/dev/null 2>&1
for c in widget-fetch widget-clock widget-music widget-cava; do
  pgrep -f "class $c " >/dev/null && continue
done
setsid -f env -u WAYLAND_DISPLAY alacritty --class widget-fetch -e sh -c 'fastfetch; exec "${SHELL:-sh}"' >/dev/null 2>&1
setsid -f env -u WAYLAND_DISPLAY alacritty --class widget-clock -e sh -c 'while :; do clear; printf "\n\n"; date "+%H:%M"; date "+%d %b %Y"; sleep 1; done' >/dev/null 2>&1
setsid -f env -u WAYLAND_DISPLAY alacritty --class widget-music -e sh -c 'command -v ncmpcpp >/dev/null && ncmpcpp || { echo "ncmpcpp no instalado"; exec "${SHELL:-sh}"; }' >/dev/null 2>&1
setsid -f env -u WAYLAND_DISPLAY alacritty --class widget-cava -e sh -c 'command -v cava >/dev/null && cava || echo "cava no instalado"; exec "${SHELL:-sh}"' >/dev/null 2>&1
