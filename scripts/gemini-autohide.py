#!/usr/bin/env python3
"""Hides the Gemini window (scratchpad) when focus moves to another window.

Listens to i3 window focus events. Opening/showing Gemini focuses it, so the
show itself is ignored; any focus move to a different window hides it again.
"""
import json
import socket
import struct
import subprocess

CRIT = '[class="^org\\.mozilla\\.firefox$" title="^Google Gemini"]'


def i3_socket():
    return subprocess.run(["i3", "--get-socketpath"], capture_output=True, text=True).stdout.strip()


def send(sock, msg_type, payload=b""):
    sock.sendall(b"i3-ipc" + struct.pack("<II", len(payload), msg_type) + payload)


def recv(sock):
    def read(n):
        buf = b""
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("i3 closed")
            buf += chunk
        return buf
    hdr = read(14)
    n, t = struct.unpack("<II", hdr[6:14])
    return t, json.loads(read(n))


def is_gemini(con):
    props = con.get("window_properties") or {}
    return props.get("class") == "org.mozilla.firefox" and (con.get("name") or "").startswith("Google Gemini")


def gemini_shown():
    tree = json.loads(subprocess.run(["i3-msg", "-t", "get_tree"], capture_output=True, text=True).stdout)
    found = {"shown": False}

    def walk(node, ws):
        if node.get("type") == "workspace":
            ws = node.get("name", "")
        if is_gemini(node):
            found["shown"] = ws != "__i3_scratch"
            return
        for key in ("nodes", "floating_nodes"):
            for child in node.get(key, []):
                walk(child, ws)
    walk(tree, "")
    return found["shown"]


def main():
    while True:
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.connect(i3_socket())
            send(sock, 2, b'["window"]')
            recv(sock)
            while True:
                t, ev = recv(sock)
                if t != 0x80000003 or ev.get("change") != "focus":
                    continue
                con = ev.get("container", {})
                if is_gemini(con):
                    continue
                if gemini_shown():
                    subprocess.run(["i3-msg", f"{CRIT} move scratchpad"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, ConnectionError, ValueError):
            pass
        import time
        time.sleep(1)


if __name__ == "__main__":
    main()
