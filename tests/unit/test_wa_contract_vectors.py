"""The vectors of the wire, version 2, between the gateway and the WhatsApp
link service (``project-docs/specs/team_chats.md`` §7.12.2, TC-WA-0).

The gateway (TC-WA-1) and the service (TC-WA-2) each test against
``apps/services/wa_group_trial/contract/v2/vectors.json``. This test proves
that the file follows the rules of §7.12.2, with a clean implementation
here. A change of the rules changes the file and this test together.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from pathlib import Path

import jsonschema
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ROOT = Path(__file__).resolve().parents[2]
VECTORS = ROOT / "apps" / "services" / "wa_group_trial" / "contract" / "v2" / "vectors.json"


def _key(secret: str, info: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info.encode("utf-8")).derive(
        secret.encode("utf-8")
    )


def _load() -> dict:
    return json.loads(VECTORS.read_text(encoding="utf-8"))


def test_the_keys_come_from_the_secret() -> None:
    v = _load()
    assert v["seal_key_hex"] == _key(v["secret"], "metorite-wa-seal-v2").hex()
    assert v["sign_key_hex"] == _key(v["secret"], "metorite-wa-sign-v2").hex()


def _schema(name: str) -> dict:
    return json.loads((VECTORS.parent / f"{name}.schema.json").read_text(encoding="utf-8"))


def test_each_case_seals_signs_and_answers() -> None:
    v = _load()
    seal = bytes.fromhex(v["seal_key_hex"])
    sign = bytes.fromhex(v["sign_key_hex"])
    assert len(v["cases"]) >= 10
    for c in v["cases"]:
        aad = f"{c['time']}.{c['path']}.{c['org']}".encode()
        env = json.loads(c["envelope"])
        assert env["v"] == 2
        nonce = base64.b64decode(env["n"], validate=True)
        assert len(nonce) == 12
        opened = AESGCM(seal).decrypt(nonce, base64.b64decode(env["c"], validate=True), aad)
        assert opened == c["plaintext"].encode("utf-8")
        mac = hmac.new(sign, aad + b"." + c["envelope"].encode("utf-8"), hashlib.sha256).hexdigest()
        assert c["signature"] == "sha256=" + mac
        answer_text = f"answer.{c['answer_status']}.{c['signature']}".encode()
        answer = hmac.new(sign, answer_text, hashlib.sha256).hexdigest()
        assert c["answer_signature"] == "sha256=" + answer
        a_env = json.loads(c["answer_envelope"])
        got = AESGCM(seal).decrypt(
            base64.b64decode(a_env["n"]), base64.b64decode(a_env["c"]), answer_text
        )
        assert got == c["answer_plaintext"].encode("utf-8")


def test_each_body_fits_its_schema() -> None:
    v = _load()
    for c in v["cases"]:
        jsonschema.validate(json.loads(c["plaintext"]), _schema(c["request_schema"]))
        jsonschema.validate(json.loads(c["answer_plaintext"]), _schema(c["answer_schema"]))


def test_an_answer_fits_one_request_only() -> None:
    """The answer of one call does not open as the answer of another call."""
    v = _load()
    seal = bytes.fromhex(v["seal_key_hex"])
    a, b = v["cases"][0], v["cases"][1]
    a_env = json.loads(a["answer_envelope"])
    wrong = f"answer.{b['answer_status']}.{b['signature']}".encode()
    try:
        AESGCM(seal).decrypt(base64.b64decode(a_env["n"]), base64.b64decode(a_env["c"]), wrong)
    except Exception:
        return
    raise AssertionError("an answer opened for another request")


def test_a_refused_case_does_not_verify() -> None:
    v = _load()
    sign = bytes.fromhex(v["sign_key_hex"])
    for c in v["refused"]:
        aad = f"{c['time']}.{c['path']}.{c['org']}".encode()
        mac = (
            "sha256="
            + hmac.new(sign, aad + b"." + c["envelope"].encode("utf-8"), hashlib.sha256).hexdigest()
        )
        assert not hmac.compare_digest(mac, c["signature"])
        assert c["answer_status"] == 401


def test_a_changed_org_does_not_open() -> None:
    """The org is in the additional data, so a body of org A never opens as org B."""
    v = _load()
    seal = bytes.fromhex(v["seal_key_hex"])
    c = v["cases"][0]
    env = json.loads(c["envelope"])
    other = f"{c['time']}.{c['path']}.00000000-0000-4000-8000-000000000bbb".encode()
    try:
        AESGCM(seal).decrypt(base64.b64decode(env["n"]), base64.b64decode(env["c"]), other)
    except Exception:
        return
    raise AssertionError("a body of one org opened as another org")
