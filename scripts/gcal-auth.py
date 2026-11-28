#!/usr/bin/env python3
"""Google Calendar authorisation (phase 1).

  gcal-auth.py           sign in (opens the browser once) and save the token
  gcal-auth.py --check   refresh the saved token and list your calendars

Read-only access: scope calendar.readonly. Files live in ~/.config/calendar-reminders:
  google_client_secret.json   OAuth client from Google Cloud (you download it)
  google_token.json           saved token, permissions 600, never committed
"""
import os
import sys

CONFIG_DIR = os.path.expanduser("~/.config/calendar-reminders")
CLIENT_FILE = os.path.join(CONFIG_DIR, "google_client_secret.json")
TOKEN_FILE = os.path.join(CONFIG_DIR, "google_token.json")
SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]


def missing_client_help():
    print("Falta el archivo de credenciales:")
    print(f"  {CLIENT_FILE}")
    print("Crea un cliente OAuth de tipo 'App de escritorio' en Google Cloud Console,")
    print("descárgalo (JSON) y guárdalo con ese nombre.")
    return 1


def load_or_sign_in(interactive=True):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    elif not interactive:
        raise RuntimeError("Token de Google ausente o caducado: ejecuta gcal-auth.py")
    else:
        flow = InstalledAppFlow.from_client_secrets_file(CLIENT_FILE, SCOPES)
        creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    os.makedirs(CONFIG_DIR, exist_ok=True)
    fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(creds.to_json())
    return creds


def list_calendars(creds):
    from googleapiclient.discovery import build

    service = build("calendar", "v3", credentials=creds, cache_discovery=False)
    items = service.calendarList().list().execute().get("items", [])
    print(f"Calendarios encontrados: {len(items)}")
    for cal in items:
        role = cal.get("accessRole", "")
        print(f"  - {cal.get('summary', '(sin nombre)')}  [{role}]")
    return 0


def main():
    if not os.path.exists(CLIENT_FILE):
        return missing_client_help()
    try:
        creds = load_or_sign_in()
    except Exception as exc:  # show the reason, do not hide it
        print(f"No se pudo autorizar: {exc}")
        return 2
    return list_calendars(creds)


if __name__ == "__main__":
    sys.exit(main())
