"""The BC credential, and the stores that hold it (§3.8.15.3, "The credential").

The credential is the BC user name and its web service access key (``basic``)
or the domain user and its password (``windows``). The stores follow the
pattern of the link store (``transport/link/store.py``), with no new store
family:

- ``MemoryBcStore``: for tests.
- ``BlobBcStore``: over a ``Blob``. On Windows, that is ``bc.bin``, a
  ``DpapiBlobFile`` at machine scope beside ``link.bin``.
- ``DevFileBcStore``: DEV ONLY, a JSON file with mode 600.

The program never sends the credential to Metorite. Its repr hides the
secret, so no log line holds it. Unlink keeps it, because it belongs to the
BC server and not to the link. Uninstall deletes it.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from tally_bridge.bc.reader.auth import FixedSignIn
from tally_bridge.transport.link.store import Blob


@dataclass(frozen=True)
class BcCredential:
    #: The BC user name, or ``DOMAIN\\user`` for ``windows``.
    user: str
    #: The web service access key, or the password. Never logged.
    secret: str

    def __repr__(self) -> str:  # the secret never reaches a log
        return f"BcCredential(user={self.user!r}, secret=<hidden>)"

    __str__ = __repr__


def credential_to_bytes(cred: BcCredential) -> bytes:
    return json.dumps({"user": cred.user, "secret": cred.secret}).encode("utf-8")


def credential_from_bytes(raw: bytes) -> BcCredential | None:
    """The credential, or None when the bytes are not a whole credential."""
    try:
        data = json.loads(raw.decode("utf-8"))
        cred = BcCredential(user=str(data["user"]), secret=str(data["secret"]))
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        return None
    return cred if cred.user and cred.secret else None


class BcStore(Protocol):
    def load(self) -> BcCredential | None: ...

    def save(self, cred: BcCredential) -> None: ...

    def delete(self) -> None: ...


class MemoryBcStore:
    """For tests."""

    def __init__(self, cred: BcCredential | None = None) -> None:
        self.cred = cred

    def __repr__(self) -> str:
        return f"MemoryBcStore(saved={self.cred is not None})"

    def load(self) -> BcCredential | None:
        return self.cred

    def save(self, cred: BcCredential) -> None:
        self.cred = cred

    def delete(self) -> None:
        self.cred = None


class BlobBcStore:
    """The credential in a protected blob. A blob that cannot be read or
    unprotected reads as no credential, so the reader signs in with nothing."""

    def __init__(self, blob: Blob) -> None:
        self._blob = blob

    def load(self) -> BcCredential | None:
        raw = self._blob.read()
        return credential_from_bytes(raw) if raw else None

    def save(self, cred: BcCredential) -> None:
        self._blob.write(credential_to_bytes(cred))

    def delete(self) -> None:
        self._blob.delete()


class DevFileBcStore:
    """DEV ONLY: the credential in a JSON file with mode 600. The product uses
    the DPAPI store on Windows."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self._path = Path(path)

    def __repr__(self) -> str:
        return f"DevFileBcStore({str(self._path)!r})"

    def load(self) -> BcCredential | None:
        try:
            return credential_from_bytes(self._path.read_bytes())
        except FileNotFoundError:
            return None

    def save(self, cred: BcCredential) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_name(self._path.name + ".tmp")
        tmp.unlink(missing_ok=True)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(credential_to_bytes(cred))
        os.replace(tmp, self._path)

    def delete(self) -> None:
        self._path.unlink(missing_ok=True)


class StoredSignIn:
    """The sign-in of the BC reader, read from a store at each request
    (BC-OP-4b). A key that the setup page saves holds from the next read, with
    no restart. With no saved credential, the user and the secret are empty,
    so BC refuses the sign-in and the health check reads down.

    It fits the ``SignIn`` protocol of ``bc/reader/auth.py``. Its repr hides
    the secret."""

    def __init__(self, store: BcStore) -> None:
        self.store = store

    def __repr__(self) -> str:
        return "StoredSignIn(<hidden>)"

    def _load(self) -> BcCredential | None:
        try:
            return self.store.load()
        except Exception:  # an unreadable store signs in with nothing
            return None

    def fixed(self) -> FixedSignIn:
        """The sign-in of one read of the store, for one HTTP client."""
        cred = self._load()
        return FixedSignIn(cred.user if cred else "", cred.secret if cred else "")

    @property
    def user(self) -> str:
        cred = self._load()
        return cred.user if cred else ""

    @property
    def secret(self) -> str:
        cred = self._load()
        return cred.secret if cred else ""
