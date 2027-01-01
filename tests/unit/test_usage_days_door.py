"""The shape of the two usage doors of the Console, with no database. USG-3 (task 7036).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §3, §4.3 and §5.3. What
the doors write is in ``test_usage_days_r8.py``.

The failure modes:

  1. **A field or a key outside the closed list gets in.** It could hold text of
     a customer.
  2. **An answer repeats a refused value**, such as an address.
  3. **The operator arm opens a door of a box.**
  4. **A large body stops each other call of the process**, AI answers too.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import re
import time
import uuid
from datetime import date
from pathlib import Path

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
    # With monkeypatch, because two tests set the same key again. A plain delete
    # here runs before their undo, and the undo then puts this box back for good.
    monkeypatch.setitem(main.app.dependency_overrides, auth._serve_read_dependency, lambda: box)
    return TestClient(main.app)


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
    "a day that is not measured, with a person": body(person(row()), not_measured=True),
    "a mark that is no true or false": body(not_measured="leak"),
    "a day that is no day": body(person(row()), day="leak"),
    "an address that is no text": body(person(row(), email=["leak"])),
    "501 people": body(*[person(row())] * 501),
    "too many rows of one person": body(person(*[
        row(key="custom-app", app_id=str(uuid.UUID(int=i))) for i in range(usage_days.MAX_ROWS + 1)])),
}
BAD_FORGET = {
    "a field of the body": {"org_slug": "acme", "emails": [SECRET], "leak": "leak"},
    "101 addresses": {"org_slug": "acme", "emails": [SECRET] * 101},
    "an address that is no text": {"org_slug": "acme", "emails": [{"leak": SECRET}]},
    "no slug": {"emails": [SECRET]},
}


@pytest.mark.parametrize("path, sent", [
    *[pytest.param(DAYS, b, id=f"days: {n}") for n, b in BAD_DAYS.items()],
    *[pytest.param(FORGET, b, id=f"forget: {n}") for n, b in BAD_FORGET.items()],
])
def test_a_refused_body_gets_422_with_no_value_of_it(client, caplog, path, sent):
    r = client.post(path, content=json.dumps(sent), headers={"Content-Type": "application/json"})
    assert r.status_code == 422, r.text
    assert all(set(e) == {"type", "loc"} for e in r.json()["detail"])
    for text in (r.text, caplog.text):
        assert "leak" not in text and SECRET not in text


def test_very_many_errors_give_one(client):
    r = client.post(FORGET, json={"org_slug": "acme", "emails": [1] * 100})
    assert (r.status_code, r.json()) == (
        422, {"detail": [{"type": "too_many_errors", "loc": ["body"]}]})


@pytest.mark.parametrize("path", [DAYS, FORGET])
@pytest.mark.parametrize("raw", [b"{leak", b"\xff\xfeleak", b"[" * 100_000, b"", b'"leak"', b"9" * 5000])
def test_bytes_that_are_no_body_get_422_with_no_value_of_them(client, path, raw):
    r = client.post(path, content=raw, headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "leak" not in r.text


# ── The size of a body ─────────────────────────────────────────────────────


@pytest.fixture
def never_parsed(monkeypatch):
    def parse(*_a):
        raise AssertionError("the body was parsed")

    monkeypatch.setattr(usage_days, "_parse", parse)


def _call(path: str, chunks, headers=()) -> tuple[int, int, bytes]:
    """The status, the chunks that the door took before its answer, and the answer.
    The test client of Starlette joins the chunks first, so this one talks ASGI."""
    taken, before, sent = 0, 0, []

    async def receive():
        nonlocal taken
        taken += 1
        return {"type": "http.request", "body": next(chunks), "more_body": True}

    async def send(message):
        nonlocal before
        before = before if sent else taken
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
             "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
             "scheme": "http", "server": ("t", 80), "client": ("t", 1),
             "headers": [(b"content-type", b"application/json"), *headers]}
    asyncio.run(main.app(scope, receive, send))
    return sent[0]["status"], before, b"".join(m.get("body", b"") for m in sent)


def _too_long():
    """Chunks of 1 MiB. ⚠️ It ends, so a door with no limit cannot fill the memory."""
    yield from [b" " * 2**20] * 30
    raise AssertionError("the door read far more than the limit")


def test_a_body_over_the_limit_stops_while_it_arrives(client, never_parsed):
    status, taken, answer = _call(DAYS, _too_long())
    assert status == 422 and taken == usage_days.MAX_BODY // 2**20 + 1
    assert json.loads(answer)["detail"] == [{"type": "too_long", "loc": ["body"]}]


def test_a_length_over_the_limit_is_refused_before_a_byte(client, never_parsed):
    length = str(usage_days.MAX_BODY + 1).encode()
    status, taken, _ = _call(DAYS, _too_long(), [(b"content-length", length)])
    assert (status, taken) == (422, 0)


def test_a_forget_is_small_and_has_the_default_limit(client, never_parsed):
    """100 addresses of 320 characters are 33 KB."""
    from customer_console.body_limit import DEFAULT_BYTES

    status, taken, _ = _call(FORGET, itertools.repeat(b" " * 2**20))
    assert status == 413 and taken == DEFAULT_BYTES // 2**20 + 1


def test_the_largest_push_passes_each_limit_of_a_body(client, monkeypatch):
    """The bytes and the values of ``body_limit``. It reaches the database."""
    raw = largest()
    monkeypatch.setattr(main, "get_engine", lambda: (_ for _ in ()).throw(OSError("reached")))
    r = client.post(DAYS, content=raw, headers={"Content-Type": "application/json"})
    assert (r.status_code, r.json()["detail"]) == (503, "the usage record failed")


@pytest.mark.parametrize("path", [DAYS, FORGET])
def test_the_key_comes_before_the_body(client, never_parsed, monkeypatch, path):
    from fastapi import HTTPException

    def refuse():
        raise HTTPException(status_code=401, detail="no")

    for arm, code in ((lambda: None, 403), (refuse, 401)):
        monkeypatch.setitem(main.app.dependency_overrides, auth._serve_read_dependency, arm)
        assert _call(path, _too_long())[:2] == (code, 0)


def largest() -> bytes:
    """The largest legal push: 500 people, and rows of apps up to the limit."""
    n = 500
    rows = [row(key="custom-app", app_id=str(uuid.UUID(int=i))) for i in range(usage_days.MAX_ROWS)]
    size = len(json.dumps(rows[0], separators=(",", ":"))) + 1
    each = min(len(rows), (usage_days.MAX_BODY - n * 120) // (n * size))
    raw = json.dumps(body(*[person(*rows[:each])] * n), separators=(",", ":")).encode()
    assert usage_days.MAX_BODY * 0.95 < len(raw) <= usage_days.MAX_BODY
    return raw


async def longest_wait(work) -> float:
    """The longest time that another async call of the loop waits during *work*."""
    worst, over = 0.0, False

    async def other():
        nonlocal worst
        while not over:
            before = time.perf_counter()
            await asyncio.sleep(0.001)
            worst = max(worst, time.perf_counter() - before - 0.001)

    beside = asyncio.create_task(other())
    await asyncio.sleep(0.02)
    await work
    over = True
    await beside
    return worst


def test_the_parse_of_the_largest_push_stops_no_other_call():
    """⚠️ The best of 3, because a busy machine adds a wait of its own."""
    raw = largest()
    waits = [asyncio.run(longest_wait(usage_days.parse_in_thread(usage_days.UsageDaysRequest, raw)))
             for _ in range(3)]
    print("the wait of another call, in ms:", [round(w * 1000) for w in waits])
    assert min(waits) < 0.1, waits


@pytest.mark.parametrize("where", ["body", "person", "row"])
def test_a_body_of_unknown_fields_stops_no_other_call(where):
    """It needs the key of a box. Each unknown field gave an error of its own, and
    800,000 of them stopped the loop for 4.9 s."""
    from fastapi.exceptions import RequestValidationError

    many = {f"f{i}": 1 for i in range(700_000)}
    raw = json.dumps({"body": body(**many), "person": body(person(**many)),
                      "row": body(person(row(**many)))}[where]).encode()
    assert usage_days.MAX_BODY * 0.7 < len(raw) <= usage_days.MAX_BODY

    async def work():
        with pytest.raises(RequestValidationError) as refused:
            await usage_days.parse_in_thread(usage_days.UsageDaysRequest, raw)
        assert len(refused.value.errors()) == 1

    waits = [asyncio.run(longest_wait(work())) for _ in range(3)]
    print("the wait of another call, in ms:", [round(w * 1000) for w in waits])
    assert min(waits) < 1.5, waits


def test_nothing_deletes_the_row_of_a_customer():
    """The four tables have no foreign key to ``organization`` (051). ⚠️ New code
    that deletes or moves a customer must delete their rows too."""
    root = Path(main.__file__).parents[4]
    files = [*(root / "apps/services/customer_console/customer_console").glob("*.py"),
             *(root / "infra/customer_console").glob("*.sql")]
    found = [f.name for f in files
             if re.search(r"(DELETE\s+FROM|TRUNCATE(\s+TABLE)?)\s+organization\b", f.read_text("utf-8"), re.I)]
    assert len(files) > 60 and not found


def test_each_field_of_a_person_and_a_row_is_in_the_spec():
    assert set(usage_days.UsageDaysRequest.model_fields) == {"org_slug", "day", "people", "not_measured"}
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
