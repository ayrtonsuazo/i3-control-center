#!/usr/bin/env bash
# Sets the wallpaper chosen in the settings widget (default: the Starship image). Runs at i3 start and reload.
img=$(cat "$HOME/.config/wallpaper.path" 2>/dev/null)
[ -f "$img" ] || img="$HOME/Imágenes/Wallpapers/04-starship-ascent.png"
exec feh --bg-fill "$img"
