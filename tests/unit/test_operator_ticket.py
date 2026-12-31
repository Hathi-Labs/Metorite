"""R8 — the ticket of the gateway door, on the Console side (OPC-ID-6, task 6975).

Spec: ``project-docs/specs/operator_signin_and_record.md`` §4.3 and §7.1. It
holds done-whens 33, 36, 38 and 41f, and the Console half of 32, 34, 35, 37, 39 and
41. The gateway half is in ``test_operator_door_ticket.py``.

Without the database most tests here SKIP, and the run reads green.
"""
from __future__ import annotations

import ast
import json
import os
import pathlib
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("fastapi")

from customer_console import (
    operator_elevation,
    operator_sessions,
    operator_tickets,
    operators,
    store,
)
from customer_console.auth import DOOR_REDEEM_CAPABILITY
from customer_console.db import get_engine
from customer_console.main import app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import (
    apply_ladder,
    ensure_deployment,
    mint_deployment_key,
)
from tests.unit.test_operator_code_signin_r8 import ON as PASSKEY_SIGNIN_ON

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
needs_db = pytest.mark.skipif(
    not _URL, reason="CUSTOMER_CONSOLE_DATABASE_URL unset. R8 requires a REAL Postgres.")

SHARED = {"Authorization": "Bearer test-operator-token"}
BOX, OTHER_BOX = "ticket-suite-box", "ticket-suite-other-box"
FORM = "0b2f6a52-6f0d-4f0f-9d36-2f6f3f6f1a11"

#: Each act with a target and a value that it accepts.
ACTS = {
    "purge": ("", ""),
    "rename": ("", "Acme Two"),
    "form_close": (FORM, "It copies a bank"),
    "member_add": ("ada@corp.example", ""),
    "member_remove": ("ada@corp.example", "remove"),
    "member_make_owner": ("ada@corp.example", ""),
    "organization_provision": ("", ""),
}


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_operator_ticket.py" in r8_lists.must_run()


def test_the_acts_are_the_writes_of_the_door() -> None:
    """A new write of the door must choose its role here."""
    source = (_ROOT / "apps/services/gateway/gateway/routes/operator.py").read_text(encoding="utf-8")
    [value] = [n.value for n in ast.parse(source).body if isinstance(n, ast.Assign)
               and ast.unparse(n.targets[0]) == "OPERATOR_ACTS"]
    assert set(ast.literal_eval(value.args[0])) - {"form_find", "form_read", "nudge_report"} == set(
        operator_tickets.ACTS) == set(ACTS)


@pytest.mark.parametrize("act, target, value", [
    ("form_read", FORM, ""),
    ("purge", "acme", ""),
    ("purge", "", "x"),
    ("rename", "", "  "),
    ("form_close", "not-an-id", "why"),
    ("form_close", FORM, ""),
    ("member_add", "ada", ""),
    ("member_remove", "ada@corp.example", ""),
    ("member_remove", "ada@corp.example", "PURGE"),
    ("member_make_owner", "ada@corp.example", "x"),
])
def test_an_ask_that_binds_nothing_clear_is_refused(act, target, value) -> None:
    with pytest.raises(operator_tickets.TicketInvalid):
        operator_tickets.bound(act, target, value)


@pytest.fixture(scope="module")
def db():
    """A database of this file only. Other suites delete each staff person, and a
    ticket that stays would refuse that."""
    name = f"cc_ticket_{uuid.uuid4().hex[:12]}"
    server = create_engine(_URL, future=True, isolation_level="AUTOCOMMIT")
    with server.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    own = _URL.rsplit("/", 1)[0] + "/" + name
    eng = create_engine(own, future=True)
    os.environ["CUSTOMER_CONSOLE_DATABASE_URL"] = own
    get_engine.cache_clear()
    try:
        with eng.begin() as conn:
            apply_ladder(conn)
        yield eng
    finally:
        eng.dispose()
        get_engine().dispose()
        os.environ["CUSTOMER_CONSOLE_DATABASE_URL"] = _URL
        get_engine.cache_clear()
        with server.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        server.dispose()


@pytest.fixture
def client(monkeypatch, db):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "test-operator-token")
    monkeypatch.delenv(operator_elevation.ELEVATION_FLAG, raising=False)
    with db.begin() as conn:
        for label in (BOX, OTHER_BOX):
            ensure_deployment(conn, label=label)
    return TestClient(app)


