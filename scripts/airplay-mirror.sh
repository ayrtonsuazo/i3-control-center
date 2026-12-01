#!/usr/bin/env bash
# AirPlay receiver for iPhone/iPad screen mirroring (UxPlay).
#   airplay-mirror.sh start   open the receiver if it is not running
#   airplay-mirror.sh stop    close the receiver
#   airplay-mirror.sh status  print "on" or "off"
case "$1" in
  start)
    pgrep -x uxplay >/dev/null || setsid -f uxplay -n "Laptop Ayrton" -nh -p >/dev/null 2>&1
    ;;
  stop)
    pkill -x uxplay
    ;;
  status)
    if pgrep -x uxplay >/dev/null; then echo on; else echo off; fi
    ;;
  *)
    echo "usage: $0 start|stop|status" >&2
    exit 2
    ;;
esac
