#!/usr/bin/env python3
"""Mod+q: ask the focused window to close; if it refuses, terminate its process."""
import json
import os
import signal
import subprocess
import sys
import time


def i3(*args):
    return subprocess.run(["i3-msg", *args], capture_output=True, text=True).stdout


def focused_con():
    def walk(node):
        if node.get("focused") and node.get("window") is not None:
            return node
        for key in ("nodes", "floating_nodes"):
            for child in node.get(key, []):
                found = walk(child)
                if found:
                    return found
        return None
    return walk(json.loads(subprocess.run(["i3-msg", "-t", "get_tree"], capture_output=True, text=True).stdout))


def still_open(con_id):
    def walk(node):
        if node.get("id") == con_id:
            return True
        return any(walk(c) for key in ("nodes", "floating_nodes") for c in node.get(key, []))
    return walk(json.loads(subprocess.run(["i3-msg", "-t", "get_tree"], capture_output=True, text=True).stdout))


def window_pid(window_id):
    out = subprocess.run(["xprop", "-id", str(window_id), "_NET_WM_PID"], capture_output=True, text=True).stdout
    return int(out.split("=")[-1]) if "=" in out else None


def main():
    con = focused_con()
    if not con:
        return 0
    con_id, win_id = con["id"], con["window"]
    pid = window_pid(win_id)
    i3("[con_id=%d]" % con_id, "kill")  # polite close (WM_DELETE_WINDOW)
    for _ in range(20):  # up to ~2 s
        time.sleep(0.1)
        if not still_open(con_id):
            return 0
    if pid:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                return 0
            for _ in range(20):
                time.sleep(0.1)
                if not still_open(con_id):
                    return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
