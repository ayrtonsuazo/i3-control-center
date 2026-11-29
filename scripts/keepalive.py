#!/usr/bin/env python3
"""Keep chosen apps open: start them at login, reopen them 10 s after they are closed.

Apps are listed in ~/.config/keepalive/apps.conf as  process_name|command.
"""
import fcntl
import os
import subprocess
import sys
import time

CONF = os.path.expanduser("~/.config/keepalive/apps.conf")
RELAUNCH_DELAY = 10
CHECK_EVERY = 2


def load_apps():
    apps = []
    try:
        with open(CONF, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#") and "|" in line:
                    proc, cmd = line.split("|", 1)
                    apps.append((proc.strip(), cmd.strip()))
    except OSError:
        pass
    return apps


def is_running(proc):
    return subprocess.run(["pgrep", "-x", proc], capture_output=True).returncode == 0


def start(cmd):
    subprocess.Popen(cmd, shell=True, start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    # single instance: a lock file (released automatically when this process exits)
    lock = open(os.path.expanduser("~/.cache/keepalive.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit(0)
    seen_running = {}      # proc -> True once it has been running in this session
    pending = {}           # proc -> time when it must be started again
    while True:
        for proc, cmd in load_apps():
            running = is_running(proc)
            if running:
                seen_running[proc] = True
                pending.pop(proc, None)
            elif proc in pending:
                if time.time() >= pending[proc]:
                    start(cmd)
                    pending.pop(proc, None)
            elif seen_running.get(proc):
                # it was open and got closed: reopen after RELAUNCH_DELAY seconds
                pending[proc] = time.time() + RELAUNCH_DELAY
            else:
                # first check of the session: start it now
                start(cmd)
                seen_running[proc] = True
        time.sleep(CHECK_EVERY)


if __name__ == "__main__":
    main()
