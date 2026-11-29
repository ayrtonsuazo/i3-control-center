#!/usr/bin/env python3
"""Hides the Gemini window (scratchpad) only on a mouse click outside it.

Moving the pointer over other windows (focus follows mouse) does not hide it.
Clicks on the top bar are ignored so the bar icon still toggles it.
"""
import json
import subprocess
import time

import gi

gi.require_version("Gdk", "3.0")
from gi.repository import Gdk  # noqa: E402

CRIT = '[class="^org\\.mozilla\\.firefox$" title="Google Gemini — Mozilla Firefox$"]'
BAR_HEIGHT = 40  # clicks above this y are on the bar, ignored
POLL = 0.08


def gemini_geometry():
    """(shown, x, y, w, h) of the Gemini window; shown is False when in scratchpad or absent."""
    tree = json.loads(subprocess.run(["i3-msg", "-t", "get_tree"], capture_output=True, text=True).stdout)
    found = {}

    def walk(node, ws):
        if node.get("type") == "workspace":
            ws = node.get("name", "")
        props = node.get("window_properties") or {}
        if props.get("class") == "org.mozilla.firefox" and (node.get("name") or "").endswith("Google Gemini — Mozilla Firefox"):
            r = node["rect"]
            found["g"] = (ws != "__i3_scratch", r["x"], r["y"], r["width"], r["height"])
            return
        for key in ("nodes", "floating_nodes"):
            for child in node.get(key, []):
                walk(child, ws)
    walk(tree, "")
    return found.get("g", (False, 0, 0, 0, 0))


def pointer():
    display = Gdk.Display.get_default()
    root = Gdk.get_default_root_window()
    _win, x, y, mask = root.get_device_position(display.get_default_seat().get_pointer())
    return x, y, bool(mask & (Gdk.ModifierType.BUTTON1_MASK | Gdk.ModifierType.BUTTON3_MASK))


def main():
    was_down = False
    while True:
        try:
            x, y, down = pointer()
            if down and not was_down and y >= BAR_HEIGHT:
                shown, gx, gy, gw, gh = gemini_geometry()
                inside = gx <= x < gx + gw and gy <= y < gy + gh
                if shown and not inside:
                    subprocess.run(["i3-msg", f"{CRIT} move scratchpad"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            was_down = down
        except Exception:
            pass
        time.sleep(POLL)


if __name__ == "__main__":
    main()
