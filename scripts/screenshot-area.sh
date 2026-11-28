#!/usr/bin/env bash
# Select an area, save it to ~/Imágenes/Screenshots and copy it to the clipboard.
dir="$HOME/Imágenes/Screenshots"
mkdir -p "$dir"
file="$dir/screenshot_$(date +%Y-%m-%d_%H-%M-%S).png"
if maim -s "$file"; then
  xclip -selection clipboard -t image/png -i "$file"
fi
