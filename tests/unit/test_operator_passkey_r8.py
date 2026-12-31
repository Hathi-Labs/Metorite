"""PK: the passkeys of staff, routes 3 to 9 (OPC-PK-2a-i and 2a-ii, task 7029).

Spec: ``project-docs/specs/operator_passkey_signin.md`` §4, §9, §11 and §14.1. Each
test that the spec names for this slice has its name here. The device is
``_soft_authenticator``, and the server checks each answer with the library.

⚠️ **R8.** The one use of a challenge, the limit of 5 and the lock order are SQL
under a lock. A fake proves none of them.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_operator_passkey_r8.py -v -rs
"""
# ruff: noqa: F811 - pytest gives a fixture by its name
from __future__ import annotations

import ast
import inspect
import io
import json
import logging
import os
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

pytest.importorskip("fastapi")
from customer_console import (
    operator_breakglass,
    operator_code,
    operator_passkey,
    operator_rescue,
    operator_sessions,
    store,
)
from customer_console.audit import ADDRESS_REMOVED, SECRET_FIELDS, write_audit
from customer_console.keys import KEY_REMOVED
from customer_console.operator_breakglass import SYSTEM_ACTOR
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from webauthn.helpers import base64url_to_bytes

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import ladder
from tests.unit._soft_authenticator import ORIGIN, SoftKey
from tests.unit.test_operator_code_signin_r8 import (  # noqa: F401 - five are fixtures
    BROKEN,
    FIRST,
    KEY,
    NOT_ACCEPTED,
    NOT_VALID,
    _add,
    _admin,
    _ask,
    _broken,
    _from,
    _give_passkey,
    _one,
    _records,
    _row,
    _said,
    _scratch_db,
    _tickets,
    _try,
    _turn,
    client,
    clock,
    eng,
    mail,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

NEW_OPTIONS = "/operators/signin/passkey/register/options"
NEW = "/operators/signin/passkey/register/verify"
OPTIONS = "/operators/signin/passkey/options"
SIGN_IN = "/operators/signin/passkey/verify"
ROUTES = (NEW_OPTIONS, NEW, OPTIONS, SIGN_IN)


# ── The short words of the cases ────────────────────────────────────────────


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _ticket(client, mail, person) -> dict[str, str]:
    """The header of a set-up ticket: ask for a code, and type it."""
    operator_code.reset()
    assert _ask(client, person.email).status_code == 202
    answer = _try(client, person.email, mail.code(person.email))
    assert answer.status_code == 200, answer.text
    return _bearer(answer.json()["setup_token"])


def _new_options(client, header) -> dict:
    answer = client.post(NEW_OPTIONS, headers=header)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _enrol(client, header, device: SoftKey, label: str = "My laptop", **wrong):
    """Routes 3 and 4 with one device. *wrong* changes the answer of the device."""
    said = device.create(_new_options(client, header), **wrong)
    return client.post(NEW, headers=header, json={"credential": said, "label": label})


def _set_up(client, eng, mail, *, role: str = "viewer", **device):
    """A person with one passkey and the session of the set-up."""
    person = _add(eng, role=role)
    person.device = SoftKey(**device)
    answer = _enrol(client, _ticket(client, mail, person), person.device)
    assert answer.status_code == 200, answer.text
    person.header = _bearer(answer.json()["token"])
    return person


def _start(client) -> dict:
    operator_code.reset()
    answer = client.post(OPTIONS)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _sign_in(client, device: SoftKey, start: dict | None = None, **wrong):
    """Routes 5 and 6 with one device. *wrong* changes the answer of the device."""
    start = start or _start(client)
    said = device.get(start["options"], **wrong)
    return client.post(SIGN_IN, json={"flow": start["flow"], "credential": said})


def _passkeys(eng) -> list[dict]:
    with eng.begin() as conn:
        return [dict(r) for r in conn.execute(text(
            "SELECT * FROM operator_passkey ORDER BY created_at, id")).mappings()]


def _sessions(eng) -> int:
    return _one(eng, "SELECT count(*) FROM operator_session")


def _set(eng, sql: str, **params) -> None:
    with eng.begin() as conn:
        assert conn.execute(text(sql), params).rowcount > 0, "the case changed no row"


def _whys(eng) -> list[str]:
    return [r["detail"]["why"] for r in _records(eng, "operator.signin_refused")]


def _challenge_age(eng, minutes: int) -> None:
    _set(eng, "UPDATE operator_webauthn_challenge SET expires_at = expires_at - "
              "make_interval(mins => :m)", m=minutes)


# ── §3.2: the first sign-in ─────────────────────────────────────────────────


def test_a_ticket_and_a_correct_answer_make_one_passkey_and_one_session(client, eng, mail) -> None:
    """Done-when 25."""
    person, device = _add(eng, role="editor"), SoftKey(synced=True)
    header = _ticket(client, mail, person)
    options = _new_options(client, header)
    assert options["rp"] == {"id": "operator.example.test", "name": "Example"}
    assert options["user"]["name"] == options["user"]["displayName"] == person.email
    assert options["authenticatorSelection"] == {
        "residentKey": "required", "requireResidentKey": True, "userVerification": "required"}
    assert options["attestation"] == "none" and options["excludeCredentials"] == []
    assert options["timeout"] == 300_000
    assert len(base64url_to_bytes(options["challenge"])) >= 32
    handle = base64url_to_bytes(options["user"]["id"])
    assert len(handle) == 32 and person.email.encode() not in handle
    assert _sessions(eng) == 0 and _passkeys(eng) == []

    said = client.post(NEW, headers={**header, "User-Agent": "A Browser"}, json={
        "credential": device.create(options), "label": "  My phone "})
    assert said.status_code == 200, said.text
    body = said.json()
    assert set(body) == {"token", "expires_at", "operator"}
    assert body["operator"] == {"id": person.id, "email": person.email, "role": "editor"}
    left = datetime.fromisoformat(body["expires_at"]) - datetime.now(UTC)
    assert timedelta(hours=11, minutes=59) < left <= operator_sessions.absolute_ttl()

    [passkey] = _passkeys(eng)
    assert str(passkey["operator_id"]) == person.id and passkey["label"] == "My phone"
    assert bytes(passkey["credential_id"]) == device.id and passkey["sign_count"] == 0
    assert (passkey["backup_eligible"], passkey["backup_state"]) == (True, True)
    assert passkey["transports"] == ["hybrid", "internal"] and passkey["removed_at"] is None
    with eng.begin() as conn:
        [session] = conn.execute(text("SELECT * FROM operator_session")).mappings().all()
    assert session["auth_method"] == "setup" and session["passkey_id"] == passkey["id"]
    assert str(session["ip"]) == "127.0.0.1" and session["user_agent"] == "A Browser"
    assert client.get("/operators/session", headers=_bearer(body["token"])).json() == {
        "method": "session", "actor": person.email, "role": "editor"}


def test_the_records_of_a_set_up_and_of_a_sign_in(client, eng, mail) -> None:
    """Done-when 28. By name, in the shape of OPC-ID-3."""
    person = _set_up(client, eng, mail)
    [passkey] = _passkeys(eng)
    assert _sign_in(client, person.device).status_code == 200
    ours = [r for r in _records(eng) if r["action"] != "operator.code_sent"]
    # The first two are of one transaction, so they have one time and no order.
    said = [(r["action"], r["detail"]) for r in ours]
    assert sorted(said[:2], key=str) == [
        ("operator.passkey_added", {"passkey_id": str(passkey["id"]), "label": "My laptop"}),
        ("operator.signin", {"role": "viewer", "method": "setup"})]
    assert said[2:] == [("operator.signin", {"role": "viewer", "method": "passkey"})]
    for r in ours:
        assert (r["actor"], r["actor_kind"], r["target_kind"], r["target_id"]) == (
            person.email, "staff", "operator", person.email)


def test_the_first_admin_sets_up_a_passkey(client, eng, mail) -> None:
    """§3.5, from an empty list to a session."""
    _ask(client, FIRST)
    header = _bearer(_try(client, FIRST, mail.code(FIRST)).json()["setup_token"])
    said = _enrol(client, header, SoftKey())
    assert said.status_code == 200 and said.json()["operator"]["role"] == "admin"
    assert client.get("/operators", headers=_bearer(said.json()["token"])).status_code == 200


def test_no_session_exists_before_the_first_passkey(client, eng, mail) -> None:
    """T11. Each step before a correct answer of the device, and each wrong answer."""
    person = _add(eng)
    header = _ticket(client, mail, person)
    _new_options(client, header)
    assert _enrol(client, header, SoftKey(), verified=False).status_code == 401
    assert _enrol(client, header, SoftKey(), origin="https://other.example").status_code == 401
    assert _sessions(eng) == 0 and _passkeys(eng) == []


def test_a_second_ticket_enrols_nothing_after_the_first_passkey(client, eng, mail) -> None:
    """T32 and done-when 26. The other ticket has its own open challenge."""
    person = _add(eng)
    one, two = _ticket(client, mail, person), _ticket(client, mail, person)
    options = _new_options(client, two)
    operator_code.reset()
    _ask(client, person.email)  # and one more open code
    late = mail.code(person.email)
    assert _enrol(client, one, SoftKey()).status_code == 200

    for table in ("operator_signin_code", "operator_setup_ticket", "operator_webauthn_challenge"):
        assert _one(eng, f"SELECT count(*) FROM {table} WHERE consumed_at IS NULL") == 0, table
    assert _row(eng, person.email)["setup_open_until"] is None
    said = client.post(NEW, headers=two, json={"credential": SoftKey().create(options)})
    assert _said(said) == NOT_ACCEPTED
    assert _said(client.post(NEW_OPTIONS, headers=two)) == NOT_ACCEPTED
    assert _said(client.post(NEW_OPTIONS, headers=one)) == NOT_ACCEPTED
    assert _said(_try(client, person.email, late)) == NOT_ACCEPTED
    assert len(_passkeys(eng)) == 1 and _sessions(eng) == 1
    assert set(_whys(eng)) == {"state"}


def test_two_tickets_at_the_same_time_make_one_passkey(client, eng, mail) -> None:
    """The lock of the staff row. Both answers are correct."""
    person = _add(eng)
    headers = [_ticket(client, mail, person) for _ in range(2)]
    said = [SoftKey().create(_new_options(client, h)) for h in headers]
    with ThreadPoolExecutor(2) as pool:
        answers = [pool.submit(client.post, NEW, headers=h, json={"credential": c})
                   for h, c in zip(headers, said, strict=True)]
        assert sorted(a.result(30).status_code for a in answers) == [200, 401]
    assert len(_passkeys(eng)) == 1 and _sessions(eng) == 1


@pytest.mark.parametrize(("change", "why"), [
    ("UPDATE operator SET status = 'suspended'", "inactive"),
    ("UPDATE operator SET status = 'deactivated'", "inactive"),
    ("UPDATE operator SET setup_open_until = now()", "window"),
    ("UPDATE operator SET setup_open_until = NULL", "window"),
    ("UPDATE operator_setup_ticket SET expires_at = now()", "state"),
    ("UPDATE operator_setup_ticket SET consumed_at = now()", "state"),
])
def test_routes_3_and_4_read_the_person_again(client, eng, mail, change, why) -> None:
    person = _add(eng)
    header = _ticket(client, mail, person)
    options = _new_options(client, header)
    _set(eng, change)
    said = client.post(NEW, headers=header, json={"credential": SoftKey().create(options)})
    assert _said(said) == NOT_ACCEPTED
    assert _said(client.post(NEW_OPTIONS, headers=header)) == NOT_ACCEPTED
    assert _passkeys(eng) == [] and _sessions(eng) == 0 and _whys(eng) == [why]


def test_a_live_ticket_adds_nothing_to_a_live_passkey(client, eng, mail) -> None:
    """The ticket itself is still good, and the window is open."""
    person = _add(eng)
    header = _ticket(client, mail, person)
    options = _new_options(client, header)
    _give_passkey(eng, person)
    said = client.post(NEW, headers=header, json={"credential": SoftKey().create(options)})
    assert _said(said) == NOT_ACCEPTED
    assert _said(client.post(NEW_OPTIONS, headers=header)) == NOT_ACCEPTED
    assert _tickets(eng)[0]["consumed_at"] is None
    assert len(_passkeys(eng)) == 1 and _sessions(eng) == 0 and _whys(eng) == ["state"]


def test_a_ticket_that_waits_for_a_deactivation_sees_it(client, eng, mail) -> None:
    """Two connections. The deactivation has the staff row, and route 4 waits."""
    person = _add(eng)
    header = _ticket(client, mail, person)
    said = SoftKey().create(_new_options(client, header))
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.operator_by_id(conn, person.id, for_update=True)
        racing = pool.submit(client.post, NEW, headers=header, json={"credential": said})
        time.sleep(0.5)
        assert not racing.done(), "route 4 did not wait for the staff row"
        store.operator_signin_stop(conn, person.id)  # the ticket only: the person stays active
        act.commit()
        assert _said(racing.result(30)) == NOT_ACCEPTED
    assert _passkeys(eng) == [] and _sessions(eng) == 0


@pytest.mark.parametrize("path", [NEW_OPTIONS, NEW])
def test_a_ticket_row_that_goes_during_the_wait_is_refused(client, eng, mail, path) -> None:
    """The removal of old rows reads no lock of a person. It answers 401, no 500."""
    person = _add(eng)
    header = _ticket(client, mail, person)
    said = SoftKey().create(_new_options(client, header))
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.operator_by_id(conn, person.id, for_update=True)
        racing = pool.submit(client.post, path, headers=header, json={"credential": said})
        time.sleep(0.5)
        assert not racing.done(), "the route did not wait for the staff row"
        assert conn.execute(text("DELETE FROM operator_setup_ticket")).rowcount == 1
        act.commit()
        assert _said(racing.result(30)) == NOT_ACCEPTED
    # The holder of a row that is gone is nobody, so no record names the person.
    assert _records(eng, "operator.signin_refused") == []
    assert _passkeys(eng) == [] and _sessions(eng) == 0


@pytest.mark.parametrize("path", [NEW_OPTIONS, NEW])
@pytest.mark.parametrize("change", [
    "UPDATE operator_session SET revoked_at = now()",  # a sign-out
    "UPDATE operator SET status = 'suspended'",
], ids=["a sign-out", "a suspend"])
def test_a_session_that_ends_during_the_wait_adds_no_passkey(
    client, eng, mail, change, path,
) -> None:
    person = _set_up(client, eng, mail)
    said = SoftKey().create(_new_options(client, person.header))
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.operator_by_id(conn, person.id, for_update=True)
        racing = pool.submit(client.post, path, headers=person.header, json={"credential": said})
        time.sleep(0.5)
        assert not racing.done(), "the route did not wait for the staff row"
        conn.execute(text(change))
        act.commit()
        assert _said(racing.result(30)) == NOT_ACCEPTED
    assert len(_passkeys(eng)) == 1


def test_a_dead_ticket_and_an_old_session_write_one_record_a_minute(
    client, eng, mail, monkeypatch, caplog,
) -> None:
    """The holder can call routes 3 and 4 with no limit. Each call has a log line."""
    at = [1000.0]
    monkeypatch.setattr(operator_breakglass, "_now", lambda: at[0])
    late, old = _add(eng), _set_up(client, eng, mail)
    ticket = _ticket(client, mail, late)
    _set(eng, "UPDATE operator_setup_ticket SET expires_at = now() WHERE consumed_at IS NULL")
    _set(eng, "UPDATE operator_session SET issued_at = now() - interval '11 minutes'")

    def flood() -> None:
        for header in (ticket, old.header):
            for path in (NEW_OPTIONS, NEW, NEW_OPTIONS, NEW, NEW_OPTIONS):
                said = client.post(path, headers=header, json={"credential": {}})
                assert _said(said) == NOT_ACCEPTED

    caplog.set_level(logging.WARNING)
    flood()
    refused = [(r["target_id"], r["detail"]) for r in _records(eng, "operator.signin_refused")]
    assert refused == [(late.email, {"why": "state"}), (old.email, {"why": "state"})]
    assert caplog.text.count("operator.signin_refused step=register") == 10
    _set(eng, "UPDATE operator SET status = 'suspended' WHERE id = CAST(:i AS UUID)", i=late.id)
    flood()  # another reason is another record
    assert _whys(eng) == ["state", "state", "inactive"]
    at[0] += 60
    flood()
    assert _whys(eng)[3:] == ["inactive", "state"]


@pytest.mark.parametrize("header", [
    {}, {"Authorization": ""}, {"Authorization": "Bearer "}, KEY,
    {"Authorization": "Bearer cc_setup_"}, {"Authorization": "Bearer cc_sess_half"},
    _bearer("cc_setup_0123456789ab_" + "x" * 43), _bearer("cc_sess_0123456789ab_" + "x" * 43),
    _bearer("cc_live_0123456789ab_" + "x" * 43),
], ids=["none", "empty", "no token", "the shared key", "half a ticket", "half a session",
        "an unknown ticket", "an unknown session", "an organization key"])
def test_routes_3_and_4_need_a_ticket_or_a_session(client, eng, header) -> None:
    """The shared key is no person. It leaves no record of a use here."""
    for path in (NEW_OPTIONS, NEW):
        said = client.post(path, headers=header, json={"credential": {}})
        assert _said(said) == NOT_ACCEPTED, path
    assert _records(eng) == []


def test_a_ticket_with_a_wrong_secret_half_opens_nothing(client, eng, mail) -> None:
    person = _add(eng)
    token = _ticket(client, mail, person)["Authorization"]
    wrong = {"Authorization": token[:-4] + ("aaaa" if token[-4:] != "aaaa" else "bbbb")}
    assert _said(client.post(NEW_OPTIONS, headers=wrong)) == NOT_ACCEPTED
    assert _records(eng, "operator.signin_refused") == []
    assert _tickets(eng)[0]["consumed_at"] is None


# ── T13: one challenge, one time, for one caller ────────────────────────────


def test_a_challenge_works_one_time(client, eng, mail) -> None:
    """In both flows, after a correct answer and after a wrong one."""
    person = _set_up(client, eng, mail)
    start = _start(client)
    assert _sign_in(client, person.device, start).status_code == 200
    assert _said(_sign_in(client, person.device, start)) == NOT_ACCEPTED
    start = _start(client)
    assert _said(_sign_in(client, person.device, start, origin="https://x.example")) == NOT_ACCEPTED
    assert _said(_sign_in(client, person.device, start)) == NOT_ACCEPTED
    assert _whys(eng) == ["challenge", "passkey", "challenge"]

    options, device = _new_options(client, person.header), SoftKey()
    for verified, status in ((False, 401), (True, 401)):
        said = device.create(options, verified=verified)
        answer = client.post(NEW, headers=person.header, json={"credential": said})
        assert answer.status_code == status
    options = _new_options(client, person.header)
    for device, status in ((SoftKey(), 200), (SoftKey(), 401)):
        answer = client.post(NEW, headers=person.header, json={"credential": device.create(options)})
        assert answer.status_code == status
    assert len(_passkeys(eng)) == 2


def test_two_sign_ins_with_one_challenge_at_the_same_time(client, eng, mail) -> None:
    """Two people, so the lock of the staff row does not help."""
    people = [_set_up(client, eng, mail) for _ in range(2)]
    before, start = _sessions(eng), _start(client)
    with ThreadPoolExecutor(2) as pool:
        racing = [pool.submit(_sign_in, client, p.device, start) for p in people]
        assert sorted(r.result(30).status_code for r in racing) == [200, 401]
    assert _sessions(eng) == before + 1


def test_a_challenge_lives_5_minutes(client, eng, mail) -> None:
    person = _set_up(client, eng, mail)
    start = _start(client)
    _challenge_age(eng, 4)
    assert _sign_in(client, person.device, start).status_code == 200
    start = _start(client)
    _challenge_age(eng, 5)
    assert _said(_sign_in(client, person.device, start)) == NOT_ACCEPTED
    options = _new_options(client, person.header)
    _challenge_age(eng, 5)
    said = client.post(NEW, headers=person.header, json={"credential": SoftKey().create(options)})
    assert _said(said) == NOT_ACCEPTED


def test_a_challenge_of_another_flow_is_refused(client, eng, mail) -> None:
    """The answer to one start, sent with the flow id of another, and with an id
    that the server never gave."""
    person = _set_up(client, eng, mail)
    one, two = _start(client), _start(client)
    for flow in (two["flow"], "no such flow", "\x00"):
        said = client.post(SIGN_IN, json={
            "flow": flow, "credential": person.device.get(one["options"])})
        assert _said(said) == NOT_ACCEPTED, flow
    assert _sign_in(client, person.device, one).status_code == 200


def test_a_challenge_of_another_ticket_is_refused(client, eng, mail) -> None:
    """Of the same person, and of another one."""
    person, other = _add(eng), _add(eng)
    mine, second, theirs = (_ticket(client, mail, p) for p in (person, person, other))
    for header in (second, theirs):
        said = SoftKey().create(_new_options(client, header))
        assert _said(client.post(NEW, headers=mine, json={"credential": said})) == NOT_ACCEPTED
        _new_options(client, mine)  # and with an open challenge of its own
        assert _said(client.post(NEW, headers=mine, json={"credential": said})) == NOT_ACCEPTED
    assert _passkeys(eng) == []


def test_a_challenge_of_another_session_is_refused(client, eng, mail) -> None:
    """Of the same person: two browsers."""
    person = _set_up(client, eng, mail)
    other = _bearer(_sign_in(client, person.device).json()["token"])
    said = SoftKey().create(_new_options(client, other))
    assert _said(client.post(NEW, headers=person.header, json={"credential": said})) == NOT_ACCEPTED
    assert client.post(NEW, headers=other, json={"credential": said}).status_code == 200


def test_a_challenge_of_a_set_up_signs_nobody_in(client, eng, mail) -> None:
    """The two purposes stay apart, and the caller cannot choose a purpose."""
    person = _set_up(client, eng, mail)
    options = _new_options(client, person.header)
    said = person.device.get({"rpId": options["rp"]["id"], "challenge": options["challenge"]})
    token = person.header["Authorization"].removeprefix("Bearer ")
    for flow in (token, _start(client)["flow"]):
        answer = client.post(SIGN_IN, json={"flow": flow, "credential": said})
        assert _said(answer) == NOT_ACCEPTED
    start = _start(client)
    said = SoftKey().create(options, challenge=start["options"]["challenge"])
    assert _said(client.post(NEW, headers=person.header, json={"credential": said})) == NOT_ACCEPTED


# ── T14 to T16 and T35: what the library refuses ────────────────────────────


@pytest.mark.parametrize("origin", [
    "https://operator.example.test.evil.example", "https://example.test", "http://operator.example.test",
    "https://operator.example.test:8443", "https://OPERATOR.example.test", "null", ""])
def test_an_answer_for_another_origin_is_refused(client, eng, mail, origin) -> None:
    person = _set_up(client, eng, mail)
    assert origin != ORIGIN
    assert _said(_sign_in(client, person.device, origin=origin)) == NOT_ACCEPTED
    assert _said(_enrol(client, person.header, SoftKey(), origin=origin)) == NOT_ACCEPTED
    assert len(_passkeys(eng)) == 1


@pytest.mark.parametrize("rp_id", ["example.test", "evil.example", "Operator.example.test"])
def test_an_answer_for_another_rp_id_is_refused(client, eng, mail, rp_id) -> None:
    person = _set_up(client, eng, mail)
    assert _said(_sign_in(client, person.device, rp_id=rp_id)) == NOT_ACCEPTED
    assert _said(_enrol(client, person.header, SoftKey(), rp_id=rp_id)) == NOT_ACCEPTED
    assert len(_passkeys(eng)) == 1


def test_the_origin_comes_from_the_setting_and_not_from_a_header(client, eng, mail) -> None:
    person, evil = _set_up(client, eng, mail), "https://evil.example"
    start = _start(client)
    said = person.device.get(start["options"], origin=evil, rp_id="evil.example")
    answer = client.post(SIGN_IN, json={"flow": start["flow"], "credential": said}, headers={
        "Origin": evil, "Host": "evil.example", "X-Forwarded-Host": "evil.example"})
    assert _said(answer) == NOT_ACCEPTED


def test_an_answer_with_no_user_verification_is_refused(client, eng, mail) -> None:
    person = _set_up(client, eng, mail)
    assert _said(_sign_in(client, person.device, verified=False)) == NOT_ACCEPTED
    assert _said(_enrol(client, person.header, SoftKey(), verified=False)) == NOT_ACCEPTED
    assert _sign_in(client, person.device).status_code == 200
    assert len(_passkeys(eng)) == 1


def test_a_tampered_signature_is_refused(client, eng, mail) -> None:
    """A changed byte, the signature of another key, and signed data that changed."""
    person = _set_up(client, eng, mail)
    start = _start(client)
    said = person.device.get(start["options"])
    text_ = said["response"]["signature"]
    said["response"]["signature"] = text_[:20] + ("A" if text_[20] != "A" else "B") + text_[21:]
    assert _said(client.post(SIGN_IN, json={
        "flow": start["flow"], "credential": said})) == NOT_ACCEPTED
    assert _said(_sign_in(client, person.device, signed_by=SoftKey())) == NOT_ACCEPTED
    start = _start(client)
    said, other = (person.device.get(start["options"], count=n) for n in (50, 60))
    said["response"]["authenticatorData"] = other["response"]["authenticatorData"]
    assert _said(client.post(SIGN_IN, json={
        "flow": start["flow"], "credential": said})) == NOT_ACCEPTED
    assert _whys(eng) == ["passkey"] * 3
    assert _passkeys(eng)[0]["sign_count"] == 0


def test_a_lower_counter_is_refused_and_recorded(client, eng, mail) -> None:
    """T16. The library refuses it, the record says `counter`, and nothing goes."""
    person = _set_up(client, eng, mail)
    for count in (1, 5):
        assert _sign_in(client, person.device, count=count).status_code == 200
        assert _passkeys(eng)[0]["sign_count"] == count
    for count in (5, 4, 0):
        assert _said(_sign_in(client, person.device, count=count)) == NOT_ACCEPTED, count
    assert _whys(eng) == ["counter"] * 3
    # A lower counter with a wrong signature is no copy of the device.
    assert _said(_sign_in(client, person.device, count=4, signed_by=SoftKey())) == NOT_ACCEPTED
    assert _whys(eng)[-1] == "passkey"
    [passkey] = _passkeys(eng)
    assert passkey["sign_count"] == 5 and passkey["removed_at"] is None
    assert _sign_in(client, person.device, count=6).status_code == 200


def test_a_counter_of_zero_passes(client, eng, mail) -> None:
    """A synced passkey says 0 each time."""
    person = _set_up(client, eng, mail, synced=True)
    for _ in range(3):
        assert _sign_in(client, person.device).status_code == 200
    [passkey] = _passkeys(eng)
    assert passkey["sign_count"] == 0 and passkey["last_used_at"] is not None


def test_an_answer_with_another_user_handle_is_refused(client, eng, mail) -> None:
    """T35. A handle that is absent, random, or of another person."""
    person, other = _set_up(client, eng, mail), _set_up(client, eng, mail)
    assert person.device.handle != other.device.handle
    for handle in (b"", b"x" * 32, other.device.handle, person.email.encode()):
        assert _said(_sign_in(client, person.device, handle=handle)) == NOT_ACCEPTED
    assert _whys(eng) == ["handle"] * 4
    _set(eng, "UPDATE operator SET passkey_user_handle = NULL")
    assert _said(_sign_in(client, person.device, handle=b"")) == NOT_ACCEPTED


def test_a_credential_id_of_another_person_is_refused(client, eng, mail) -> None:
    """At the set-up. The row of the first person does not change."""
    person, other = _set_up(client, eng, mail), _add(eng)
    copy = SoftKey()
    copy.id = person.device.id
    header = _ticket(client, mail, other)
    assert _said(_enrol(client, header, copy)) == NOT_ACCEPTED
    assert _said(_enrol(client, person.header, copy)) == NOT_ACCEPTED, "the same person"
    [passkey] = _passkeys(eng)
    assert str(passkey["operator_id"]) == person.id
    assert _sign_in(client, person.device).status_code == 200
    # The ticket stays, so the other person sets up a true device.
    assert _enrol(client, header, SoftKey()).status_code == 200


@pytest.mark.parametrize(("bits", "cose"), [
    (0, {-3: bytes(31) + b"\x05"}), (0, {-2: b"\xff" * 32}), (0, {-1: 99}),
    (2048, {-2: b"\x02"}), (2048, {-1: b"\x03"}),
], ids=["no point of the curve", "a number over the field", "no such curve",
        "an even exponent", "a short modulus"])
def test_a_public_key_that_does_not_load_is_refused(client, eng, mail, bits, cose) -> None:
    """Else the person holds a passkey that never signs in. The ticket stays good."""
    person = _add(eng)
    header = _ticket(client, mail, person)
    assert _said(_enrol(client, header, SoftKey(rsa_bits=bits), cose=cose)) == NOT_ACCEPTED
    assert _passkeys(eng) == [] and _sessions(eng) == 0 and _whys(eng) == ["passkey"]
    assert _enrol(client, header, SoftKey()).status_code == 200


def test_the_options_offer_two_algorithms(client, eng, mail) -> None:
    """ES256 and RS256, and nothing else."""
    options = _new_options(client, _ticket(client, mail, _add(eng)))
    assert options["pubKeyCredParams"] == [
        {"type": "public-key", "alg": -7}, {"type": "public-key", "alg": -257}]


def _modulus(bits: int) -> bytes:
    """An odd number of *bits* bits. No device signs with it."""
    return ((1 << bits) - 1).to_bytes((bits + 7) // 8, "big")


#: Point 2 of the generator of P-384, as COSE has it: a true point.
_P384 = ec.derive_private_key(2, ec.SECP384R1()).public_key().public_numbers()

#: An Ed25519 key that is the identity point. One fixed signature is good for it.
_IDENTITY = b"\x01" + bytes(31)


@pytest.mark.parametrize(("kind", "cose"), [
    ("eddsa", {}), ("eddsa", {-2: _IDENTITY}), ("eddsa", {-2: b"\x02" + bytes(31)}),
    ("eddsa", {3: -7}), ("eddsa", {3: -257}),
    ("rsa", {-1: _modulus(512)}), ("rsa", {-1: _modulus(1023)}), ("rsa", {-1: _modulus(2047)}),
    ("rsa", {-1: _modulus(8193)}), ("rsa", {-1: _modulus(30_000)}),
    ("rsa", {3: -7}), ("rsa", {3: -37}), ("rsa", {3: -258}),
    ("ec", {3: -257}), ("ec", {3: -35}), ("ec", {3: -8}),
    ("ec", {-1: 2, -2: _P384.x.to_bytes(48, "big"), -3: _P384.y.to_bytes(48, "big")}),
], ids=["EdDSA", "the identity point", "no point", "EdDSA as ES256", "EdDSA as RS256",
        "RSA 512", "RSA 1023", "RSA 2047", "RSA 8193", "RSA 30000",
        "RSA as ES256", "PS256", "RS384", "EC as RS256", "EC as ES384", "EC as EdDSA",
        "P-384 as ES256"])
def test_a_key_that_is_not_es256_or_rs256_is_refused(client, eng, mail, kind, cose) -> None:
    """Each of these could be a key that somebody forges, or one that never works."""
    person = _add(eng)
    header = _ticket(client, mail, person)
    device = SoftKey(rsa_bits=2048 if kind == "rsa" else 0, eddsa=kind == "eddsa")
    said = device.create(_new_options(client, header), cose=cose)
    del said["response"]["authenticatorData"], said["response"]["publicKey"]  # a short body
    answer = client.post(NEW, headers=header, json={"credential": said})
    assert _said(answer) == NOT_ACCEPTED
    assert _passkeys(eng) == [] and _sessions(eng) == 0 and _whys(eng) == ["passkey"]
    assert _enrol(client, header, SoftKey()).status_code == 200


@pytest.mark.parametrize("bits", [0, 2048, 3072], ids=["ES256", "RSA 2048", "RSA 3072"])
def test_a_key_of_es256_or_rs256_works(client, eng, mail, bits) -> None:
    person = _set_up(client, eng, mail, rsa_bits=bits)
    assert _sign_in(client, person.device).status_code == 200


def test_the_largest_rsa_key_has_8192_bits(client, eng, mail) -> None:
    person = _add(eng)
    said = _enrol(client, _ticket(client, mail, person), SoftKey(rsa_bits=2048),
                  cose={-1: _modulus(8192)})
    assert said.status_code == 200


@pytest.mark.parametrize("weak", [{"eddsa": True}, {"rsa_bits": 1024}], ids=["EdDSA", "RSA 1024"])
def test_a_stored_key_that_is_not_on_the_list_signs_nobody_in(client, eng, mail, weak) -> None:
    """No route stores one. The case guards a later change of the list."""
    person, other = _set_up(client, eng, mail), SoftKey(**weak)
    other.id, other.handle = person.device.id, person.device.handle
    _set(eng, "UPDATE operator_passkey SET public_key = :k", k=other.public_key())
    assert _said(_sign_in(client, other)) == NOT_ACCEPTED
    assert _whys(eng) == ["passkey"]


def test_an_unknown_and_a_removed_passkey_are_refused(client, eng, mail) -> None:
    person = _set_up(client, eng, mail)
    assert _said(_sign_in(client, SoftKey(), handle=person.device.handle)) == NOT_ACCEPTED
    assert _whys(eng) == [], "nobody knows whose it is"
    _set(eng, "UPDATE operator_passkey SET removed_at = now()")
    assert _said(_sign_in(client, person.device)) == NOT_ACCEPTED
    assert _whys(eng) == ["passkey"]


@pytest.mark.parametrize("status", ["suspended", "deactivated"])
def test_an_inactive_person_does_not_sign_in(client, eng, mail, status) -> None:
    person, admin = _set_up(client, eng, mail), _set_up(client, eng, mail, role="admin")
    url = f"/operators/{person.id}"
    assert client.patch(url, headers=admin.header, json={"status": status}).status_code == 200
    assert client.get("/operators", headers=person.header).status_code == 401
    assert _said(_sign_in(client, person.device)) == NOT_ACCEPTED
    assert _said(client.post(NEW_OPTIONS, headers=person.header)) == NOT_ACCEPTED
    assert _whys(eng) == ["inactive"]


def test_a_sign_in_that_waits_for_a_deactivation_gets_no_session(client, eng, mail) -> None:
    person = _set_up(client, eng, mail)
    before = _sessions(eng)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.operator_by_id(conn, person.id, for_update=True)
        racing = pool.submit(_sign_in, client, person.device)
        time.sleep(0.5)
        assert not racing.done(), "route 6 did not wait for the staff row"
        store.operator_set_status(conn, operator_id=person.id, status="deactivated")
        act.commit()
        assert _said(racing.result(30)) == NOT_ACCEPTED
    assert _sessions(eng) == before


@pytest.mark.parametrize("wrong", [
    {}, {"id": 5}, {"id": "\ud800"}, {"rawId": "!!"}, {"rawId": "a"}, {"response": []},
    {"response": {}}, {"type": "password"}, {"id": "AAAA"}, {"extra": [[]] * 500},
], ids=ascii)
def test_an_answer_of_a_wrong_form_is_refused(client, eng, mail, wrong) -> None:
    """The library raises for each one. An error that is not its own refuses too."""
    person = _set_up(client, eng, mail)
    head = {"Content-Type": "application/json"}
    if "extra" in wrong:
        start = _start(client)
        good = person.device.get(start["options"]) | wrong
        assert client.post(SIGN_IN, json={"flow": start["flow"], "credential": good}
                           ).status_code == 200, "a field that nobody reads"
        return
    start, options = _start(client), _new_options(client, person.header)
    for path, body in ((SIGN_IN, person.device.get(start["options"])),
                       (NEW, SoftKey().create(options))):
        raw = json.dumps({"flow": start["flow"], "credential": (body | wrong) if wrong else {}})
        said = client.post(path, content=raw, headers={**head, **person.header})
        assert _said(said) == NOT_ACCEPTED, (path, wrong)


def test_a_broken_part_inside_an_answer_is_refused(client, eng, mail) -> None:
    """Bytes that are no JSON, no CBOR and no authenticator data."""
    person = _set_up(client, eng, mail)
    for part in ("clientDataJSON", "authenticatorData", "signature", "userHandle"):
        for junk in ("", "AA", "_" * 60, "é", "[" * 900):
            start = _start(client)
            said = person.device.get(start["options"])
            said["response"][part] = junk
            answer = client.post(SIGN_IN, json={"flow": start["flow"], "credential": said})
            assert _said(answer) == NOT_ACCEPTED, (part, junk)
    for part in ("clientDataJSON", "attestationObject"):
        for junk in ("", "AA", "_" * 60, "é"):
            said = SoftKey().create(_new_options(client, person.header))
            said["response"][part] = junk
            answer = client.post(NEW, headers=person.header, json={"credential": said})
            assert _said(answer) == NOT_ACCEPTED, (part, junk)


# ── One more passkey, with a session ────────────────────────────────────────


def test_a_session_adds_a_passkey_and_makes_no_session(client, eng, mail) -> None:
    person = _set_up(client, eng, mail)
    options = _new_options(client, person.header)
    [first] = options["excludeCredentials"]
    assert base64url_to_bytes(first["id"]) == person.device.id
    assert first["transports"] == ["hybrid", "internal"]
    assert base64url_to_bytes(options["user"]["id"]) == person.device.handle, "one handle"
    device = SoftKey()
    said = client.post(NEW, headers=person.header, json={"credential": device.create(options)})
    assert said.status_code == 200
    made = said.json()["passkey"]
    assert set(said.json()) == {"passkey"}
    assert set(made) == {"id", "label", "created_at", "last_used_at"}
    assert made["label"] == "Passkey" and made["last_used_at"] is None
    assert _sessions(eng) == 1 and len(_passkeys(eng)) == 2
    assert _sign_in(client, device).status_code == 200
    assert _sign_in(client, person.device).status_code == 200


def test_an_old_session_adds_no_passkey(client, eng, mail) -> None:
    """T22 and done-when 87. The session stays good for each other route."""
    person = _set_up(client, eng, mail)
    said = SoftKey().create(_new_options(client, person.header))
    _set(eng, "UPDATE operator_session SET issued_at = now() - interval '10 minutes 1 second'")
    assert _said(client.post(NEW, headers=person.header, json={"credential": said})) == NOT_ACCEPTED
    assert _said(client.post(NEW_OPTIONS, headers=person.header)) == NOT_ACCEPTED
    assert client.get("/operators", headers=person.header).status_code == 200
    _set(eng, "UPDATE operator_session SET issued_at = now() - interval '9 minutes'")
    assert _enrol(client, person.header, SoftKey()).status_code == 200


@pytest.mark.parametrize("change", [
    "revoked_at = now()", "expires_at = now()", "last_seen_at = now() - interval '61 minutes'",
    "auth_method = NULL"])
def test_a_dead_session_adds_no_passkey(client, eng, mail, change) -> None:
    person = _set_up(client, eng, mail)
    _set(eng, f"UPDATE operator_session SET {change}")
    assert _said(client.post(NEW_OPTIONS, headers=person.header)) == NOT_ACCEPTED
    said = client.post(NEW, headers=person.header, json={"credential": {}})
    assert _said(said) == NOT_ACCEPTED


def test_a_session_of_a_person_with_no_live_passkey_adds_none(client, eng, mail) -> None:
    """Such a person sets the first one up with a code and a ticket."""
    person = _set_up(client, eng, mail)
    _set(eng, "UPDATE operator_passkey SET removed_at = now()")
    assert _said(client.post(NEW_OPTIONS, headers=person.header)) == NOT_ACCEPTED


def test_the_sixth_passkey_answers_409(client, eng, mail, caplog) -> None:
    """On both routes: an answer to options of before the fifth one is too late."""
    person = _set_up(client, eng, mail)
    other = _bearer(_sign_in(client, person.device).json()["token"])
    late = SoftKey().create(_new_options(client, other))
    for _ in range(4):
        assert _enrol(client, person.header, SoftKey()).status_code == 200
    for said in (client.post(NEW_OPTIONS, headers=person.header),
                 client.post(NEW, headers=other, json={"credential": late})):
        assert said.status_code == 409 and "5 passkeys" in said.json()["detail"]
    lines = [r.getMessage() for r in caplog.records if "signin_refused" in r.getMessage()]
    assert lines == [f"operator.signin_refused step={step} why=state fault=the limit of passkeys "
                     "client=shared" for step in ("register-options", "register")]
    assert _whys(eng) == [], "a limit is no refused sign-in, so it writes no record"
    assert len(_passkeys(eng)) == operator_passkey.MAX_PASSKEYS == 5
    _set(eng, "UPDATE operator_passkey SET removed_at = now() WHERE credential_id <> :c",
         c=person.device.id)
    assert _enrol(client, person.header, SoftKey()).status_code == 200, "a removed one is free"


# ── R-4: a code admits nobody who has a passkey ─────────────────────────────


@pytest.mark.parametrize("window", ["closed", "open"])
def test_a_person_with_a_passkey_gets_no_mail(client, eng, mail, window) -> None:
    person = _set_up(client, eng, mail)
    if window == "open":  # no route makes this state, and the passkey wins in it
        with eng.begin() as conn:
            store.operator_window_open(conn, person.id)
    mail.clear()
    operator_code.reset()
    assert _said(_ask(client, person.email)) == (202, {"ok": True})
    assert mail == []


def test_a_code_does_not_admit_a_person_with_a_passkey(client, eng, mail) -> None:
    """The correct code of an open window. The passkey came after the mail."""
    person = _add(eng)
    _ask(client, person.email)
    _give_passkey(eng, person)
    assert _said(_try(client, person.email, mail.code(person.email))) == NOT_ACCEPTED
    assert _tickets(eng) == [] and _whys(eng) == ["state"]


# ── T33: a session of before the flip ───────────────────────────────────────


def _old_session(eng, person) -> dict[str, str]:
    """A session that the old route made: no method and no passkey."""
    issued = operator_sessions.issue(now=datetime.now(UTC))
    with eng.begin() as conn:
        store.operator_session_insert(
            conn, operator_id=person.id, prefix=issued.prefix, key_hash=issued.key_hash,
            expires_at=issued.expires_at)
    return _bearer(issued.token)


def test_a_session_of_before_the_flip_is_refused(client, eng, monkeypatch) -> None:
    old = _old_session(eng, _add(eng))
    for word, status in (("off", 200), ("", 200), ("on", 401), ("off", 200)):
        _turn(monkeypatch, word)
        for path in ("/operators", "/operators/session"):
            assert client.get(path, headers=old).status_code == status, (word, path)


@pytest.mark.parametrize("env", [
    {"OPERATOR_CONSOLE_ORIGIN": ""}, {"OPERATOR_MAIL_SMTP_HOST": ""}, {"OPERATOR_CODE_SECRET": ""},
    {"OPERATOR_PASSKEY_SIGNIN": "onn"}, {"OPERATOR_PASSKEY_SIGNIN": "1"}], ids=str)
def test_an_incomplete_setting_refuses_a_session_of_before_the_flip(
    client, eng, monkeypatch, env,
) -> None:
    old = _old_session(eng, _add(eng))
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert client.get("/operators", headers=old).status_code == 401


@pytest.mark.parametrize("env", [
    {"OPERATOR_CONSOLE_ORIGIN": ""}, {"OPERATOR_MAIL_SMTP_HOST": ""},
    {"OPERATOR_PASSKEY_SIGNIN": "onn"}, {"OPERATOR_PASSKEY_SIGNIN": "off"}], ids=str)
def test_an_incomplete_setting_keeps_a_passkey_session(client, eng, mail, monkeypatch, env) -> None:
    person = _set_up(client, eng, mail)
    header = _bearer(_sign_in(client, person.device).json()["token"])
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    for said in (person.header, header):
        assert client.get("/operators", headers=said).status_code == 200


# ── The same answer for each caller ─────────────────────────────────────────


class _Statements:
    """Each statement of one call, and the tables that it locks, in order."""

    def __init__(self) -> None:
        self.said: list[str] = []

    def statement(self, _c, _cur, statement, _p, _ctx, _many) -> None:
        self.said.append(" ".join(statement.split()))

    def end(self, _conn) -> None:
        self.said.append("COMMIT")

    def of(self, call) -> list[str]:
        self.said = []
        call()
        return self.said[: self.said.index("COMMIT") + 1]  # the record comes after it


@pytest.fixture
def statements(client):
    from customer_console.db import get_engine

    engine, seen = get_engine(), _Statements()
    event.listen(engine, "before_cursor_execute", seen.statement)
    event.listen(engine, "commit", seen.end)
    yield seen
    event.remove(engine, "before_cursor_execute", seen.statement)
    event.remove(engine, "commit", seen.end)


def _kinds(client, eng, mail) -> dict[str, SoftKey]:
    """One device of each kind of person, and of a stranger."""
    people = {kind: _set_up(client, eng, mail) for kind in ("staff", "suspended", "removed")}
    _set(eng, "UPDATE operator SET status = 'suspended' WHERE id = CAST(:i AS UUID)",
         i=people["suspended"].id)
    _set(eng, "UPDATE operator_passkey SET removed_at = now() WHERE operator_id = CAST(:i AS UUID)",
         i=people["removed"].id)
    stranger = SoftKey()
    stranger.handle = b"h" * 32
    return {kind: p.device for kind, p in people.items()} | {"a stranger": stranger}


def test_route_6_answers_the_same_for_a_stranger_and_for_staff(
    client, eng, mail, statements,
) -> None:
    """The status, the body, the headers and the statements, for a refused answer."""
    answers, runs = {}, {}
    for kind, device in _kinds(client, eng, mail).items():
        start = _start(client)
        said = {"flow": start["flow"], "credential": device.get(
            start["options"], signed_by=SoftKey())}
        held: list = []
        runs[kind] = tuple(statements.of(lambda s=said, h=held: h.append(client.post(SIGN_IN, json=s))))
        answers[kind] = (held[0].status_code, held[0].content, tuple(held[0].headers.raw))
    [one] = set(answers.values())
    assert one[0] == 401 and one[1] == b'{"detail":"not accepted"}'
    [run] = set(runs.values())
    assert len(run) == 5, run


def test_route_5_shows_nothing_about_a_person(client, eng, mail, statements) -> None:
    """T: an empty list of staff, a list with passkeys, and a body with an address
    of a person. The answer has one form, and only the random parts differ."""
    empty = _start(client)
    person = _set_up(client, eng, mail)
    bodies = [{}, {"json": {"email": person.email}}, {"headers": person.header}]
    for call in bodies:
        operator_code.reset()
        held: list = []
        run = statements.of(lambda c=call, h=held: h.append(client.post(OPTIONS, **c)))
        assert [s.split(" (")[0] for s in run] == ["INSERT INTO operator_webauthn_challenge", "COMMIT"]
        said = held[0].json()
        assert held[0].status_code == 200 and set(said) == {"flow", "options"}
        assert said["flow"] != empty["flow"]
        assert said["options"].pop("challenge") != empty["options"]["challenge"]
        assert said["options"] == {"rpId": "operator.example.test", "timeout": 300_000,
                                   "allowCredentials": [], "userVerification": "required"}
        assert len(held[0].content) == len(json.dumps(empty, separators=(",", ":")))
    assert _one(eng, "SELECT count(*) FROM operator_webauthn_challenge "
                     "WHERE purpose = 'signin' AND operator_id IS NOT NULL") == 0


#: §3.4, as the tables that a route locks. The advisory locks come before them.
_ORDER = ["operator", "operator_session", "operator_passkey", "operator_signin_code",
          "operator_setup_ticket", "operator_webauthn_challenge"]


def _locked(run: list[str]) -> list[str]:
    """The tables whose rows a call locks, each one at its FIRST lock. An INSERT is
    not one: nobody else sees the new row, so nobody waits for it."""
    found: list[str] = []
    for said in run:
        table = None
        if said.startswith("SELECT") and "FOR NO KEY UPDATE" in said:
            outer = said
            while (flat := re.sub(r"\([^()]*\)", "", outer)) != outer:
                outer = flat  # the lock is on the outer table, not on one of a subquery
            table = re.search(r"\bFROM (\w+)", outer)
        elif said.startswith("UPDATE"):
            table = re.match(r"UPDATE (\w+)", said)
        assert table or not re.match(r"DELETE|LOCK|WITH", said), said
        if table and table[1] not in found:
            found.append(table[1])
    return found


def test_each_route_takes_its_locks_in_one_order(client, eng, mail, statements) -> None:
    """T44 and done-when 89, for the routes of this slice."""
    person, device = _add(eng), SoftKey()
    header = _ticket(client, mail, person)
    held: dict = {}

    def call(name: str, path: str, **kw):
        operator_code.reset()

        def go() -> None:
            held[name] = client.post(path, **kw)

        run = _locked(statements.of(go))
        assert held[name].status_code in (200, 401), held[name].text
        assert run == sorted(run, key=_ORDER.index), (name, run)
        return run

    assert call("options", NEW_OPTIONS, headers=header)[0] == "operator"
    wrong = {"credential": device.create(held["options"].json(), verified=False)}
    assert call("refused", NEW, headers=header, json=wrong) == [
        "operator", "operator_webauthn_challenge"]
    call("options", NEW_OPTIONS, headers=header)
    good = {"credential": device.create(held["options"].json())}
    assert call("first", NEW, headers=header, json=good) == [
        "operator", "operator_signin_code", "operator_setup_ticket", "operator_webauthn_challenge"]
    header = _bearer(held["first"].json()["token"])
    assert call("options", NEW_OPTIONS, headers=header)[:2] == ["operator", "operator_session"]
    good = {"credential": SoftKey().create(held["options"].json())}
    assert call("more", NEW, headers=header, json=good) == [
        "operator", "operator_session", "operator_webauthn_challenge"]
    start = _start(client)
    good = {"flow": start["flow"], "credential": device.get(start["options"])}
    assert call("sign in", SIGN_IN, json=good) == [
        "operator", "operator_passkey", "operator_webauthn_challenge"]


def test_no_route_of_a_passkey_waits_for_the_staff_list(client, eng, mail) -> None:
    """A staff write that hangs stops no sign-in."""
    person = _add(eng)
    header = _ticket(client, mail, person)
    device = SoftKey()
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.lock_staff_list(conn)
        assert pool.submit(_enrol, client, header, device).result(10).status_code == 200
        assert pool.submit(_sign_in, client, device).result(10).status_code == 200
        act.rollback()


def test_a_refused_sign_in_is_recorded_after_the_answer(client, eng, mail, monkeypatch) -> None:
    person, held = _set_up(client, eng, mail), []
    real = operator_passkey.after_refusal
    monkeypatch.setattr(operator_passkey, "after_refusal", lambda *a: held.append(a))
    assert _said(_sign_in(client, person.device, verified=False)) == NOT_ACCEPTED
    assert _records(eng, "operator.signin_refused") == []
    real(*held.pop())
    [record] = _records(eng, "operator.signin_refused")
    assert (record["actor"], record["actor_kind"]) == ("system", "system")
    assert (record["target_kind"], record["target_id"]) == ("operator", person.email)
    assert record["detail"] == {"why": "passkey"}


# ── T23, T27, T28 and T40: what nobody may read ─────────────────────────────


def test_no_record_and_no_log_line_holds_a_code_a_challenge_or_a_token(
    client, eng, mail, caplog,
) -> None:
    caplog.set_level(logging.DEBUG)
    person, device = _add(eng), SoftKey()
    header = _ticket(client, mail, person)
    secrets_ = [mail.code(person.email), header["Authorization"].split("_", 3)[3]]
    options = _new_options(client, header)
    said = client.post(NEW, headers=header, json={"credential": device.create(options)})
    start = _start(client)
    good = device.get(start["options"])
    signed = client.post(SIGN_IN, json={"flow": start["flow"], "credential": good})
    again = client.post(SIGN_IN, json={"flow": start["flow"], "credential": good})
    assert (said.status_code, signed.status_code, again.status_code) == (200, 200, 401)
    _sign_in(client, SoftKey())  # a stranger
    [passkey] = _passkeys(eng)
    secrets_ += [
        options["challenge"], start["options"]["challenge"], start["flow"], good["response"]["signature"],
        *(r.json()["token"].split("_", 3)[3] for r in (said, signed)),
        bytes(passkey["public_key"]).hex(), base64url_to_bytes(options["challenge"]).hex()]
    records = json.dumps(_records(eng), default=str)
    ours = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("platform."))
    assert "operator.signin_refused step=passkey why=challenge" in ours
    for secret in secrets_:
        assert len(secret) >= 6 and secret not in records and secret not in caplog.text
    assert person.email not in ours and person.email in records


def test_audit_refuses_a_challenge(eng) -> None:
    assert "challenge" in SECRET_FIELDS
    with eng.begin() as conn, pytest.raises(ValueError, match="challenge"):
        write_audit(conn, None, "x", {"old": {"challenge": "c"}}, actor=SYSTEM_ACTOR,
                    target_kind="operator", target_id="a")


def test_the_passkey_module_calls_the_library(monkeypatch) -> None:
    """T27 and done-when 32. Of the source: no primitive, and no hash of its own."""
    tree = ast.parse(inspect.getsource(operator_passkey))
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    modules |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert "webauthn" in modules
    assert not [m for m in modules
                if m.split(".")[0] in ("cryptography", "hashlib", "hmac", "jwt", "OpenSSL")]
    for name in ("verify_registration_response", "verify_authentication_response"):
        [call] = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                  and getattr(n.func, "id", None) == name]
        given = {k.arg: ast.unparse(k.value) for k in call.keywords}
        assert given["require_user_verification"] == "True"
        if name == "verify_registration_response":
            assert given["supported_pub_key_algs"] == "KEY_ALGORITHMS"
        assert (given["expected_origin"], given["expected_rp_id"]) == (
            "config.origin", "config.rp_id")


