"""The role ``super_admin`` of the operator registry — OPC-ID-9a, task 7017.

Spec: ``project-docs/specs/operator_signin_and_record.md`` §11.3. Decision D277.

R8: each rule runs on a real Postgres, in a database that this module makes and
drops. The guards COUNT the staff, so a row of another suite would change them.

The two-connection tests hold the lock of the staff list first. So both calls
pass the sign-in check, and both wait. Then the lock opens and they race.
"""
from __future__ import annotations

import logging
import os
import pathlib
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import apply_ladder, ladder

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

FLAG = "OPERATOR_SUPER_ADMIN"
SHARED = "test-operator-token"
TENANT = "11111111-2222-3333-4444-555555555555"
HANG_S = 20.0


@pytest.fixture(scope="module")
def _scratch_db():
    from customer_console.db import get_engine

    name = f"cc_superadmin_{uuid.uuid4().hex[:12]}"
    server = create_engine(_URL, future=True, isolation_level="AUTOCOMMIT")
    with server.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    scratch = _URL.rsplit("/", 1)[0] + "/" + name
    eng = create_engine(scratch, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    eng.dispose()

    os.environ["CUSTOMER_CONSOLE_DATABASE_URL"] = scratch
    get_engine.cache_clear()
    try:
        yield scratch
    finally:
        get_engine().dispose()
        os.environ["CUSTOMER_CONSOLE_DATABASE_URL"] = _URL
        get_engine.cache_clear()
        with server.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        server.dispose()


@pytest.fixture
def eng(_scratch_db):
    e = create_engine(_scratch_db, future=True)
    with e.begin() as conn:
        for table in ("control_audit", "operator_session", "operator_elevation"):
            conn.execute(text(f"DELETE FROM {table}"))
        conn.execute(text("UPDATE operator SET added_by = NULL"))
        conn.execute(text("DELETE FROM operator"))
    yield e
    e.dispose()


@pytest.fixture
def client(monkeypatch, eng):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", SHARED)
    monkeypatch.delenv(FLAG, raising=False)
    from customer_console.main import app

    return TestClient(app)


@pytest.fixture
def on(monkeypatch, client):
    monkeypatch.setenv(FLAG, "1")


class Person:
    def __init__(self, op_id: str, email: str, token: str) -> None:
        self.id, self.email = op_id, email
        self.auth = {"Authorization": f"Bearer {token}"}


KEY = {"Authorization": f"Bearer {SHARED}"}


@pytest.fixture
def person(eng) -> Callable[..., Person]:
    from customer_console import operator_sessions, store

    def make(role: str, *, status: str = "active", signed_in: bool = True) -> Person:
        email = f"p{uuid.uuid4().hex[:10]}@staff.example"
        now = datetime.now(UTC)
        issued = operator_sessions.issue(now=now)
        with eng.begin() as conn:
            op_id = str(conn.execute(
                text("INSERT INTO operator (email, role, status, directory_subject) "
                     "VALUES (:e, :r, :s, :sub) RETURNING id"),
                {"e": email, "r": role, "s": status, "sub": "sub" if signed_in else None},
            ).scalar_one())
            store.operator_session_insert(
                conn, operator_id=op_id, prefix=issued.prefix, key_hash=issued.key_hash,
                expires_at=now + timedelta(hours=1))
        return Person(op_id, email, issued.token)

    return make


@pytest.fixture
def patch(client):
    return lambda who, target, **body: client.patch(
        f"/operators/{target.id}", headers=who.auth if isinstance(who, Person) else who, json=body)


@pytest.fixture
def add(client):
    def go(who, role: str, email: str | None = None):
        return client.post(
            "/operators", headers=who.auth if isinstance(who, Person) else who,
            json={"email": email or f"n{uuid.uuid4().hex[:10]}@staff.example", "role": role})
    return go


@pytest.fixture
def state(eng):
    def go(who: Person) -> tuple[str, str]:
        with eng.begin() as conn:
            row = conn.execute(text("SELECT role, status FROM operator WHERE id = CAST(:i AS UUID)"),
                               {"i": who.id}).one()
        return row[0], row[1]
    return go


def _rows(eng, action: str) -> list[dict]:
    with eng.begin() as conn:
        return [dict(r._mapping) for r in conn.execute(
            text("SELECT actor, detail, target_id FROM control_audit WHERE action = :a "
                 "ORDER BY created_at, id"), {"a": action})]


def _live(eng) -> int:
    with eng.begin() as conn:
        return conn.execute(text("SELECT count(*) FROM operator WHERE role = 'super_admin' "
                                 "AND status = 'active'")).scalar_one()


def _at_once(eng, *acts: Callable[[], object]) -> list:
    """Run *acts* at the same time. Each one waits on the lock of the staff list first."""
    from customer_console import store

    with ThreadPoolExecutor(len(acts)) as pool:
        with eng.begin() as conn:
            store.lock_staff_list(conn)
            runs = [pool.submit(a) for a in acts]
            deadline = time.monotonic() + HANG_S
            while True:
                with eng.connect() as seen:
                    waits = seen.execute(text(
                        "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted "
                        "AND database = (SELECT oid FROM pg_database "
                        "                 WHERE datname = current_database())")).scalar_one()
                if waits == len(acts):
                    break
                assert time.monotonic() < deadline, "an act never waited for the lock of the staff list"
                time.sleep(0.05)
        return [r.result(timeout=HANG_S) for r in runs]


# ── Migration 048 ──────────────────────────────────────────────────────────


def test_one_check_holds_the_four_roles_and_a_replay_keeps_the_rows(eng, person):
    person("super_admin")
    with eng.begin() as conn:
        checks = conn.execute(text(
            "SELECT conname FROM pg_constraint WHERE conrelid = 'operator'::regclass "
            "AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%role%'")).scalars().all()
        assert checks == ["operator_role_check"]
        # The deploy has no ledger, so each file runs again on each deploy.
        [path] = [p for p in ladder() if "_operator_super_admin" in p]
        sql = pathlib.Path(path).read_text(encoding="utf-8")
        for _ in range(2):
            conn.exec_driver_sql(sql)
        conn.execute(text("INSERT INTO operator (email, role) VALUES ('v@staff.example', 'viewer')"))
    assert _live(eng) == 1
    with pytest.raises(IntegrityError), eng.begin() as conn:
        conn.execute(text("INSERT INTO operator (email, role) VALUES ('x@staff.example', 'owner')"))


# ── The flag is off ────────────────────────────────────────────────────────


@pytest.mark.parametrize("value", ["", "0", "off", "banana"])
def test_with_the_flag_off_nobody_writes_the_value(client, person, patch, add, state, monkeypatch, value):
    monkeypatch.setenv(FLAG, value)
    admin, other, top = person("admin"), person("editor"), person("super_admin")
    for who in (admin, KEY, top):
        assert add(who, "super_admin").status_code == 400
        assert patch(who, other, role="super_admin").status_code == 400
    assert state(other) == ("editor", "active")
    # Another unknown word keeps its answer of today.
    assert patch(admin, other, role="owner").status_code == 409


def test_with_the_flag_off_an_admin_administers_as_today(client, person, patch, add, state):
    admin, other = person("admin"), person("editor")
    person("super_admin")
    assert add(admin, "admin").status_code == 200
    assert patch(admin, other, role="admin").status_code == 200
    assert patch(admin, other, status="deactivated").status_code == 200
    assert add(KEY, "admin").status_code == 200
    assert patch(KEY, other, status="active").status_code == 200
    assert state(other) == ("admin", "active")


def test_after_on_then_off_a_super_admin_keeps_the_acts_of_an_admin(client, person, patch, add):
    top, other = person("super_admin"), person("viewer")
    assert add(top, "admin").status_code == 200
    assert patch(top, other, role="editor").status_code == 200
    # An act of `admin` that is no staff write.
    opened = client.post("/operators/elevate", headers=top.auth, json={"reason": "a test of the rank"})
    assert opened.status_code == 200, opened.text


@pytest.mark.parametrize("body", [
    {"role": "viewer"}, {"role": "admin"}, {"status": "suspended"}, {"status": "active"}])
@pytest.mark.parametrize("status", ["active", "suspended"])
def test_with_the_flag_off_a_named_admin_never_changes_a_super_admin(
        client, person, patch, state, body, status):
    admin, top = person("admin"), person("super_admin", status=status)
    r = patch(admin, top, **body)
    assert r.status_code == 403 and "super admin" in r.json()["detail"]
    assert client.delete(f"/operators/{top.id}", headers=admin.auth).status_code == 403
    assert state(top) == ("super_admin", status)


def test_with_the_flag_off_the_shared_key_takes_the_last_super_admin_down(client, person, patch, state):
    """The way back. It must work for the ONLY super admin, who may be the lost one."""
    top = person("super_admin")
    # Nobody else can administer, so the row cannot go below `admin`.
    assert patch(KEY, top, role="viewer").status_code == 409
    assert patch(KEY, top, status="deactivated").status_code == 409
    person("admin")
    assert patch(KEY, top, status="deactivated").status_code == 200
    # It gives the role back to nobody, and it can open the row as an admin.
    assert patch(KEY, top, status="active").status_code == 403
    assert patch(KEY, top, status="active", role="admin").status_code == 200
    assert state(top) == ("admin", "active")


def test_with_the_flag_off_a_sole_super_admin_can_become_an_admin(client, person, patch, state):
    top = person("super_admin")
    assert patch(KEY, top, role="admin").status_code == 200
    assert state(top) == ("admin", "active")


# ── Case 3: the flag is on, and an active super admin exists ───────────────


def test_only_a_super_admin_writes_a_staff_row(client, eng, person, patch, add, state, on):
    top, admin, other = person("super_admin"), person("admin"), person("editor")
    before = _rows(eng, "operator.update")
    for who in (admin, KEY):
        for r in (add(who, "viewer"), add(who, "super_admin"), add(who, "viewer", other.email),
                  patch(who, other, role="viewer"), patch(who, other, role="super_admin"),
                  patch(who, other, status="suspended"), patch(who, top, role="viewer"),
                  client.delete(f"/operators/{other.id}", headers=who.auth if who is admin else KEY),
                  # An unknown id reads the same, so the refusal tells nothing.
                  patch(who, Person(str(uuid.uuid4()), "", ""), role="viewer")):
            assert r.status_code == 403 and "super admin" in r.json()["detail"], r.text
    assert state(other) == ("editor", "active") and _rows(eng, "operator.update") == before
    # The other acts of an admin stay.
    assert client.post("/operators/elevate", headers=admin.auth,
                       json={"reason": "a test of the rank"}).status_code == 200


def test_a_super_admin_does_each_staff_write(client, eng, person, patch, add, state, on):
    top, other = person("super_admin"), person("editor")
    assert add(top, "super_admin").status_code == 200
    assert patch(top, other, role="super_admin", reason="Second one").status_code == 200
    assert state(other) == ("super_admin", "active")
    assert patch(top, other, role="viewer").status_code == 200
    assert client.delete(f"/operators/{other.id}", headers=top.auth).status_code == 200
    assert patch(top, other, status="active").status_code == 200
    # One record for each act, with both sides. None of them is a first gift.
    said = [r["detail"] for r in _rows(eng, "operator.update")]
    assert (said[0]["old"], said[0]["new"], said[0]["reason"]) == (
        {"role": "editor"}, {"role": "super_admin"}, "Second one")
    assert len(said) == 4 and _rows(eng, "operator.first_super_admin") == []


def test_nobody_changes_the_own_row(client, person, patch, state, on):
    top = person("super_admin")
    person("super_admin")
    assert patch(top, top, role="viewer").status_code == 409
    assert patch(top, top, status="suspended").status_code == 409
    assert state(top) == ("super_admin", "active")


def test_the_last_admin_can_go_while_a_super_admin_stays(client, person, patch, on):
    top, admin = person("super_admin"), person("admin")
    assert patch(top, admin, role="viewer").status_code == 200


@pytest.mark.parametrize("change", [
    {"new_role": "admin"}, {"new_role": "viewer"}, {"new_status": "suspended"},
    {"new_role": "super_admin", "new_status": "deactivated"}])
def test_the_guard_keeps_the_last_super_admin_and_counts_no_admin(change):
    """No route reaches this one alone: the writer is a super admin too, and
    ``guard_not_self`` answers first. So the guard is called here."""
    from customer_console import operators

    here = {"target_role": "super_admin", "target_status": "active", "super_admin_on": True}
    with pytest.raises(operators.AdminRefused, match="last active super admin"):
        operators.guard_last_admin(active_admins=5, active_super_admins=1, **here, **change)
    operators.guard_last_admin(active_admins=0, active_super_admins=2, **here, **change)


# ── Case 2: the flag is on, and no active super admin exists ───────────────


def test_an_admin_keeps_the_staff_writes_until_the_first_super_admin(client, person, patch, add, on):
    admin, other = person("admin"), person("editor")
    assert add(admin, "admin").status_code == 200
    assert patch(admin, other, role="admin").status_code == 200
    assert patch(admin, other, status="suspended").status_code == 200


def test_the_first_gift_has_its_own_record_and_one_warning(client, eng, person, patch, add, state, on, caplog):
    admin, other = person("admin"), person("admin")
    with caplog.at_level(logging.WARNING):
        r = patch(admin, other, role="super_admin", reason="Ishaan said yes")
    assert r.status_code == 200, r.text
    assert state(other) == ("super_admin", "active")
    [row] = _rows(eng, "operator.first_super_admin")
    assert (row["actor"], row["target_id"]) == (admin.email, other.email)
    assert (row["detail"]["old"], row["detail"]["new"], row["detail"]["reason"]) == (
        {"role": "admin"}, {"role": "super_admin"}, "Ishaan said yes")
    assert _rows(eng, "operator.update") == []
    said = [m for m in caplog.messages if m.startswith("operator.first_super_admin")]
    assert len(said) == 1
    # The giver is an admin still, and writes no more staff rows.
    assert add(admin, "viewer").status_code == 403
    assert patch(admin, other, role="viewer").status_code == 403


def test_the_first_gift_goes_only_to_another_active_person_who_signed_in(
        client, eng, person, patch, add, on):
    admin = person("admin")
    person("admin")
    for target, more in (
        (admin, {}),
        (person("editor", signed_in=False), {}),
        (person("editor", status="suspended"), {}),
        (person("editor", status="suspended"), {"status": "active"}),
        (person("editor"), {"status": "suspended"}),
    ):
        assert patch(admin, target, role="super_admin", **more).status_code == 409
    assert add(admin, "super_admin").status_code == 409
    assert _live(eng) == 0 and _rows(eng, "operator.first_super_admin") == []


def test_an_admin_does_not_open_an_old_super_admin_row(client, person, patch, state, on):
    """That would be a first gift with no record, to a person who was switched off."""
    admin, gone = person("admin"), person("super_admin", status="deactivated")
    assert patch(admin, gone, status="active").status_code == 403
    assert patch(admin, gone, role="super_admin").status_code == 403
    assert state(gone) == ("super_admin", "deactivated")


def test_the_shared_key_writes_no_staff_row_while_the_flag_is_on(client, eng, person, patch, add, state, on):
    """With no super admin too, and on an empty list. The way back is the flag."""
    assert add(KEY, "admin").status_code == 403
    person("admin")
    other, gone = person("editor"), person("super_admin", status="suspended")
    for r in (add(KEY, "super_admin"), add(KEY, "admin"), add(KEY, "viewer"),
              patch(KEY, other, role="super_admin"), patch(KEY, other, role="admin"),
              patch(KEY, other, status="suspended"), patch(KEY, gone, status="active"),
              patch(KEY, gone, role="viewer"),
              client.delete(f"/operators/{other.id}", headers=KEY)):
        assert r.status_code == 403 and "shared key" in r.json()["detail"], r.text
    assert (state(other), state(gone)) == (("editor", "active"), ("super_admin", "suspended"))
    assert _rows(eng, "operator.add") == _rows(eng, "operator.update") == []


def test_a_viewer_with_the_shared_key_never_becomes_a_super_admin(client, eng, person, patch, state, on):
    """The whole path, before the first super admin exists. The person knows the
    passphrase, holds a `viewer` row and owns a second account on the list."""
    person("admin")
    me, second = person("viewer"), person("viewer")
    # Each step runs, whatever the one before it said.
    raised = patch(KEY, me, role="admin")
    given = patch(me, second, role="super_admin")
    back = patch(second, me, role="super_admin")
    assert _live(eng) == 0, "a person with the shared key made a super admin"
    assert (state(me)[0], state(second)[0]) == ("viewer", "viewer")
    assert [r.status_code for r in (raised, given, back)] == [403, 403, 403]


def test_the_guard_keeps_the_last_admin_while_no_super_admin_exists():
    """With the flag on, no route reaches it alone. So the guard is called here."""
    from customer_console import operators

    here = {"target_role": "admin", "target_status": "active", "super_admin_on": True,
            "active_super_admins": 0, "new_role": "viewer"}
    with pytest.raises(operators.AdminRefused, match="last active admin"):
        operators.guard_last_admin(active_admins=1, **here)
    operators.guard_last_admin(active_admins=2, **here)


# ── Two writes at the same time ────────────────────────────────────────────


@pytest.mark.parametrize(("flag", "role"), [("1", "super_admin"), ("", "admin"), ("1", "admin")])
def test_two_people_demote_each_other_and_one_passes(
        client, person, patch, state, monkeypatch, eng, flag, role):
    monkeypatch.setenv(FLAG, flag)
    a, b = person(role), person(role)
    answers = _at_once(eng, lambda: patch(a, b, role="viewer"), lambda: patch(b, a, role="viewer"))
    # The loser is no longer staff with that role, so the read after the lock says 403.
    assert sorted(r.status_code for r in answers) == [200, 403]
    assert sorted([state(a)[0], state(b)[0]]) == sorted([role, "viewer"])


def test_a_person_whom_the_first_write_switched_off_adds_nobody(client, person, patch, add, eng):
    a, b = person("admin"), person("admin")

    def b_adds():
        return add(b, "admin", "late@staff.example")

    def a_stops_b():
        return patch(a, b, status="deactivated")

    stopped, added = _at_once(eng, a_stops_b, b_adds)
    assert stopped.status_code == 200
    # Either order is legal. After the stop, no add passes.
    with eng.begin() as conn:
        late = conn.execute(text("SELECT count(*) FROM operator WHERE email = 'late@staff.example'"))
        assert late.scalar_one() == (1 if added.status_code == 200 else 0)
    assert added.status_code in (200, 401)
    assert b_adds().status_code == 401


def _while_it_waits(eng, act: Callable[[], object], change: Callable[..., object]):
    """Run *act*. Make *change* while it waits for the lock of the staff list."""
    from customer_console import store

    with ThreadPoolExecutor(1) as pool:
        with eng.begin() as conn:
            store.lock_staff_list(conn)
            late = pool.submit(act)
            deadline = time.monotonic() + HANG_S
            while not conn.execute(text(
                    "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted "
                    "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
            )).scalar_one():
                assert time.monotonic() < deadline and not late.done(), "the act took no lock"
                time.sleep(0.05)
            change(conn)
        return late.result(timeout=HANG_S)


@pytest.mark.parametrize(("change", "status"), [
    ("role = 'viewer'", 403), ("status = 'deactivated'", 401)])
def test_the_writer_is_read_again_after_the_lock(client, eng, person, add, change, status):
    """The deterministic half: the role or the access goes away while the add waits.
    A person who is not active has no session, so that answer is the 401 of the door."""
    a = person("admin")
    person("admin")
    r = _while_it_waits(eng, lambda: add(a, "admin"), lambda conn: conn.execute(
        text(f"UPDATE operator SET {change} WHERE id = CAST(:i AS UUID)"), {"i": a.id}))
    assert r.status_code == status
    assert _rows(eng, "operator.add") == []


@pytest.mark.parametrize("who", ["admin", "key"])
def test_a_flag_that_goes_on_during_the_wait_binds_the_write(client, eng, person, add, monkeypatch, who):
    writer = person("admin") if who == "admin" else KEY
    person("super_admin")
    r = _while_it_waits(eng, lambda: add(writer, "viewer"), lambda _c: monkeypatch.setenv(FLAG, "1"))
    assert r.status_code == 403
    assert _rows(eng, "operator.add") == []


@pytest.mark.parametrize("act", ["add", "patch"])
def test_a_flag_that_goes_off_during_the_wait_makes_no_super_admin(
        client, eng, person, add, patch, on, monkeypatch, act):
    top, other = person("super_admin"), person("editor")
    go = (lambda: add(top, "super_admin")) if act == "add" else (lambda: patch(top, other, role="super_admin"))
    r = _while_it_waits(eng, go, lambda _c: monkeypatch.setenv(FLAG, ""))
    assert r.status_code == {"add": 400, "patch": 409}[act]
    assert _live(eng) == 1


def test_two_first_gifts_at_once_make_one_super_admin(client, eng, person, patch, on):
    a, b, x, y = person("admin"), person("admin"), person("editor"), person("editor")
    answers = _at_once(eng, lambda: patch(a, x, role="super_admin"), lambda: patch(b, y, role="super_admin"))
    assert sorted(r.status_code for r in answers) == [200, 403]
    assert _live(eng) == 1 and len(_rows(eng, "operator.first_super_admin")) == 1


# ── Case 1: the bootstrap ──────────────────────────────────────────────────


@pytest.fixture
def sign_in(client, monkeypatch):
    from customer_console import operator_signin

    monkeypatch.setenv("OPERATOR_ENTRA_TENANT_ID", TENANT)
    monkeypatch.setenv("OPERATOR_STAFF_DOMAINS", "staff.example")
    monkeypatch.setenv("OPERATOR_BOOTSTRAP_EMAIL", "first@staff.example")
    monkeypatch.setattr(
        operator_signin, "verify_signin_token",
        lambda email: operator_signin.VerifiedIdentity(
            email=email, tid=TENANT, subject=f"sub-{email}", method="oauth"))
    return lambda email: client.post("/operators/session", json={"access_token": email})


@pytest.mark.parametrize(("flag", "role"), [("", "admin"), ("1", "super_admin")])
def test_the_bootstrap_gives_the_top_role_of_the_flag(sign_in, eng, monkeypatch, flag, role):
    monkeypatch.setenv(FLAG, flag)
    r = sign_in("first@staff.example")
    assert r.status_code == 200 and r.json()["operator"]["role"] == role
    [row] = _rows(eng, "operator.bootstrap")
    assert row["detail"] == {"email": "first@staff.example", "role": role}


def test_two_first_sign_ins_at_once_make_one_row_and_one_record(sign_in, eng):
    answers = _at_once(eng, *[lambda: sign_in("first@staff.example")] * 2)
    assert [r.status_code for r in answers] == [200, 200]
    assert len(_rows(eng, "operator.bootstrap")) == 1


def test_a_sign_in_takes_no_lock_when_the_list_holds_a_person(sign_in, eng, person):
    """A staff write that hangs must not stop each sign-in."""
    from customer_console import store

    known = person("viewer")
    with ThreadPoolExecutor(2) as pool, eng.begin() as conn:
        store.lock_staff_list(conn)
        runs = [pool.submit(sign_in, e) for e in (known.email, "stranger@staff.example")]
        assert [r.result(timeout=HANG_S).status_code for r in runs] == [200, 403]


# ── The script of the lock-out ─────────────────────────────────────────────


@pytest.mark.parametrize("command", ["add", "promote"])
def test_the_rescue_script_does_not_offer_the_role(command, capsys):
    from customer_console import operator_rescue

    with pytest.raises(SystemExit):
        operator_rescue.main([command, "--email", "a@staff.example", "--role", "super_admin", "--reason", "x"])
    assert "invalid choice" in capsys.readouterr().err


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_operator_super_admin.py" in r8_lists.must_run()
