"""The wire of the gateway against the vectors of version 2 (TC-WA-1, task 4485).

Spec: ``project-docs/specs/team_chats.md`` §7.12.2. Code:
``gateway/team_channels/wa_wire.py``. The service (TC-WA-2) tests the same
file, ``apps/services/wa_group_trial/contract/v2/vectors.json``, so the two
sides agree byte for byte.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | the seal key takes the info of the sign key | ``test_the_keys_are_the_keys_of_the_vectors`` |
| M2 | the additional data drops the org | ``test_each_case_opens_and_seals_as_the_vectors_say`` |
| M3 | the signature skips the dot before the envelope | ``test_each_case_opens_and_seals_as_the_vectors_say`` |
| M4 | the answer text drops the status | ``test_each_answer_is_the_answer_of_the_vectors`` |
| M5 | ``verify_request`` compares with ``==`` | ``test_each_compare_is_constant_time`` |
| M6 | ``fits`` reads a missing schema as a fit | ``test_a_missing_schema_fits_nothing`` |
"""

from __future__ import annotations

import base64
import inspect
import json
from pathlib import Path

import pytest

pytest.importorskip("gateway.team_channels", reason="gateway not installed")

from gateway.team_channels import wa_wire

ROOT = Path(__file__).resolve().parents[2]
VECTORS = ROOT / "apps" / "services" / "wa_group_trial" / "contract" / "v2" / "vectors.json"


def _vectors() -> dict:
    return json.loads(VECTORS.read_text(encoding="utf-8"))


def _keys() -> wa_wire.Keys:
    return wa_wire.keys(_vectors()["secret"])


def test_the_contract_folder_is_the_folder_of_the_vectors() -> None:
    assert VECTORS.parent == wa_wire.CONTRACT
    assert wa_wire.schemas_present()


def test_the_keys_are_the_keys_of_the_vectors() -> None:
    v, k = _vectors(), _keys()
    assert k.seal.hex() == v["seal_key_hex"]
    assert k.sign.hex() == v["sign_key_hex"]
    assert "hidden" in repr(k) and v["seal_key_hex"] not in repr(k)


def test_each_case_opens_and_seals_as_the_vectors_say() -> None:
    k = _keys()
    cases = _vectors()["cases"]
    assert len(cases) >= 10
    for c in cases:
        aad = wa_wire.request_aad(c["time"], c["path"], c["org"])
        env = c["envelope"].encode("utf-8")
        assert wa_wire.open_envelope(k, env, aad) == c["plaintext"].encode("utf-8"), c["name"]
        nonce = base64.b64decode(json.loads(c["envelope"])["n"])
        # The same nonce gives the same bytes: the envelope of the service.
        assert wa_wire.seal(k, c["plaintext"].encode("utf-8"), aad, nonce=nonce) == env
        assert wa_wire.sign_request(k, c["time"], c["path"], c["org"], env) == c["signature"]
        assert wa_wire.verify_request(k, c["time"], c["path"], c["org"], env, c["signature"])
        assert wa_wire.fits(c["request_schema"], json.loads(c["plaintext"])), c["name"]


def test_each_answer_is_the_answer_of_the_vectors() -> None:
    k = _keys()
    for c in _vectors()["cases"]:
        status, sig = int(c["answer_status"]), c["signature"]
        assert wa_wire.sign_answer(k, status, sig) == c["answer_signature"], c["name"]
        assert wa_wire.verify_answer(k, status, sig, c["answer_signature"])
        a_env = c["answer_envelope"].encode("utf-8")
        assert wa_wire.open_answer(k, status, sig, a_env) == c["answer_plaintext"].encode()
        nonce = base64.b64decode(json.loads(c["answer_envelope"])["n"])
        assert wa_wire.seal_answer(
            k, status, sig, c["answer_plaintext"].encode("utf-8"), nonce=nonce) == a_env
        assert wa_wire.fits(c["answer_schema"], json.loads(c["answer_plaintext"]))
        # The answer of another status does not verify and does not open.
        assert not wa_wire.verify_answer(k, status + 1, sig, c["answer_signature"])
        with pytest.raises(wa_wire.WireError):
            wa_wire.open_answer(k, status + 1, sig, a_env)


