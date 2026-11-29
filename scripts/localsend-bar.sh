#!/usr/bin/env bash
# Bar icon: the real LocalSend logo (font glyph U+E000, font-2 of the bar), coloured by state.
glyph=$(printf '\xee\x80\x80')   # U+E000
if pgrep -x localsend >/dev/null; then color='#ef5350'; else color='#8a8a8a'; fi
echo "%{T3}%{F${color}}${glyph}%{F-}%{T-}"