def _box(db, label=BOX) -> str:
    with db.begin() as conn:
        return str(conn.execute(text("SELECT id FROM deployment WHERE label = :l"),
                                {"l": label}).scalar_one())


def _key(db, label=BOX, capabilities=(DOOR_REDEEM_CAPABILITY,)) -> dict:
    with db.begin() as conn:
        box = conn.execute(text("SELECT id FROM deployment WHERE label = :l"),
                           {"l": label}).scalar_one()
        key = mint_deployment_key(conn, deployment_id=str(box), capabilities=list(capabilities))
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture
def key(client, db) -> dict:
    return _key(db)


def _person(db, role="admin") -> dict:
    """One operator with a live session. ``email``, ``id`` and ``auth``."""
    email = f"op-{uuid.uuid4().hex[:8]}@hathilabs.example"
    issued = operator_sessions.issue(now=datetime.now(UTC))
    with db.begin() as conn:
        op = conn.execute(text(
            "INSERT INTO operator (email, role, status) VALUES (:e, :r, 'active') RETURNING id"),
            {"e": email, "r": role}).scalar_one()
        conn.execute(text(
            "INSERT INTO operator_session (operator_id, prefix, key_hash, expires_at) "
            "VALUES (:o, :p, :h, :x)"),
            {"o": op, "p": issued.prefix, "h": issued.key_hash, "x": issued.expires_at})
    return {"email": email, "id": str(op),
            "auth": {"Authorization": f"Bearer {issued.token}"}}


@pytest.fixture
def org(client) -> dict:
    return _org(client)


def _org(client, box=BOX) -> dict:
    slug = f"tk-{uuid.uuid4().hex[:8]}"
    r = client.post("/orgs/provision", headers=SHARED, json={
        "slug": slug, "name": "N", "owner_email": f"owner@{slug}.example",
        "core_seats": 3, "deployment_label": box})
    assert r.status_code == 200, r.text
    return {"slug": slug, "id": r.json()["organization_id"]}


def _ask(client, who, org, act="member_remove", target=None, value=None, **more):
    given = ACTS[act]
    return client.post("/orgs/tickets", headers=who, json={
        "org_slug": org["slug"], "act": act,
        "target": given[0] if target is None else target,
        "value": given[1] if value is None else value, **more})


def _redeem(client, key, ticket, org, act="member_remove", target=None, value=None):
    given = ACTS[act]
    return client.post("/registry/tickets/redeem", headers=key, json={
        "ticket": ticket, "org_slug": org["slug"], "act": act,
        "target": given[0] if target is None else target,
        "value": given[1] if value is None else value})


def _why(r) -> str:
    assert r.status_code == 403, r.text
    return r.json()["detail"]["reason"]


def _records(db, org) -> list:
    with db.begin() as conn:
        return conn.execute(text(
            "SELECT action, actor, actor_kind, target_kind, target_id, detail FROM control_audit "
            "WHERE organization_id = :o AND action LIKE 'org.%' AND action <> 'org.provision' "
            "ORDER BY created_at, action"), {"o": org["id"]}).all()


def _assign(db, person, *orgs) -> None:
    """Give the person these customers only."""
    with db.begin() as conn:
        conn.execute(text("UPDATE operator SET customer_scope = 'assigned' WHERE id = :o"),
                     {"o": person["id"]})
        conn.execute(text("DELETE FROM operator_customer WHERE operator_id = :o"), {"o": person["id"]})
        for org in orgs:
            conn.execute(text("INSERT INTO operator_customer (operator_id, organization_id) "
                              "VALUES (:o, :c)"), {"o": person["id"], "c": org["id"]})


