#!/usr/bin/env bash
# Bar icon colour: cyan when the Gemini window exists, muted when it does not.
glyph=$(printf '\xee\x80\x81')   # U+E001 (Gemini glyph)
if i3-msg -t get_tree | grep -q '"name":"[^"]*Google Gemini — Mozilla Firefox"'; then color="$(python3 ~/.local/bin/theme.py get cyan)"; else color="$(python3 ~/.local/bin/theme.py get muted)"; fi
echo "%{T4}%{F${color}}${glyph}%{F-}%{T-}"
