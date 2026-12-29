"""Which staff person sees which customer — OPC-ID-9b, task 7018.

Spec: ``project-docs/specs/operator_signin_and_record.md`` §11.4. Decision D277.

R8: each rule runs on a real Postgres, in a database that this module makes and
drops. Each ``customer`` row of ``operator_roles.MATRIX`` has a probe here, with
a VALID body, so that a 400 or a 422 does not hide the 404.

⚠️ Do not read the source here. ``test_operator_scope_matrix.py`` does that, and
it runs with no database.
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import partial
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("fastapi")
from cryptography.fernet import Fernet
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

FLAG = "OPERATOR_CUSTOMER_SCOPE"
SUPER = "OPERATOR_SUPER_ADMIN"
SHARED = "test-operator-token"
KEY = {"Authorization": f"Bearer {SHARED}"}
HANG_S = 20.0


@pytest.fixture(scope="module")
def _scratch_db():
    from customer_console.db import get_engine

    name = f"cc_scope_{uuid.uuid4().hex[:12]}"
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
        for table in ("control_audit", "operator_ticket", "operator_customer", "operator_session", "operator_elevation"):
            conn.execute(text(f"DELETE FROM {table}"))
        conn.execute(text("UPDATE operator SET added_by = NULL"))
        conn.execute(text("DELETE FROM operator"))
    yield e
    e.dispose()


@pytest.fixture
def client(monkeypatch, eng):
    from customer_console import key_check

    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", SHARED)
    monkeypatch.setenv("CUSTOMER_CONSOLE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("OPERATOR_USAGE", "1")
    monkeypatch.delenv(FLAG, raising=False)
    monkeypatch.delenv(SUPER, raising=False)
    monkeypatch.delenv("OPERATOR_ELEVATION_REQUIRED", raising=False)
    # No probe reaches a vendor.
    monkeypatch.setattr(key_check, "check", lambda *_a, **_k: key_check.KeyResult(
        ok=False, status=401, said="no", live=None))
    from customer_console.main import app

    return TestClient(app)


@pytest.fixture
def enforce(monkeypatch, client):
    monkeypatch.setenv(FLAG, "enforce")


class Person:
    def __init__(self, op_id: str, email: str, token: str) -> None:
        self.id, self.email = op_id, email
        self.auth = {"Authorization": f"Bearer {token}"}


class Org:
    def __init__(self, org_id: str, slug: str) -> None:
        self.id, self.slug = org_id, slug


@pytest.fixture
def org(eng) -> Callable[..., Org]:
    def make(status: str = "active") -> Org:
        slug = f"co-{uuid.uuid4().hex[:10]}"
        with eng.begin() as conn:
            org_id = conn.execute(
                text("INSERT INTO organization (slug, name, status) VALUES (:s, :n, :t) RETURNING id"),
                {"s": slug, "n": f"Name {slug}", "t": status}).scalar_one()
        return Org(str(org_id), slug)
    return make


@pytest.fixture
def person(eng) -> Callable[..., Person]:
    from customer_console import operator_sessions, store

    def make(role: str = "admin", *customers: Org, assigned: bool | None = None,
             status: str = "active", named: bool = False) -> Person:
        """With a customer, or with ``assigned``, the scope is ``assigned``."""
        email = f"p{uuid.uuid4().hex[:10]}@staff.example"
        now = datetime.now(UTC)
        issued = operator_sessions.issue(now=now)
        limited = bool(customers) if assigned is None else assigned
        with eng.begin() as conn:
            op_id = str(conn.execute(
                text("INSERT INTO operator (email, role, status, directory_subject, customer_scope, "
                     "named_usage) VALUES (:e, :r, :s, 'sub', :c, :n) RETURNING id"),
                {"e": email, "r": role, "s": status, "n": named,
                 "c": "assigned" if limited else "all"}).scalar_one())
            for one in customers:
                conn.execute(text("INSERT INTO operator_customer (operator_id, organization_id) "
                                  "VALUES (:o, :c)"), {"o": op_id, "c": one.id})
            store.operator_session_insert(
                conn, operator_id=op_id, prefix=issued.prefix, key_hash=issued.key_hash,
                expires_at=now + timedelta(hours=1))
        return Person(op_id, email, issued.token)

    return make


def _auth(who) -> dict[str, str]:
    return who.auth if isinstance(who, Person) else who


def _rows(eng, action: str) -> list[dict]:
    with eng.begin() as conn:
        return [dict(r._mapping) for r in conn.execute(
            text("SELECT actor, detail, target_id FROM control_audit WHERE action = :a "
                 "ORDER BY created_at, id"), {"a": action})]


def _holds(eng, who: Person) -> tuple[str, set[str]]:
    with eng.begin() as conn:
        scope = conn.execute(text("SELECT customer_scope FROM operator WHERE id = CAST(:i AS UUID)"),
                             {"i": who.id}).scalar_one()
        links = conn.execute(text("SELECT organization_id FROM operator_customer "
                                  "WHERE operator_id = CAST(:i AS UUID)"), {"i": who.id}).scalars()
        return scope, {str(x) for x in links}


# ── Migration 049 ──────────────────────────────────────────────────────────


def test_the_migration_replays_and_the_old_code_runs_on_it(eng, person, org):
    a = org()
    limited = person("viewer", a, named=True)
    [path] = [p for p in ladder() if "_operator_customer_scope" in p]
    sql = pathlib.Path(path).read_text(encoding="utf-8")
    with eng.begin() as conn:
        for _ in range(2):
            conn.exec_driver_sql(sql)
        # The INSERT of the release before this one names no new column.
        row = conn.execute(text("INSERT INTO operator (email, role, added_by) VALUES "
                                "('old@staff.example', 'viewer', NULL) "
                                "RETURNING customer_scope, named_usage")).one()
    assert tuple(row) == ("all", False)
    assert _holds(eng, limited) == ("assigned", {a.id})
    with pytest.raises(IntegrityError), eng.begin() as conn:
        conn.execute(text("UPDATE operator SET customer_scope = 'some'"))


# ── Each route that names a customer ───────────────────────────────────────

_WHO = "person@customer.example"


def _q(**more):
    return lambda s: {"params": {"org_slug": s, **more}}


def _b(**body):
    return lambda s: {"json": {"org_slug": s, **body}}


#: ⚠️ One probe for each row of the class ``customer``. A row with no probe fails
#: ``test_each_customer_row_has_a_probe``. Each body is valid for a real customer.
PROBES: dict[tuple[str, str], Callable[[str], dict]] = {
    ("GET", "/billing/summary"): _q(),
    ("GET", "/credits/balance"): _q(),
    ("GET", "/credits/ledger"): _q(),
    ("GET", "/keys"): _q(),
    ("GET", "/activity"): _q(),
    ("GET", "/admin/usage/daily"): _q(),
    ("GET", "/admin/usage/breakdown"): _q(),
    ("GET", "/admin/usage/calls"): _q(),
    ("GET", "/admin/usage/people"): _q(),
    ("GET", "/admin/usage/active"): _q(),
    ("GET", "/admin/usage/health"): _q(),
    ("GET", "/orgs/apps"): _q(),
    ("GET", "/orgs/scope"): _q(),
    ("POST", "/registry/seats/overview"): _b(),
    ("POST", "/registry/resolve"): _b(email=_WHO),
    ("POST", "/registry/seats"): _b(member_email=_WHO, plan_slug="projects"),
    ("POST", "/registry/seats/release"): _b(member_email=_WHO, plan_slug="projects"),
    ("POST", "/registry/seats/tier"): _b(member_email=_WHO, seat_tier="pro"),
    ("POST", "/registry/seats/tier/cancel"): _b(member_email=_WHO),
    ("POST", "/registry/members"): _b(email=_WHO, member_email=_WHO),
    ("POST", "/registry/members/remove"): _b(member_email=_WHO),
    ("POST", "/registry/members/make-owner"): _b(member_email=_WHO),
    ("POST", "/registry/orgs/rename"): _b(name="A new name"),
    ("POST", "/billing/subscriptions/activate"): _b(plan_slug="core", seats=1),
    ("POST", "/billing/seats"): _b(email=_WHO, plan_slug="core"),
    ("POST", "/billing/seats/release"): _b(email=_WHO, plan_slug="core"),
    ("POST", "/billing/seats/count"): _b(seats=5, reason="a probe of the scope"),
    ("POST", "/orgs/apps"): _b(app="aroh", enabled=False, seats=0, reason="a probe of the scope"),
    ("POST", "/orgs/forms/takedown"): _b(form_id="f1", reason="a probe", step="asked"),
    ("POST", "/orgs/tickets"): _b(act="rename", value="A new name"),
    ("POST", "/orgs/lifecycle"): _b(target="suspended", reason="a probe"),
    ("POST", "/orgs/purge"): lambda s: {"json": {"org_slug": s, "confirm": s}},
    ("POST", "/credits/grant"): _b(credits="5", reason="manual", ref="probe"),
    ("POST", "/keys"): _b(label="probe"),
    ("POST", "/keys/revoke"): _b(prefix="cc_live_" + "0" * 12),
    ("POST", "/discounts"): _b(label="probe", kind="percent", percent_bp=100),
    ("POST", "/providers/credentials"): _b(provider="openai", secret="made-up-" + "x" * 24),
    ("POST", "/providers/credentials/revoke"): _b(provider="openai"),
    ("POST", "/catalog/providers/{provider_id}/connect"): _b(secret="made-up-" + "x" * 24),
}
#: It refuses each operator, so a probe of a person says nothing. It checks the
#: person of the ticket: ``test_operator_ticket.py::TestTheCustomersOfAPerson``.
FOR_A_BOX_ONLY = {("POST", "/registry/tickets/redeem")}
_IDS = [f"{m} {p}" for m, p in PROBES]


def _probe(client, who, key: tuple[str, str], slug: str | None):
    kwargs = PROBES[key](slug or "")
    if slug is None:
        for part in kwargs.values():
            part.pop("org_slug")
    return client.request(key[0], key[1].replace("{provider_id}", "openai"), headers=_auth(who), **kwargs)


def _said(response, slug: str) -> tuple[int, str]:
    return response.status_code, response.text.replace(slug, "<slug>")


def _tables(eng) -> dict[str, int]:
    """The size of each table that a probe can write, but not the refusal record."""
    with eng.begin() as conn:
        names = conn.execute(text(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' "
            "AND table_type = 'BASE TABLE' AND table_name <> 'operator_session'")).scalars().all()
        out = {n: conn.execute(text(f'SELECT count(*) FROM "{n}"')).scalar_one() for n in names}
        out["control_audit"] = conn.execute(text(
            "SELECT count(*) FROM control_audit WHERE action <> 'refused'")).scalar_one()
        return out


def test_each_customer_row_has_a_probe():
    from customer_console.operator_roles import MATRIX

    assert set(PROBES) | FOR_A_BOX_ONLY == {k for k, r in MATRIX.items() if r.scope == "customer"}


def test_a_route_for_a_box_only_refuses_a_person(client, person):
    for method, path in FOR_A_BOX_ONLY:
        r = client.request(method, path, headers=person("admin").auth, json={
            "ticket": "no-ticket", "org_slug": "nobody", "act": "purge"})
        assert r.status_code == 400, r.text


@pytest.mark.parametrize("key", PROBES, ids=_IDS)
def test_a_customer_outside_answers_as_an_unknown_one(client, eng, person, org, enforce, key):
    mine, other, nobody = org(), org(), f"co-{uuid.uuid4().hex[:10]}"
    who = person("admin", mine)
    before = _tables(eng)
    outside, unknown = _probe(client, who, key, other.slug), _probe(client, who, key, nobody)
    assert _said(outside, other.slug) == _said(unknown, nobody)
    assert outside.status_code == (200 if key == ("GET", "/activity") else 404), outside.text
    assert _tables(eng) == before, "a refused act wrote a row"
    # The own customer is found, so the 404 above is the scope and not a bad probe.
    # A 404 for a member who is not there is an answer of that customer.
    inside, wide = _probe(client, who, key, mine.slug), _probe(client, person("admin"), key, org().slug)
    assert inside.status_code == wide.status_code not in {403, 422, 500}, inside.text
    assert "no organization" not in inside.text + wide.text


@pytest.mark.parametrize("mode", ["", "off", "report"])
def test_with_no_enforce_no_answer_changes(client, person, org, monkeypatch, mode):
    monkeypatch.setenv(FLAG, mode)
    who, wide = person("admin", org()), person("admin")
    for key in PROBES:
        limited, free = _probe(client, who, key, org().slug), _probe(client, wide, key, org().slug)
        assert limited.status_code == free.status_code not in {403, 422, 500}, (key, limited.text)
        assert "no organization" not in limited.text, key


@pytest.mark.parametrize("key", PROBES, ids=_IDS)
def test_a_missing_customer_is_no_act_for_all_customers(client, eng, person, org, enforce, key):
    who = person("admin", org())
    before = _tables(eng)
    r = _probe(client, who, key, None)
    if key in FILTERED:  # the own scope or the own customers, and no word of another one
        assert r.status_code == 200
        return
    assert r.status_code in {400, 403, 422}, r.text
    assert _tables(eng) == before


FILTERED = {("GET", "/orgs/scope"), ("GET", "/admin/usage/daily"), ("GET", "/activity")}
OPTIONAL = [("POST", "/discounts"),
            ("POST", "/providers/credentials"), ("POST", "/providers/credentials/revoke"),
            ("POST", "/catalog/providers/{provider_id}/connect")]


@pytest.mark.parametrize("key", OPTIONAL, ids=[f"{m} {p}" for m, p in OPTIONAL])
def test_an_optional_customer_that_is_missing_or_blank_is_403(client, person, org, enforce, key):
    who = person("admin", org())
    blank = {"", None} if key[1] != "/catalog/providers/{provider_id}/connect" else {None}
    for slug in blank:
        assert _probe(client, who, key, slug).status_code == 403
    assert _probe(client, person("admin"), key, None).status_code not in {403, 404}


def test_activity_of_a_customer_outside_shows_no_row(client, eng, person, org, enforce):
    mine, other = org(), org()
    wide, who = person("admin"), person("viewer", mine)
    for one in (mine, other):
        assert client.post("/registry/orgs/rename", headers=wide.auth,
                           json={"org_slug": one.slug, "name": "X"}).status_code == 200
    read = lambda p, s: client.get("/activity", headers=p.auth, params={"org_slug": s}).json()  # noqa: E731
    assert len(read(wide, other.slug)["activity"]) == 1
    assert len(read(who, mine.slug)["activity"]) == 1
    assert read(who, other.slug) == {"activity": [], "next_cursor": None, "breakglass_uses_7d": None}
    # The id of the other customer as a target opens nothing (OPC-ID-5).
    target = {"target_kind": "org", "target_id": other.id}
    ask = lambda p, **more: client.get("/activity", headers=p.auth, params=target | more)  # noqa: E731
    assert len(ask(wide).json()["activity"]) == 1
    assert ask(who).json() == {"activity": [], "next_cursor": None, "breakglass_uses_7d": None, "scope": "assigned"}
    assert ask(who, org_slug=mine.slug).json()["activity"] == []


def test_the_lots_of_a_customer_count_from_1(client, eng, person, org, enforce):
    """The number of a lot is one count over all customers, so the answer holds the
    place in the list."""
    theirs, outside = org(), org()
    who, boss = person("admin", theirs), person("admin")
    for one in (outside, theirs, outside, theirs):
        r = client.post("/credits/grant", headers=_auth(boss), json={
            "org_slug": one.slug, "credits": "5", "reason": "manual", "ref": uuid.uuid4().hex})
        assert r.status_code < 300, r.text
    r = client.get("/billing/summary", headers=_auth(who), params={"org_slug": theirs.slug})
    assert [lot["id"] for lot in r.json()["credit_lots"]] == [1, 2]


def test_a_scope_change_is_live_at_once(client, eng, person, org, enforce):
    a = org()
    who = person("viewer", a)
    go = lambda: client.get("/keys", headers=who.auth, params={"org_slug": a.slug}).status_code  # noqa: E731
    assert go() == 200
    with eng.begin() as conn:
        conn.execute(text("DELETE FROM operator_customer"))
    assert go() == 404


def test_the_shared_key_and_a_person_with_all_meet_no_scope(client, person, org, enforce):
    a = org()
    for who in (KEY, person("viewer")):
        assert client.get("/keys", headers=_auth(who), params={"org_slug": a.slug}).status_code == 200
        assert client.get("/orgs", headers=_auth(who)).status_code == 200


def test_no_staff_identity_is_a_fault_and_never_an_answer(eng, org):
    from customer_console import main

    a = org()
    with eng.begin() as conn:
        for call in (main._org_id, main._find_org):
            with pytest.raises(RuntimeError):
                call(conn, a.slug, None)
        for slug in (a.slug, None):
            with pytest.raises(RuntimeError):
                main._optional_org_id(conn, slug, None, "x")
        with pytest.raises(RuntimeError):
            main._require_all_customers(conn, None, "x")


# ── The other classes ──────────────────────────────────────────────────────


def _limited_rows() -> list[tuple[str, str]]:
    from customer_console.operator_roles import MATRIX

    return [k for k, r in MATRIX.items() if r.scope in {"total", "global"}]


def _bare(client, who, key):
    path = key[1].replace("{provider_id}", "openai").replace("{operator_id}", str(uuid.uuid4()))
    return client.request(key[0], path, headers=_auth(who), **({} if key[0] == "GET" else {"json": {}}))


def test_each_total_and_global_row_is_403_for_an_assigned_person(client, eng, person, org, enforce):
    """No body, so a route that read its body first would say 422."""
    who = person("admin", org())
    before = _tables(eng)
    box = {("POST", "/registry/orgs"), ("POST", "/registry/providers/health")}
    provision = ("POST", "/orgs/provision")
    # `OPERATOR_PASSKEY_SIGNIN` is off here. `test_operator_passkey_r8.py` has it on.
    dark = ("POST", "/operators/{operator_id}/passkeys/reset")
    assert dark in _limited_rows()
    for key in _limited_rows():
        if key == provision:
            continue
        r = _bare(client, who, key)
        assert r.status_code == (404 if key == dark else 400 if key in box else 403), (key, r.text)
    assert _tables(eng) == before


def test_an_assigned_person_makes_no_customer(client, eng, person, org, enforce):
    who, theirs = person("editor", org()), org()
    before = _tables(eng)
    body = {"name": "New", "owner_email": _WHO, "deployment_label": "no-such-box"}
    said = [client.post("/orgs/provision", headers=who.auth, json={**body, "slug": s})
            for s in (theirs.slug, f"co-{uuid.uuid4().hex[:8]}")]
    # The same answer for a taken slug, a free slug and an unknown box.
    assert {(r.status_code, r.text) for r in said} == {(403, '{"detail":"Forbidden"}')}
    assert _tables(eng) == before
    wide = client.post("/orgs/provision", headers=person("editor").auth, json={**body, "slug": "co-x"})
    assert wide.status_code == 404


def test_an_assigned_person_never_previews_or_runs_a_clean_start(
    client, eng, person, org, enforce, monkeypatch
):
    """OPC-8. The act is for the whole fleet, so the own customer is refused too."""
    monkeypatch.setenv("OPERATOR_CLEAN_START", "1")
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    own, theirs = org("trial"), org("trial")

    def ask(who, *orgs: Org, dry_run: bool):
        return client.post("/orgs/clean-start", headers=_auth(who), json={
            "org_slugs": [o.slug for o in orgs], "run": f"r-{uuid.uuid4().hex[:8]}", "reason": "clean start",
            "trial_ends_on": (today + timedelta(days=30)).isoformat(), "counts_from": today.isoformat(),
            "dry_run": dry_run})

    who, before = person("admin", own), _tables(eng)
    for dry_run in (True, False):
        for picked in ([own], [theirs], [own, theirs]):
            r = ask(who, *picked, dry_run=dry_run)
            assert (r.status_code, r.text) == (403, '{"detail":"Forbidden"}'), (dry_run, len(picked))
    assert _tables(eng) == before
    # The same body from a person with all customers works, so the 403 is the scope.
    wide = person("admin")
    for dry_run, outcome in ((True, "would_change"), (False, "changed")):
        r = ask(wide, own, theirs, dry_run=dry_run)
        assert r.status_code == 200, r.text
        assert [row["outcome"] for row in r.json()["rows"]] == [outcome] * 2


def test_the_open_rows_answer_an_assigned_person(client, person, org, enforce):
    who = person("admin", org())
    for path in ("/operators/session", "/operators/elevate", "/admin/usage/status", "/catalog/providers"):
        assert client.get(path, headers=who.auth).status_code == 200, path
    # ⚠️ `/billing/catalog` answers 401 to EACH staff session, with no scope too:
    # `auth.customer_or_operator` reads a session token as the key of a customer.
    said = [client.get("/billing/catalog", headers=p.auth).status_code for p in (who, person("admin"))]
    assert said[0] == said[1] != 403


def test_the_rank_still_comes_first(client, person, org, enforce):
    who, theirs = person("viewer", org()), org()
    assert _probe(client, who, ("POST", "/credits/grant"), theirs.slug).status_code == 403


@pytest.mark.parametrize(("mode", "status"), [
    ("", 200), ("off", 200), ("0", 200), ("report", 200), (" Report ", 200),
    # A word that nobody knows keeps the customers closed.
    ("enforce", 403), (" ENFORCE ", 403), ("on", 403), ("enforced", 403)])
def test_the_modes(client, person, org, monkeypatch, mode, status):
    monkeypatch.setenv(FLAG, mode)
    assert client.get("/providers/health", headers=person("viewer", org()).auth).status_code == status
    assert client.get("/providers/health", headers=person("viewer").auth).status_code == 200


def test_report_logs_ids_only(client, person, org, monkeypatch, caplog):
    mine, other = org(), org()
    who = person("admin", mine)
    monkeypatch.setenv(FLAG, "report")
    with caplog.at_level(logging.WARNING, logger="platform.operators"):
        _probe(client, who, ("GET", "/keys"), mine.slug)
        client.get("/keys", headers=person("viewer").auth, params={"org_slug": other.slug})
        assert [m for m in caplog.messages if "operator.scope" in m] == []
        _probe(client, who, ("GET", "/keys"), other.slug)
        _probe(client, who, ("POST", "/discounts"), None)
        client.get("/orgs", headers=who.auth)
    said = [m for m in caplog.messages if "operator.scope" in m]
    assert len(said) == 3 and all(who.id in m and "would_refuse" in m for m in said)
    assert other.id in said[0] and "GET /orgs" in said[2]
    assert not [m for m in said if other.slug in m or who.email in m]


# ── GET /orgs/scope ────────────────────────────────────────────────────────


def test_the_scope_read_gives_the_own_scope_and_the_own_customers(client, person, org, enforce):
    a, b, other = org(), org(), org()
    who, second = person("viewer", a, b), person("viewer", other)
    body = client.get("/orgs/scope", headers=who.auth).json()
    assert body["scope"] == "assigned" and body["enforced"] is True
    assert sorted(c["slug"] for c in body["customers"]) == sorted([a.slug, b.slug])
    assert set(body["customers"][0]) == {"slug", "name"}
    assert other.slug not in json.dumps(body) and second.email not in json.dumps(body)
    assert client.get("/orgs/scope", headers=person("viewer", assigned=True).auth).json()["customers"] == []
    for wide in (KEY, person("viewer")):
        said = client.get("/orgs/scope", headers=_auth(wide)).json()
        assert said == {"scope": "all", "customers": None, "enforced": True}


def test_the_scope_read_answers_for_one_customer(client, person, org, enforce, monkeypatch):
    a, other = org(), org()
    who = person("viewer", a)
    ask = lambda s: client.get("/orgs/scope", headers=who.auth, params={"org_slug": s}).status_code  # noqa: E731
    assert (ask(a.slug), ask(other.slug), ask("nobody")) == (200, 404, 404)
    monkeypatch.setenv(FLAG, "report")
    assert (ask(other.slug), ask("nobody")) == (200, 404)


# ── Who gives customers ────────────────────────────────────────────────────


@pytest.fixture
def give(client):
    def go(who, target, scope: str, *orgs: Org | str, **more):
        return client.patch(
            f"/operators/{target.id}/scope", headers=_auth(who),
            json={"customer_scope": scope, "org_slugs": [getattr(o, "slug", o) for o in orgs], **more})
    return go


@pytest.fixture
def named(client):
    return lambda who, target, allowed, **more: client.patch(
        f"/operators/{target.id}/named-usage", headers=_auth(who), json={"named_usage": allowed, **more})


@pytest.fixture
def on(monkeypatch, client):
    monkeypatch.setenv(SUPER, "1")


def test_a_super_admin_gives_and_takes_customers_with_a_record(client, eng, person, org, give, on):
    top, who, a, b = person("super_admin"), person("viewer"), org(), org()
    r = give(top, who, "assigned", b, a, a, reason="Handles both")
    assert r.status_code == 200, r.text
    assert r.json() == {"id": who.id, "customer_scope": "assigned", "customers": sorted([a.slug, b.slug])}
    assert _holds(eng, who) == ("assigned", {a.id, b.id})
    assert give(top, who, "assigned", a).status_code == 200
    assert _holds(eng, who) == ("assigned", {a.id})
    assert give(top, who, "all").status_code == 200
    assert _holds(eng, who) == ("all", set())
    said = [r["detail"] for r in _rows(eng, "operator.scope")]
    assert said[0]["old"] == {"customer_scope": "all", "customers": []}
    assert said[0]["new"] == {"customer_scope": "assigned", "customers": sorted([a.id, b.id])}
    assert (said[0]["reason"], said[0]["email"]) == ("Handles both", who.email)
    assert said[1]["old"] == {"customers": sorted([a.id, b.id])} and said[1]["new"] == {"customers": [a.id]}
    assert said[2]["old"] == {"customer_scope": "assigned", "customers": [a.id]}
    # The record outlives a purge, so it never holds the name of a customer.
    assert a.slug not in json.dumps(said) and b.slug not in json.dumps(said)
    with eng.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM operator WHERE id = CAST(:i AS UUID)"
                                 " AND updated_at > created_at"), {"i": who.id}).scalar_one() == 1


def test_only_an_active_super_admin_with_the_flag_on_writes_a_scope(
        client, eng, person, org, give, monkeypatch):
    a, who = org(), person("viewer")
    top, admin = person("super_admin"), person("admin")
    for value, writers in (("", (top, admin, KEY)), ("1", (admin, KEY))):
        monkeypatch.setenv(SUPER, value)
        for writer in writers:
            assert give(writer, who, "assigned", a).status_code == 403
            # The refusal tells nothing about the person or the customer.
            assert give(writer, Person(str(uuid.uuid4()), "", ""), "assigned", "nobody").status_code == 403
    assert _holds(eng, who) == ("all", set()) and _rows(eng, "operator.scope") == []


def test_with_no_super_admin_yet_an_admin_writes_no_scope(client, eng, person, org, give, on):
    who = person("viewer")
    assert give(person("admin"), who, "assigned", org()).status_code == 403
    assert _holds(eng, who) == ("all", set())


def test_the_refusals_of_a_scope_write(client, eng, person, org, give, on):
    top, second, who, a = person("super_admin"), person("super_admin"), person("viewer", org()), org()
    held = _holds(eng, who)
    assert give(top, top, "all").status_code == 409
    assert give(top, second, "assigned", a).status_code == 409
    assert give(top, second, "all").status_code == 200
    assert give(top, who, "some").status_code == 422
    assert give(top, who, "all", a).status_code == 400
    assert give(top, Person(str(uuid.uuid4()), "", ""), "all").status_code == 404
    # One unknown customer in the list stops the whole write.
    r = give(top, who, "assigned", a, "nobody")
    assert r.status_code == 404 and "nobody" in r.json()["detail"]
    assert _holds(eng, who) == held
    assert len(_rows(eng, "operator.scope")) == 1


def test_an_assigned_person_never_becomes_a_super_admin(client, eng, person, org, give, on):
    top, who = person("super_admin"), person("admin", org())
    go = lambda p, by: client.patch(f"/operators/{p.id}", headers=by.auth, json={"role": "super_admin"})  # noqa: E731
    r = go(who, top)
    assert r.status_code == 409 and "customers" in r.json()["detail"]
    assert client.patch(f"/operators/{who.id}", headers=top.auth, json={"role": "editor"}).status_code == 200
    assert give(top, who, "all").status_code == 200
    assert go(who, top).status_code == 200


def test_the_first_super_admin_is_no_assigned_person(client, eng, person, org, on):
    giver, who = person("admin"), person("admin", org())
    r = client.patch(f"/operators/{who.id}", headers=giver.auth, json={"role": "super_admin"})
    assert r.status_code == 409
    assert _rows(eng, "operator.first_super_admin") == []


# ── Named use ──────────────────────────────────────────────────────────────


def test_the_named_use_right_and_its_record(client, eng, person, named, on):
    top, who = person("super_admin"), person("viewer")
    assert named(top, who, True, reason="Support lead").json() == {"id": who.id, "named_usage": True}
    assert named(top, who, True).status_code == 200
    assert named(top, who, False).status_code == 200
    said = [r["detail"] for r in _rows(eng, "operator.named_usage")]
    assert (said[0]["old"], said[0]["new"], said[0]["reason"]) == (
        {"named_usage": False}, {"named_usage": True}, "Support lead")
    assert said[1]["changed"] is False
    assert (said[2]["old"], said[2]["new"]) == ({"named_usage": True}, {"named_usage": False})


def test_who_gives_the_named_use_right(client, eng, person, named, monkeypatch):
    admin, who = person("admin"), person("viewer")
    assert named(admin, who, True).status_code == 200  # an admin administers the staff
    assert named(admin, admin, True).status_code == 409
    assert named(person("editor"), who, True).status_code == 403
    assert named(KEY, who, False).status_code == 403  # never the shared key, with the flag off too
    assert named(admin, Person(str(uuid.uuid4()), "", ""), True).status_code == 404
    top = person("super_admin")
    assert named(admin, top, True).status_code == 403
    monkeypatch.setenv(SUPER, "1")
    for writer in (admin, KEY):
        assert named(writer, who, False).status_code == 403
    assert len(_rows(eng, "operator.named_usage")) == 1


@pytest.mark.parametrize("mode", ["off", "enforce"])
def test_who_may_read_named_use(client, eng, person, org, monkeypatch, mode):
    from customer_console import main
    from customer_console.auth import SHARED_TOKEN_ACTOR, StaffIdentity
    from fastapi import HTTPException

    monkeypatch.setenv(FLAG, mode)
    a, other = org(), org()

    def may(who, one: Org) -> bool:
        staff = (StaffIdentity(actor=SHARED_TOKEN_ACTOR) if who is KEY else
                 StaffIdentity(actor=who.email, operator_id=who.id, role="admin", session_id="s"))
        with eng.begin() as conn:
            try:
                main._require_named_usage(conn, staff, one.id)
            except HTTPException as exc:
                assert exc.status_code == 403
                return False
        return True

    assert may(person("admin"), a) and may(person("super_admin"), a)
    assert may(person("viewer", named=True), a) and not may(person("viewer"), a)
    # The role comes from the row and not from the identity, which says admin here.
    assert not may(person("editor"), a)
    assert may(person("admin", a), a) and not may(person("admin", a), other)
    assert may(person("viewer", a, named=True), a) and not may(person("viewer", a, named=True), other)
    assert not may(person("admin", status="suspended"), a)
    assert not may(KEY, a)


# ── Two writes at the same time ────────────────────────────────────────────


def _waits(eng, done: Callable[[], bool], what: str, kind: str = "%") -> None:
    """Return when one backend of this database waits for a lock of another."""
    deadline = time.monotonic() + HANG_S
    while True:
        with eng.connect() as conn:
            if conn.execute(text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND wait_event_type = 'Lock' AND query ILIKE :k"), {"k": kind}).scalar_one():
                return
        assert time.monotonic() < deadline and not done(), what
        time.sleep(0.05)


def test_a_promotion_and_an_assignment_at_once_never_both_pass(client, eng, person, org, give, on):
    from customer_console import store

    a, b, who, one = person("super_admin"), person("super_admin"), person("admin"), org()
    with ThreadPoolExecutor(2) as pool:
        with eng.begin() as conn:
            store.lock_staff_list(conn)
            runs = [pool.submit(give, a, who, "assigned", one),
                    pool.submit(client.patch, f"/operators/{who.id}", headers=b.auth,
                                json={"role": "super_admin"})]
            _waits(eng, lambda: False, "no write waited for the lock of the staff list")
        answers = [r.result(timeout=HANG_S).status_code for r in runs]
    assert sorted(answers) == [200, 409]


@pytest.fixture
def purge(client, person):
    wide = person("admin")
    return lambda one: client.post("/orgs/purge", headers=wide.auth,
                                   json={"org_slug": one.slug, "confirm": one.slug, "reason": "a test"})


def test_a_purge_that_comes_first_makes_the_assignment_wait_and_then_404(
        client, eng, person, org, give, purge, on):
    """Without the lock of the purge this is a deadlock. The purge deletes the link
    first, the write holds the customer and waits for that link, and the purge then
    waits for the customer to change its slug."""
    top, gone, other = person("super_admin"), org("deleted"), org()
    who = person("viewer", gone)
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO control_audit (organization_id, actor, action, detail) "
                          "VALUES (:o, 'm@customer.example', 'member.add', '{}')"), {"o": gone.id})
    with ThreadPoolExecutor(2) as pool:
        with eng.begin() as hold:
            # The purge deletes the links, and then it waits here.
            hold.execute(text("SELECT id FROM control_audit WHERE organization_id = :o FOR UPDATE"),
                         {"o": gone.id})
            first = pool.submit(purge, gone)
            _waits(eng, first.done, "the purge never reached the record", "%control_audit%")
            second = pool.submit(give, top, who, "assigned", gone, other)
            deadline = time.monotonic() + HANG_S
            while True:
                with eng.connect() as conn:
                    if conn.execute(text(
                            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                            "AND wait_event_type = 'Lock'")).scalar_one() >= 2:
                        break
                assert time.monotonic() < deadline and not second.done(), "the assignment never waited"
                time.sleep(0.05)
        purged, given = first.result(timeout=HANG_S), second.result(timeout=HANG_S)
    assert (purged.status_code, given.status_code) == (200, 404), (purged.text, given.text)
    assert purged.json()["deleted"]["operator_customer"] == 1
    assert _holds(eng, who) == ("assigned", set())


@pytest.fixture
def filled(eng, org) -> Callable[..., Org]:
    """A customer that has one row in each table whose rows a door locks."""
    def make(status: str = "deleted") -> Org:
        one = org(status)
        with eng.begin() as conn:
            conn.execute(text("INSERT INTO llm_api_key (organization_id, prefix, key_hash) "
                              "VALUES (:o, :p, 'x')"), {"o": one.id, "p": f"cc_live_{one.id[-12:]}"})
            conn.execute(text("INSERT INTO provider_credential (organization_id, provider, secret_enc) "
                              "VALUES (:o, 'openai', 'x')"), {"o": one.id})
            who = conn.execute(text("INSERT INTO user_identity (email) VALUES (:e) "
                                    "ON CONFLICT (email) DO UPDATE SET email = EXCLUDED.email RETURNING id"),
                               {"e": _WHO}).scalar_one()
            conn.execute(text("INSERT INTO org_membership (organization_id, user_identity_id, role, status) "
                              "VALUES (:o, :w, 'member', 'active')"), {"o": one.id, "w": who})
            conn.execute(text("INSERT INTO seat_grant (organization_id, plan_slug, quantity_purchased, reason) "
                              "VALUES (:o, 'max', 5, 'test'), (:o, 'core', 5, 'test')"), {"o": one.id})
            conn.execute(text("INSERT INTO seat_assignment (organization_id, user_identity_id, plan_slug) "
                              "VALUES (:o, :w, 'max')"), {"o": one.id, "w": who})
            conn.execute(text("INSERT INTO seat_tier_change (organization_id, user_identity_id, from_tier, "
                              "to_tier, effective_at) VALUES (:o, :w, 'max', 'core', now() + interval '9 days')"),
                         {"o": one.id, "w": who})
        return one
    return make


WRITES = [k for k in PROBES if k[0] == "POST" and k != ("POST", "/orgs/purge")]


def _filled_probe(client, who, key, one: Org):
    """The probe, aimed at the rows of ``filled``. So the door locks one of them."""
    kwargs = PROBES[key](one.slug)
    aim = {("POST", "/keys/revoke"): {"prefix": f"cc_live_{one.id[-12:]}"},
           ("POST", "/billing/seats/release"): {"plan_slug": "max"},
           ("POST", "/registry/seats/release"): {"plan_slug": "max"}}
    kwargs["json"].update(aim.get(key, {}))
    return client.request(key[0], key[1].replace("{provider_id}", "openai"), headers=_auth(who), **kwargs)


@pytest.fixture
def good_key(monkeypatch):
    from customer_console import key_check

    ok = key_check.KeyResult(ok=True, status=200, said="", live=frozenset())
    monkeypatch.setattr(key_check, "check", lambda *_a, **_k: ok)


@pytest.mark.parametrize("status", ["deleted", "active"])
@pytest.mark.parametrize("key", WRITES, ids=[f"{m} {p}" for m, p in WRITES])
def test_a_purge_and_each_write_of_a_customer_never_lock_each_other(
        client, eng, person, filled, purge, good_key, key, status):
    """With the flag OFF. The door holds its row and waits at its record, and then
    the purge starts. The record needs the customer (a foreign key), so a purge that
    holds the customer FOR UPDATE and waits for that row is a deadlock.

    ``active``: the customer becomes deleted after the door read its state, so also
    a door that refuses a deleted customer holds its rows here.
    """
    one, wide = filled(status), person("admin")
    with ThreadPoolExecutor(2) as pool:
        with eng.connect() as hold, hold.begin():
            hold.execute(text("LOCK TABLE control_audit IN SHARE MODE"))
            door = pool.submit(_filled_probe, client, wide, key, one)
            _count_waits(eng, 1, door.done)
            if status == "active" and key not in {("POST", "/orgs/lifecycle"), ("POST", "/registry/orgs/rename")}:
                # These two hold the row of the customer itself.
                with eng.begin() as conn:
                    conn.execute(text("UPDATE organization SET status = 'deleted' WHERE id = :o"), {"o": one.id})
            late = pool.submit(purge, one)
            _count_waits(eng, 1 if door.done() else 2, late.done)
        done, purged = door.result(timeout=HANG_S), late.result(timeout=HANG_S)
    assert done.status_code != 500 and purged.status_code in {200, 409}, (done.text, purged.text)


def _count_waits(eng, n: int, done: Callable[[], bool]) -> None:
    """Wait until *n* backends wait for a lock, or until *done*."""
    deadline = time.monotonic() + HANG_S
    while not done():
        with eng.connect() as conn:
            if conn.execute(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                                 "AND wait_event_type = 'Lock'")).scalar_one() >= n:
                return
        assert time.monotonic() < deadline, "nothing waited, and nothing ended"
        time.sleep(0.02)


def test_the_two_revokes_do_lock_a_row_and_then_wait(client, eng, person, filled):
    """The test above proves nothing for a door that locks no row of the purge."""
    wide = person("admin")
    for key in (("POST", "/keys/revoke"), ("POST", "/providers/credentials/revoke")):
        r = _filled_probe(client, wide, key, filled())
        assert r.status_code == 200 and r.json().get("revoked"), r.text


@pytest.mark.parametrize("key", [("POST", "/keys/revoke"), ("POST", "/providers/credentials/revoke")],
                         ids=["keys", "credentials"])
def test_a_natural_race_of_a_purge_and_a_revoke_makes_no_500(client, eng, person, filled, purge, key):
    import random

    wide, seen = person("admin"), set()
    with ThreadPoolExecutor(2) as pool:
        for _ in range(60):
            one = filled()
            first = pool.submit(purge, one)
            time.sleep(random.random() * 0.012)
            seen |= {first.result, pool.submit(_filled_probe, client, wide, key, one).result}
        codes = {f(timeout=HANG_S).status_code for f in seen}
    assert codes <= {200, 404}


# ── The live key check, which runs between two transactions ────────────────


@pytest.mark.parametrize("change", ["purged", "taken"])
def test_a_connect_whose_customer_goes_away_during_the_key_check_stores_nothing(
        client, eng, person, org, purge, enforce, monkeypatch, change):
    from customer_console import key_check

    one = org("deleted" if change == "purged" else "active")
    who = person("admin", one)

    def slow(*_a, **_k):
        if change == "purged":
            assert purge(one).status_code == 200
        else:
            with eng.begin() as conn:
                conn.execute(text("DELETE FROM operator_customer"))
        return key_check.KeyResult(ok=True, status=200, said="", live=frozenset())

    monkeypatch.setattr(key_check, "check", slow)
    r = _probe(client, who, ("POST", "/catalog/providers/{provider_id}/connect"), one.slug)
    assert r.status_code == 404, r.text
    with eng.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM provider_credential WHERE organization_id = :o"),
                            {"o": one.id}).scalar_one() == 0


def test_a_connect_for_the_platform_reads_the_scope_again(client, eng, person, enforce, monkeypatch):
    """No customer named. The person gets the scope ``assigned`` during the check."""
    from customer_console import key_check

    who = person("admin")

    def slow(*_a, **_k):
        with eng.begin() as conn:
            conn.execute(text("UPDATE operator SET customer_scope = 'assigned' WHERE id = CAST(:i AS UUID)"),
                         {"i": who.id})
        return key_check.KeyResult(ok=True, status=200, said="", live=frozenset())

    monkeypatch.setattr(key_check, "check", slow)
    count = lambda: _tables(eng)["provider_credential"]  # noqa: E731
    before = count()
    assert _probe(client, who, ("POST", "/catalog/providers/{provider_id}/connect"), None).status_code == 403
    assert count() == before


def test_a_connect_for_only_spaces_never_reaches_the_platform(client, eng, person, good_key):
    before = _tables(eng)["provider_credential"]
    r = _probe(client, person("admin"), ("POST", "/catalog/providers/{provider_id}/connect"), "   ")
    assert r.status_code == 404 and _tables(eng)["provider_credential"] == before


def test_a_staff_id_that_is_no_uuid_is_422(client, person, on):
    top = person("super_admin")
    bad = Person("not-a-uuid", "", "")
    for path, body in (("scope", {"customer_scope": "all"}), ("named-usage", {"named_usage": True})):
        assert client.patch(f"/operators/{bad.id}/{path}", headers=top.auth, json=body).status_code == 422


def test_an_assignment_that_comes_first_makes_the_purge_wait(eng, person, org, purge):
    from customer_console import store

    gone, who = org("deleted"), person("viewer")
    with ThreadPoolExecutor(1) as pool:
        with eng.begin() as conn:
            store.lock_staff_list(conn)
            store.operator_by_id(conn, who.id, for_update=True)
            [held] = store.lock_customers(conn, [gone.slug])
            late = pool.submit(purge, gone)
            _waits(eng, late.done, "the purge did not wait for the assignment")
            store.operator_set_scope(conn, operator_id=who.id, scope="assigned",
                                     organization_ids=[str(held["id"])], added_by=None)
        r = late.result(timeout=HANG_S)
    assert r.status_code == 200, r.text
    assert r.json()["deleted"]["operator_customer"] == 1
    assert _holds(eng, who) == ("assigned", set())


def test_the_customers_are_locked_in_the_order_of_the_id(eng, org):
    from customer_console import store

    made = [org() for _ in range(6)]
    with eng.begin() as conn:
        rows = store.lock_customers(conn, [o.slug for o in reversed(made)])
    assert [str(r["id"]) for r in rows] == sorted(o.id for o in made)


# ── Part B: the lists and the totals of the own customers ──────────────────
#
# ⚠️ The fence of this part is `test_data_outside_the_scope_changes_no_byte`. A new
# list adds its path to `LISTS`, or `test_each_list_row_is_read_here` fails.

LISTS: dict[tuple[str, str], list[dict]] = {
    ("GET", "/orgs"): [{}],
    ("GET", "/providers/credentials"): [{}, {"include_revoked": "true"}],
    ("GET", "/activity"): [{}, {"limit": "2"}, {"action": "key.issue"}, {"action": "refused"},
                           {"actor": "boss@staff.example"}],
    ("GET", "/activity/actions"): [{}],
    ("GET", "/activity/last"): [{"target": ["tier:tier-fast", "org_key:cc_live_x"]}],
    ("GET", "/admin/usage/orgs"): [{}, {"days": "7"}, {"older": "true"}, {"from": "2026-01-01", "to": "2026-01-05"}],
    ("GET", "/admin/usage/daily"): [{}, {"days": "3"}, {"older": "true"}, {"org_slug": ""}],
    ("GET", "/catalog/models"): [{}],
    ("GET", "/operators"): [{}],
}


def test_each_list_row_is_read_here():
    from customer_console.operator_roles import MATRIX

    lists = {k for k, r in MATRIX.items() if r.scope == "list"}
    assert set(LISTS) == lists | {("GET", "/admin/usage/daily"), ("GET", "/activity")}


@pytest.fixture
def busy(eng) -> Callable[..., None]:
    """Give a customer one row in each table that a list reads."""
    def make(one: Org, *, calls: int = 1, by: str = "boss@staff.example") -> None:
        n = uuid.uuid4().hex
        with eng.begin() as conn:
            run = lambda sql, **k: conn.execute(text(sql), {"o": one.id, "n": n, **k})  # noqa: E731
            run("INSERT INTO org_subscription (organization_id, status, provider) "
                "VALUES (:o, 'active', 'manual') ON CONFLICT DO NOTHING")
            run("INSERT INTO seat_grant (organization_id, plan_slug, quantity_purchased, reason) "
                "VALUES (:o, 'core', 3, 'test')")
            who = run("INSERT INTO user_identity (email) VALUES (:n || '@member.example') RETURNING id").scalar_one()
            run("INSERT INTO seat_assignment (organization_id, user_identity_id, plan_slug) "
                "VALUES (:o, :w, 'core')", w=who)
            run("INSERT INTO llm_api_key (organization_id, prefix, key_hash) VALUES (:o, 'cc_live_' || :n, 'x')")
            run("INSERT INTO provider_credential (organization_id, provider, secret_enc, label, revoked_at) "
                "VALUES (:o, 'openai', 'x', 'byok-' || :n, now())")
            run("INSERT INTO credit_ledger (organization_id, delta, reason, ref) VALUES (:o, 70, 'manual', :n)")
            lot = run("INSERT INTO credit_lot (organization_id, source, credits, credits_used, price_paid_inr) "
                      "VALUES (:o, 'purchase', 90, 40, 45) RETURNING id").scalar_one()
            run("INSERT INTO credit_draw (organization_id, lot_id, credits, created_at) "
                "VALUES (:o, :l, 5, now() - interval '2 days'), (:o, NULL, 1, now() - interval '9 days')", l=lot)
            for i in range(calls):
                for fault, rank in ((None, 1), ("usage_partition", 2), ("client_left", 1)):
                    run("INSERT INTO usage_event (organization_id, user_email, model, tier, task, prompt_tokens, "
                        "provider_cost_usd, billed_credits, request_id, metering_fault, served_rank, created_at) "
                        "VALUES (:o, :n || '@member.example', 'openai/gpt-x', 'tier-fast', 'chat', 11, 0.5, 2, "
                        ":r, :f, :k, now() - interval '1 day')", r=f"{n}{i}{fault}", f=fault, k=rank)
            run("INSERT INTO control_audit (organization_id, actor, actor_kind, action, target_kind, target_id) "
                "VALUES (:o, :b, 'staff', 'key.issue', 'org_key', :n), (:o, :b, 'staff', 'only.' || :n, 'org', :o), "
                "(:o, :b, 'staff', 'key.issue', 'org_key', 'cc_live_x')",
                b=by)
    return make


def _lists(client, who) -> dict[tuple, bytes]:
    out = {}
    for (method, path), queries in LISTS.items():
        for q in queries:
            r = client.request(method, path, headers=_auth(who), params=q)
            assert r.status_code == 200, (path, q, r.text)
            out[(path, json.dumps(q))] = r.content
    return out


@pytest.mark.parametrize("held", [2, 1, 0])
def test_data_outside_the_scope_changes_no_byte(client, eng, person, org, busy, enforce, held):
    """🔴 The one rule of the lists. An id, a count, a total, a cursor or an order that
    moves with another customer gives that customer away."""
    mine = [org() for _ in range(held)]
    who, other = person("admin", *mine, assigned=True), org()
    for one in mine:
        busy(one)
    before = _lists(client, who)
    # The other customer is new, old, larger, and the person acted on it too.
    for one, calls in ((other, 6), (org(), 1), (org("deleted"), 1)):
        busy(one, calls=calls)
        busy(one, by=who.email)
    with eng.begin() as conn:
        conn.execute(text("UPDATE credit_draw SET created_at = now() - interval '90 days' "
                          "WHERE organization_id = :o"), {"o": other.id})
        # Acts of other people that name no customer, and a use of the shared key.
        for action, kind in (("operator.add", "staff"), ("catalog.binding", "staff"), ("refused", "staff"),
                             ("operator.breakglass", "breakglass")):
            conn.execute(text("INSERT INTO control_audit (actor, actor_kind, action) VALUES "
                              "('else@staff.example', :k, :a)"), {"a": action, "k": kind})
    after = _lists(client, who)
    moved = {k: (before[k][:3000], after[k][:3000]) for k in before if before[k] != after[k]}
    assert not moved, moved
    said = b"".join(after.values()).decode()
    assert other.slug not in said and other.id not in said
    # The same reads of a person with all customers do move. So the test can fail.
    assert other.slug in b"".join(_lists(client, person("viewer")).values()).decode()


#: The four statements of ``store`` that take the start date AND the customers of a
#: person, and what each one gives for the own customer: with ``older``, and without.
JOINED = {
    "draws_by_org": (lambda got: {k: int(v["unbacked_credits"]) for k, v in got["rows"].items()}, {"mine": 11}, {"mine": 1}),
    "unbilled_fleet_total": (lambda got: (got["orgs"], got["calls"]), (1, 2), (1, 1)),
    "usage_by_org": (lambda got: ({r["slug"]: int(r["credits"]) for r in got["rows"]}, got["total"]),
                     ({"mine": 11}, 1), ({"mine": 1}, 1)),
    "usage_daily": (lambda got: sum(int(r["credits"]) for r in got), 11, 1),
}


@pytest.mark.parametrize("name", JOINED)
def test_the_start_date_and_the_customers_of_a_person_bind_together(eng, person, org, name):
    """🔴 A read that loses one of the two shows the totals of all customers, or the
    use of the time before the clean start."""
    from customer_console import store

    mine, other = org(), org()
    who, (read, all_, kept) = person("viewer", mine), JOINED[name]
    with eng.begin() as conn:
        # The other customers of the database have no use, so a lost filter shows `other` only.
        for one, now_, before in ((mine, 1, 10), (other, 100, 1000)):
            conn.execute(text(  # a start date is a midnight in India
                "UPDATE organization SET counts_from = date_trunc('day', now() - interval '2 days', 'Asia/Kolkata') "
                "WHERE id = :o"), {"o": one.id})
            for credits, ago in ((now_, 1), (before, 5)):
                values = {"o": one.id, "c": credits, "d": ago}
                conn.execute(text("INSERT INTO credit_draw (organization_id, credits, created_at) "
                                  "VALUES (:o, :c, now() - make_interval(days => :d))"), values)
                conn.execute(text(
                    "INSERT INTO usage_event (organization_id, model, tier, billed_credits, metering_fault, request_id, "
                    "created_at) VALUES (:o, 'm', 'tier-fast', :c, 'usage_partition', gen_random_uuid()::text, now() - make_interval(days => :d))"), values)
    with eng.connect() as conn:
        for older, want in ((True, all_), (False, kept)):
            got = read(getattr(store, name)(conn, days=30, held_by=who.id, older=older))
            said = json.dumps(got).replace(mine.slug, "mine")
            assert said == json.dumps(want), (older, said)
            # With no filter of the person the other customer counts too. So the test can fail.
            assert read(getattr(store, name)(conn, days=30, older=older)) != got


@pytest.mark.parametrize("name", ["last_seen_by_org", "live_key_count_by_org", "credit_balance_by_org"])
def test_a_map_of_all_customers_holds_the_own_ones_only(eng, person, org, name):
    """The page reads these maps by an own customer, so no answer shows a lost filter."""
    from customer_console import store

    mine, other = org(), org()
    who = person("viewer", mine)
    with eng.connect() as conn:
        assert set(getattr(store, name)(conn, held_by=who.id)) == {mine.slug}
        assert {mine.slug, other.slug} <= set(getattr(store, name)(conn))


def test_the_burn_and_the_open_holds_are_of_the_own_customers(eng, person, org):
    """The two reads of the credit limit (task 7139) that the customer list takes."""
    from customer_console import store

    mine, other = org(), org()
    who = person("viewer", mine)
    with eng.begin() as conn:
        for one in (mine, other):
            conn.execute(text("INSERT INTO usage_event (organization_id, model, tier, billed_credits, metering_fault, "
                              "request_id) VALUES (:o, 'm', 'tier-fast', 7, 'usage_partition', gen_random_uuid()::text)"),
                         {"o": one.id})
            conn.execute(text("INSERT INTO credit_ledger (organization_id, delta, reason, ref) "
                              "VALUES (:o, -5, 'hold', gen_random_uuid()::text)"), {"o": one.id})
    with eng.connect() as conn:
        for read, want in ((partial(store.recent_burn_by_org, conn, days=7), 7),
                           (partial(store.open_holds_by_org, conn), 5)):
            assert read(held_by=who.id) == {str(mine.id): want}
            assert {str(mine.id), str(other.id)} <= set(read())


def test_the_last_change_is_the_newest_one_that_the_person_can_read(client, eng, person, org, enforce):
    """OPC-ID-5 meets part B. The row of another customer hides no own row under it."""
    mine, other = org(), org()
    who, key, tier = person("viewer", mine), f"cc_live_{uuid.uuid4().hex[:8]}", f"t-{uuid.uuid4().hex[:8]}"

    def act(kind: str, id_: str, action: str, actor: str, one: Org | None, ago: int) -> None:
        with eng.begin() as conn:
            conn.execute(text(
                "INSERT INTO control_audit (organization_id, actor, actor_kind, action, target_kind, target_id, detail, "
                "created_at) VALUES (:o, :a, 'staff', :n, :k, :i, '{}', now() - make_interval(mins => :m))"),
                {"o": one and one.id, "a": actor, "n": action, "k": kind, "i": id_, "m": ago})

    act("org_key", key, "key.issue", "own@staff.example", mine, 9)
    act("org_key", key, "key.revoke", "else@staff.example", other, 1)
    act("org", other.id, "org.lifecycle", "else@staff.example", other, 1)
    act("tier", tier, "catalog.binding", who.email, None, 9)
    act("tier", tier, "catalog.unbind", "else@staff.example", None, 1)
    asked = {"target": [f"org_key:{key}", f"org:{other.id}", f"tier:{tier}"]}

    def last(p: Person) -> set[tuple[str, str]]:
        return {(r["target_kind"], r["action"]) for r in client.get(
            "/activity/last", headers=p.auth, params=asked).json()["last"]}

    assert last(who) == {("org_key", "key.issue"), ("tier", "catalog.binding")}
    assert last(person("viewer")) == {("org_key", "key.revoke"), ("org", "org.lifecycle"), ("tier", "catalog.unbind")}
    # A target of a customer outside answers as a target with no record.
    outside, nothing = (client.get("/activity/last", headers=who.auth, params={"target": f"org:{i}"})
                        for i in (other.id, uuid.uuid4()))
    assert (outside.status_code, outside.content) == (nothing.status_code, nothing.content) == (
        200, b'{"last":[],"scope":"assigned"}')


def test_a_list_holds_the_whole_row_of_each_own_customer(client, person, org, busy, enforce):
    a, b, other = org(), org(), org()
    for one in (a, b, other):
        busy(one)
    who, wide = person("viewer", a, b), person("viewer")
    read = lambda p, path: client.get(path, headers=p.auth).json()  # noqa: E731
    own = {a.slug, b.slug}
    for path, rows, slug in (("/orgs", "organizations", "slug"), ("/admin/usage/orgs", "rows", "slug"),
                             ("/providers/credentials?include_revoked=true", "credentials", "org_slug")):
        mine, all_ = read(who, path), read(wide, path)
        assert mine[rows] == [r for r in all_[rows] if r[slug] in own] and len(mine[rows]) == 2, path
        assert mine["scope"] == "assigned" and "scope" not in all_
    usage = read(who, "/admin/usage/orgs")
    assert (usage["total"], usage["shown"]) == (2, 2)
    assert (usage["unbilledOrgs"], usage["unbilledCallsTotal"], usage["clientLeftCallsTotal"]) == (2, 2, 2)
    daily = read(who, "/admin/usage/daily")
    assert sum(d["calls"] for d in daily["days"]) == 6 and daily["scope"] == "assigned"
    # One named customer is that customer, with no filter beside it.
    assert "scope" not in read(who, f"/admin/usage/daily?org_slug={a.slug}")


def test_a_silent_customer_outside_is_not_named(client, eng, person, org, enforce):
    mine, other = org(), org()
    with eng.begin() as conn:
        for one in (mine, other):
            conn.execute(text("INSERT INTO credit_ledger (organization_id, delta, reason) VALUES (:o, 9, 'manual')"),
                         {"o": one.id})
    read = lambda p: client.get("/admin/usage/orgs", headers=p.auth).json()["silentSlugs"]  # noqa: E731
    assert read(person("viewer", mine)) == [mine.slug]
    assert {mine.slug, other.slug} <= set(read(person("viewer")))


def test_the_list_of_models_has_no_number_of_all_customers(client, person, org, busy, enforce):
    """§11.4: the models, without the credits, the cost and the margin."""
    mine = org()
    busy(mine)
    read = lambda p: client.get("/catalog/models", headers=p.auth).json()  # noqa: E731
    limited, wide = read(person("viewer", mine)), read(person("viewer"))
    assert wide["tier_margins"] and "scope" not in wide
    assert limited["tier_margins"] == [] and limited["failovers"] == [] and limited["scope"] == "assigned"
    same = set(wide) - {"tier_margins", "failovers"}
    assert {k: limited[k] for k in same} == {k: wide[k] for k in same}


def test_a_page_of_activity_never_shows_that_rows_are_hidden(client, eng, person, org, enforce):
    from customer_console import operator_activity

    mine, other = org(), org()
    who = person("viewer", mine)
    with eng.begin() as conn:
        for i in range(12):
            conn.execute(text("INSERT INTO control_audit (organization_id, actor, action, created_at) VALUES "
                              "(:o, 'boss@staff.example', :a, now() - make_interval(mins => :i))"),
                         {"o": mine.id if i % 3 == 2 else other.id, "a": f"act.{i}", "i": i})
    seen, cursor, ids = [], None, set()
    while True:
        page = client.get("/activity", headers=who.auth,
                          params={"limit": 2, **({"cursor": cursor} if cursor else {})}).json()
        ids |= {r["id"] for r in page["activity"]}
        seen += [r["action"] for r in page["activity"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
        assert len(page["activity"]) == 2, "a short page with a cursor"
        assert operator_activity.decode_cursor(cursor).row_id in ids
    assert seen == ["act.2", "act.5", "act.8", "act.11"]
    # A cursor of a hidden row, made by hand, opens nothing.
    with eng.begin() as conn:
        at, row = conn.execute(text("SELECT created_at, id FROM control_audit WHERE action = 'act.4'")).one()
    page = client.get("/activity", headers=who.auth,
                      params={"cursor": operator_activity.encode_cursor(at, str(row))}).json()
    assert [r["action"] for r in page["activity"]] == ["act.5", "act.8", "act.11"]


def test_the_own_acts_that_name_no_customer_are_read_and_the_others_are_not(client, eng, person, org, enforce):
    mine, other = org(), org()
    who = person("admin", mine)
    with eng.begin() as conn:
        for actor, kind, action, on in (
            (who.email, "staff", "catalog.binding", None), ("else@staff.example", "staff", "operator.add", None),
            (who.email, "staff", "own.outside", other.id), ("else@staff.example", "staff", "their.inside", mine.id),
            # This record holds the ids of customers, and it names none.
            (who.email, "staff", "operator.scope", None),
            # A member of a customer can have the same address. It is no staff person.
            (who.email, "member", "seat.request", None)):
            conn.execute(text("INSERT INTO control_audit (organization_id, actor, actor_kind, action) "
                              "VALUES (:o, :a, :k, :c)"), {"o": on, "a": actor, "k": kind, "c": action})
    body = client.get("/activity", headers=who.auth).json()
    assert {r["action"] for r in body["activity"]} == {"catalog.binding", "their.inside"}
    assert body["breakglass_uses_7d"] is None and body["scope"] == "assigned"
    assert client.get("/activity/actions", headers=who.auth).json() == {
        "actions": ["catalog.binding", "their.inside"], "scope": "assigned"}


@pytest.mark.parametrize("mode", ["", "off", "report", "enforce"])
def test_a_refused_row_names_its_customer_only_with_enforce(client, eng, person, org, monkeypatch, mode):
    monkeypatch.setenv(FLAG, mode)
    one, wide = org("deleted"), person("admin")
    r = client.post("/registry/members", headers=wide.auth, json={"org_slug": one.slug, "member_email": _WHO})
    assert r.status_code == 403, r.text
    with eng.begin() as conn:
        row = conn.execute(text("SELECT organization_id, target_id FROM control_audit WHERE action = 'refused'")).one()
    assert row.target_id == "POST /registry/members"
    assert (row.organization_id and str(row.organization_id)) == (one.id if mode == "enforce" else None)


def _all_rows(client, who) -> list:
    """Each row of Activity, page by page, without its id and its time. A page of 2,
    so a hidden row in between would move a page border or a cursor."""
    out, cursor = [], None
    while True:
        page = client.get("/activity", headers=_auth(who),
                          params={"limit": 2, **({"cursor": cursor} if cursor else {})}).json()
        out.append([(r["actor"], r["action"], r["org_slug"], r["org_name"], json.dumps(r["detail"]))
                    for r in page["activity"]])
        cursor = page["next_cursor"]
        if cursor is None:
            return [*out, client.get("/activity/actions", headers=_auth(who)).json()]


def _every_write() -> list[tuple[str, str]]:
    from customer_console.operator_roles import MATRIX

    # The sign-out takes no body and refuses nobody, and it ends the session.
    return [k for k in MATRIX if k[0] != "GET" and k != ("DELETE", "/operators/session")]


@pytest.mark.parametrize("role", ["viewer", "admin"])
@pytest.mark.parametrize("key", _every_write(), ids=lambda k: f"{k[0]} {k[1]}")
def test_a_refused_row_never_says_which_names_are_real(client, eng, person, org, enforce, monkeypatch, key, role):
    """🔴 Each write route, refused by the rank, the scope class, the scope or the body.
    A real customer outside and a free name leave the same Activity for that person."""
    monkeypatch.setenv(SUPER, "1")
    other, free = org(), f"co-{uuid.uuid4().hex[:10]}"
    said = []
    for name in (other.slug, free):
        # Two people with the same history, so each one reads the row of one name only.
        who = person(role, org())
        before = _all_rows(client, who)
        codes = []
        for body in ({}, {"slug": name, "org_slugs": [name], "name": "N", "owner_email": _WHO,
                          "deployment_label": "box", "customer_scope": "assigned", "named_usage": True},
                     PROBES[key](name)["json"] if key in PROBES else {},
                     {"actor_email": _WHO, "member_email": _WHO, "plan_slug": "projects", "confirm": "no"}):
            path = key[1].replace("{provider_id}", "openai").replace("{operator_id}", who.id)
            codes.append(client.request(key[0], path, headers=who.auth, json={**body, "org_slug": name}).status_code)
        assert 500 not in codes
        text_ = json.dumps([before, _all_rows(client, who), codes])
        said.append(text_.replace(name, "<name>").replace(who.email, "<me>").replace(who.id, "<id>"))
    assert said[0] == said[1]
    assert other.slug not in said[0]


def test_the_rows_of_the_time_before_enforce_stay_hidden(client, eng, person, org, enforce):
    who, other = person("admin", org()), org()
    before = _all_rows(client, who)
    with eng.begin() as conn:
        for target in ("POST /keys", "POST /catalog/feed/sync", None):
            conn.execute(text("INSERT INTO control_audit (actor, actor_kind, action, target_kind, target_id, detail) "
                              "VALUES (:a, 'staff', 'refused', 'route', :t, CAST(:d AS jsonb))"),
                         {"a": who.email, "t": target, "d": json.dumps({"why": f"no organization {other.slug!r}"})})
    assert _all_rows(client, who) == before


def test_which_own_refused_rows_a_person_reads(client, eng, person, org, enforce):
    mine, other = org(), org()
    who, viewer = person("admin", mine), person("viewer", mine)
    post = lambda p, path, **b: client.post(path, headers=p.auth, json=b).status_code  # noqa: E731
    assert post(who, "/orgs/lifecycle", org_slug=mine.slug, target="deleted", reason="x") == 409
    assert post(who, "/catalog/feed/sync", org_slug=other.slug) == 403
    assert post(who, "/keys", org_slug=other.slug, label="x") == 404
    assert post(viewer, "/keys", org_slug=other.slug, label="x") == 403
    rows = lambda p, **q: [(r["org_slug"], r["detail"]["path"]) for r in  # noqa: E731
                           client.get("/activity", headers=p.auth, params=q).json()["activity"]]
    # The own customer, whoever acted. The refusal by the class and the one by the rank
    # came before a name was read, so each one is an own act with no customer.
    assert rows(who) == [(None, "/catalog/feed/sync"), (mine.slug, "/orgs/lifecycle")]
    assert rows(viewer) == [(None, "/keys"), (mine.slug, "/orgs/lifecycle")]
    # A person with all customers reads who tried the real one.
    assert rows(person("viewer"), org_slug=other.slug) == [(other.slug, "/keys")]


#: Text that Postgres cannot hold. A lone surrogate is legal in the JSON of a call.
BAD = pytest.mark.parametrize("bad", ["\x00", "a\x00b", "\ud800", "a\udfffb"],
                              ids=["nul", "nul-inside", "surrogate", "surrogate-inside"])


def _raw(client, who, path: str, **body):
    """``json=`` of the client cannot send a lone surrogate."""
    return client.post(path, headers={**who.auth, "Content-Type": "application/json"}, content=json.dumps(body))


@BAD
@pytest.mark.parametrize("mode", ["off", "enforce"])
def test_a_name_that_postgres_cannot_hold_still_leaves_one_row(client, eng, person, org, monkeypatch, mode, bad):
    monkeypatch.setenv(FLAG, mode)
    who = person("viewer", org())
    for n, path in enumerate(("/keys", "/catalog/feed/sync"), start=1):
        assert _raw(client, who, path, org_slug=bad, label="x").status_code == 403
        assert len(_rows(eng, "refused")) == n


@BAD
def test_the_lookup_reads_it_as_a_name_that_nobody_has(client, eng, person, org, enforce, bad):
    who = person("admin", org())
    for n, (path, more) in enumerate((("/keys", {"label": "x"}), ("/orgs/lifecycle", {"target": "suspended"}),
                                      ("/orgs/purge", {"confirm": bad})), start=1):
        r = _raw(client, who, path, org_slug=bad, **more)
        assert (r.status_code, r.json()) == (404, {"detail": f"no organization {bad!r}"})
        assert len(_rows(eng, "refused")) == n


@BAD
@pytest.mark.parametrize("mode", ["off", "report", "enforce"])
def test_typed_text_that_postgres_cannot_hold_is_refused_with_one_row(
    client, eng, person, org, monkeypatch, mode, bad):
    monkeypatch.setenv(FLAG, mode)
    mine = org()
    who = person("admin", mine)
    for n, (path, more) in enumerate((("/keys", {"label": bad}),
                                      ("/orgs/lifecycle", {"target": "suspended", "reason": bad})), start=1):
        r = _raw(client, who, path, org_slug=mine.slug, **more)
        assert r.status_code == 422 and bad not in r.json()["detail"]
        assert len(_rows(eng, "refused")) == n
    assert not _rows(eng, "key.issue")
    with eng.begin() as conn:
        assert conn.execute(text("SELECT status FROM organization WHERE slug = :s"),
                            {"s": mine.slug}).scalar_one() == "active"


@pytest.mark.parametrize("mode", ["off", "report", "enforce"])
def test_a_422_that_quotes_half_a_pair_is_an_answer_with_one_row(client, eng, person, org, monkeypatch, mode):
    """🔴 A length rule on a name makes the framework quote it, and UTF-8 cannot hold it."""
    monkeypatch.setenv(FLAG, mode)
    who = person("admin", org())
    r = _raw(client, who, "/catalog/providers/openai/connect", org_slug="a\ud800", secret="sk-made-up")
    assert r.status_code == 422
    assert [(e["loc"], e["input"]) for e in r.json()["detail"]] == [(["body", "org_slug"], "a\ufffd")]
    (row,) = _rows(eng, "refused")
    assert row["detail"]["status"] == 422 and "sk-made-up" not in json.dumps(row["detail"])


@pytest.mark.parametrize("key", _every_write(), ids=lambda k: f"{k[0]} {k[1]}")
def test_no_write_route_answers_500_to_half_a_pair(client, eng, person, org, enforce, key):
    path = key[1].replace("{provider_id}", "openai")
    who = person("admin", org())
    r = client.request(key[0], path, headers={**who.auth, "Content-Type": "application/json"},
                       content=json.dumps({"org_slug": "\ud800", "x\ud800": ["\ud800"]}))
    assert r.status_code < 500
    if "\ufffd" in r.text:
        assert len(_rows(eng, "refused")) == 1


def test_a_normal_422_is_the_one_of_the_framework_and_leaves_no_row(client, eng, person, org, enforce):
    from fastapi.exception_handlers import request_validation_exception_handler
    from fastapi.exceptions import RequestValidationError

    for body in ({}, {"org_slug": "Zoë \U0001f600 \x00", "label": 5}, {"org_slug": ["é"], "x": None}):
        errors = []
        with pytest.MonkeyPatch.context() as m:
            handler = client.app.exception_handlers[RequestValidationError]

            async def both(request, exc, handler=handler, errors=errors):
                errors.append((await request_validation_exception_handler(request, exc)).body)
                return await handler(request, exc)

            m.setitem(client.app.exception_handlers, RequestValidationError, both)
            m.setattr(client.app, "middleware_stack", None)
            r = client.post("/keys", headers=person("admin", org()).auth, json=body)
        assert r.status_code == 422 and [r.content] == errors
    client.app.middleware_stack = None
    assert not _rows(eng, "refused")


@pytest.mark.parametrize("bad", ["%00", "%ED%A0%80"], ids=["nul", "surrogate"])
@pytest.mark.parametrize("mode", ["off", "enforce"])
def test_a_path_that_postgres_cannot_hold_still_leaves_one_row(client, eng, person, monkeypatch, mode, bad):
    monkeypatch.setenv(FLAG, mode)
    r = client.delete(f"/operators/x{bad}", headers=person("viewer").auth)
    assert 400 <= r.status_code < 500
    assert [row["detail"]["path"].rstrip("\ufffd") for row in _rows(eng, "refused")] == ["/operators/x"]


def test_a_refusal_that_quotes_such_text_still_leaves_one_row(client, eng, person, org, monkeypatch):
    """Our sentence can quote the caller, so ``why`` is cleaned too. ⚠️ Only a NUL here:
    a report with a raw surrogate stops xdist. ``test_operator_scope_matrix`` has both."""
    from customer_console import main
    from fastapi import HTTPException

    def refuse(*_a, **_k):
        raise HTTPException(status_code=409, detail="no a\x00b")

    monkeypatch.setattr(main, "_typed_reason", refuse)
    mine = org()
    r = client.post("/orgs/lifecycle", headers=person("admin", mine).auth,
                    json={"org_slug": mine.slug, "target": "suspended", "reason": "x"})
    assert r.status_code == 409
    assert [row["detail"]["why"] for row in _rows(eng, "refused")] == ["no a\ufffdb"]


def test_a_route_that_reads_a_slug_on_its_own_never_says_no_name_was_read(client, eng, person, org, enforce):
    """``GLOBAL_WITH_A_SLUG``: no ``_find_org`` runs there, so the record promises nothing."""
    who, other = person("admin", org()), org()
    calls = (("POST", "/orgs/provision", {"slug": other.slug, "name": "N", "owner_email": _WHO,
                                          "deployment_label": "box"}),
             ("PATCH", f"/operators/{who.id}/scope", {"customer_scope": "assigned", "org_slugs": [other.slug]}))
    for n, (method, path, body) in enumerate(calls, start=1):
        assert client.request(method, path, headers=who.auth, json=body).status_code == 403
        rows = _rows(eng, "refused")
        assert len(rows) == n and "no_name_read" not in rows[-1]["detail"]
    assert client.get("/activity", headers=who.auth).json()["activity"] == []


def test_a_refused_call_with_an_unfinished_body_stops_nobody(client, eng, person, org, enforce):
    """🔴 The writer of the record never waits for the client with a connection held."""
    import socket
    import threading

    import httpx
    import uvicorn
    from customer_console.main import app

    who = person("viewer", org())
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    open_ = []
    try:
        deadline = time.monotonic() + HANG_S
        while not server.started:
            assert time.monotonic() < deadline
            time.sleep(0.02)
        port = server.servers[0].sockets[0].getsockname()[1]
        for _ in range(16):
            s = socket.create_connection(("127.0.0.1", port))
            s.sendall((f"POST /catalog/feed/sync HTTP/1.1\r\nHost: x\r\nAuthorization: {who.auth['Authorization']}"
                       "\r\nContent-Type: application/json\r\nContent-Length: 500\r\n\r\n{").encode())
            open_.append(s)
        time.sleep(0.5)
        other = person("viewer")
        begin = time.monotonic()
        r = httpx.get(f"http://127.0.0.1:{port}/orgs", headers=other.auth, timeout=HANG_S)
        assert r.status_code == 200 and time.monotonic() - begin < 1
    finally:
        for s in open_:
            s.close()
        server.should_exit = True
        thread.join(HANG_S)


def test_the_purge_of_a_customer_outside_finds_nothing(client, eng, person, org, enforce):
    """The console app looks in ``GET /orgs`` first, and deletes the tenant before it
    calls ``POST /orgs/purge``. So the list must not hold the customer."""
    mine, other = org("deleted"), org("deleted")
    who = person("admin", mine)
    assert [o["slug"] for o in client.get("/orgs", headers=who.auth).json()["organizations"]] == [mine.slug]
    before = _tables(eng)
    r = client.post("/orgs/purge", headers=who.auth, json={"org_slug": other.slug, "confirm": other.slug})
    assert r.status_code == 404 and _tables(eng) == before


@pytest.mark.parametrize("mode", ["", "off", "report"])
def test_with_no_enforce_each_list_is_the_one_of_a_person_with_all(client, person, org, busy, monkeypatch, mode):
    monkeypatch.setenv(FLAG, mode)
    a, b = org(), org()
    busy(a)
    busy(b)
    limited, wide = person("viewer", a), person("viewer")
    client.get("/orgs", headers=limited.auth)
    said = _lists(client, limited)
    assert said == _lists(client, wide)
    assert not [k for k, v in said.items() if b'"scope":"assigned"' in v]


def test_report_logs_each_list_that_would_be_filtered(client, person, org, monkeypatch, caplog):
    monkeypatch.setenv(FLAG, "report")
    who = person("viewer", org())
    with caplog.at_level(logging.WARNING, logger="platform.operators"):
        _lists(client, who)
        _lists(client, person("viewer"))
    said = {m.split("what=")[1] for m in caplog.messages if "operator.scope_would_refuse" in m}
    # The staff list holds no customer, so it changes for nobody.
    assert said == {f"{m} {p}" for m, p in LISTS} - {"GET /operators"}


def test_a_list_that_is_filtered_is_no_refusal_in_the_log(client, person, org, enforce, caplog):
    with caplog.at_level(logging.WARNING, logger="platform.operators"):
        _lists(client, person("viewer", org()))
    assert not [m for m in caplog.messages if "operator.scope" in m]


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_operator_scope_r8.py" in r8_lists.must_run()
