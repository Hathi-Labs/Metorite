"""The store key in the login Keychain, and AES-256-GCM over each blob.

``KeychainProtector`` implements the ``Protector`` seam of
``tally_bridge.protected`` (CONN-D7). DPAPI does not exist on macOS, so the
program encrypts each store file itself:

* The key is 32 random bytes. The first ``protect`` makes it and keeps it in
  the login Keychain as base64, service ``com.<brand>.connector``, account
  ``store-key``. The key never goes to a file, a command line or a log.
  ``keyring`` talks to the Keychain through the Security framework, so no
  ``/usr/bin/security`` process sees the key in its arguments.
* A blob is one version byte, a fresh random 12-byte nonce, and the AES-GCM
  output. The associated data ties each blob to this program, like the
  ``ENTROPY`` of DPAPI.
* ``unprotect`` never makes a key. A missing key, a short blob, a wrong
  version or a failed tag raises ``ProtectError``, so the store reads as
  empty and the program asks for a new setup link.

The ``keyring`` package loads only in the real back end, so this module
imports on any system. A test on Linux gives a fake back end.
"""

from __future__ import annotations

import base64
import binascii
import os
from typing import Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from tally_bridge.macos import macos_brand
from tally_bridge.protected import ProtectError

#: The first byte of each blob. A later format takes a new value.
VERSION = b"\x01"
KEY_BYTES = 32
NONCE_BYTES = 12
TAG_BYTES = 16
#: Ties each blob to this program. It is not a secret.
ASSOCIATED_DATA = b"tally-bridge/keychain/v1"
ACCOUNT = "store-key"


def service_name(brand: str | None = None) -> str:
    """The Keychain service of the build brand: ``com.<brand>.connector``."""
    return f"com.{macos_brand(brand)}.connector"


class KeyringBackend(Protocol):
    """The three calls of the ``keyring`` module that the protector uses."""

    def get_password(self, service_name: str, username: str) -> str | None: ...

    def set_password(self, service_name: str, username: str, password: str) -> None: ...

    def delete_password(self, service_name: str, username: str) -> None: ...


def system_keyring() -> KeyringBackend:  # pragma: no cover - macOS
    """The real back end: the ``keyring`` module, which uses the Keychain on macOS."""
    import keyring

    return keyring  # type: ignore[return-value]


class KeychainProtector:
    """The protector of the macOS stores. Each error message holds no key."""

    def __init__(
        self,
        keyring_backend: KeyringBackend | None = None,
        service: str | None = None,
        account: str = ACCOUNT,
        brand: str | None = None,
    ) -> None:
        self._backend_value = keyring_backend
        self._service = service or service_name(brand)
        self._account = account

    def _backend(self) -> KeyringBackend:
        if self._backend_value is None:  # pragma: no cover - macOS
            self._backend_value = system_keyring()
        return self._backend_value

    def _stored(self) -> str | None:
        try:
            return self._backend().get_password(self._service, self._account)
        except Exception as exc:
            raise ProtectError(f"The Keychain refused the read ({type(exc).__name__}).") from None

    def _read_key(self) -> bytes | None:
        """The key in the Keychain, or None when the item is absent.

        It reads the Keychain on each call and keeps no copy. So a key that
        another process wrote later is the key of the next blob."""
        raw = self._stored()
        if raw is None:
            return None
        try:
            key = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError):
            raise ProtectError("The Keychain item is not a store key.") from None
        if len(key) != KEY_BYTES:
            raise ProtectError("The Keychain item is not a store key.")
        return key

    def _key_for_protect(self) -> bytes:
        """The key, made and kept on first use.

        The protector writes a new key only when the item is absent. It then
        reads the item again and uses what the Keychain holds. A narrow race
        stays, because ``keyring`` has no compare-and-set. Two processes can
        each find no item, and the second write then replaces the first key.
        A process that read its own key back before that write made a blob
        that no longer decrypts. That blob reads as empty, and the program
        asks for a new setup link. Only the first run can meet this race."""
        key = self._read_key()
        if key is not None:
            return key
        fresh = base64.b64encode(os.urandom(KEY_BYTES)).decode("ascii")
        try:
            self._backend().set_password(self._service, self._account, fresh)
        except Exception as exc:
            raise ProtectError(f"The Keychain refused the write ({type(exc).__name__}).") from None
        key = self._read_key()
        if key is None:
            raise ProtectError("The Keychain did not keep the store key.")
        return key

    def protect(self, data: bytes) -> bytes:
        key = self._key_for_protect()
        nonce = os.urandom(NONCE_BYTES)
        return VERSION + nonce + AESGCM(key).encrypt(nonce, data, VERSION + ASSOCIATED_DATA)

    def unprotect(self, blob: bytes) -> bytes:
        """The plain bytes, or raise ``ProtectError``. It never makes a key."""
        if len(blob) < 1 + NONCE_BYTES + TAG_BYTES or blob[:1] != VERSION:
            raise ProtectError("The blob is not a Keychain blob.")
        key = self._read_key()
        if key is None:
            raise ProtectError("The Keychain holds no store key.")
        nonce = blob[1 : 1 + NONCE_BYTES]
        try:
            return AESGCM(key).decrypt(nonce, blob[1 + NONCE_BYTES :], VERSION + ASSOCIATED_DATA)
        except InvalidTag:
            raise ProtectError("The blob does not decrypt with the store key.") from None

    def delete_key(self) -> None:
        """Uninstall: the Keychain item goes. A missing item is not an error."""
        if self._stored() is None:
            return
        try:
            self._backend().delete_password(self._service, self._account)
        except Exception as exc:
            if self._stored() is not None:
                raise ProtectError(
                    f"The Keychain refused the delete ({type(exc).__name__})."
                ) from None