@needs_db
class TestTheCustomersOfAPerson:
    """Done-when 41f."""

    @pytest.fixture(autouse=True)
    def _on(self, monkeypatch):
        monkeypatch.setenv(operators.CUSTOMER_SCOPE_FLAG, "enforce")

    def test_nobody_asks_for_a_customer_that_is_not_theirs(self, client, db, org):
        ada, other = _person(db), _org(client)
        _assign(db, ada, org)
        assert _ask(client, ada["auth"], org).status_code == 200
        refused = _ask(client, ada["auth"], other)
        unknown = _ask(client, ada["auth"], {"slug": "nobody-here"})
        assert (refused.status_code, unknown.status_code) == (404, 404)
        assert refused.json()["detail"].replace(other["slug"], "nobody-here") == unknown.json()["detail"]
        assert _records(db, other) == []

    def test_a_customer_taken_away_after_the_ask_stops_the_redeem(self, client, db, key, org, monkeypatch):
        ada = _person(db)
        _assign(db, ada, org)
        first, second = (_ask(client, ada["auth"], org).json() for _ in range(2))
        assert _redeem(client, key, first["ticket"], org).status_code == 200
        _assign(db, ada)
        assert _why(_redeem(client, key, second["ticket"], org)) == "ticket_scope"
        # The act that ran keeps its end, and the refused ticket was not used.
        for ticket, result in ((first, "done"), (second, "failed")):
            assert client.post("/orgs/tickets/close", headers=ada["auth"], json={
                "record": ticket["record"], "result": result}).status_code == 200
        assert [r.detail["ticket_used"] for r in _records(db, org) if "ticket_used" in r.detail] == [True, False]

    @pytest.mark.parametrize("mode", ["off", "report"])
    def test_the_scope_stops_nothing_before_enforce(self, client, db, key, org, monkeypatch, mode):
        monkeypatch.setenv(operators.CUSTOMER_SCOPE_FLAG, mode)
        ada = _person(db)
        _assign(db, ada)
        r = _ask(client, ada["auth"], org)
        assert r.status_code == 200, r.text
        assert _redeem(client, key, r.json()["ticket"], org).status_code == 200

    def test_the_shared_key_has_no_scope(self, client, key, org):
        r = _ask(client, SHARED, org)
        assert _redeem(client, key, r.json()["ticket"], org).status_code == 200


@needs_db
class TestTheAsk:
    @pytest.mark.parametrize("act", sorted(ACTS))
    def test_each_act_opens_with_its_ticket(self, client, db, key, org, act):
        ada = _person(db)
        r = _ask(client, ada["auth"], org, act)
        assert r.status_code == 200, r.text
        got = _redeem(client, key, r.json()["ticket"], org, act)
        assert got.status_code == 200, got.text
        assert got.json() == {"record": r.json()["record"], "actor": ada["email"],
                              "actor_kind": "staff"}

    @pytest.mark.parametrize("role", ["viewer", "editor", "admin", "super_admin"])
    def test_the_role_of_each_act(self, client, db, org, role):
        who = _person(db, role)["auth"]
        got = {act: _ask(client, who, org, act).status_code for act in ACTS}
        got["remove+purge"] = _ask(client, who, org, value="purge").status_code
        admin_only = {"purge", "form_close", "remove+purge"}
        assert got == {
            act: 200 if role in ("admin", "super_admin")
            or (role == "editor" and act not in admin_only) else 403 for act in got}

    def test_a_sharp_act_needs_the_window_at_both_ends(self, client, db, key, org, monkeypatch):
        ada = _person(db)
        early = _ask(client, ada["auth"], org, "purge").json()["ticket"]
        monkeypatch.setenv(operator_elevation.ELEVATION_FLAG, "1")
        assert operator_elevation.elevation_required()
        assert _ask(client, ada["auth"], org, "purge").status_code == 403
        assert _ask(client, ada["auth"], org, "rename").status_code == 200
        assert _why(_redeem(client, key, early, org, "purge")) == "ticket_window"
        with db.begin() as conn:
            conn.execute(text(
                "INSERT INTO operator_elevation (operator_id, reason, expires_at) "
                "VALUES (:o, 'a test of the window', now() + interval '5 minutes')"),
                {"o": ada["id"]})
        assert _redeem(client, key, early, org, "purge").status_code == 200

    def test_no_box_and_no_stranger_can_ask(self, client, db, org):
        """Done-when 38."""
        every = _key(db, capabilities=[
            "resolve", "provision", "seat_admin", "member_admin", "serve", DOOR_REDEEM_CAPABILITY])
        for headers in (every, {}, {"Authorization": "Bearer wrong"}):
            for path, body in (("/orgs/tickets", {"org_slug": org["slug"], "act": "purge"}),
                               ("/orgs/tickets/close", {"record": str(uuid.uuid4()),
                                                        "result": "done"})):
                assert client.post(path, headers=headers, json=body).status_code == 401

    def test_an_unknown_customer_and_an_unknown_act(self, client, db, org):
        who = _person(db)["auth"]
        assert _ask(client, who, {"slug": "nobody-here"}).status_code == 404
        r = client.post("/orgs/tickets", headers=who,
                        json={"org_slug": org["slug"], "act": "form_read", "target": FORM})
        assert r.status_code == 422

    def test_the_database_keeps_no_secret(self, client, db, org):
        ticket = _ask(client, _person(db)["auth"], org).json()["ticket"]
        secret = ticket.split("_", 3)[3]
        with db.begin() as conn:
            rows = conn.execute(text("SELECT row_to_json(t)::text FROM operator_ticket t "
                                     "UNION ALL SELECT detail::text FROM control_audit")).scalars()
            assert not [r for r in rows if secret in r]


