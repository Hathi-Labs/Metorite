"""The entry of ``tally_bridge_tray.exe``: the tray icon of the signed-in
person (TLY-3). It has no console window. The service does not need it."""

import sys

from tally_bridge.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main(["tray", *sys.argv[1:]]))
