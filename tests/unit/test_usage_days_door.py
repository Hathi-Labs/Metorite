"""The shape of the two usage doors of the Console, with no database. USG-3 (task 7036).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §3, §4.3 and §5.3. What
the doors write is in ``test_usage_days_r8.py``.

The failure modes:

  1. **A field or a key outside the closed list gets in.** It could hold text of
     a customer.
  2. **An answer repeats a refused value**, such as an address.
  3. **The operator arm opens a door of a box.**
"""
from __future__ import annotations

import uuid
from datetime import date

import pytest

pytest.importorskip("fastapi")
from customer_console import auth, main, usage_days, usage_keys
from customer_console.operator_roles import MATRIX
from fastapi.testclient import TestClient

DAYS, FORGET = "/registry/usage/days", "/registry/usage/forget"
SECRET = "ada@secret.example"
APP = str(uuid.uuid4())


@pytest.fixture
def client(monkeypatch):
    """The key check is replaced, and a call that reaches the database fails."""
    def no_database():
        raise AssertionError("a refused body reached the database")

    monkeypatch.setenv("OPERATOR_USAGE", "1")
    monkeypatch.setattr(main, "get_engine", no_database)
    box = auth.DeploymentCaller(
        deployment_id=str(uuid.uuid4()), key_prefix="cc_depl_x", capabilities=frozenset({"serve"}))
    main.app.dependency_overrides[auth._serve_read_dependency] = lambda: box
    yield TestClient(main.app)
    del main.app.dependency_overrides[auth._serve_read_dependency]


def row(**more):
    return {"kind": "module", "key": "crm", "app_id": None, "count": 1, "minutes": 5, **more}


def person(*rows, **more):
    return {"email": SECRET, "department": None, "role": "unknown", "rows": list(rows), **more}


def body(*people, **more):
    return {"org_slug": "acme", "day": date.today().isoformat(), "people": list(people), **more}


#: ⚠️ Each refused value holds ``leak``, so one scan finds an echo.
BAD_DAYS = {
    "a field of the body": body(person(row()), leak_field="leak"),
    "a field of a person": body(person(row(), leak_name="leak")),
    "a field of a row": body(person(row(leak_title="leak"))),
    "the day on the row": body(person(row(day="2026-12-01"))),
    "an unknown module": body(person(row(key="leak"))),
    "an act as a module": body(person(row(key="app_made"))),
    "a module as an act": body(person(row(kind="act", minutes=0))),
    "an unknown kind": body(person(row(kind="leak"))),
    "minutes on an act": body(person(row(kind="act", key="app_made", minutes=1))),
    "an app id on a module": body(person(row(app_id=APP))),
    "an app id that is no uuid": body(person(row(key="custom-app", app_id="leak"))),
    "a count under 0": body(person(row(count=-1))),
    "a count over the column": body(person(row(count=2**31))),
    "too many minutes": body(person(row(minutes=1441))),
    "the same row twice": body(person(row(), row())),
    "a department before USG-4": body(person(row(), department="leak")),
    "a role before USG-4": body(person(row(), role="owner")),
    "no rows": body({"email": SECRET, "department": None, "role": "unknown"}),
    "a day that is no day": body(person(row()), day="leak"),
    "an address with a null byte": body(person(row(), email="leak\x00@x.example")),
    "an address with half a letter": body(person(row(), email="leak\ud800@x.example")),
    "a slug with a null byte": body(person(row()), org_slug="leak\x00"),
    "501 people": body(*[person(row())] * 501),
}
BAD_FORGET = {
    "a field of the body": {"org_slug": "acme", "emails": [SECRET], "leak": "leak"},
    "101 addresses": {"org_slug": "acme", "emails": [SECRET] * 101},
    "an address that is no text": {"org_slug": "acme", "emails": [{"leak": SECRET}]},
    "an address with a null byte": {"org_slug": "acme", "emails": ["leak\x00"]},
    "no slug": {"emails": [SECRET]},
}