def test_the_passkey_table_holds_public_data_only(eng) -> None:
    """T28. A new column is a choice that a reviewer makes here."""
    with eng.begin() as conn:
        columns = conn.execute(text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'operator_passkey'")).scalars().all()
    assert set(columns) == {
        "id", "operator_id", "credential_id", "public_key", "sign_count", "transports", "aaguid",
        "backup_eligible", "backup_state", "label", "created_at", "last_used_at", "removed_at",
        "removed_by"}


# ── The limits, the bodies and a fault ──────────────────────────────────────


def test_one_client_address_meets_the_limit_of_routes_5_and_6(client, eng, clock) -> None:
    here = _from("203.0.113.7")
    for call in (lambda h: client.post(OPTIONS, headers=h),
                 lambda h: client.post(SIGN_IN, headers=h, json={"flow": "f", "credential": {}})):
        codes = [call(here) for _ in range(21)]
        assert codes[19].status_code in (200, 401) and codes[20].status_code == 429
        assert codes[20].json() == {"detail": "Too many requests. Wait, then try again."}
        assert codes[20].headers["Retry-After"] == "60"
        assert call(_from("203.0.113.8")).status_code in (200, 401)
    clock[0] += 60
    assert client.post(OPTIONS, headers=here).status_code == 200


def test_route_5_has_a_box_limit(client, eng, clock) -> None:
    for n in range(1200):
        assert operator_code.call_allowed("options", f"address {n}")
    assert client.post(OPTIONS, headers=_from("203.0.113.9")).status_code == 429


def _post(client, path: str, raw: str | bytes, **headers):
    return client.post(path, content=raw, headers={"Content-Type": "application/json", **headers})


@pytest.mark.parametrize("raw", [
    "", "[]", "5", "null", "{", "{}", '{"flow": "f"}', '{"credential": {}}',
    '{"flow": 5, "credential": {}}', '{"flow": "f", "credential": []}',
    '{"flow": "", "credential": {}}', "[" * 15_000, b"\xff\xfe", '{"flow": "\\ud800", "credential": {}}', b'{"flow": "\xff"}',
    '{"flow": "f", "credential": ' + "5" * 8000 + "}",
], ids=lambda raw: str(raw)[:30])
def test_a_body_of_a_wrong_form_answers_422(client, eng, raw) -> None:
    assert _said(_post(client, SIGN_IN, raw)) == NOT_VALID


@pytest.mark.parametrize("label", ["x" * 61, "a\nb", "a\x00b", "\u202eb", 5, None, "\ud800"])
def test_a_label_is_one_short_line(client, eng, mail, label) -> None:
    person = _set_up(client, eng, mail)
    raw = json.dumps({"credential": {}, "label": label})
    assert _said(_post(client, NEW, raw, **person.header)) == NOT_VALID


def test_a_label_keeps_no_key_and_no_address(client, eng, mail) -> None:
    """A person can paste one there. The table and the record keep the label, and no
    purge reaches the two."""
    person = _set_up(client, eng, mail)
    half = ("xY" * 22)[:43]
    for typed, kept in (("a@staff.example phone", f"{ADDRESS_REMOVED} phone"),
                        (f"cc_setup_0123456789ab_{half}"[:60], KEY_REMOVED),
                        (f"my {half}", f"my {KEY_REMOVED}")):
        said = _enrol(client, person.header, SoftKey(), label=typed)
        assert said.status_code == 200
        label = _passkeys(eng)[-1]["label"]
        assert said.json()["passkey"]["label"] == label
        assert _records(eng, "operator.passkey_added")[-1]["detail"]["label"] == label
        assert label == kept


def test_a_label_stays_short_after_the_mask_and_a_blank_one_gets_a_name(client, eng, mail) -> None:
    """A mark is longer than a short address, so the limit of 60 holds after the mask
    too. A label of spaces gets the default name."""
    person = _set_up(client, eng, mail)
    said = _enrol(client, person.header, SoftKey(), label=("a@b " * 15).strip())
    assert said.status_code == 200
    label = _passkeys(eng)[-1]["label"]
    assert label.startswith(ADDRESS_REMOVED) and len(label) <= 60 and label == label.strip()
    assert _records(eng, "operator.passkey_added")[-1]["detail"]["label"] == label
    said = _enrol(client, person.header, SoftKey(), label="   ")
    assert said.status_code == 200
    assert _passkeys(eng)[-1]["label"] == said.json()["passkey"]["label"] == "Passkey"


def test_a_device_that_enrolled_at_a_high_count_cannot_go_back(client, eng, mail) -> None:
    """The set-up keeps the counter of the device. A copy that says a lower number
    signs nobody in."""
    person = _add(eng)
    device = SoftKey()
    assert _enrol(client, _ticket(client, mail, person), device, count=40).status_code == 200
    assert _passkeys(eng)[-1]["sign_count"] == 40
    assert _said(_sign_in(client, device, count=3)) == NOT_ACCEPTED
    assert _sign_in(client, device, count=41).status_code == 200


def test_an_answer_with_no_user_present_or_of_the_other_kind_is_refused(client, eng, mail) -> None:
    person = _set_up(client, eng, mail)
    before = len(_passkeys(eng))
    assert _said(_sign_in(client, person.device, present=False)) == NOT_ACCEPTED
    assert _said(_sign_in(client, person.device, kind="webauthn.create")) == NOT_ACCEPTED
    assert _said(_enrol(client, person.header, SoftKey(), present=False)) == NOT_ACCEPTED
    assert _said(_enrol(client, person.header, SoftKey(), kind="webauthn.get")) == NOT_ACCEPTED
    assert len(_passkeys(eng)) == before


def test_the_largest_answer_fits_the_limit(client, eng, mail) -> None:
    """A credential id of 1,023 bytes and an RSA key of 4,096 bits, with each field
    that a browser sends. The first body is over the 4 KiB of the code routes, and
    the second one is almost as long."""
    from customer_console.main import PASSKEY_BODY_BYTES, SIGNIN_BODY_BYTES

    assert PASSKEY_BODY_BYTES == 16_384
    person = _add(eng)
    header = _ticket(client, mail, person)
    device = SoftKey(id_bytes=1023, rsa_bits=4096)
    made = json.dumps({"credential": device.create(_new_options(client, header)),
                       "label": "\U0001f511" * 60})
    assert SIGNIN_BODY_BYTES < len(made) < PASSKEY_BODY_BYTES * 3 // 4, len(made)
    assert _post(client, NEW, made, **header).status_code == 200
    start = _start(client)
    said = json.dumps({"flow": start["flow"], "credential": device.get(start["options"])})
    assert 4000 < len(said) < PASSKEY_BODY_BYTES * 3 // 4, len(said)
    assert _post(client, SIGN_IN, said).status_code == 200


def test_a_credential_id_that_is_too_long_is_refused(client, eng, mail) -> None:
    person = _add(eng)
    said = _enrol(client, _ticket(client, mail, person), SoftKey(id_bytes=1024))
    assert _said(said) == NOT_ACCEPTED


def test_each_route_has_a_limit_of_its_body(client, eng) -> None:
    for path, limit in ((NEW_OPTIONS, 4096), (OPTIONS, 4096), (NEW, 16_384), (SIGN_IN, 16_384)):
        body = '{"flow": "f", "credential": {}}'
        fits = _post(client, path, body.ljust(limit))
        assert fits.status_code in (200, 401), (path, fits.text)
        assert _said(_post(client, path, body.ljust(limit + 1))) == NOT_VALID, path


def test_a_database_fault_answers_one_body_and_logs_no_address(client, eng, mail, caplog) -> None:
    person = _set_up(client, eng, mail)
    start, options = _start(client), _new_options(client, person.header)
    caplog.set_level(logging.DEBUG)
    with _broken(eng, "operator_webauthn_challenge"):
        for path, body in ((OPTIONS, {}), (NEW_OPTIONS, {}),
                           (SIGN_IN, {"flow": start["flow"],
                                      "credential": person.device.get(start["options"])}),
                           (NEW, {"credential": SoftKey().create(options)})):
            assert _said(client.post(path, headers=person.header, json=body)) == BROKEN, path
    ours = [r.getMessage() for r in caplog.records if r.name == "platform.operator_signin"]
    assert set(ours) == {"operator.signin_fault UndefinedTable sqlstate=42P01 "
                         "table=operator_webauthn_challenge"}
    assert person.email not in caplog.text and "SELECT" not in caplog.text


def test_a_set_up_that_fails_at_the_end_leaves_nothing(client, eng, mail) -> None:
    """Done-when 25, "in one transaction". The record is the last statement."""
    person = _add(eng)
    header = _ticket(client, mail, person)
    said = SoftKey().create(_new_options(client, header))
    with _broken(eng, "control_audit"):
        assert _said(client.post(NEW, headers=header, json={"credential": said})) == BROKEN
    assert _passkeys(eng) == [] and _sessions(eng) == 0
    assert _row(eng, person.email)["setup_open_until"] is not None
    assert client.post(NEW, headers=header, json={"credential": said}).status_code == 200


# ── "Signed in", and the first super admin (task 7017) ──────────────────────


def test_a_person_with_a_passkey_shows_as_signed_in(client, eng, mail) -> None:
    admin, never = _set_up(client, eng, mail, role="admin"), _add(eng)
    gone = _add(eng)
    _give_passkey(eng, gone)
    _set(eng, "UPDATE operator_passkey SET removed_at = now() WHERE operator_id = CAST(:i AS UUID)",
         i=gone.id)
    rows = client.get("/operators", headers=admin.header).json()["operators"]
    assert {r["email"]: r["has_signed_in"] for r in rows} == {
        admin.email: True, never.email: False, gone.email: False}


def test_the_staff_list_shows_the_passkeys_and_the_open_window(
    client, eng, mail, monkeypatch, statements,
) -> None:
    """§12 and done-when 117: a count and a time, and never an id or a label. It is
    one statement for each number of people. With the setting off, no key is new."""
    admin, viewer = _set_up(client, eng, mail, role="admin"), _set_up(client, eng, mail)
    old = {"id", "email", "role", "status", "has_signed_in", "live_sessions"}

    def row(email: str, header=viewer.header) -> tuple:
        got = client.get("/operators", headers=header)
        rows = {r["email"]: r for r in got.json()["operators"]}
        assert all(r.keys() == old | {"passkeys", "setup_open_until"} for r in rows.values())
        until = rows[email]["setup_open_until"]
        assert until is None or datetime.fromisoformat(until) == _row(eng, email)["setup_open_until"]
        return rows[email]["passkeys"], until is not None

    assert row(admin.email) == row(viewer.email) == (1, False)
    made = client.post("/operators", headers=admin.header,
                       json={"email": "new@staff.example", "role": "viewer"}).json()["id"]
    person = SimpleNamespace(id=made, email="new@staff.example", device=SoftKey())
    assert row(person.email) == (0, True)
    _set(eng, "UPDATE operator SET setup_open_until = now() - interval '1 second' "
              "WHERE id = CAST(:i AS UUID)", i=made)
    assert row(person.email) == (0, False), "a window of the past is not open"
    _set(eng, "UPDATE operator SET setup_open_until = now() + interval '1 hour' "
              "WHERE id = CAST(:i AS UUID)", i=made)
    said = _enrol(client, _ticket(client, mail, person), person.device)
    assert said.status_code == 200 and row(person.email) == (1, False)
    mine = _bearer(_sign_in(client, person.device).json()["token"])
    more = _enrol(client, mine, SoftKey()).json()["passkey"]["id"]
    assert row(person.email) == (2, False)
    assert _remove(client, mine, more)[0] == 200 and row(person.email) == (1, False)
    assert _reset(client, admin, person).status_code == 200 and row(person.email) == (0, True)
    for status, open_ in (("deactivated", False), ("active", True)):
        assert client.patch(f"/operators/{made}", headers=admin.header,
                            json={"status": status}).status_code == 200
        assert row(person.email) == (0, open_)

    statements.said = []
    row(viewer.email)
    [_] = [s for s in statements.said if "FROM operator o" in s and "live_sessions" in s]
    for word in ("off", "onn"):  # a word that nobody knows shows nothing new either
        _turn(monkeypatch, word)
        off = client.get("/operators", headers=viewer.header).json()["operators"]
        assert len(off) == 3 and all(r.keys() == old for r in off), word


def test_the_first_super_admin_can_be_a_person_with_a_passkey(client, eng, mail, monkeypatch) -> None:
    """No directory of Google wrote a `directory_subject` on such a box. A person
    with neither stays refused, and so does one whose passkey is gone."""
    monkeypatch.setenv("OPERATOR_SUPER_ADMIN", "1")
    admin, never = _set_up(client, eng, mail, role="admin"), _add(eng, role="admin")
    person = _set_up(client, eng, mail, role="admin")

    def gift(who) -> int:
        return client.patch(f"/operators/{who.id}", headers=admin.header,
                            json={"role": "super_admin"}).status_code

    assert gift(never) == 409
    _set(eng, "UPDATE operator_passkey SET removed_at = now() WHERE operator_id = CAST(:i AS UUID)",
         i=person.id)
    assert gift(person) == 409
    _set(eng, "UPDATE operator_passkey SET removed_at = NULL")
    assert _one(eng, "SELECT count(*) FROM operator WHERE directory_subject IS NOT NULL") == 0
    assert gift(person) == 200
    assert _row(eng, person.email)["role"] == "super_admin"


# ── Route 7: my passkeys ────────────────────────────────────────────────────

MINE = "/operators/me/passkeys"


def _mine(client, header) -> list[dict]:
    answer = client.get(MINE, headers=header)
    assert answer.status_code == 200, answer.text
    assert set(answer.json()) == {"passkeys"}
    return answer.json()["passkeys"]


def _remove(client, header, passkey_id) -> tuple[int, dict]:
    return _said(client.delete(f"{MINE}/{passkey_id}", headers=header))


def _two_passkeys(client, eng, mail, **kw):
    """A person with two devices. The first one made the session of the header."""
    person = _set_up(client, eng, mail, **kw)
    person.second = SoftKey()
    made = _enrol(client, person.header, person.second, label="My phone")
    assert made.status_code == 200, made.text
    person.first_id, person.second_id = (str(p["id"]) for p in _passkeys(eng)[-2:])
    assert made.json()["passkey"]["id"] == person.second_id
    return person


def test_a_person_reads_the_own_passkeys(client, eng, mail) -> None:
    """The live ones only, the oldest first, and nothing that names the device."""
    person, other = _two_passkeys(client, eng, mail), _set_up(client, eng, mail)
    assert _sign_in(client, person.second).status_code == 200
    one, two = _mine(client, person.header)
    assert set(one) == set(two) == {"id", "label", "created_at", "last_used_at"}
    assert (one["id"], one["label"], one["last_used_at"]) == (person.first_id, "My laptop", None)
    assert (two["id"], two["label"]) == (person.second_id, "My phone")
    assert datetime.fromisoformat(two["last_used_at"]) > datetime.fromisoformat(two["created_at"])
    assert len(_mine(client, other.header)) == 1
    _set(eng, "UPDATE operator_session SET issued_at = now() - interval '11 hours'")
    assert len(_mine(client, person.header)) == 2, "an old session may read"
    assert _remove(client, person.header, uuid.uuid4())[0] == 401, "and it may not remove"


def test_the_shared_key_gets_409_on_the_own_passkey_routes(client, eng, mail) -> None:
    """S10 and done-when 90. It is no person."""
    person = _two_passkeys(client, eng, mail)
    said = (409, {"detail": "the shared key is no person and has no passkeys"})
    assert _said(client.get(MINE, headers=KEY)) == said
    assert _remove(client, KEY, person.first_id) == said
    assert len(_mine(client, person.header)) == 2


# ── Route 8: remove one of mine ─────────────────────────────────────────────


def test_a_person_removes_one_passkey_while_one_stays(client, eng, mail) -> None:
    """Done-when 37. The sessions that this passkey made end, and no other one."""
    person, other = _two_passkeys(client, eng, mail), _set_up(client, eng, mail)
    mine = _bearer(_sign_in(client, person.second).json()["token"])
    again = _bearer(_sign_in(client, person.device).json()["token"])
    assert _remove(client, mine, person.first_id) == (200, {"removed": True})

    [passkey] = [p for p in _passkeys(eng) if str(p["id"]) == person.first_id]
    assert passkey["removed_at"] is not None and str(passkey["removed_by"]) == person.id
    assert [p["id"] for p in _mine(client, mine)] == [person.second_id]
    for ended in (person.header, again):  # the set-up made one, and a sign-in the other
        assert client.get("/operators", headers=ended).status_code == 401
    for stays in (mine, other.header):
        assert client.get("/operators", headers=stays).status_code == 200
    assert _said(_sign_in(client, person.device)) == NOT_ACCEPTED
    assert _sign_in(client, person.second).status_code == 200
    [record] = _records(eng, "operator.passkey_removed")
    assert record == {
        "action": "operator.passkey_removed", "actor": person.email, "actor_kind": "staff",
        "target_kind": "operator", "target_id": person.email,
        "detail": {"passkey_id": person.first_id, "label": "My laptop", "sessions_ended": 2}}
    # The device of the removed one comes back as no passkey, and a new one does.
    assert _said(_enrol(client, mine, person.device)) == NOT_ACCEPTED
    assert _enrol(client, mine, SoftKey()).status_code == 200


def test_the_session_of_the_removed_passkey_can_remove_it(client, eng, mail) -> None:
    """The answer is 200, and then that session is over."""
    person = _two_passkeys(client, eng, mail)
    assert _remove(client, person.header, person.first_id) == (200, {"removed": True})
    assert client.get(MINE, headers=person.header).status_code == 401


def test_the_last_passkey_stays(client, eng, mail) -> None:
    """T20. In a row, and with two connections at the same time."""
    person = _set_up(client, eng, mail)
    [only] = _mine(client, person.header)
    before = _one(eng, "SELECT count(*) FROM control_audit WHERE action LIKE 'operator.%'")
    status, body = _remove(client, person.header, only["id"])
    assert status == 409 and body["detail"].startswith("this is your last passkey")
    assert client.get("/operators", headers=person.header).status_code == 200
    assert _one(eng, "SELECT count(*) FROM control_audit WHERE action LIKE 'operator.%'") == before

    person = _two_passkeys(client, eng, mail)
    other = _bearer(_sign_in(client, person.second).json()["token"])
    with ThreadPoolExecutor(2) as pool, eng.connect() as conn:
        act = conn.begin()
        store.operator_by_id(conn, person.id, for_update=True)
        # Each session removes the passkey of the OTHER one, so both are good at first.
        racing = [pool.submit(_remove, client, person.header, person.second_id),
                  pool.submit(_remove, client, other, person.first_id)]
        time.sleep(0.5)
        assert not any(r.done() for r in racing), "route 8 did not wait for the staff row"
        act.commit()
        said = sorted(r.result(30)[0] for r in racing)
    assert said == [200, 401], "the first one ended the session of the second one"
    assert _one(eng, "SELECT count(*) FROM operator_passkey WHERE removed_at IS NULL "
                     "AND operator_id = CAST(:i AS UUID)", i=person.id) == 1


def test_two_removals_by_one_session_leave_one_passkey(client, eng, mail) -> None:
    """The session is of a third passkey, so only the count refuses the second call."""
    person = _set_up(client, eng, mail)
    _give_passkey(eng, person)
    first, second = (p["id"] for p in _mine(client, person.header))
    _set(eng, "UPDATE operator_session SET passkey_id = NULL")
    with ThreadPoolExecutor(2) as pool, eng.connect() as conn:
        act = conn.begin()
        store.operator_by_id(conn, person.id, for_update=True)
        racing = [pool.submit(_remove, client, person.header, i) for i in (first, second)]
        time.sleep(0.5)
        act.commit()
        assert sorted(r.result(30)[0] for r in racing) == [200, 409]
    assert len(_mine(client, person.header)) == 1


def test_a_passkey_of_nobody_of_another_person_or_a_removed_one_answers_404(
    client, eng, mail, statements,
) -> None:
    """One status, one body and the same statements. It shows no id of a person."""
    person, other = _two_passkeys(client, eng, mail), _two_passkeys(client, eng, mail)
    third = _give_passkey(eng, person)
    assert _remove(client, person.header, third)[0] == 200
    answers, runs = set(), set()
    for passkey_id in (uuid.uuid4(), other.first_id, third):
        statements.said = []
        answer = client.delete(f"{MINE}/{passkey_id}", headers=person.header)
        answers.add((answer.status_code, answer.content))
        runs.add(tuple(statements.said))
    assert answers == {(404, b'{"detail":"you have no such passkey"}')} and len(runs) == 1
    assert len(_mine(client, person.header)) == len(_mine(client, other.header)) == 2
    assert _said(client.delete(f"{MINE}/not-an-id", headers=person.header)) == NOT_VALID


def test_an_old_session_removes_no_passkey(client, eng, mail) -> None:
    """T22 and done-when 38. The session stays good for each other route."""
    person = _two_passkeys(client, eng, mail)
    _set(eng, "UPDATE operator_session SET issued_at = now() - interval '10 minutes 1 second'")
    assert _remove(client, person.header, person.second_id) == NOT_ACCEPTED
    assert len(_mine(client, person.header)) == 2
    assert _records(eng, "operator.passkey_removed") == []
    _set(eng, "UPDATE operator_session SET issued_at = now() - interval '9 minutes'")
    assert _remove(client, person.header, person.second_id)[0] == 200


def test_a_session_that_ends_during_the_wait_removes_no_passkey(client, eng, mail) -> None:
    """The door let the call in, and a sign-out came before the staff row was free."""
    person = _two_passkeys(client, eng, mail)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.operator_by_id(conn, person.id, for_update=True)
        racing = pool.submit(_remove, client, person.header, person.second_id)
        time.sleep(0.5)
        assert not racing.done(), "route 8 did not wait for the staff row"
        store.operator_sessions_revoke_all(conn, person.id)
        act.commit()
        assert racing.result(30) == NOT_ACCEPTED
    assert _one(eng, "SELECT count(*) FROM operator_passkey WHERE removed_at IS NULL") == 2


# ── Route 9: another admin resets a person ──────────────────────────────────


def _reset(client, by, person, **body):
    header = by if isinstance(by, dict) else by.header
    return client.post(f"/operators/{person.id}/passkeys/reset", headers=header,
                       json=body or {"reason": "a lost phone"})


def _open_rows(eng, person) -> dict[str, int]:
    """What still lets *person* in, in each table."""
    where = "operator_id = CAST(:i AS UUID) AND"
    return {table: _one(eng, f"SELECT count(*) FROM {table} WHERE {where} {live} IS NULL",
                        i=person.id)
            for table, live in (
                ("operator_session", "revoked_at"), ("operator_passkey", "removed_at"),
                ("operator_signin_code", "consumed_at"), ("operator_setup_ticket", "consumed_at"),
                ("operator_webauthn_challenge", "consumed_at"))}


NOTHING = dict.fromkeys(("operator_session", "operator_passkey", "operator_signin_code",
                         "operator_setup_ticket", "operator_webauthn_challenge"), 0)


def _with_each_way_in(client, eng, mail, **kw):
    """Two passkeys, two sessions, and an open code, ticket and challenge. No route
    makes all of them for one person, so some rows come from the store."""
    person = _two_passkeys(client, eng, mail, **kw)
    person.other = _bearer(_sign_in(client, person.second).json()["token"])
    person.late = SoftKey().create(_new_options(client, person.header))  # an open challenge
    with eng.begin() as conn:
        store.operator_ticket_insert(
            conn, operator_id=person.id, prefix=f"cc_setup_{uuid.uuid4().hex[:12]}",
            key_hash="h", life_s=600)
    operator_code.reset()
    _ask(client, person.email)
    assert _open_rows(eng, person) == {
        "operator_session": 2, "operator_passkey": 2, "operator_signin_code": 1,
        "operator_setup_ticket": 1, "operator_webauthn_challenge": 1}
    return person


def test_a_reset_ends_each_way_in_and_opens_the_window(client, eng, mail) -> None:
    """Done-when 34, and the record of §7."""
    admin = _set_up(client, eng, mail, role="admin")
    person, other = _with_each_way_in(client, eng, mail), _set_up(client, eng, mail)
    before = datetime.now(UTC)
    said = _reset(client, admin, person, reason="  the phone is lost ")
    assert said.status_code == 200, said.text
    body = said.json()
    assert set(body) == {"removed", "sessions_ended", "setup_open_until"}
    assert (body["removed"], body["sessions_ended"]) == (2, 2)

    assert _open_rows(eng, person) == NOTHING
    row = _row(eng, person.email)
    assert row["setup_open_until"] == datetime.fromisoformat(body["setup_open_until"])
    assert row["length"] == timedelta(hours=72) and row["setup_opened_at"] >= before
    assert row["status"] == "active"
    assert {str(p["removed_by"]) for p in _passkeys(eng) if p["removed_at"]} == {admin.id}
    [record] = _records(eng, "operator.passkey_reset")
    assert record == {
        "action": "operator.passkey_reset", "actor": admin.email, "actor_kind": "staff",
        "target_kind": "operator", "target_id": person.email,
        "detail": {"reason": "the phone is lost", "count": 2, "sessions_ended": 2}}
    for stays in (admin, other):
        assert client.get("/operators", headers=stays.header).status_code == 200


def test_a_reset_ends_each_session_of_the_person(client, eng, mail) -> None:
    """T19. The old passkeys sign nobody in, and each old session gets 401 on each
    route. The next code asks for a NEW passkey, and that one works."""
    admin, person = _set_up(client, eng, mail, role="admin"), _with_each_way_in(client, eng, mail)
    assert _reset(client, admin, person).status_code == 200
    for header in (person.header, person.other):
        for method, path in (("GET", "/operators"), ("GET", MINE),
                             ("DELETE", f"{MINE}/{person.first_id}"), ("POST", NEW_OPTIONS)):
            assert client.request(method, path, headers=header).status_code == 401, path
        said = client.post(NEW, headers=header, json={"credential": person.late})
        assert _said(said) == NOT_ACCEPTED
    for device in (person.device, person.second):
        assert _said(_sign_in(client, device)) == NOT_ACCEPTED

    _set(eng, "UPDATE operator_signin_code SET created_at = created_at - interval '61 minutes'")
    header = _ticket(client, mail, person)  # a code gives a ticket, and no session
    assert _open_rows(eng, person)["operator_session"] == 0
    assert _said(_enrol(client, header, person.device)) == NOT_ACCEPTED, "the old credential"
    device = SoftKey()
    assert _enrol(client, header, device).status_code == 200
    assert _sign_in(client, device).status_code == 200
    assert _open_rows(eng, person)["operator_passkey"] == 1


def test_a_code_of_before_the_reset_opens_nothing(client, eng, mail) -> None:
    admin, person = _set_up(client, eng, mail, role="admin"), _add(eng)
    header = _ticket(client, mail, person)
    options = _new_options(client, header)
    operator_code.reset()
    _ask(client, person.email)
    assert _reset(client, admin, person).json()["removed"] == 0, "no passkey is no refusal"
    assert _said(_try(client, person.email, mail.code(person.email))) == NOT_ACCEPTED
    said = client.post(NEW, headers=header, json={"credential": SoftKey().create(options)})
    assert _said(said) == NOT_ACCEPTED
    assert _passkeys(eng)[-1]["operator_id"] != uuid.UUID(person.id)


def test_a_reset_ends_a_code_that_names_only_the_address(client, eng, mail) -> None:
    """A code of before the staff row has no person id. The reset uses it up in the
    table too, and not only by the time of the new window."""
    admin, person, other = _set_up(client, eng, mail, role="admin"), _add(eng), _add(eng)
    for who in (person, other):
        _ask(client, who.email)
    _set(eng, "UPDATE operator_signin_code SET operator_id = NULL")
    still_open = "SELECT count(*) FROM operator_signin_code WHERE consumed_at IS NULL AND address_hash = :h"
    hashes = [operator_code.address_hash(who.email) for who in (person, other)]
    assert [_one(eng, still_open, h=h) for h in hashes] == [1, 1]
    assert _reset(client, admin, person).status_code == 200
    assert [_one(eng, still_open, h=h) for h in hashes] == [0, 1]


def test_a_reset_opens_a_closed_window_again(client, eng, mail) -> None:
    """§3.1 and §3.7: a person with no passkey, and a row of before the flip."""
    admin, person = _set_up(client, eng, mail, role="admin"), _add(eng)
    _set(eng, "UPDATE operator SET setup_open_until = NULL, setup_opened_at = NULL "
              "WHERE id = CAST(:i AS UUID)", i=person.id)
    _ask(client, person.email)
    assert [m for m in mail if m.to == person.email] == []
    assert _reset(client, admin, person).json() | {"setup_open_until": None} == {
        "removed": 0, "sessions_ended": 0, "setup_open_until": None}
    assert _enrol(client, _ticket(client, mail, person), SoftKey()).status_code == 200


def test_nobody_resets_the_own_passkeys(client, eng, mail) -> None:
    """T18 and done-when 36. Nothing changes."""
    admin = _set_up(client, eng, mail, role="admin")
    said = _reset(client, admin, admin)
    assert said.status_code == 409 and "own" in said.json()["detail"]
    assert client.get("/operators", headers=admin.header).status_code == 200
    assert _open_rows(eng, admin)["operator_passkey"] == 1
    assert _records(eng, "operator.passkey_reset") == []


#: The text of the shared type `Reason` (task of PR 5337).
NO_RECORD_KEEPS_IT = "a text here holds a sign that no record can keep"


@pytest.mark.parametrize(("body", "status", "detail"), [
    ({"reason": "  "}, 400, "give a reason"), ({"reason": None}, 400, "give a reason"),
    ({"reason": ""}, 400, "give a reason"), ({"other": 1}, 400, "give a reason"),
    ({"reason": "x" * 501}, 422, "the request is not valid"),
    ({"reason": 5}, 422, "the request is not valid"),
    ({"reason": "a\x00b"}, 422, NO_RECORD_KEEPS_IT),
])
def test_a_reset_needs_a_reason(client, eng, mail, body, status, detail) -> None:
    admin, person = _set_up(client, eng, mail, role="admin"), _set_up(client, eng, mail)
    assert _said(_reset(client, admin, person, **body)) == (status, {"detail": detail})
    assert _open_rows(eng, person)["operator_passkey"] == 1
    path = f"/operators/{person.id}/passkeys/reset"
    for raw in ("", "[]", '{"reason": "x"}'.ljust(16_385)):
        assert _said(_post(client, path, raw, **admin.header)) == NOT_VALID, raw[:20]
    lone = _post(client, path, '{"reason": "\\ud800"}', **admin.header)
    assert _said(lone) == (422, {"detail": NO_RECORD_KEEPS_IT})
    assert _said(client.post(path, headers=admin.header)) == NOT_VALID, "no body at all"
    assert client.get("/operators", headers=person.header).status_code == 200


def test_a_reset_of_an_unknown_or_an_inactive_person_writes_nothing(client, eng, mail) -> None:
    """Done-when 36."""
    admin = _set_up(client, eng, mail, role="admin")
    nobody = _add(eng)
    nobody.id = str(uuid.uuid4())
    assert _said(_reset(client, admin, nobody)) == (404, {"detail": "no such operator"})
    nobody.id = "not-an-id"
    assert _said(_reset(client, admin, nobody)) == NOT_VALID
    for status in ("suspended", "deactivated"):
        person = _add(eng, status=status)
        _give_passkey(eng, person)
        _set(eng, "UPDATE operator SET setup_open_until = NULL WHERE id = CAST(:i AS UUID)",
             i=person.id)
        assert _said(_reset(client, admin, person)) == (409, {
            "detail": f"this person is {status}. Reactivate the person first"})
        assert _open_rows(eng, person)["operator_passkey"] == 1
        assert _row(eng, person.email)["setup_open_until"] is None
    assert _records(eng, "operator.passkey_reset") == []


@pytest.mark.parametrize(("role", "status"), [
    ("viewer", 403), ("editor", 403), ("admin", 200)])
def test_the_role_of_a_reset_is_the_role_of_a_staff_write(client, eng, mail, role, status) -> None:
    """§4.3. Each role has its own passkeys, and only an admin resets another person."""
    by, person = _two_passkeys(client, eng, mail, role=role), _set_up(client, eng, mail)
    said = _reset(client, by, person)
    assert said.status_code == status
    if status == 403:
        assert said.json() == {"detail": "Forbidden"}
        assert _open_rows(eng, person)["operator_passkey"] == 1
        [refused] = _records(eng, "refused")
        assert refused["target_id"] == "POST /operators/{operator_id}/passkeys/reset"
    assert len(_mine(client, by.header)) == 2
    assert _remove(client, by.header, by.second_id)[0] == 200


def test_with_the_role_super_admin_on_only_a_super_admin_resets(
    client, eng, mail, monkeypatch,
) -> None:
    """The guards of task 7017, before the first write."""
    top = _set_up(client, eng, mail, role="super_admin")
    admin, person = _set_up(client, eng, mail, role="admin"), _set_up(client, eng, mail)
    # With the flag off, an admin still changes no row of a super admin.
    said = _reset(client, admin, top)
    assert said.status_code == 403 and "super admin" in said.json()["detail"]
    monkeypatch.setenv("OPERATOR_SUPER_ADMIN", "1")
    for by in (admin, KEY):
        for who in (person, top):
            assert _reset(client, by, who).status_code == 403
    assert _open_rows(eng, person)["operator_passkey"] == 1
    assert _open_rows(eng, top)["operator_passkey"] == 1
    assert _reset(client, top, person).status_code == 200
    assert _records(eng, "operator.passkey_reset")[0]["actor"] == top.email
    # With the flag off, the shared key resets a super admin too (§4.3).
    monkeypatch.delenv("OPERATOR_SUPER_ADMIN")
    assert _reset(client, KEY, top).status_code == 200
    assert _open_rows(eng, top)["operator_passkey"] == 0


def test_a_person_with_assigned_customers_resets_nobody(client, eng, mail, monkeypatch) -> None:
    """Task 7018. A reset is of the class of a staff write, and the own passkeys are
    of the class `self`."""
    monkeypatch.setenv("OPERATOR_CUSTOMER_SCOPE", "enforce")
    admin, person = _two_passkeys(client, eng, mail, role="admin"), _set_up(client, eng, mail)
    _set(eng, "UPDATE operator SET customer_scope = 'assigned' WHERE id = CAST(:i AS UUID)",
         i=admin.id)
    assert _reset(client, admin, person).status_code == 403
    assert len(_mine(client, admin.header)) == 2
    assert _remove(client, admin.header, admin.second_id)[0] == 200


def test_a_reset_with_the_shared_key_is_a_breakglass_record(client, eng, mail) -> None:
    """§3.7 and §4.3: each admin lost the device. Also the row of the ONLY admin."""
    admin = _set_up(client, eng, mail, role="admin")
    assert _reset(client, KEY, admin).status_code == 200
    [record] = _records(eng, "operator.passkey_reset")
    assert (record["actor"], record["actor_kind"], record["target_id"]) == (
        "breakglass", "breakglass", admin.email)
    [passkey] = _passkeys(eng)
    assert passkey["removed_at"] is not None and passkey["removed_by"] is None
    assert [r["target_id"] for r in _records(eng, "operator.breakglass")] == [
        "POST /operators/{operator_id}/passkeys/reset"]
    assert _enrol(client, _ticket(client, mail, admin), SoftKey()).status_code == 200


def test_the_reason_of_a_reset_keeps_no_key_and_no_address(client, eng, mail) -> None:
    admin, person = _set_up(client, eng, mail, role="admin"), _set_up(client, eng, mail)
    half = ("xY" * 22)[:43]
    said = _reset(client, admin, person, reason=f"a@staff.example gave cc_live_0123456789ab_{half}")
    assert said.status_code == 200
    [record] = _records(eng, "operator.passkey_reset")
    assert record["detail"]["reason"] == f"{ADDRESS_REMOVED} gave {KEY_REMOVED}"
    assert person.email not in said.text


def test_a_reset_that_fails_at_the_end_changes_nothing(client, eng, mail, caplog) -> None:
    """One transaction. The record is the last statement."""
    admin, person = _set_up(client, eng, mail, role="admin"), _with_each_way_in(client, eng, mail)
    before, row = _open_rows(eng, person), _row(eng, person.email)
    with _broken(eng, "control_audit"):
        assert _said(_reset(client, admin, person)) == BROKEN
        assert _remove(client, person.header, person.second_id) == BROKEN
    assert _open_rows(eng, person) == before and _row(eng, person.email) == row
    assert person.email not in caplog.text
    assert client.get("/operators", headers=person.header).status_code == 200


# ── The races of a reset ────────────────────────────────────────────────────


def test_a_sign_in_that_races_a_reset_gets_no_session(client, eng, mail) -> None:
    """T19 and done-when 35, with 2 connections. The reset holds the staff row."""
    person = _set_up(client, eng, mail)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.operator_by_id(conn, person.id, for_update=True)
        racing = pool.submit(_sign_in, client, person.device)
        time.sleep(0.5)
        assert not racing.done(), "route 6 did not wait for the staff row"
        store.operator_window_open(conn, person.id)
        assert store.operator_passkey_stop_all(
            conn, person.id, address_hash=None, removed_by=None) == (1, 1)
        act.commit()
        assert _said(racing.result(30)) == NOT_ACCEPTED
    assert _open_rows(eng, person) == NOTHING


def test_a_reset_that_waits_for_a_sign_in_ends_its_session(client, eng, mail) -> None:
    """The other order. The session is new to the reset."""
    admin, person = _set_up(client, eng, mail, role="admin"), _set_up(client, eng, mail)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.operator_lock_by_id(conn, person.id)
        waiting = pool.submit(_reset, client, admin, person)
        time.sleep(0.5)
        assert not waiting.done(), "the reset did not wait for the staff row"
        store.operator_session_insert(
            conn, operator_id=person.id, prefix="p", key_hash="h", auth_method="passkey",
            expires_at=datetime.now(UTC) + timedelta(hours=1), passkey_id=str(_passkeys(eng)[-1]["id"]))
        act.commit()
        assert waiting.result(30).json()["sessions_ended"] == 2
    assert _open_rows(eng, person) == NOTHING


def test_two_admins_who_reset_each_other_leave_one_with_a_passkey(client, eng, mail) -> None:
    """Both calls pass the door. The first one ends the session of the second one."""
    one, two = (_set_up(client, eng, mail, role="admin") for _ in range(2))
    with ThreadPoolExecutor(2) as pool, eng.connect() as conn:
        act = conn.begin()
        store.lock_staff_list(conn)
        racing = [pool.submit(_reset, client, one, two), pool.submit(_reset, client, two, one)]
        time.sleep(0.5)
        assert not any(r.done() for r in racing), "a reset did not wait for the staff list"
        act.commit()
        assert sorted(r.result(30).status_code for r in racing) == [200, 401]
    assert len(_records(eng, "operator.passkey_reset")) == 1
    assert _one(eng, "SELECT count(*) FROM operator_passkey WHERE removed_at IS NULL") == 1


def _wait_for_the_staff_list(conn, calls: int) -> None:
    """Return when *calls* calls stand in the queue of the lock that *conn* holds."""
    for _ in range(1000):
        if conn.execute(text(
            "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted "
            "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
        )).scalar_one() == calls:
            return
        time.sleep(0.01)
    raise AssertionError(f"{calls} calls did not wait for the staff list")


_WRITES = {
    "add": ("POST", "/operators", {"email": "new@staff.example", "role": "viewer"}),
    "role": ("PATCH", "/operators/{id}", {"role": "editor"}),
    "status": ("PATCH", "/operators/{id}", {"status": "deactivated"}),
    "scope": ("PATCH", "/operators/{id}/scope", {"customer_scope": "assigned"}),
    "named usage": ("PATCH", "/operators/{id}/named-usage", {"named_usage": True}),
    "reset": ("POST", "/operators/{id}/passkeys/reset", {"reason": "a lost phone"}),
}


@pytest.mark.parametrize("write", _WRITES)
def test_a_staff_write_reads_the_session_again_after_the_wait(
    client, eng, mail, monkeypatch, write,
) -> None:
    """The door let the call in. Then a reset of the caller committed first."""
    monkeypatch.setenv("OPERATOR_SUPER_ADMIN", "1")  # the scope route needs it
    who, other = _set_up(client, eng, mail, role="super_admin"), _set_up(client, eng, mail)
    method, path, body = _WRITES[write]
    path = path.format(id=other.id)

    def people():
        with eng.begin() as conn:
            return conn.execute(text(
                "SELECT email, role, status, customer_scope, named_usage FROM operator "
                "ORDER BY email")).all()

    before = people()
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.lock_staff_list(conn)
        waiting = pool.submit(client.request, method, path, headers=who.header, json=body)
        _wait_for_the_staff_list(conn, 1)
        store.operator_window_open(conn, who.id)
        store.operator_passkey_stop_all(conn, who.id, address_hash=None, removed_by=None)
        act.commit()
        assert _said(waiting.result(30)) == (401, {"detail": "Unauthorized"})
    # And a call that comes after the commit gets the same answer at the door.
    again = client.request(method, path, headers=who.header, json=body)
    assert _said(again) == (401, {"detail": "Unauthorized"})
    assert people() == before and _open_rows(eng, other)["operator_passkey"] == 1


@pytest.mark.parametrize("status", ["suspended", "deactivated"])
def test_a_staff_write_needs_an_active_writer(
    client, eng, mail, status,
) -> None:
    """A staff write needs an active writer."""
    who, other = _set_up(client, eng, mail, role="admin"), _set_up(client, eng, mail)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.lock_staff_list(conn)
        waiting = pool.submit(client.patch, f"/operators/{other.id}", headers=who.header,
                              json={"role": "editor"})
        _wait_for_the_staff_list(conn, 1)
        store.operator_set_status(conn, operator_id=who.id, status=status)
        act.commit()
        assert _said(waiting.result(30)) == (401, {"detail": "Unauthorized"})
    assert _one(eng, "SELECT role FROM operator WHERE id = CAST(:i AS UUID)", i=other.id) == "viewer"


def test_a_reset_and_a_deactivation_of_each_other_leave_one_admin(client, eng, mail) -> None:
    """200 rounds. One admin resets the other one, who deactivates the first one. The
    call that is first in the queue wins, and the other call gets 401."""
    one, two = _admin(eng), _admin(eng)
    seen = set()

    def ready(person) -> dict[str, str]:
        issued = operator_sessions.issue(now=datetime.now(UTC))
        with eng.begin() as conn:
            conn.execute(text("UPDATE operator SET status = 'active' WHERE id = CAST(:i AS UUID)"),
                         {"i": person.id})
            store.operator_passkey_stop_all(conn, person.id, address_hash=None, removed_by=None)
        passkey_id = _give_passkey(eng, person)
        with eng.begin() as conn:
            store.operator_session_insert(
                conn, operator_id=person.id, prefix=issued.prefix, key_hash=issued.key_hash,
                expires_at=issued.expires_at, auth_method="passkey", passkey_id=passkey_id)
        return _bearer(issued.token)

    with ThreadPoolExecutor(2) as pool:
        for n in range(200):
            first, second = ready(one), ready(two)
            calls = [
                lambda h=first: _reset(client, h, two),
                lambda h=second: client.patch(f"/operators/{one.id}", headers=h,
                                              json={"status": "deactivated"})]
            with eng.connect() as conn:
                act = conn.begin()
                store.lock_staff_list(conn)
                racing = {}
                for place, call in enumerate((n % 2, 1 - n % 2), start=1):
                    racing[call] = pool.submit(calls[call])
                    _wait_for_the_staff_list(conn, place)
                act.commit()
            said = racing[0].result(30).status_code, racing[1].result(30).status_code
            assert sorted(said) == [200, 401], (n, said)
            assert _one(eng, "SELECT count(*) FROM operator o WHERE o.status = 'active' AND EXISTS "
                             "(SELECT 1 FROM operator_passkey p WHERE p.operator_id = o.id "
                             "AND p.removed_at IS NULL)") == 1, n
            seen.add(said)
    assert seen == {(200, 401), (401, 200)}


def test_200_rounds_of_resets_removals_and_sign_ins_make_no_deadlock(client, eng, mail) -> None:
    """Postgres ends a deadlock after 1 second, and the call then answers 503. In each
    round four calls come at the same time for one person. A person has a passkey, or
    a reset removed them all."""
    admin, person = _admin(eng), _add(eng)
    with eng.begin() as conn:
        row = store.operator_user_handle(conn, person.id, new=b"h" * 32)
    seen: set[tuple[str, int]] = set()

    def round_() -> None:
        operator_code.reset()
        ids, headers = [_give_passkey(eng, person) for _ in range(2)], []
        for passkey_id in ids:
            issued = operator_sessions.issue(now=datetime.now(UTC))
            with eng.begin() as conn:
                store.operator_session_insert(
                    conn, operator_id=person.id, prefix=issued.prefix, key_hash=issued.key_hash,
                    expires_at=issued.expires_at, auth_method="passkey", passkey_id=passkey_id)
            headers.append(_bearer(issued.token))
        device, start = SoftKey(), _start(client)
        device.handle = row
        _set(eng, "UPDATE operator_passkey SET credential_id = :c, public_key = :k "
                  "WHERE id = CAST(:i AS UUID)", c=device.id, k=device.public_key(), i=ids[0])
        with eng.begin() as conn:
            resets = conn.execute(text("SELECT count(*) FROM control_audit WHERE action = "
                                       "'operator.passkey_reset'")).scalar_one()
        calls = [
            ("remove", lambda: _remove(client, headers[0], ids[1])[0]),
            ("remove", lambda: _remove(client, headers[1], ids[0])[0]),
            ("sign in", lambda: _sign_in(client, device, start).status_code)]
        with_reset = len(rounds) % 2 == 0
        if with_reset:
            calls.append(("reset", lambda: _reset(client, admin, person).status_code))
        got = [(name, pool.submit(call)) for name, call in calls]
        seen.update((name, f.result(30)) for name, f in got)
        live = _open_rows(eng, person)["operator_passkey"]
        assert live == (0 if with_reset else 1), (live, got)
        after = _one(eng, "SELECT count(*) FROM control_audit WHERE action = 'operator.passkey_reset'")
        assert after == resets + with_reset
        _set(eng, "UPDATE operator_passkey SET removed_at = COALESCE(removed_at, now())")
        rounds.append(1)

    rounds: list[int] = []
    with ThreadPoolExecutor(4) as pool:
        for _ in range(200):
            round_()
    assert {("remove", 200), ("remove", 401), ("sign in", 200), ("reset", 200)} <= seen
    assert seen <= {("remove", 200), ("remove", 401), ("remove", 404), ("remove", 409),
                    ("sign in", 200), ("sign in", 401), ("reset", 200)}


# ── R-8: a deactivation, and the way back ───────────────────────────────────


@pytest.mark.parametrize("word", ["on", "off"])
@pytest.mark.parametrize("status", ["suspended", "deactivated"])
def test_a_deactivated_person_has_no_code_no_ticket_and_no_passkey(
    client, eng, mail, monkeypatch, status, word,
) -> None:
    """T21, T36 and done-when 39. In one transaction, also with the setting off."""
    admin, person = _set_up(client, eng, mail, role="admin"), _with_each_way_in(client, eng, mail)
    _turn(monkeypatch, word)
    before, row = _open_rows(eng, person), _row(eng, person.email)
    url = f"/operators/{person.id}"
    with _broken(eng, "control_audit"), pytest.raises(Exception, match="control_audit"):
        client.patch(url, headers=admin.header, json={"status": status})
    assert _open_rows(eng, person) == before and _row(eng, person.email) == row

    said = client.patch(url, headers=admin.header, json={"status": status})
    assert _said(said) == (200, {"id": person.id, "sessions_revoked": 2})
    assert _open_rows(eng, person) == NOTHING
    assert _row(eng, person.email)["setup_open_until"] is None
    assert {str(p["removed_by"]) for p in _passkeys(eng) if p["removed_at"]} == {admin.id}
    [record] = _records(eng, "operator.update")
    assert (record["detail"]["sessions_revoked"], record["detail"]["passkeys_removed"]) == (2, 2)
    _turn(monkeypatch, "on")
    assert client.get("/operators", headers=person.other).status_code == 401
    assert _said(_sign_in(client, person.device)) == NOT_ACCEPTED


def test_a_reactivated_person_starts_again_with_a_new_passkey(client, eng, mail) -> None:
    """Done-whens 40 and 112. The old passkey signs nobody in."""
    admin, person = _set_up(client, eng, mail, role="admin"), _set_up(client, eng, mail)
    url = f"/operators/{person.id}"
    for status in ("deactivated", "active"):
        assert client.patch(url, headers=admin.header, json={"status": status}).status_code == 200
    assert _row(eng, person.email)["length"] == timedelta(hours=72)
    assert _said(_sign_in(client, person.device)) == NOT_ACCEPTED
    assert client.get("/operators", headers=person.header).status_code == 401
    device = SoftKey()
    assert _enrol(client, _ticket(client, mail, person), device).status_code == 200
    assert _sign_in(client, device).status_code == 200


def test_a_reactivation_ends_what_came_during_the_deactivation(client, eng, mail) -> None:
    """Done-when 112. A row of before this slice can hold a live passkey, and a call
    in flight can leave a session. A second PATCH to `active` ends nothing."""
    admin, person = _set_up(client, eng, mail, role="admin"), _with_each_way_in(client, eng, mail)
    url = f"/operators/{person.id}"
    _set(eng, "UPDATE operator SET status = 'deactivated' WHERE id = CAST(:i AS UUID)", i=person.id)
    said = client.patch(url, headers=admin.header, json={"status": "active"})
    assert _said(said) == (200, {"id": person.id, "sessions_revoked": 2})
    assert _open_rows(eng, person) == NOTHING
    for header in (person.header, person.other):
        assert client.get("/operators", headers=header).status_code == 401

    assert _enrol(client, _ticket_after_an_hour(client, eng, mail, person), SoftKey()
                  ).status_code == 200
    opened = _row(eng, person.email)
    assert client.patch(url, headers=admin.header, json={"status": "active"}).json() == {
        "id": person.id, "sessions_revoked": 0}
    assert _row(eng, person.email) == opened and opened["setup_open_until"] is None
    assert _open_rows(eng, person) | {"operator_webauthn_challenge": 0} == NOTHING | {
        "operator_session": 1, "operator_passkey": 1}


def _ticket_after_an_hour(client, eng, mail, person) -> dict[str, str]:
    """A ticket, when the person used some of the 3 sends of the hour before."""
    _set(eng, "UPDATE operator_signin_code SET created_at = created_at - interval '61 minutes'")
    return _ticket(client, mail, person)


# ── The rescue script ───────────────────────────────────────────────────────


def _rescue(client, email: str, *, typed: str | None = None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    client.headers.update(KEY)
    code = operator_rescue.main(
        ["reset-passkeys", "--email", email, "--reason", "each admin lost the phone"],
        client=client, ask=lambda _q: email if typed is None else typed, out=out, err=err)
    client.headers.pop("Authorization")
    return code, out.getvalue(), err.getvalue()


def test_the_rescue_script_resets_the_passkeys_of_one_person(client, eng, mail) -> None:
    """Done-when 42."""
    admin, other = (_set_up(client, eng, mail, role="admin") for _ in range(2))
    code, out, err = _rescue(client, admin.email)
    assert code == 0, err
    assert f"{admin.email} is active, with the role admin. 1 passkeys removed" in out
    assert "A code by mail works until" in out and "each admin lost the phone" in out
    [record] = _records(eng, "operator.passkey_reset")
    assert (record["actor_kind"], record["target_id"]) == ("breakglass", admin.email)
    assert record["detail"]["reason"] == "each admin lost the phone"
    assert _open_rows(eng, admin) == NOTHING
    assert _open_rows(eng, other)["operator_passkey"] == 1


def test_the_rescue_reset_refuses_before_any_write(client, eng, mail, monkeypatch) -> None:
    person, gone = _set_up(client, eng, mail), _add(eng, status="deactivated")
    for email, typed, words in (
        (person.email, "another@staff.example", "do not match"),
        ("nobody@staff.example", None, "is not on the staff list"),
        (gone.email, None, "Use `reactivate` first"),
    ):
        code, _, err = _rescue(client, email, typed=typed)
        assert code == 2 and err.startswith("refused:") and words in err
    _turn(monkeypatch, "off")
    code, _, err = _rescue(client, person.email)
    assert code == 2 and "404" in err
    assert _open_rows(eng, person)["operator_passkey"] == 1


def test_the_rescue_reset_reads_its_result_back(client, eng, mail, monkeypatch) -> None:
    """A 200 with no answer of a reset, and a person who still has a session."""
    person = _set_up(client, eng, mail)
    real = client.request

    def request(method, path, **kw):
        answer = real(method, path, **kw)
        if method == "POST":
            return real("GET", "/operators", **kw) if fault == "a list" else answer
        for row in answer.json()["operators"]:
            row["live_sessions"] = 1
        return type(answer)(200, json={"operators": [row | {"live_sessions": 1}
                                                     for row in answer.json()["operators"]]})

    monkeypatch.setattr(client, "request", request)
    for fault, want, words in (("a list", 3, "accepted, and the read-back failed"),
                               ("a session", 2, "still has a session")):
        code, out, err = _rescue(client, person.email)
        assert code == want and words in err and "done:" not in out, fault


# ── "Changed by" (task 6973), and the records ───────────────────────────────


def _changed_by(client, header, person) -> str | None:
    said = client.get("/activity/last", headers=header,
                      params={"target": f"operator:{person.email}"}).json()["last"]
    return said[0]["actor"] if said else None


def test_a_passkey_of_a_person_does_not_hide_who_changed_the_row(client, eng, mail) -> None:
    """The person adds and removes one after the admin changed the role."""
    admin, other = (_set_up(client, eng, mail, role="admin") for _ in range(2))
    person = _set_up(client, eng, mail)
    assert _changed_by(client, admin.header, person) is None
    assert client.patch(f"/operators/{person.id}", headers=admin.header,
                        json={"role": "editor"}).status_code == 200
    made = _enrol(client, person.header, SoftKey()).json()["passkey"]["id"]
    assert _changed_by(client, admin.header, person) == admin.email
    assert _remove(client, person.header, made)[0] == 200
    assert _changed_by(client, admin.header, person) == admin.email
    assert _reset(client, other, person).status_code == 200
    assert _changed_by(client, admin.header, person) == other.email


def test_the_records_of_a_removal_and_a_reset_hold_no_secret(client, eng, mail, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    admin, person = _set_up(client, eng, mail, role="admin"), _two_passkeys(client, eng, mail)
    header = _bearer(_sign_in(client, person.second).json()["token"])
    assert _remove(client, header, person.first_id)[0] == 200
    assert _reset(client, admin, person).status_code == 200
    kept = json.dumps(_records(eng), default=str) + caplog.text
    for secret in (header, person.header, admin.header):
        assert secret["Authorization"].split("_", 3)[3] not in kept
    for passkey in _passkeys(eng):
        for value in (passkey["public_key"], passkey["credential_id"]):
            assert bytes(value).hex() not in kept
    assert person.email not in "\n".join(
        r.getMessage() for r in caplog.records if r.name.startswith("platform."))


def test_the_acts_of_this_slice_take_their_locks_in_one_order(client, eng, mail, statements) -> None:
    """T44, for routes 8 and 9 and for the PATCH. The staff list comes first."""
    admin, person = _set_up(client, eng, mail, role="admin"), _with_each_way_in(client, eng, mail)

    def act(call, *, staff_list: bool) -> list[str]:
        statements.said = []
        assert call().status_code == 200
        runs, one = [], []
        for said in statements.said:
            if said == "COMMIT":
                runs.append(one)
                one = []
            else:
                one.append(said)
        [run] = [r for r in runs if any("INSERT INTO control_audit" in s for s in r)]
        assert ("pg_advisory_xact_lock" in run[0]) is staff_list
        assert "INSERT INTO control_audit" in run[-1], "the record is the last write"
        found = _locked(run)
        assert found == sorted(found, key=_ORDER.index), run
        return found

    url = f"/operators/{person.id}"
    assert act(lambda: client.delete(f"{MINE}/{person.second_id}", headers=person.header),
               staff_list=False) == _ORDER[:3]
    assert act(lambda: _reset(client, admin, person), staff_list=True) == _ORDER
    for status in ("suspended", "active"):
        assert act(lambda s=status: client.patch(url, headers=admin.header, json={"status": s}),
                   staff_list=True) == _ORDER


# ── The rows, the migration and the routes ──────────────────────────────────


def test_a_request_removes_old_challenges(client, eng, clock, monkeypatch) -> None:
    """After 24 hours, at most one time in 5 minutes, and at most 3 rows here."""
    monkeypatch.setattr(operator_code, "_SWEEP_ROWS", 3)
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO operator_webauthn_challenge (purpose, flow_hash, challenge, expires_at, "
            "created_at) SELECT 'signin', n::text, 'c', now(), now() - make_interval(hours => n) "
            "FROM generate_series(22, 29) n"))

    def left() -> int:
        return _one(eng, "SELECT count(*) FROM operator_webauthn_challenge WHERE challenge = 'c'")

    client.post(OPTIONS)
    assert left() == 5  # 29, 28 and 27 hours went first
    clock[0] += 299
    client.post(OPTIONS)
    assert left() == 5
    clock[0] += 1
    client.post(OPTIONS)
    assert left() == 2 and _one(
        eng, "SELECT max(flow_hash) FROM operator_webauthn_challenge WHERE challenge = 'c'") == "23"


def test_the_migration_runs_two_times_and_the_old_statements_still_work(_scratch_db, eng) -> None:
    """R6 and done-when 33. The statements of the release before name no new column."""
    [path] = [p for p in ladder() if p.endswith("_operator_passkey.sql")]
    person = _add(eng)
    with eng.begin() as conn:
        with open(path, encoding="utf-8") as f:
            sql = f.read()
        kept = []
        for _ in range(2):
            conn.exec_driver_sql(sql)
            kept.append(conn.execute(text(
                "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) "
                "FROM pg_constraint WHERE conrelid = ANY(CAST(:t AS regclass[])) ORDER BY 1, 2"),
                {"t": ["operator", "operator_session", "operator_passkey",
                       "operator_webauthn_challenge"]}).all())
        assert kept[0] == kept[1], "the second run made one more constraint"
        assert {r[0] for r in kept[0]} == {
            "operator", "operator_session", "operator_passkey", "operator_webauthn_challenge"}
        conn.execute(text(
            "INSERT INTO operator_session (operator_id, prefix, key_hash, expires_at, ip, user_agent) "
            "VALUES (CAST(:o AS UUID), 'p', 'h', now(), NULL, NULL)"), {"o": person.id})
        assert conn.execute(text("SELECT auth_method FROM operator_session")).scalar() is None
        for wrong, check in (
            ("UPDATE operator_session SET auth_method = 'google'", "auth_method_check"),
            ("INSERT INTO operator_webauthn_challenge (purpose, flow_hash, challenge, expires_at) "
             "VALUES ('register', 'f', 'c', now())", "person_check"),
            ("INSERT INTO operator_webauthn_challenge (purpose, flow_hash, challenge, expires_at) "
             "VALUES ('other', 'f', 'c', now())", "purpose_check"),
        ):
            with pytest.raises(Exception, match=check), conn.begin_nested():
                conn.execute(text(wrong))


def test_the_write_of_the_user_handle_does_not_wait_for_a_child_row(eng) -> None:
    """A UNIQUE index on the column would make it a key, and the write would then
    wait for each session that is new."""
    person = _add(eng)
    with eng.connect() as one, eng.connect() as two:
        held = one.begin()
        store.operator_session_insert(one, operator_id=person.id, prefix="p", key_hash="h",
                                      expires_at=datetime.now(UTC))
        with two.begin():
            two.execute(text("SET LOCAL lock_timeout = '300ms'"))
            assert store.operator_user_handle(two, person.id, new=b"h" * 32) == b"h" * 32
            assert store.operator_user_handle(two, person.id, new=b"other") == b"h" * 32
        held.rollback()


def test_the_new_routes_stand_before_the_path_parameter(client) -> None:
    order = [r.path for r in client.app.routes if getattr(r, "path", "").startswith("/operators")]
    ours = [*ROUTES, MINE, f"{MINE}/{{passkey_id}}", "/operators/{operator_id}/passkeys/reset"]
    assert max(order.index(p) for p in ours) < order.index("/operators/{operator_id}")


def test_with_the_setting_off_no_route_answers_and_no_row_comes(client, eng, mail, monkeypatch) -> None:
    person = _set_up(client, eng, mail)
    start = _start(client)
    _turn(monkeypatch, "off")
    before = _one(eng, "SELECT count(*) FROM operator_webauthn_challenge")
    for path in ROUTES:
        assert _said(client.post(path, headers=person.header, json={})) == (404, {"detail": "Not Found"})
    assert _sign_in_off(client, person, start) == 404
    nothing = (404, {"detail": "Not Found"})
    assert _said(client.get(MINE, headers=person.header)) == nothing
    assert _remove(client, person.header, _passkeys(eng)[0]["id"]) == nothing
    assert _said(_reset(client, KEY, person)) == nothing
    assert _open_rows(eng, person)["operator_passkey"] == 1
    assert _one(eng, "SELECT count(*) FROM operator_webauthn_challenge") == before


def _sign_in_off(client: TestClient, person, start: dict) -> int:
    said = {"flow": start["flow"], "credential": person.device.get(start["options"])}
    return client.post(SIGN_IN, json=said).status_code


def test_ci_runs_this_suite() -> None:
    assert "tests/unit/test_operator_passkey_r8.py" in r8_lists.must_run()
