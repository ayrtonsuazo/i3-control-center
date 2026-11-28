#!/usr/bin/env bash
# Start the music widget; it places itself under the pointer (the bar title click).
setsid -f "$HOME/.local/bin/music-$(echo widget).py" >/dev/null 2>&1
