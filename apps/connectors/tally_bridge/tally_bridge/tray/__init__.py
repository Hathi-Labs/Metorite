"""The tray icon of the Tally program (TLY-3, ``integrations_console.md`` §3.8.13).

Two halves, joined by one small file:

- **The service writes** ``status.json`` every few seconds (``status.py``). It
  holds the time, whether TallyPrime answers, and the link mode. It holds no
  secret and no company name.
- **The icon reads** that file (``app.py``) and shows one of three states:
  Connected, TallyPrime closed, or Not connected. A click opens the setup page.

The service does not need the icon. With nobody signed in, the service still
serves, and the icon is only a window on the file. Nothing starts the icon
yet: the installer and the sign-in entry are a later, Windows-only slice.
"""