def test_a_refused_case_does_not_verify() -> None:
    k = _keys()
    refused = _vectors()["refused"]
    assert refused
    for c in refused:
        env = c["envelope"].encode("utf-8")
        assert not wa_wire.verify_request(k, c["time"], c["path"], c["org"], env, c["signature"])


def test_a_changed_org_or_path_does_not_open() -> None:
    k = _keys()
    c = _vectors()["cases"][0]
    env = c["envelope"].encode("utf-8")
    other = "00000000-0000-4000-8000-000000000bbb"
    for aad in (wa_wire.request_aad(c["time"], c["path"], other),
                wa_wire.request_aad(c["time"], "/internal/team-chats/wa-event", c["org"]),
                wa_wire.request_aad(str(int(c["time"]) + 1), c["path"], c["org"])):
        with pytest.raises(wa_wire.WireError):
            wa_wire.open_envelope(k, env, aad)
    assert not wa_wire.verify_request(k, c["time"], c["path"], other, env, c["signature"])


@pytest.mark.parametrize("envelope", [
    b"", b"[]", b"{}", b'{"v":1,"n":"AAAAAAAAAAAAAAAA","c":"AAAA"}',
    b'{"v":2,"n":"not base64","c":"AAAA"}', b'{"v":2,"n":"AAAA","c":"AAAA"}',
    b'{"v":2,"n":"AAAAAAAAAAAAAAAA","c":"AAAA","x":1}', b"\xff\xfe", b"[" * 5000,
])
def test_a_bad_envelope_is_a_wire_error(envelope: bytes) -> None:
    with pytest.raises(wa_wire.WireError) as caught:
        wa_wire.open_envelope(_keys(), envelope, b"1.p.o")
    assert caught.value.__cause__ is None


def test_the_names_of_rule_5() -> None:
    assert wa_wire.good_org("00000000-0000-4000-8000-000000000aaa")
    assert not wa_wire.good_org("00000000-0000-4000-8000-000000000AAA")
    assert not wa_wire.good_org("00000000000040008000000000000aaa")
    assert wa_wire.good_time("1765432100") and not wa_wire.good_time("17654321.0")
    assert not wa_wire.good_signature("sha256=" + "A" * 64)
    assert wa_wire.fresh("1000", 1300) and not wa_wire.fresh("1000", 1301)
    assert wa_wire.fresh("1300", 1000) and not wa_wire.fresh("1301", 1000)


def test_each_compare_is_constant_time() -> None:
    for fn in (wa_wire.verify_request, wa_wire.verify_answer):
        src = inspect.getsource(fn)
        assert "hmac.compare_digest" in src and " == " not in src


def test_a_missing_schema_fits_nothing(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(wa_wire, "CONTRACT", tmp_path)
    wa_wire._validator.cache_clear()
    try:
        assert not wa_wire.fits("stored", {})
        assert not wa_wire.schemas_present()
    finally:
        monkeypatch.undo()
        wa_wire._validator.cache_clear()
    assert wa_wire.fits("stored", {})
    assert not wa_wire.fits("no_such_schema", {})


# Moved here from test_wa_trial_ingest_r8.py: an R8 file must not scan the
# tree (the cap of R8 scanners in test_affected_tests.py).
_ROOT = Path(__file__).resolve().parents[2]


def test_wa_group_trial_org_is_gone_from_the_gateway() -> None:
    """§7.12.4 item 2. The org comes from the signed header and a row."""
    for base in ("apps/services/gateway", "packages/acb_common"):
        for path in (_ROOT / base).rglob("*.py"):
            assert "WA_GROUP_TRIAL_ORG" not in path.read_text(encoding="utf-8"), path
            assert "wa_group_trial_org" not in path.read_text(encoding="utf-8"), path