@needs_db
class TestTheRedeem:
    def test_a_ticket_works_one_time(self, client, db, key, org):
        r = _ask(client, _person(db)["auth"], org).json()
        assert _redeem(client, key, r["ticket"], org).status_code == 200
        assert _why(_redeem(client, key, r["ticket"], org)) == "ticket_used"
        box = _box(db)
        with db.begin() as conn:  # the second guard, alone
            assert not store.act_ticket_use(conn, r["record"], deployment_id=box)

    def test_of_many_redeems_at_once_only_one_passes(self, client, db, key, org):
        ticket = _ask(client, _person(db)["auth"], org).json()["ticket"]
        got, start = [], threading.Barrier(6)

        def one():
            start.wait()
            got.append(_redeem(client, key, ticket, org).status_code)

        threads = [threading.Thread(target=one) for _ in range(6)]
        [t.start() for t in threads]
        [t.join(30) for t in threads]
        assert sorted(got) == [200] + [403] * 5

    def test_it_ends_after_five_minutes(self, client, db, key, org):
        assert timedelta(minutes=5) == operator_tickets.TTL
        r = _ask(client, _person(db)["auth"], org).json()
        assert r["expires_in"] == 300
        with db.begin() as conn:
            left = conn.execute(text(
                "UPDATE operator_ticket SET expires_at = now() - interval '1 second' "
                "WHERE id = :i RETURNING created_at"), {"i": r["record"]}).scalar_one()
            assert left
        assert _why(_redeem(client, key, r["ticket"], org)) == "ticket_expired"

    def test_it_opens_only_what_it_names(self, client, db, key, org):
        """Done-whens 33, 34 and 35. A refusal does not use the ticket."""
        other = _org(client)
        ticket = _ask(client, _person(db)["auth"], org).json()["ticket"]
        for said, wrong in {
            "ticket_other_act": {"act": "member_make_owner"},
            "ticket_other_target": {"target": "bob@corp.example"},
            "ticket_other_value": {"value": "purge"},
        }.items():
            assert _why(_redeem(client, key, ticket, org, **wrong)) == said
        assert _why(_redeem(client, key, ticket, other)) == "ticket_other_customer"
        assert _redeem(client, key, ticket, org, target=" ADA@corp.example").status_code == 200

    def test_an_editor_ticket_opens_no_purge(self, client, db, key, org):
        """Done-when 33."""
        ticket = _ask(client, _person(db, "editor")["auth"], org).json()["ticket"]
        assert _why(_redeem(client, key, ticket, org, "purge")) == "ticket_other_act"
        assert _why(_redeem(client, key, ticket, org, value="purge")) == "ticket_other_value"

    def test_a_box_opens_only_its_own_customers(self, client, db, key, org):
        away = _org(client, box=OTHER_BOX)
        ticket = _ask(client, _person(db)["auth"], away).json()["ticket"]
        assert _why(_redeem(client, key, ticket, away)) == "ticket_other_customer"
        assert _redeem(client, _key(db, OTHER_BOX), ticket, away).status_code == 200

    @pytest.mark.parametrize("result", ["done", "failed", "unconfirmed"])
    def test_a_closed_ticket_opens_nothing(self, client, db, key, org, result):
        """The app gave up on a slow box and said so. The box must not act later."""
        ada = _person(db)
        r = _ask(client, ada["auth"], org).json()
        assert client.post("/orgs/tickets/close", headers=ada["auth"], json={
            "record": r["record"], "result": result}).status_code == 200
        assert _why(_redeem(client, key, r["ticket"], org)) == "ticket_closed"
        box = _box(db)
        with db.begin() as conn:
            assert not store.act_ticket_use(conn, r["record"], deployment_id=box)

    @pytest.mark.parametrize("change, why", [
        ("status = 'deactivated'", "ticket_operator_not_active"),
        ("role = 'editor'", "ticket_role"),
    ])
    def test_the_person_is_read_again(self, client, db, key, org, change, why):
        """Done-when 37."""
        ada = _person(db)
        ticket = _ask(client, ada["auth"], org, "form_close").json()["ticket"]
        with db.begin() as conn:
            conn.execute(text(f"UPDATE operator SET {change} WHERE id = :i"), {"i": ada["id"]})
        assert _why(_redeem(client, key, ticket, org, "form_close")) == why

    @pytest.mark.parametrize("how", ["reset", "reactivation"])
    def test_a_ticket_ends_when_the_person_starts_again(
        self, client, db, key, org, monkeypatch, how
    ):
        """OPC-PK-2a-ii. A reset and a reactivation take each way in. A ticket of
        another person, one of the shared key and a new one still open their act."""
        ada, bob = _person(db), _person(db)
        old, other, shared = (_ask(client, who, org).json()["ticket"]
                              for who in (ada["auth"], bob["auth"], SHARED))
        if how == "reset":
            for name, value in PASSKEY_SIGNIN_ON.items():
                monkeypatch.setenv(name, value)
            said = [client.post(f"/operators/{ada['id']}/passkeys/reset", headers=SHARED,
                                json={"reason": "a lost phone"})]
        else:
            said = [client.patch(f"/operators/{ada['id']}", headers=SHARED, json={"status": s})
                    for s in ("deactivated", "active")]
        assert {r.status_code for r in said} == {200}, said[-1].text
        assert _why(_redeem(client, key, old, org)) == "ticket_before_reset"
        assert _redeem(client, key, other, org).status_code == 200
        assert _redeem(client, key, shared, org).status_code == 200
        monkeypatch.delenv("OPERATOR_PASSKEY_SIGNIN", raising=False)
        with db.begin() as conn:
            conn.execute(text("UPDATE operator_session SET revoked_at = NULL "
                              "WHERE operator_id = :o"), {"o": ada["id"]})
        new = _ask(client, ada["auth"], org).json()["ticket"]
        assert _redeem(client, key, new, org).status_code == 200

    def test_the_id_of_the_record_opens_nothing(self, client, db, key, org):
        """Done-when 36."""
        r = _ask(client, _person(db)["auth"], org).json()
        prefix = r["ticket"].rsplit("_", 1)[0]
        for guess in (r["record"], prefix, f"{prefix}_x", f"cc_tick_{'0' * 12}_x", ""):
            assert _why(_redeem(client, key, guess, org)) == "ticket_unknown"

    def test_only_a_key_with_the_capability_may_redeem(self, client, db, org):
        ada = _person(db)
        ticket = _ask(client, ada["auth"], org).json()["ticket"]
        plain = _key(db, capabilities=["resolve", "serve", "member_admin", "provision"])
        r = _redeem(client, plain, ticket, org)
        assert r.status_code == 403 and "door_redeem" in r.json()["detail"]
        # The shared key and a named person reach the route, and it refuses them.
        assert _redeem(client, SHARED, ticket, org).status_code == 400
        assert _redeem(client, ada["auth"], ticket, org).status_code == 400
        assert _redeem(client, {}, ticket, org).status_code == 401
        assert _redeem(client, _key(db), ticket, org).status_code == 200

    def test_a_request_cannot_send_a_name(self, client, db, key, org):
        ticket = _ask(client, _person(db)["auth"], org).json()["ticket"]
        r = client.post("/registry/tickets/redeem", headers=key, json={
            "ticket": ticket, "org_slug": org["slug"], "act": "member_remove",
            "target": "ada@corp.example", "value": "remove", "staff": "eve@x.example"})
        assert r.status_code == 422

    def test_the_log_of_a_refusal_holds_no_secret(self, client, db, key, org, caplog):
        ticket = _ask(client, _person(db)["auth"], org).json()["ticket"]
        with caplog.at_level("WARNING"):
            _redeem(client, key, ticket, org, target="bob@corp.example")
        [line] = [r.getMessage() for r in caplog.records
                  if r.getMessage().startswith("operator_ticket.refused")]
        assert "reason=other_target act=member_remove" in line
        assert "@" not in line and ticket.split("_", 3)[3] not in line


