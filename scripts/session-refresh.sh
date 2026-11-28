#!/usr/bin/env bash
# Mod+r: refresh the session (runs the body detached so it survives the i3 restart).
setsid -f "$HOME/.local/bin/session-refresh-run.sh" >/dev/null 2>&1
