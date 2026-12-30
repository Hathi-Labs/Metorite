"""The wire, version 2, between the gateway and the WhatsApp link service
(TC-WA-1, task 4485, D272).

Spec: ``project-docs/specs/team_chats.md`` §7.12.2. The bytes are owned by
that section and by ``apps/services/wa_group_trial/contract/v2/``. The service
(TC-WA-2) and this module each test against ``contract/v2/vectors.json``.

Rules that must stay true:

* **Two keys.** HKDF-SHA256 takes a seal key and a sign key of 32 bytes from
  ``WA_GROUP_TRIAL_SECRET``, as UTF-8, with an empty salt (rule 4).
* **Each body is sealed.** AES-256-GCM under the seal key, with a random nonce
  of 12 bytes. The additional data of a request is ``<time>.<path>.<org>``.
  The envelope is ``{"v":2,"n":<nonce>,"c":<sealed bytes>}`` (rule 6).
* **Each request is signed.** An HMAC-SHA256 under the sign key, over
  ``<time>.<path>.<org>.`` and the raw bytes of the envelope (rule 7).
* **Each answer is sealed and signed** over ``answer.<status>.<signature of
  the request>`` (rule 8). So an answer fits one request and one status only.
* Each compare of a signature is constant-time.
* **Each body fits its schema.** :func:`fits` reads ``contract/v2/*.schema.json``,
  the one source of each field. A missing schema file fits nothing, so the
  door stays shut.
* This module holds no secret and writes no log. It never sees an org from a
  body.

Fence: ``tests/unit/test_wa_wire.py``.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

VERSION = 2
SEAL_INFO = b"metorite-wa-seal-v2"
SIGN_INFO = b"metorite-wa-sign-v2"
NONCE_BYTES = 12
#: A time more than this far from now gets a 401 (rule 7).
WINDOW_S = 300

TIME_HEADER = "X-Metorite-Time"
ORG_HEADER = "X-Metorite-Org"
SIGNATURE_HEADER = "X-Metorite-Signature"
ANSWER_HEADER = "X-Metorite-Answer"

#: Rule 5: whole seconds, a lowercase UUID with dashes, and ``sha256=`` with
#: 64 lowercase hex digits.
_TIME = re.compile(r"^[0-9]{1,12}$")
_ORG = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_SIGNATURE = re.compile(r"^sha256=[0-9a-f]{64}$")

#: The folder of the schemas. The gateway runs from the repository checkout,
#: so the service and the gateway read the same files.
CONTRACT = Path(__file__).resolve().parents[3] / "wa_group_trial" / "contract" / "v2"


class WireError(ValueError):
    """An envelope that does not open. It holds no byte of the body."""


@dataclass(frozen=True)
class Keys:
    """The two keys of the wire. The ``repr`` shows neither."""

    seal: bytes
    sign: bytes

    def __repr__(self) -> str:
        return "Keys(<hidden>)"


def _hkdf(secret: str, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(
        secret.encode("utf-8"))


def keys(secret: str) -> Keys:
    """The seal key and the sign key of *secret* (rule 4)."""
    return Keys(seal=_hkdf(secret, SEAL_INFO), sign=_hkdf(secret, SIGN_INFO))


def good_time(raw: str | None) -> bool:
    return bool(raw) and bool(_TIME.match(raw or ""))


def good_org(raw: str | None) -> bool:
    return bool(raw) and bool(_ORG.match(raw or ""))


def good_signature(raw: str | None) -> bool:
    return bool(raw) and bool(_SIGNATURE.match(raw or ""))


def fresh(raw_time: str, now: float) -> bool:
    """True when the time is at most :data:`WINDOW_S` seconds from *now*."""
    return good_time(raw_time) and abs(int(raw_time) - int(now)) <= WINDOW_S


def request_aad(time: str, path: str, org: str) -> bytes:
    """The additional data of a request: ``<time>.<path>.<org>``."""
    return f"{time}.{path}.{org}".encode()


def answer_aad(status: int, request_signature: str) -> bytes:
    """The text of an answer: ``answer.<status>.<signature of the request>``."""
    return f"answer.{int(status)}.{request_signature}".encode()


def _mac(key: bytes, data: bytes) -> str:
    return "sha256=" + hmac.new(key, data, hashlib.sha256).hexdigest()


def seal(k: Keys, plaintext: bytes, aad: bytes, *, nonce: bytes | None = None) -> bytes:
    """The envelope of *plaintext*. A test gives a fixed *nonce*. Each other
    caller gives none, and the nonce is random."""
    n = os.urandom(NONCE_BYTES) if nonce is None else nonce
    if len(n) != NONCE_BYTES:
        raise WireError("a nonce has 12 bytes")
    sealed = AESGCM(k.seal).encrypt(n, plaintext, aad)
    return json.dumps(
        {"v": VERSION, "n": base64.b64encode(n).decode("ascii"),
         "c": base64.b64encode(sealed).decode("ascii")},
        separators=(",", ":")).encode("ascii")


def open_envelope(k: Keys, envelope: bytes, aad: bytes) -> bytes:
    """The plain bytes of *envelope*. Raises :class:`WireError` for an envelope
    that is not version 2, that is no JSON, or that does not open."""
    try:
        env = json.loads(envelope)
        if not isinstance(env, dict) or env.get("v") != VERSION or set(env) != {"v", "n", "c"}:
            raise WireError("not an envelope of version 2")
        n = base64.b64decode(str(env["n"]), validate=True)
        c = base64.b64decode(str(env["c"]), validate=True)
        if len(n) != NONCE_BYTES:
            raise WireError("a nonce has 12 bytes")
        return AESGCM(k.seal).decrypt(n, c, aad)
    except WireError:
        raise
    except (ValueError, TypeError, binascii.Error, InvalidTag, RecursionError):
        pass
    # Outside the `except`, so the error keeps no link to the first one.
    raise WireError("the envelope does not open")


def sign_request(k: Keys, time: str, path: str, org: str, envelope: bytes) -> str:
    """The ``X-Metorite-Signature`` of a request (rule 7)."""
    return _mac(k.sign, request_aad(time, path, org) + b"." + envelope)


def verify_request(k: Keys, time: str, path: str, org: str, envelope: bytes,
                   signature: str | None) -> bool:
    """True when *signature* is the one of the request. Constant-time."""
    if not good_signature(signature):
        return False
    return hmac.compare_digest(sign_request(k, time, path, org, envelope), str(signature))


def sign_answer(k: Keys, status: int, request_signature: str) -> str:
    """The ``X-Metorite-Answer`` of an answer (rule 8)."""
    return _mac(k.sign, answer_aad(status, request_signature))


def verify_answer(k: Keys, status: int, request_signature: str, answer: str | None) -> bool:
    if not good_signature(answer):
        return False
    return hmac.compare_digest(sign_answer(k, status, request_signature), str(answer))


def seal_answer(k: Keys, status: int, request_signature: str, plaintext: bytes,
                *, nonce: bytes | None = None) -> bytes:
    return seal(k, plaintext, answer_aad(status, request_signature), nonce=nonce)


def open_answer(k: Keys, status: int, request_signature: str, envelope: bytes) -> bytes:
    return open_envelope(k, envelope, answer_aad(status, request_signature))


# ── The schemas ─────────────────────────────────────────────────────────────

#: The schemas that the gateway reads.
SCHEMAS: tuple[str, ...] = (
    "ingest", "event", "voice", "file", "stored", "control_request", "status", "groups", "error",
    "people_request", "people",
    "answer_request", "answer",
    # The direct messages of the company number (WN-10). No route uses them yet.
    "direct", "direct_answer", "direct_send", "direct_sent", "direct_mode")


@cache
def _validator(name: str) -> Any:
    """The validator of one schema, or None when its file is missing."""
    if name not in SCHEMAS:
        return None
    try:
        from jsonschema import Draft202012Validator

        schema = json.loads((CONTRACT / f"{name}.schema.json").read_text(encoding="utf-8"))
        return Draft202012Validator(schema)
    except (OSError, ValueError, ImportError):
        return None


def schemas_present() -> bool:
    """True when each schema loads. The door stays shut while one does not."""
    return all(_validator(name) is not None for name in SCHEMAS)


def fits(name: str, value: Any) -> bool:
    """True when *value* fits the schema *name*. A missing schema fits nothing."""
    validator = _validator(name)
    if validator is None:
        return False
    try:
        return bool(validator.is_valid(value))
    except (RecursionError, TypeError, ValueError):
        return False
