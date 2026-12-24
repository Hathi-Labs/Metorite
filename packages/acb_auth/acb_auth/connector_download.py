"""The flag and the folder of the program download (WS-LNK LNK-5).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.13 and the LNK-5 row.

``LINK_DOWNLOAD_ON`` is one plain on/off flag. It is off by default. The agent
edge reads it for the four download routes, and the gateway reads it for the
signal that the console draws. ``LINK_DOWNLOAD_MACOS_ON`` is a second
flag for the macOS package. ``CONNECTOR_DIST_DIR`` names the one folder that
holds the update file, its signature and the installers. Both are settings of
the box. Neither one names an organization, and no request sets either.
"""
from __future__ import annotations

from acb_common import get_settings


def download_on() -> bool:
    """True when ``LINK_DOWNLOAD_ON`` is on. The ONE reader of the flag."""
    return bool(get_settings().link_download_on)


def download_macos_on() -> bool:
    """True when the macOS package is on. It needs ``LINK_DOWNLOAD_ON`` too.

    ``LINK_DOWNLOAD_MACOS_ON`` is the second flag (CONN-11f, task 6377). The
    macOS route and the console button read it through this ONE function.
    """
    return download_on() and bool(get_settings().link_download_macos_on)


def dist_dir() -> str:
    """The folder of the files, or an empty string when none is set."""
    return str(get_settings().connector_dist_dir or "").strip()
