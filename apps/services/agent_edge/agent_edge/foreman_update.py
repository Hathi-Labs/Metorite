"""The update files of the Foreman, on the agent edge (APP-4b, task 7340).

Spec: ``project-docs/specs/metorite_forge.md`` §22.5, U7 to U11.

Four public GET routes. Each serves ONE file of the folder that the setting
``FOREMAN_DIST_DIR`` names:

* ``GET /foreman/update`` is the update file, JSON.
* ``GET /foreman/update.sig`` is its detached Ed25519 signature, 64 raw bytes.
* ``GET /foreman/update/engine`` is the engine, one JSON file with the text of
  each file, as the install command gets it.
* ``GET /foreman/update/app-win32-x64`` is the Windows app.

**No sign-in, and no token.** The files are the same for everyone, and the
Foreman sends no token here (U7). A token in such a call would only be one more
place that can lose it.

**No path from the request.** The four file names are constants, and the code
reads no query. Each failure answers 404, and so does a flag that is off. The
one file reader is :func:`agent_edge.connector_download.fixed_file`.

**Not a trust boundary.** The Foreman checks the signature with a key that it
already holds. So :func:`latest` is a hint only: "look now", and never "take
this".
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from acb_auth import foreman_update as settings
from fastapi import Response
from fastapi.responses import FileResponse

from agent_edge.connector_download import fixed_file, not_found, small

MANIFEST_PATH = "/foreman/update"
SIGNATURE_PATH = "/foreman/update.sig"
ENGINE_PATH = "/foreman/update/engine"
APP_WINDOWS_PATH = "/foreman/update/app-win32-x64"

MANIFEST_FILE = "update.json"
SIGNATURE_FILE = "update.json.sig"
ENGINE_FILE = "engine.json"
APP_WINDOWS_FILE = "app-win32-x64.exe"

#: The caps of the check in the Foreman (``src/selfupdate/check.mjs``).
MAX_MANIFEST_BYTES = 256 * 1024
MAX_FILE_BYTES = 128 * 1024 * 1024
SIGNATURE_BYTES = 64

#: The version form of the check in the Foreman.
_VERSION = re.compile(r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}")

#: No cache may hold a file of an old release beside a new update file.
_HEADERS = {"Cache-Control": "no-cache"}


def _path(name: str, limit: int) -> Path | None:
    return fixed_file(settings.dist_dir(), name, limit)


def _large(name: str, media_type: str) -> Response:
    path = _path(name, MAX_FILE_BYTES)
    if path is None:
        return not_found()
    return FileResponse(path, media_type=media_type, filename=name, headers=_HEADERS)


async def manifest() -> Response:
    return small(_path(MANIFEST_FILE, MAX_MANIFEST_BYTES), MAX_MANIFEST_BYTES, "application/json")


async def signature() -> Response:
    return small(_path(SIGNATURE_FILE, SIGNATURE_BYTES), SIGNATURE_BYTES, "application/octet-stream")


async def engine() -> Response:
    return _large(ENGINE_FILE, "application/json")


async def app_windows() -> Response:
    return _large(APP_WINDOWS_FILE, "application/octet-stream")


def latest() -> dict[str, str]:
    """``{"latest": version}`` for the answer of a sync, or an empty dict (U9).

    It never raises: the answer of a sync holds orders that already left the
    gateway, and an error here would lose them.
    """
    path = _path(MANIFEST_FILE, MAX_MANIFEST_BYTES)
    if path is None:
        return {}
    try:
        body = json.loads(path.read_bytes())
    except (OSError, ValueError, RecursionError):
        return {}
    # The folder of LNK-5 uses the same file name, so a wrong folder is easy to set.
    if not isinstance(body, dict) or body.get("product") != "foreman":
        return {}
    version = body.get("version")
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        return {}
    return {"latest": version}


__all__ = ["APP_WINDOWS_PATH", "ENGINE_PATH", "MANIFEST_PATH", "SIGNATURE_PATH",
           "app_windows", "engine", "latest", "manifest", "signature"]
