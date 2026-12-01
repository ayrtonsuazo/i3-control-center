#!/usr/bin/env python3
"""Central colour palette for the i3 desktop.

The palette lives in ~/.config/theme/palette.json with two groups:
  "widgets": colours of the GTK widgets (cards, buttons, bars inside the widgets)
  "bar":     colours of the polybar bar
Widgets call recolor(css) so their hard-coded default colours are replaced by the
chosen palette; polybar and i3 read the generated files written by write_files().

Command line:
  theme.py get <key>            print one widget colour (for shell scripts)
  theme.py write                regenerate the polybar and i3 colour files
"""
import json
import os
import sys

HOME = os.path.expanduser("~")
THEME_DIR = os.path.join(HOME, ".config", "theme")
PALETTE_FILE = os.path.join(THEME_DIR, "palette.json")
POLYBAR_FILE = os.path.join(THEME_DIR, "polybar.ini")
I3_FILE = os.path.join(THEME_DIR, "i3.conf")

# the colours the widgets were written with (purple theme): replaced at run time
DEFAULT_WIDGETS = {
    "bg": "#272727", "border": "#383838", "sel": "#4a4a4a", "fg": "#d6d3e4", "muted": "#8e89a8",
    "cyan": "#6fc3c8", "pink": "#e5707a", "purple": "#9a8fd0", "yellow": "#e0b872", "green": "#a8d8a0",
}
# keys that a palette file may define for the bar
BAR_KEYS = ("bg", "fg", "muted", "cyan", "pink", "purple", "green", "yellow")

PRESETS = {
    "Morado": {
        "widgets": dict(DEFAULT_WIDGETS),
        "bar": {"bg": "#000000", "fg": "#ffffff", "muted": "#ffffff", "cyan": "#ffffff", "pink": "#ffffff",
                "purple": "#ffffff", "green": "#ffffff", "yellow": "#ffffff"},
    },
    "Grafito": {
        "widgets": {"bg": "#1f1f1f", "border": "#333333", "sel": "#3a3a3a", "fg": "#e6e6e6", "muted": "#8a8a8a",
                    "cyan": "#9fd3c7", "pink": "#e08a8a", "purple": "#b0b0b0", "yellow": "#e0c97a",
                    "green": "#9fd39a"},
        "bar": {"bg": "#000000", "fg": "#ffffff", "muted": "#ffffff", "cyan": "#ffffff", "pink": "#ffffff",
                "purple": "#ffffff", "green": "#ffffff", "yellow": "#ffffff"},
    },
    "Azul": {
        "widgets": {"bg": "#14161c", "border": "#2a2f3a", "sel": "#2e3a4f", "fg": "#d8e2f0", "muted": "#7d8aa0",
                    "cyan": "#5fb8ff", "pink": "#ff7a8a", "purple": "#8ea8ff", "yellow": "#f0c674",
                    "green": "#8fd694"},
        "bar": {"bg": "#0b0d12", "fg": "#e6eefc", "muted": "#7d8aa0", "cyan": "#5fb8ff", "pink": "#ff7a8a",
                "purple": "#8ea8ff", "green": "#8fd694", "yellow": "#f0c674"},
    },
    "Esmeralda": {
        "widgets": {"bg": "#141a17", "border": "#2a3a33", "sel": "#2e4a3e", "fg": "#dcefe6", "muted": "#7fa394",
                    "cyan": "#6fd6a8", "pink": "#e07a7a", "purple": "#9fd6b8", "yellow": "#e6d07a",
                    "green": "#7fd6a0"},
        "bar": {"bg": "#070a08", "fg": "#e6f5ee", "muted": "#7fa394", "cyan": "#6fd6a8", "pink": "#e07a7a",
                "purple": "#9fd6b8", "green": "#7fd6a0", "yellow": "#e6d07a"},
    },
}


def load():
    """Current palette; falls back to the purple preset when there is no file yet."""
    try:
        with open(PALETTE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        widgets = dict(DEFAULT_WIDGETS)
        widgets.update(data.get("widgets", {}))
        bar = dict(PRESETS["Morado"]["bar"])
        bar.update(data.get("bar", {}))
        return {"name": data.get("name", "Morado"), "widgets": widgets, "bar": bar}
    except (OSError, ValueError):
        return {"name": "Morado", "widgets": dict(DEFAULT_WIDGETS), "bar": dict(PRESETS["Morado"]["bar"])}


_CURRENT = load()


def color(key):
    return _CURRENT["widgets"][key]


SQUARE_CSS = "* { border-radius: 0; }\n"  # the whole desktop has square corners


def recolor(css):
    """Replace the default widget colours in a CSS string (str or bytes) with the palette's.
    Also drops the GTK theme's rounded corners: every widget stays square."""
    is_bytes = isinstance(css, bytes)
    text = css.decode("utf-8") if is_bytes else css
    # two passes, so a new colour equal to another default is never replaced twice
    for i, (key, default) in enumerate(DEFAULT_WIDGETS.items()):
        text = text.replace(default, f"@@theme{i}@@")
    for i, key in enumerate(DEFAULT_WIDGETS):
        text = text.replace(f"@@theme{i}@@", _CURRENT["widgets"][key])
    text = SQUARE_CSS + text  # first, so any rule below can still override it
    return text.encode("utf-8") if is_bytes else text


def save(name, widgets, bar):
    os.makedirs(THEME_DIR, exist_ok=True)
    with open(PALETTE_FILE, "w", encoding="utf-8") as fh:
        json.dump({"name": name, "widgets": widgets, "bar": bar}, fh, indent=2)


def write_files():
    """Write the polybar colour include and the i3 colour variables for the current palette."""
    os.makedirs(THEME_DIR, exist_ok=True)
    bar = _CURRENT["bar"]
    widgets = _CURRENT["widgets"]
    with open(POLYBAR_FILE, "w", encoding="utf-8") as fh:
        fh.write("[colors]\n")
        fh.write(f"background = {bar['bg']}\nbackground-alt = {bar['bg']}\nforeground = {bar['fg']}\n")
        for key in ("muted", "pink", "cyan", "purple", "green", "yellow"):
            fh.write(f"{key} = {bar[key]}\n")
    with open(I3_FILE, "w", encoding="utf-8") as fh:
        fh.write("# generated by theme.py: colours used by i3 window borders and the bar\n")
        fh.write(f"set $th_bg {widgets['bg']}\n")
        fh.write(f"set $th_border {widgets['border']}\n")
        fh.write(f"set $th_fg {widgets['fg']}\n")
        fh.write(f"set $th_accent {widgets['cyan']}\n")
        fh.write(f"set $th_muted {widgets['muted']}\n")
        fh.write(f"set $th_pink {widgets['pink']}\n")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "get":
        print(color(sys.argv[2]))
    elif len(sys.argv) >= 2 and sys.argv[1] == "write":
        write_files()
    else:
        print(__doc__)
