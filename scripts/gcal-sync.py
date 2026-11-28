#!/usr/bin/env python3
"""Google Calendar sync, phase 2: download events in a date range to a local file.

  gcal-sync.py            fetch events (3 months back, 6 months ahead) and print a summary
  gcal-sync.py --next 15  also list the next 15 events to compare with the Google web
  gcal-sync.py --background  non-interactive (used by the reminder daemon); exit 3 if re-authorisation is needed

Read-only. Output: ~/.config/calendar-reminders/google_events.json (never committed).
Recurring events are expanded into single occurrences (singleEvents=true).
"""
import datetime
import json
import os
import sys

import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "gcal_auth", os.path.expanduser("~/.local/bin/gcal-auth.py"))
gcal_auth = importlib.util.module_from_spec(_spec)  # phase 1: credentials and token
_spec.loader.exec_module(gcal_auth)

from googleapiclient.discovery import build  # noqa: E402

OUT_FILE = os.path.join(gcal_auth.CONFIG_DIR, "google_events.json")
BACK_DAYS = 90
AHEAD_DAYS = 180


def fetch_calendars(service):
    items = []
    token = None
    while True:
        res = service.calendarList().list(pageToken=token).execute()
        items.extend(res.get("items", []))
        token = res.get("nextPageToken")
        if not token:
            return items


def fetch_events(service, cal_id, time_min, time_max):
    events = []
    token = None
    while True:
        res = service.events().list(
            calendarId=cal_id, timeMin=time_min, timeMax=time_max,
            singleEvents=True, orderBy="startTime", showDeleted=False,
            maxResults=250, pageToken=token,
        ).execute()
        events.extend(res.get("items", []))
        token = res.get("nextPageToken")
        if not token:
            return events


def to_local(value):
    """Return (naive local datetime, all_day flag) from a Google start/end object."""
    if "dateTime" in value:
        dt = datetime.datetime.fromisoformat(value["dateTime"])
        return dt.astimezone().replace(tzinfo=None), False
    day = datetime.date.fromisoformat(value["date"])
    return datetime.datetime.combine(day, datetime.time.min), True


def normalise(ev, cal):
    start, all_day = to_local(ev.get("start", {}))
    end, _ = to_local(ev.get("end", {}))
    return {
        "id": ev.get("id"),
        "calendar": cal.get("summary", ""),
        "calendar_id": cal.get("id", ""),
        "color": cal.get("backgroundColor", ""),
        "summary": ev.get("summary", "(sin título)"),
        "start": start.isoformat(timespec="minutes"),
        "end": end.isoformat(timespec="minutes"),
        "all_day": all_day,
        "status": ev.get("status", ""),
        "link": ev.get("htmlLink", ""),
    }


def main():
    next_count = 0
    if "--next" in sys.argv:
        next_count = int(sys.argv[sys.argv.index("--next") + 1])

    if not os.path.exists(gcal_auth.CLIENT_FILE):
        return gcal_auth.missing_client_help()
    background = "--background" in sys.argv
    try:
        creds = gcal_auth.load_or_sign_in(interactive=not background)
    except RuntimeError as exc:
        print(exc)
        return 3
    service = build("calendar", "v3", credentials=creds, cache_discovery=False)

    now = datetime.datetime.now(datetime.timezone.utc)
    time_min = (now - datetime.timedelta(days=BACK_DAYS)).isoformat()
    time_max = (now + datetime.timedelta(days=AHEAD_DAYS)).isoformat()

    all_events = []
    print(f"Rango: {BACK_DAYS} días atrás a {AHEAD_DAYS} días adelante")
    for cal in fetch_calendars(service):
        if cal.get("accessRole") not in ("owner", "writer", "reader"):
            continue
        evs = [normalise(e, cal) for e in fetch_events(service, cal["id"], time_min, time_max)
               if e.get("status") != "cancelled"]
        all_events.extend(evs)
        print(f"  {cal.get('summary', '')}: {len(evs)} eventos")

    all_events.sort(key=lambda e: e["start"])
    os.makedirs(gcal_auth.CONFIG_DIR, exist_ok=True)
    tmp = OUT_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"fetched_at": now.astimezone().isoformat(timespec="seconds"),
                   "events": all_events}, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT_FILE)
    os.chmod(OUT_FILE, 0o600)
    print(f"Total: {len(all_events)} eventos guardados en {OUT_FILE}")

    if next_count:
        today = datetime.datetime.now().isoformat(timespec="minutes")
        upcoming = [e for e in all_events if e["start"] >= today][:next_count]
        print(f"\nPróximos {len(upcoming)} eventos:")
        for e in upcoming:
            when = e["start"][:10] if e["all_day"] else e["start"].replace("T", " ")
            print(f"  {when}  [{e['calendar']}]  {e['summary']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
