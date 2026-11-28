#!/usr/bin/env bash
# Start the music widget and place it top-center under the bar (i3 rules are not
# applied reliably on first map, so move it after it appears).
setsid -f "$HOME/.local/bin/music-$(echo widget).py" >/dev/null 2>&1
setsid -f sh -c 'sleep 2; i3-msg "[title=\"^widget-player\$\"] move absolute position 790px 40px" >/dev/null 2>&1'
