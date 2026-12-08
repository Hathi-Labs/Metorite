"""The DPAPI stores of Windows: the two hashes, and the key of the local copy.

The store classes and the file names live in ``tally_bridge.protected``
(CONN-3a, CONN-D7), the one home of the file formats for Windows and macOS.
This module keeps the Windows names of each, and the Windows paths.

``data_dir`` is ``%ProgramData%\\TallyBridge``. The installer makes it, and
only the service account and the administrators may write it.
"""

from __future__ import annotations

import os
from pathlib import Path

from tally_bridge.protected import (
    BC_FILE,
    COPY_KEY_FILE,
    LINK_FILE,
    SECRETS_FILE,
    ProtectedBlobFile,
    ProtectedKeyProvider,
    ProtectedSecretStore,
    _write_atomic,
)
from tally_bridge.windows.dpapi import ProtectError, Protector

__all__ = [
    "APP_DIR",
    "BC_FILE",
    "COPY_KEY_FILE",
    "LINK_FILE",
    "SECRETS_FILE",
    "STATUS_DIR",
    "DpapiBlobFile",
    "DpapiKeyProvider",
    "DpapiSecretStore",
    "ProtectError",
    "Protector",
    "_write_atomic",
    "data_dir",
    "status_path",
]

#: The Windows names of the protected stores (CONN-3a). Each is the same
#: class, so an ``isinstance`` check sees no change.
DpapiSecretStore = ProtectedSecretStore
DpapiKeyProvider = ProtectedKeyProvider
DpapiBlobFile = ProtectedBlobFile

APP_DIR = "TallyBridge"


def data_dir(env: dict[str, str] | None = None) -> Path:
    """``%ProgramData%\\TallyBridge``. It needs ``PROGRAMDATA``."""
    base = (env if env is not None else os.environ).get("PROGRAMDATA", "")
    if not base:
        raise RuntimeError("PROGRAMDATA is not set. This path is for Windows.")
    return Path(base) / APP_DIR


#: TLY-3: the status file of the tray icon lives in its OWN folder. The data
#: folder lets nobody but SYSTEM and the administrators read. The installer
#: makes this folder with read-only rights for Users, and only SYSTEM and the
#: administrators write it. The file holds no secret.
STATUS_DIR = "TallyBridgeStatus"


def status_path(env: dict[str, str] | None = None) -> Path:
    """``%ProgramData%\\TallyBridgeStatus\\status.json``. It needs ``PROGRAMDATA``."""
    from tally_bridge.tray.status import STATUS_FILE

    base = (env if env is not None else os.environ).get("PROGRAMDATA", "")
    if not base:
        raise RuntimeError("PROGRAMDATA is not set. This path is for Windows.")
    return Path(base) / STATUS_DIR / STATUS_FILE
