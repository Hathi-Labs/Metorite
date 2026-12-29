"""An authenticator in software, for the tests of the operator passkeys.

It makes the JSON that a browser sends after ``navigator.credentials.create`` and
``.get``. ⚠️ For tests only. The server has no cryptography of its own: the library
``webauthn`` checks each answer. Each argument with a name changes ONE part of a
correct answer, so a case shows which check refuses it.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import struct
from typing import Any

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url

ORIGIN = "https://operator.example.test"
_UP, _UV, _BE, _BS, _AT = 0x01, 0x04, 0x08, 0x10, 0x40


class SoftKey:
    """One passkey on one device."""

    def __init__(self, *, id_bytes: int = 32, synced: bool = False, rsa_bits: int = 0,
                 eddsa: bool = False) -> None:
        self.id = secrets.token_bytes(id_bytes)
        self.count = 0
        self.handle = b""
        self.synced = synced
        self._key: Any = (
            rsa.generate_private_key(65537, rsa_bits) if rsa_bits
            else ed25519.Ed25519PrivateKey.generate() if eddsa
            else ec.generate_private_key(ec.SECP256R1())
        )

    def create(
        self, options: dict[str, Any], *, origin: str = ORIGIN, rp_id: str | None = None,
        verified: bool = True, challenge: str | None = None, kind: str = "webauthn.create",
        cose: dict[int, Any] | None = None, count: int = 0, present: bool = True,
    ) -> dict[str, Any]:
        """The answer to creation options. *cose* changes parts of the public key.
        A part with the value ``None`` goes away."""
        self.handle = base64url_to_bytes(options["user"]["id"])
        client = self._client(kind, challenge or options["challenge"], origin)
        parts = cbor2.loads(self.public_key()) | (cose or {})
        key = cbor2.dumps({k: v for k, v in parts.items() if v is not None})
        attested = bytes(16) + struct.pack(">H", len(self.id)) + self.id + key
        self.count = count
        data = self._data(rp_id or options["rp"]["id"], verified, _AT, count, present) + attested
        whole = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": data})
        return self._whole({
            "clientDataJSON": bytes_to_base64url(client),
            "attestationObject": bytes_to_base64url(whole),
            "transports": ["internal", "hybrid"],
            # A browser sends these three too. The library reads none of them.
            "authenticatorData": bytes_to_base64url(data),
            "publicKey": bytes_to_base64url(key),
            "publicKeyAlgorithm": parts[3],
        })

    def get(
        self, options: dict[str, Any], *, origin: str = ORIGIN, rp_id: str | None = None,
        verified: bool = True, challenge: str | None = None, kind: str = "webauthn.get",
        handle: bytes | None = None, count: int | None = None, signed_by: SoftKey | None = None,
        present: bool = True,
    ) -> dict[str, Any]:
        """The answer to the options of a sign-in. Each one moves the counter, but a
        synced passkey always says 0."""
        if count is None:
            self.count += 0 if self.synced else 1
            count = self.count
        client = self._client(kind, challenge or options["challenge"], origin)
        data = self._data(rp_id or options["rpId"], verified, 0, count, present)
        signature = (signed_by or self)._sign(data + hashlib.sha256(client).digest())
        said = self.handle if handle is None else handle
        return self._whole({
            "clientDataJSON": bytes_to_base64url(client),
            "authenticatorData": bytes_to_base64url(data),
            "signature": bytes_to_base64url(signature),
            **({"userHandle": bytes_to_base64url(said)} if said else {}),
        })

    def _client(self, kind: str, challenge: str, origin: str) -> bytes:
        return json.dumps({
            "type": kind, "challenge": challenge, "origin": origin, "crossOrigin": False,
        }).encode()

    def _data(self, rp_id: str, verified: bool, more: int, count: int = 0,
              present: bool = True) -> bytes:
        flags = (_UP if present else 0) | more | (_UV if verified else 0) | ((_BE | _BS) if self.synced else 0)
        return hashlib.sha256(rp_id.encode()).digest() + struct.pack(">BI", flags, count)

    def public_key(self) -> bytes:
        """The public key in the form of COSE, as a device sends it."""
        if isinstance(self._key, ed25519.Ed25519PrivateKey):
            raw = self._key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
            return cbor2.dumps({1: 1, 3: -8, -1: 6, -2: raw})
        numbers = self._key.public_key().public_numbers()
        if isinstance(self._key, rsa.RSAPrivateKey):
            size = self._key.key_size // 8
            return cbor2.dumps({1: 3, 3: -257, -1: numbers.n.to_bytes(size, "big"),
                                -2: numbers.e.to_bytes(3, "big")})
        return cbor2.dumps({1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32, "big"),
                            -3: numbers.y.to_bytes(32, "big")})

    def _sign(self, data: bytes) -> bytes:
        if isinstance(self._key, ed25519.Ed25519PrivateKey):
            return self._key.sign(data)
        if isinstance(self._key, rsa.RSAPrivateKey):
            return self._key.sign(data, padding.PKCS1v15(), hashes.SHA256())
        return self._key.sign(data, ec.ECDSA(hashes.SHA256()))

    def _whole(self, response: dict[str, Any]) -> dict[str, Any]:
        said = bytes_to_base64url(self.id)
        return {"id": said, "rawId": said, "type": "public-key", "response": response,
                "authenticatorAttachment": "platform", "clientExtensionResults": {}}
