"""The flag and the folder of the update of the Foreman (APP-4b, task 7340).

Spec: ``project-docs/specs/metorite_forge.md`` §21.5, U7 to U11.

``FOREMAN_UPDATE_ON`` is one plain on/off flag. It is off by default.
``FOREMAN_DIST_DIR`` names the one folder that holds the update file, its
signature, the engine and the app. Both are settings of the box, and only the
agent edge reads them. No request sets either one. The sibling for the program
of LNK-5 is :mod:`acb_auth.connector_download`.
"""
from __future__ import annotations

from acb_common import get_settings


def dist_dir() -> str:
    """The folder of the files. Empty while the flag is off or none is set.

    The ONE reader of the flag and of the folder.
    """
    settings = get_settings()
    if not settings.foreman_update_on:
        return ""
    return str(settings.foreman_dist_dir or "").strip()
