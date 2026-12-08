"""The entry of ``tally_bridge_tray`` in the macOS app: the menu-bar program,
and what a double click on the app starts. CONN-3c (task 5637) builds the macOS
icon behind the ``tray`` command."""

import sys

from tally_bridge.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main(["tray", *sys.argv[1:]]))
