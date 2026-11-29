#!/usr/bin/env bash
# Bar icon colour: cyan when the Gemini app window exists, muted when it does not.
glyph=$(printf '\xee\x80\x81')   # U+E001 (Gemini glyph)
if i3-msg -t get_tree | grep -q '"instance":"crx_aenkghcjmafhmiloejakejkpbhaipmjc"'; then color='#6fc3c8'; else color='#8e89a8'; fi
echo "%{T4}%{F${color}}${glyph}%{F-}%{T-}"
