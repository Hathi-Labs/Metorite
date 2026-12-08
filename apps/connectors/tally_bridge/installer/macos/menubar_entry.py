"""The entry of ``tally_bridge_tray`` in the macOS app: the menu-bar program,
and what a double click on the app starts. CONN-3c (task 5637) builds the macOS
icon behind the ``tray --macos`` command.

CONN-3d (task 5758): a command that comes in runs as that command. The icon that
a double click started calls this same program for "Open setup"."""

import sys

from tally_bridge.__main__ import main


def command(args: list[str]) -> list[str]:
    """The command to run. With none, it is the menu-bar icon of macOS. An old
    macOS adds ``-psn_...`` on a double click, which is not a command."""
    words = [word for word in args if not word.startswith("-psn_")]
    return words or ["tray", "--macos"]


if __name__ == "__main__":
    raise SystemExit(main(command(sys.argv[1:])))
