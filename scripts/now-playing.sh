#!/usr/bin/env bash
# Bar title: "artist - title" of the player that is playing (YouTube Music in Chrome, or SimpMusic).
p=$("$HOME/.local/bin/mpris-pick.sh")
[ -z "$p" ] && exit 0
playerctl -p "$p" metadata --format '{{artist}} - {{title}}' 2>/dev/null | cut -c1-40
