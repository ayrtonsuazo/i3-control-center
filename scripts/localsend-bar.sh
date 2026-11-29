#!/usr/bin/env bash
# Bar icon colour: cyan when LocalSend is open, muted when it is closed.
glyph=$(printf '\xef\x87\xa8')   # paper plane (U+F1D8)
if pgrep -x localsend >/dev/null; then color='#6fc3c8'; else color='#8e89a8'; fi
echo "%{F${color}}${glyph}%{F-}"