@pytest.mark.parametrize("path, sent", [
    *[pytest.param(DAYS, b, id=f"days: {n}") for n, b in BAD_DAYS.items()],
    *[pytest.param(FORGET, b, id=f"forget: {n}") for n, b in BAD_FORGET.items()],
])
def test_a_refused_body_gets_422_with_no_value_of_it(client, caplog, path, sent):
    import json

    r = client.post(path, content=json.dumps(sent), headers={"Content-Type": "application/json"})
    assert r.status_code == 422, r.text
    assert all(set(e) == {"type", "loc"} for e in r.json()["detail"])
    for text in (r.text, caplog.text):
        assert "leak" not in text and SECRET not in text


@pytest.mark.parametrize("path", [DAYS, FORGET])
@pytest.mark.parametrize("raw", [b"{leak", b"\xff\xfeleak", b"[" * 100_000, b"", b'"leak"'])
def test_bytes_that_are_no_body_get_422_with_no_value_of_them(client, path, raw):
    r = client.post(path, content=raw, headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "leak" not in r.text


def test_each_field_of_a_person_and_a_row_is_in_the_spec():
    assert set(usage_days.UsageDaysRequest.model_fields) == {"org_slug", "day", "people"}
    assert set(usage_days.UsagePerson.model_fields) == {"email", "department", "role", "rows"}
    assert set(usage_days.UsageRow.model_fields) == {"kind", "key", "app_id", "count", "minutes"}
    assert set(usage_days.UsageForgetRequest.model_fields) == {"org_slug", "emails"}


def test_each_legal_key_is_taken():
    for key in usage_keys.MODULE_KEYS:
        usage_days.UsageRow(**row(key=key))
    for key in usage_keys.ACT_KEYS:
        usage_days.UsageRow(**row(kind="act", key=key, minutes=0))
    for key in usage_keys.APP_ID_KEYS:
        kind = "act" if key in usage_keys.ACT_KEYS else "module"
        usage_days.UsageRow(**row(kind=kind, key=key, minutes=0, app_id=APP))


@pytest.mark.parametrize("path, sent", [(DAYS, body()), (FORGET, {"org_slug": "acme", "emails": []})])
def test_the_operator_arm_is_refused(client, monkeypatch, path, sent):
    """The shared key passes the role table, so the door refuses it by itself. A
    signed-in person has no row there, and no row is a 403."""
    monkeypatch.setitem(main.app.dependency_overrides, auth._serve_read_dependency, lambda: None)
    r = client.post(path, json=sent)
    assert (r.status_code, r.json()) == (403, {"detail": "only a box may call this door"})
    assert ("POST", path) not in MATRIX


def test_a_fault_gives_503_and_no_address(client, monkeypatch, caplog):
    def broken():
        raise RuntimeError(f"[parameters: {{'emails': ['{SECRET}']}}]")

    monkeypatch.setattr(main, "get_engine", broken)
    for path, sent in ((DAYS, body(person(row()))), (FORGET, {"org_slug": "acme", "emails": [SECRET]})):
        r = client.post(path, json=sent)
        assert (r.status_code, r.json()) == (503, {"detail": "the usage record failed"})
        assert "RuntimeError" in caplog.text
        assert SECRET not in caplog.text + r.text and "acme" not in caplog.text


def test_the_two_copies_of_the_keys_are_equal():
    """The Console imports no tenant code, so it holds a copy (spec §4.1)."""
    box = pytest.importorskip("acb_common.usage_keys", reason="USG-2 is not in this tree")
    for name in ("MODULE_KEYS", "ACT_KEYS", "APP_ID_KEYS", "ROLE_LABELS"):
        assert getattr(usage_keys, name) == getattr(box, name), name
    assert usage_keys.CUSTOM_APP == box.CUSTOM_APP