@needs_db
class TestTheSharedKey:
    def test_it_gets_a_ticket_that_names_nobody(self, client, db, key, org):
        """Done-when 39, the Console half."""
        r = _ask(client, SHARED, org, "purge")
        assert r.status_code == 200, r.text
        got = _redeem(client, key, r.json()["ticket"], org, "purge")
        assert (got.json()["actor"], got.json()["actor_kind"]) == ("breakglass", "breakglass")
        [asked] = _records(db, org)
        assert (asked.actor, asked.actor_kind) == ("breakglass", "breakglass")

    def test_no_row_can_be_staff_with_no_person(self, client, db, org):
        """Such a row would skip the check of the role."""
        ticket = _ask(client, SHARED, org).json()["record"]
        with pytest.raises(IntegrityError), db.begin() as conn:
            conn.execute(text("UPDATE operator_ticket SET kind = 'staff' WHERE id = :i"),
                         {"i": ticket})


@needs_db
class TestTheRecord:
    def test_asked_then_done_name_the_person(self, client, db, key, org):
        """Done-when 41."""
        ada = _person(db)
        r = _ask(client, ada["auth"], org).json()
        _redeem(client, key, r["ticket"], org)
        close = {"record": r["record"], "result": "done"}
        for _ in range(2):  # a retry writes no second record
            assert client.post("/orgs/tickets/close", headers=ada["auth"],
                               json=close).status_code == 200
        asked, done = _records(db, org)
        assert [asked.action, done.action] == ["org.act_asked", "org.act_done"]
        for row in (asked, done):
            assert (row.actor, row.actor_kind) == (ada["email"], "staff")
            assert (row.target_kind, row.target_id) == ("member", "ada@corp.example")
            assert row.detail["ticket_id"] == r["record"] and row.detail["mode"] == "remove"
        assert done.detail["ticket_used"] is True
        other = client.post("/orgs/tickets/close", headers=ada["auth"],
                            json={**close, "result": "failed"})
        assert other.status_code == 409

    def test_a_close_with_no_redeem_says_so(self, client, db, org):
        ada = _person(db)
        r = _ask(client, ada["auth"], org, "rename").json()
        client.post("/orgs/tickets/close", headers=ada["auth"],
                    json={"record": r["record"], "result": "unconfirmed"})
        asked, last = _records(db, org)
        assert asked.detail["new"] == {"name": "Acme Two"}
        assert last.action == "org.act_unconfirmed" and last.detail["ticket_used"] is False

    def test_the_typed_words_go_when_the_ticket_closes(self, client, db, org):
        r = _ask(client, SHARED, org, "form_close", label="A form").json()
        for _ in range(2):  # a retry finds no words, and it is still safe
            assert client.post("/orgs/tickets/close", headers=SHARED, json={
                "record": r["record"], "result": "done"}).status_code == 200
        with db.begin() as conn:
            assert conn.execute(text("SELECT target, value, label FROM operator_ticket WHERE id = :i"),
                                {"i": r["record"]}).one() == ("", "", "")
        assert _records(db, org)[-1].detail["reason"] == ACTS["form_close"][1]

    @pytest.mark.parametrize("age, kept", [("23 hours", True), ("25 hours", False)])
    def test_the_words_of_a_ticket_that_nobody_closed_go_after_a_day(
        self, client, db, org, age, kept
    ):
        """The app can stop before it closes. The next ask then takes the words out."""
        r = _ask(client, SHARED, org, "form_close", label="A form").json()
        with db.begin() as conn:
            conn.execute(text("UPDATE operator_ticket SET expires_at = now() - CAST(:a AS interval) "
                              "WHERE id = :i"), {"a": age, "i": r["record"]})
        new = _ask(client, SHARED, org, "form_close", label="A form").json()
        with db.begin() as conn:
            words = {str(row.id): (row.target, row.value, row.label) for row in conn.execute(
                text("SELECT id, target, value, label FROM operator_ticket"))}
        assert words[new["record"]] == (*ACTS["form_close"], "A form")
        assert words[r["record"]] == ((*ACTS["form_close"], "A form") if kept else ("", "", ""))
        # A late close still says what came of the act, and only while it has the words.
        late = client.post("/orgs/tickets/close", headers=SHARED, json={
            "record": r["record"], "result": "failed"})
        assert late.status_code == (200 if kept else 404)

    def test_only_the_person_who_asked_can_close(self, client, db, org):
        ada, bob = _person(db), _person(db)
        r = _ask(client, ada["auth"], org).json()
        for who in (bob["auth"], SHARED):
            assert client.post("/orgs/tickets/close", headers=who, json={
                "record": r["record"], "result": "done"}).status_code == 404

    def test_a_form_keeps_the_words_of_its_takedown(self, client, db, org):
        ada = _person(db)
        r = _ask(client, ada["auth"], org, "form_close", label="Contact us").json()
        client.post("/orgs/tickets/close", headers=ada["auth"],
                    json={"record": r["record"], "result": "done"})
        rows = _records(db, org)
        assert [x.action for x in rows] == ["org.form_close_asked", "org.form_closed"]
        for row in rows:
            assert (row.target_kind, row.target_id) == ("form", FORM)
            assert (row.detail["form"], row.detail["reason"]) == ("Contact us", "It copies a bank")

    def test_a_key_in_a_typed_reason_does_not_stay(self, client, db, key, org):
        pasted = "cc_" + "live_" + "a" * 12 + "_" + "b" * 32
        words = f"They sent {pasted} to me"
        r = _ask(client, _person(db)["auth"], org, "form_close", value=words)
        assert pasted not in json.dumps([x.detail for x in _records(db, org)])
        # The box still sends the exact words, and they still open the act.
        assert _redeem(client, key, r.json()["ticket"], org, "form_close",
                       value=words).status_code == 200

    @pytest.mark.parametrize("field, act", [
        ("target", "member_add"), ("value", "form_close"), ("label", "form_close"),
        ("org_slug", "form_close")])
    def test_a_nul_character_is_refused(self, client, db, key, org, field, act):
        r = _ask(client, _person(db)["auth"], org, act, **{field: "a" + chr(0) + "@b"})
        assert r.status_code == 422, r.text
        assert _redeem(client, key, f"cc_tick_{chr(0)}_x", org).status_code == 422

    @pytest.mark.parametrize("bad", [
        {"act": "an act of a stranger"}, {"org_slug": "ada@corp.example"}, {"org_slug": "a\nb"}])
    def test_a_refusal_logs_no_free_words(self, client, key, org, caplog, bad):
        r = client.post("/registry/tickets/redeem", headers=key, json={
            "ticket": "no ticket", "org_slug": org["slug"], "act": "purge"} | bad)
        assert r.status_code == 422, r.text
        assert "operator_ticket.refused" not in caplog.text

    def test_an_ask_during_the_purge_leaves_nothing(self, client, db, org):
        """The purge holds the customer, so the ask waits and then finds nobody."""
        ada = _person(db)
        with ThreadPoolExecutor(1) as pool:
            with db.begin() as conn:
                conn.execute(text("SELECT status FROM organization WHERE id = :o FOR UPDATE"),
                             {"o": org["id"]})
                late = pool.submit(_ask, client, ada["auth"], org)
                with pytest.raises(TimeoutError):
                    late.result(timeout=0.8)
                conn.execute(text("UPDATE organization SET slug = slug || '-purged-abc123' "
                                  "WHERE id = :o"), {"o": org["id"]})
            assert late.result(timeout=20).status_code == 404
        assert _records(db, org) == []

    def test_a_purge_during_an_ask_takes_that_ticket(self, client, db, org):
        """The purge waits for the open ask, and only then it deletes."""
        ada = _person(db)
        with db.begin() as conn:
            conn.execute(text("UPDATE organization SET status = 'deleted' WHERE id = :o"),
                         {"o": org["id"]})
        with ThreadPoolExecutor(1) as pool:
            with db.begin() as conn:
                conn.execute(text(
                    "INSERT INTO operator_ticket (prefix, key_hash, kind, operator_id, "
                    "organization_id, act, target, value, label, expires_at) VALUES "
                    "(:p, 'h', 'staff', :a, :o, 'member_add', 'ada@corp.example', '', '', now())"),
                    {"p": f"cc_tick_{uuid.uuid4().hex[:12]}", "a": ada["id"], "o": org["id"]})
                purge = pool.submit(client.post, "/orgs/purge", headers=SHARED, json={
                    "org_slug": org["slug"], "confirm": org["slug"]})
                with pytest.raises(TimeoutError):
                    purge.result(timeout=1.5)
            assert purge.result(timeout=20).status_code == 200
        with db.begin() as conn:
            assert conn.execute(text("SELECT count(*) FROM operator_ticket WHERE "
                                     "organization_id = :o"), {"o": org["id"]}).scalar_one() == 0

    def test_a_purge_and_a_close_do_not_stop_each_other(self, client, db, org, monkeypatch):
        """The close holds the customer first. In the other order, the purge waits
        for the ticket while the record of the close waits for the purge."""
        ada = _person(db)
        ticket = _ask(client, ada["auth"], org).json()
        with db.begin() as conn:
            conn.execute(text("UPDATE organization SET status = 'deleted' WHERE id = :o"),
                         {"o": org["id"]})
        real, reached, go_on = store.act_ticket_close, threading.Event(), threading.Event()

        def slow(conn, *args, **kwargs):
            reached.set()
            go_on.wait(20)
            return real(conn, *args, **kwargs)

        monkeypatch.setattr(store, "act_ticket_close", slow)
        quiet = TestClient(app, raise_server_exceptions=False)
        with ThreadPoolExecutor(2) as pool:
            close = pool.submit(quiet.post, "/orgs/tickets/close", headers=ada["auth"],
                                json={"record": ticket["record"], "result": "done"})
            assert reached.wait(20)
            purge = pool.submit(quiet.post, "/orgs/purge", headers=SHARED,
                                json={"org_slug": org["slug"], "confirm": org["slug"]})
            with pytest.raises(TimeoutError):
                purge.result(timeout=1.5)
            go_on.set()
            assert (close.result(30).status_code, purge.result(30).status_code) == (200, 200)

    def test_a_purge_and_another_write_do_not_stop_each_other(self, client, db, org):
        """A writer locks a row of the customer, and then writes its record."""
        with db.begin() as conn:
            conn.execute(text("UPDATE organization SET status = 'deleted' WHERE id = :o"),
                         {"o": org["id"]})
        quiet = TestClient(app, raise_server_exceptions=False)
        with ThreadPoolExecutor(1) as pool:
            with db.begin() as conn:
                conn.execute(text("SELECT 1 FROM org_membership WHERE organization_id = :o "
                                  "FOR UPDATE"), {"o": org["id"]})
                purge = pool.submit(quiet.post, "/orgs/purge", headers=SHARED,
                                    json={"org_slug": org["slug"], "confirm": org["slug"]})
                with pytest.raises(TimeoutError):
                    purge.result(timeout=1.5)
                conn.execute(text("INSERT INTO control_audit (organization_id, action, actor) "
                                  "VALUES (:o, 'org.probe', 'x')"), {"o": org["id"]})
            assert purge.result(30).status_code == 200

    def test_a_refused_ask_makes_no_ticket(self, client, db, org):
        eve = _person(db, "editor")
        assert _ask(client, eve["auth"], org, "purge").status_code == 403
        assert _records(db, org) == []
        with db.begin() as conn:
            assert conn.execute(text("SELECT count(*) FROM operator_ticket WHERE operator_id = :o"),
                                {"o": eve["id"]}).scalar_one() == 0
            assert conn.execute(text("SELECT count(*) FROM control_audit WHERE action = 'refused' "
                                     "AND actor = :e"), {"e": eve["email"]}).scalar_one() == 1

    def test_the_purge_of_the_customer_takes_the_addresses(self, client, db, org):
        ada = _person(db)
        _ask(client, ada["auth"], org)
        _ask(client, ada["auth"], org, "rename", value="Owned by ada@corp.example")
        _ask(client, ada["auth"], org, "form_close", label="Write to ada@corp.example")
        with db.begin() as conn:
            conn.execute(text("UPDATE organization SET status = 'deleted' WHERE id = :o"),
                         {"o": org["id"]})
        r = client.post("/orgs/purge", headers=SHARED,
                        json={"org_slug": org["slug"], "confirm": org["slug"]})
        assert r.status_code == 200, r.text
        # The purge locks the customer before this delete. A later table would deadlock.
        assert list(r.json()["deleted"])[-1] == "operator_ticket"
        with db.begin() as conn:
            assert conn.execute(text("SELECT count(*) FROM operator_ticket WHERE "
                                     "organization_id = :o"), {"o": org["id"]}).scalar_one() == 0
        asked = [x for x in _records(db, org) if x.action.endswith("_asked")]
        assert len(asked) == 3 and "corp.example" not in json.dumps(
            [[x.target_id, x.detail] for x in asked])
        assert {x.actor for x in asked} == {ada["email"]}


def test_no_step_of_a_ticket_sets_a_stamp():
    """The source fence cannot read these acts, because their kind is a variable."""
    from customer_console import main, operator_activity

    steps = {*main._TICKET_ACTIONS.values()}
    assert len(steps) == 4 and steps <= operator_activity.UNSTAMPED_ACTIONS
    stamped = frozenset().union(*operator_activity.STAMP_ACTIONS.values())
    assert not stamped & (steps | {*main._FORM_TICKET_ACTIONS.values()})
