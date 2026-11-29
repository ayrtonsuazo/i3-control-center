#!/usr/bin/env python3
"""Native messaging host: opens a URL in Google Chrome. Called by the Gemini links extension."""
import json
import struct
import subprocess
import sys


def read_message():
    raw = sys.stdin.buffer.read(4)
    if len(raw) < 4:
        return None
    (length,) = struct.unpack("<I", raw)
    return json.loads(sys.stdin.buffer.read(length).decode("utf-8"))


def main():
    msg = read_message()
    url = (msg or {}).get("url", "")
    if url.startswith(("https://", "http://")):
        subprocess.Popen(["google-chrome-stable", url], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        reply = {"ok": True}
    else:
        reply = {"ok": False, "error": "url not allowed"}
    data = json.dumps(reply).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("<I", len(data)) + data)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
