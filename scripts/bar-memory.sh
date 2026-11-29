#!/usr/bin/env bash
# Memory in use as a percentage of total (what the bar shows).
awk '/MemTotal/{t=$2} /MemAvailable/{a=$2} END{printf "%d%%\n", (t-a)*100/t}' /proc/meminfo
