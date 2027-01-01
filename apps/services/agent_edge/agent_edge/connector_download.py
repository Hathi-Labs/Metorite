"""The download door of the program on the customer's machine (WS-LNK LNK-5).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.13 and the LNK-5 row.

Four public GET routes. They take no sign-in, because the customer downloads
the program before the pairing. Each serves ONE file of the folder that the
setting ``CONNECTOR_DIST_DIR`` names:

* ``GET /connectors/download/manifest`` is the update file, JSON.
* ``GET /connectors/download/manifest.sig`` is its detached Ed25519 signature,
  64 raw bytes.
* ``GET /connectors/download/installer`` is the signed Windows installer.
* ``GET /connectors/download/installer-macos`` is the macOS installer package
  (CONN-11f, task 6377).

**No path from the request.** The four file names are constants. A route has
no path parameter, and the code reads no query. A file that is a link, is not a
regular file, or is too large for its kind is not served. Each failure answers
404, and so does a flag that is off, so a stranger learns nothing.

The program checks the signature itself with its pinned key, so this door is
not a trust boundary. ``acb_auth.connector_download`` is the one reader of the
flag and of the folder. The files are the same for
everyone. Fence: ``tests/unit/test_connector_download.py``.
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

from acb_auth import connector_download as settings
from fastapi import Response
from fastapi.responses import FileResponse, JSONResponse

MANIFEST_PATH = "/connectors/download/manifest"
SIGNATURE_PATH = "/connectors/download/manifest.sig"
INSTALLER_PATH = "/connectors/download/installer"
INSTALLER_MACOS_PATH = "/connectors/download/installer-macos"

MANIFEST_FILE = "update.json"
SIGNATURE_FILE = "update.json.sig"
INSTALLER_FILE = "tally-bridge-setup.exe"
INSTALLER_MACOS_FILE = "tally-bridge-setup.pkg"

#: The cap of the manifest and the signature. Both are tiny.
MAX_SMALL_BYTES = 64 * 1024
#: The cap of the installer.
MAX_INSTALLER_BYTES = 512 * 1024 * 1024

#: The update file must never come from a cache. The installer may.
_NO_CACHE = {"Cache-Control": "no-cache"}
_INSTALLER_HEADERS = {"Cache-Control": "public, max-age=300"}


def not_found() -> JSONResponse:
    return JSONResponse({"detail": "Not Found"}, status_code=404)


def _file(name: str, limit: int, *, macos: bool = False) -> Path | None:
    """The file of this fixed name in the folder, or None. It follows no link.

    The macOS package also needs ``LINK_DOWNLOAD_MACOS_ON`` (CONN-11f).
    """
    if not (settings.download_macos_on() if macos else settings.download_on()):
        return None
    return fixed_file(settings.dist_dir(), name, limit)


def fixed_file(folder: str, name: str, limit: int) -> Path | None:
    """The file *name* of *folder*, or None. The ONE file reader of the public
    download doors, also of :mod:`agent_edge.foreman_update`. *name* is a
    constant of the caller, and never a value of a request."""
    if not folder:
        return None
    path = Path(folder) / name
    try:
        info = os.lstat(path)
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
        return None
    return path


def small(path: Path | None, limit: int, media_type: str) -> Response:
    """The bytes of a small file, never from a cache. 404 for no file."""
    if path is None:
        return not_found()
    try:
        body = path.read_bytes()
    except OSError:
        return not_found()
    if len(body) > limit:
        return not_found()
    return Response(body, media_type=media_type, headers=_NO_CACHE)


def _small(name: str, media_type: str) -> Response:
    return small(_file(name, MAX_SMALL_BYTES), MAX_SMALL_BYTES, media_type)


async def manifest() -> Response:
    return _small(MANIFEST_FILE, "application/json")


async def signature() -> Response:
    return _small(SIGNATURE_FILE, "application/octet-stream")


async def installer() -> Response:
    path = _file(INSTALLER_FILE, MAX_INSTALLER_BYTES)
    if path is None:
        return not_found()
    return FileResponse(
        path, media_type="application/octet-stream",
        filename=INSTALLER_FILE, headers=_INSTALLER_HEADERS)


async def installer_macos() -> Response:
    path = _file(INSTALLER_MACOS_FILE, MAX_INSTALLER_BYTES, macos=True)
    if path is None:
        return not_found()
    return FileResponse(
        path, media_type="application/octet-stream",
        filename=INSTALLER_MACOS_FILE, headers=_INSTALLER_HEADERS)
