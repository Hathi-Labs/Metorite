"""The pure checks of an update (LNK-5).

Three checks, in this order. The Ed25519 signature must hold over the exact
bytes of the manifest. The version must move forward: it is not below the
version of the program (a downgrade) and not below the highest version that
this program already saw verified (a replay of an older manifest). The
installer must match the size and the sha256 of the manifest.

Nothing here reads the network, the clock or a setting.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

#: The manifest is a few hundred bytes. A larger file is not one.
MAX_MANIFEST_BYTES = 64 * 1024
#: An installer of a Python program is tens of MB. This is the outer limit.
MAX_INSTALLER_BYTES = 512 * 1024 * 1024
SIGNATURE_BYTES = 64

_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_CHUNK = 1024 * 1024


class UpdateRejected(Exception):
    """An update that the program must not take. ``reason`` is a fixed code:
    ``bad_key``, ``bad_signature``, ``bad_manifest``, ``downgrade``,
    ``replay`` or ``bad_installer``. The text never holds a body or a key."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Offer:
    version: str
    sha256: str
    size: int


def public_key_from_hex(text: str) -> Ed25519PublicKey | None:
    """The key, or None for an empty value (updates off)."""
    if not text:
        return None
    try:
        raw = bytes.fromhex(text)
        if len(raw) != 32:
            raise ValueError("length")
        return Ed25519PublicKey.from_public_bytes(raw)
    except ValueError:
        raise UpdateRejected("bad_key") from None


def parse_version(text: object) -> tuple[int, int, int]:
    """``major.minor.patch`` as numbers. Anything else is refused."""
    match = _VERSION.fullmatch(text) if isinstance(text, str) else None
    if match is None:
        raise UpdateRejected("bad_manifest")
    return int(match[1]), int(match[2]), int(match[3])


def verify_manifest(
    manifest: bytes,
    signature: bytes,
    *,
    public_key: Ed25519PublicKey,
    current: str,
    floor: str | None = None,
) -> Offer | None:
    """The offer of a manifest that passes every check, or None when the
    version equals the version of the program (no update)."""
    if len(manifest) > MAX_MANIFEST_BYTES:
        raise UpdateRejected("bad_manifest")
    if len(signature) != SIGNATURE_BYTES:
        raise UpdateRejected("bad_signature")
    try:
        public_key.verify(signature, manifest)
    except InvalidSignature:
        raise UpdateRejected("bad_signature") from None
    offer = _read_manifest(manifest)
    version = parse_version(offer.version)
    if version < parse_version(current):
        raise UpdateRejected("downgrade")
    if floor and version < parse_version(floor):
        raise UpdateRejected("replay")
    if version == parse_version(current):
        return None
    return offer


def _read_manifest(manifest: bytes) -> Offer:
    try:
        body = json.loads(manifest.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise UpdateRejected("bad_manifest") from None
    if not isinstance(body, dict):
        raise UpdateRejected("bad_manifest")
    version, digest, size = body.get("version"), body.get("sha256"), body.get("size")
    parse_version(version)
    if not isinstance(digest, str) or _SHA256.fullmatch(digest) is None:
        raise UpdateRejected("bad_manifest")
    if type(size) is not int or not 0 < size <= MAX_INSTALLER_BYTES:
        raise UpdateRejected("bad_manifest")
    return Offer(version=str(version), sha256=digest, size=size)


def check_installer(path: Path, offer: Offer) -> None:
    """The size, then the sha256, of a downloaded installer."""
    if path.stat().st_size != offer.size:
        raise UpdateRejected("bad_installer")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    if digest.hexdigest() != offer.sha256:
        raise UpdateRejected("bad_installer")
