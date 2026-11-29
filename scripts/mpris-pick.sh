#!/usr/bin/env bash
# Print the MPRIS player to control: the one playing, else the one paused, else nothing.
playing="" paused=""
for p in $(playerctl -l 2>/dev/null); do
  case "$(playerctl -p "$p" status 2>/dev/null)" in
    Playing) playing="$p"; break ;;
    Paused) [ -z "$paused" ] && paused="$p" ;;
  esac
done
echo "${playing:-$paused}"
