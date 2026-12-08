"""The protected stores: the two hashes, the key of the local copy, and a blob.

CONN-3a (spec section 3.8.16, CONN-D7) moved these here from
``windows/dpapi.py`` and ``windows/stores.py``, so that Windows and macOS
share ONE home of the file formats. ``Protector`` is the seam: DPAPI on
Windows (``windows.dpapi.DpapiProtector``), the login Keychain with
AES-256-GCM on macOS (``macos.keychain.KeychainProtector``). The old names
stay in ``windows/`` as aliases, so each caller there works unchanged.

``ProtectedSecretStore`` implements ``secret_store.SecretStore``. It keeps the
read token hash and the setup secret hash in one JSON object, protected by
the ``Protector``, in one file. ``ProtectedKeyProvider`` implements
``localcopy.KeyProvider``: the Fernet key of the local copy, protected the
same way, made on first use. ``ProtectedBlobFile`` keeps any bytes, such as
the link state.

A file that does not unprotect (a new machine, a damaged file) reads as
empty. The bridge then asks for a new setup link, and the local copy makes a
new key and a new copy. Writes are atomic: a new file, then a replace.

This module imports nothing of a system: no ``ctypes``, no Keychain.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Protocol

from cryptography.fernet import Fernet

from tally_bridge.secret_store import _checked

SECRETS_FILE = "secrets.bin"
COPY_KEY_FILE = "copy.key"
#: TLY-2: the link state (the link credential, the connector id and the
#: company name), as one protected blob.
LINK_FILE = "link.bin"

#: BC-OP-2: the BC credential (the BC user name and its key or password),
#: as one protected blob beside the link file. Unlink keeps it. Uninstall
#: deletes it.
BC_FILE = "bc.bin"


class ProtectError(Exception):
    """The protector refused to protect or to read a blob."""


class Protector(Protocol):
    def protect(self, data: bytes) -> bytes: ...

    def unprotect(self, blob: bytes) -> bytes:
        """The plain bytes, or raise ``ProtectError``."""
        ...


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


class ProtectedSecretStore:
    """The product store of the two hashes (brief section 6.3)."""

    def __init__(self, path: str | os.PathLike[str], protector: Protector) -> None:
        self._path = Path(path)
        self._protector = protector

    def _data(self) -> dict[str, str]:
        if not self._path.exists():
            return {}
        try:
            data = json.loads(self._protector.unprotect(self._path.read_bytes()))
        except (ProtectError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, key: str, digest: str) -> None:
        data = self._data()
        data[key] = _checked(digest) or ""
        _write_atomic(self._path, self._protector.protect(json.dumps(data).encode()))

    def read_token_sha256(self) -> str | None:
        return _checked(self._data().get("read_token_sha256") or None)

    def set_read_token_sha256(self, digest: str) -> None:
        self._write("read_token_sha256", digest)

    def setup_secret_sha256(self) -> str | None:
        return _checked(self._data().get("setup_secret_sha256") or None)

    def set_setup_secret_sha256(self, digest: str) -> None:
        self._write("setup_secret_sha256", digest)

    def delete(self) -> None:
        """Uninstall: the stored hashes go."""
        self._path.unlink(missing_ok=True)


class ProtectedKeyProvider:
    """The key of the local copy, protected by the ``Protector``."""

    def __init__(self, path: str | os.PathLike[str], protector: Protector) -> None:
        self._path = Path(path)
        self._protector = protector

    def key(self) -> bytes:
        if self._path.exists():
            try:
                return self._protector.unprotect(self._path.read_bytes()).strip()
            except ProtectError:
                pass  # a new machine: a new key, and the next sync makes a new copy
        key = Fernet.generate_key()
        _write_atomic(self._path, self._protector.protect(key))
        return key


class ProtectedBlobFile:
    """Bytes kept with the ``Protector``, written atomically. A blob
    that cannot be unprotected reads as None, so the program serves nothing
    (it fails closed)."""

    def __init__(self, path: str | os.PathLike[str], protector: Protector) -> None:
        self._path = Path(path)
        self._protector = protector

    def read(self) -> bytes | None:
        try:
            raw = self._path.read_bytes()
        except FileNotFoundError:
            return None
        try:
            return self._protector.unprotect(raw)
        except ProtectError:
            return None

    def write(self, data: bytes) -> None:
        _write_atomic(self._path, self._protector.protect(data))

    def delete(self) -> None:
        self._path.unlink(missing_ok=True)
