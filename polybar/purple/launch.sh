#!/usr/bin/env bash
# Restart polybar with the purple theme.
export POLYBAR_INTERFACE="$(ip -o route show default 2>/dev/null | awk 'NR==1{print $5}')"
export POLYBAR_INTERFACE="${POLYBAR_INTERFACE:-wlp0s20f3}"
i3-msg bar mode invisible i3bar-fallback >/dev/null 2>&1 || true
polybar-msg cmd quit >/dev/null 2>&1 || true
while pgrep -u "$UID" -x polybar >/dev/null 2>&1; do sleep 0.1; done
polybar --reload -c "$HOME/.config/polybar/purple/config.ini" main >>"$HOME/.cache/polybar-purple.log" 2>&1 &
