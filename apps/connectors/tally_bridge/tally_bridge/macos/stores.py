"""The data folder of macOS, and the stores that keep their key in the Keychain.

The program runs as the person who installed it (CONN-D6). Its data and its
status file live in ``~/Library/Application Support/<Brand> Connector``, and
only that person may open the folder (mode 700).

The file formats stay in ``tally_bridge.protected``, the one home of the
stores for Windows and macOS (CONN-D7). This module builds the same store
classes with the ``KeychainProtector``, and it uses the same file names. It
imports nothing of ``tally_bridge.windows``.
"""

from __future__ import annotations

import os
from pathlib import Path

from tally_bridge.brand import product_name
from tally_bridge.macos.keychain import KeychainProtector
from tally_bridge.protected import (
    COPY_KEY_FILE,
    LINK_FILE,
    SECRETS_FILE,
    ProtectedBlobFile,
    ProtectedKeyProvider,
    ProtectedSecretStore,
    Protector,
)

__all__ = [
    "COPY_KEY_FILE",
    "DATA_MODE",
    "LINK_FILE",
    "SECRETS_FILE",
    "data_dir",
    "data_path",
    "folder_name",
    "key_provider",
    "link_file",
    "secret_store",
    "status_path",
]

#: Only the person who owns the folder may list, read or write it.
DATA_MODE = 0o700


def folder_name() -> str:
    """``<Brand> Connector``: "Metorite Connector" or "Aroh Connector"."""
    return f"{product_name()} Connector"


def data_path(home: str | os.PathLike[str] | None = None) -> Path:
    """The path of the data folder. It does not make the folder."""
    base = Path(home) if home is not None else Path.home()
    return base / "Library" / "Application Support" / folder_name()


def data_dir(home: str | os.PathLike[str] | None = None) -> Path:
    """The data folder, made when absent, with mode 700.

    The umask can drop bits from the mode of ``mkdir``, so a ``chmod``
    always sets the mode after it."""
    path = data_path(home)
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, DATA_MODE)
    return path


def status_path(home: str | os.PathLike[str] | None = None) -> Path:
    """The status file of the menu-bar icon, in the data folder.

    The person owns the folder, so the icon reads the file with no second
    folder. The Windows side needs a second folder for it."""
    from tally_bridge.tray.status import STATUS_FILE

    return data_dir(home) / STATUS_FILE


def secret_store(
    home: str | os.PathLike[str] | None = None, protector: Protector | None = None
) -> ProtectedSecretStore:
    """The store of the two hashes, with the Keychain protector."""
    return ProtectedSecretStore(data_dir(home) / SECRETS_FILE, protector or KeychainProtector())


def key_provider(
    home: str | os.PathLike[str] | None = None, protector: Protector | None = None
) -> ProtectedKeyProvider:
    """The key of the local copy, with the Keychain protector."""
    return ProtectedKeyProvider(data_dir(home) / COPY_KEY_FILE, protector or KeychainProtector())


def link_file(
    home: str | os.PathLike[str] | None = None, protector: Protector | None = None
) -> ProtectedBlobFile:
    """The link state, with the Keychain protector."""
    return ProtectedBlobFile(data_dir(home) / LINK_FILE, protector or KeychainProtector())
