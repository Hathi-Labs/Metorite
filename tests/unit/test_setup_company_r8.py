"""R8: the company list of Setup on real rows (SH-12, ``personalization.md`` §18.15).

Against a REAL Postgres with the whole ladder, and a fresh org for each test:

- each "done when" of the table, open and then done after its real row lands,
  and the near misses that must stay open;
- the books and the CRM through the real read model of the connection registry;
- a row or a choice of org B never reaches org A, as the app role (FORCE RLS)
  and as a role that bypasses RLS (the predicate of each statement);
- a snooze by one admin shows for the other, and two writes at the same time
  lose nothing;
- a fault in one check costs that row only.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_setup_status_r8 import (
    _addr,
    _admin_dsn,
    _app_dsn,
    _new_org,
    _seed_member,
    _w_email,
    _w_profile,
)

# ⚠️ Without the gate the suite ERRORS where no ladder URL is set.
pytestmark = _DB_GATE

STAMP = "2026-11-02T10:00:00+00:00"
FLAGS = {"setup_health_orgs": "*", "crm_enabled": True, "crm_orgs": "*", "crm_forms_orgs": "*",
         "api_connections_orgs": "*", "link_connector_orgs": "", "knowledge_enabled": True,
         "knowledge_orgs": "*", "knowledge_sources": "*", "knowledge_source_google": "*"}
GRANTS = ["admin:members:read", "admin:settings:manage", "admin:members:invite",
          "admin:members:manage", "admin:access:manage", "integrations:manage",
          "feature:crm", "feature:integrations", "feature:knowledge", "feature:people"]


@pytest.fixture
def db_ns(promoted, monkeypatch):  # noqa: F811 — a fixture
    for name, value in FLAGS.items():
        monkeypatch.setattr(get_settings(), name, value, raising=False)
    return promoted


def _admin(org: str, email: str, grants: list[str] | None = None) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(grants or GRANTS, roles=["admin"]))


def _run(db, sql: str, **params: object) -> None:
    with db.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _q(db, sql: str, **params: object) -> list:
    with db.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).all())


@contextlib.contextmanager
def _tenant(org: str):
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


async def _items(org: str, user: UserContext) -> dict[str, dict]:
    from gateway.routes.shell.setup import get_company_setup

    with _tenant(org):
        return {i["id"]: i for i in (await get_company_setup(user=user))["items"]}


async def _choose(org: str, user: UserContext, item: str, field: str, value: object) -> dict:
    """The write, through the whole route and its body."""
    import httpx
    from fastapi import FastAPI
    from gateway.routes import shell

    app = FastAPI()
    app.include_router(shell.router)
    app.dependency_overrides[get_current_user] = lambda: user
    with _tenant(org):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://t") as c:
            res = await c.put(f"/shell/setup/company/{item}", json={"field": field, "value": value})
    assert res.status_code == 200, res.text
    return res.json()


# ── The rows that make an item done ─────────────────────────────────────────


def _person(db, org: str, *, boss: str | None = None, status: str = "active",
            kind: str | None = None) -> str:
    pid = str(uuid.uuid4())
    _run(db, "INSERT INTO people (id, name, email, status, skills, source, source_key, "
             "organization_id, updated_by, updated_at, manager_id, employment_type) VALUES "
             "(CAST(:i AS uuid), 'P', :e, :s, ARRAY[]::text[], 'manual', :e, CAST(:o AS uuid), "
             "'t', now(), CAST(:b AS uuid), :k)",
         i=pid, e=f"p.{pid}@sh12.test", s=status, o=org, b=boss, k=kind)
    return pid


def _deal(db, org: str) -> None:
    _run(db, "WITH s AS (INSERT INTO crm_deal_statuses (organization_id, name, position, type) "
             "VALUES (CAST(:o AS uuid), :n, 90, 'open') RETURNING id) "
             "INSERT INTO crm_deals (organization_id, name, status_id) "
             "SELECT CAST(:o AS uuid), 'D', id FROM s", o=org, n=f"S{uuid.uuid4().hex[:6]}")


def _connect(db, org: str, provider: str, status: str = "connected", *, app: str = "integrations",
             member: str | None = None, error: str | None = None, meta: dict | None = None) -> str:
    cid = str(uuid.uuid4())
    _run(db, "INSERT INTO integration_connections (id, organization_id, provider, owning_app, "
             "scope_kind, member_email, status, connected_by, last_error, provider_meta) VALUES "
             "(CAST(:i AS uuid), CAST(:o AS uuid), :p, :a, :k, :m, :s, 'x@sh12.test', :e, "
             "CAST(:j AS jsonb))",
         i=cid, o=org, p=provider, a=app, k="member" if member else "org", m=member, s=status,
         e=error, j=json.dumps(meta or {}))
    return cid


def _mode(db, org: str, mode: str) -> None:
    _run(db, "INSERT INTO crm_settings (organization_id, mode) VALUES (CAST(:o AS uuid), :m) "
             "ON CONFLICT (organization_id) DO UPDATE SET mode = :m", o=org, m=mode)


def _form(db, org: str, status: str = "live", deleted: bool = False) -> str:
    fid, did = str(uuid.uuid4()), str(uuid.uuid4())
    if status != "draft":
        _run(db, "INSERT INTO public_doors (id, organization_id, kind, ref_id, token_hash, "
                 "created_by) VALUES (CAST(:i AS uuid), CAST(:o AS uuid), 'form', :f, :t, "
                 "'a@b.test')", i=did, o=org, f=fid, t=uuid.uuid4().hex * 2)
    _run(db, "INSERT INTO crm_forms (id, organization_id, name, owner_rule, thank_you, created_by, "
             "status, door_id, deleted_at) VALUES (CAST(:f AS uuid), CAST(:o AS uuid), 'F', "
             "CAST(:r AS jsonb), CAST(:t AS jsonb), 'a@b.test', :s, CAST(:d AS uuid), "
             "CASE WHEN :gone THEN now() END)",
         f=fid, o=org, s=status, d=None if status == "draft" else did, gone=deleted,
         r='{"kind":"member","email":"a@b.test"}', t='{"kind":"message","text":"T"}')
    return fid


def _enquiry(db, org: str, form: str, outcome: str = "created") -> None:
    _run(db, "INSERT INTO crm_form_submissions (organization_id, form_id, outcome) "
             "VALUES (CAST(:o AS uuid), CAST(:f AS uuid), :x)", o=org, f=form, x=outcome)


def _source(db, org: str, state: str = "ready", discovered: bool = True) -> None:
    who = _addr()
    cid = _connect(db, org, "google_drive", app="knowledge", member=who)
    _run(db, "INSERT INTO kb_sources (organization_id, connection_id, provider, owner_email, "
             "state, discovered_at) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), 'google_drive', "
             ":w, :s, CASE WHEN :d THEN now() END)", o=org, c=cid, w=who, s=state, d=discovered)


def _head(db, org: str) -> str:
    """The person of the first admin. A trigger makes it from the member row."""
    [(pid,)] = _q(db, "SELECT id FROM people WHERE organization_id = CAST(:o AS uuid)", o=org)
    return str(pid)


def _lines(db, org: str) -> None:
    _person(db, org, boss=_head(db, org))


def _enquired(db, org: str) -> None:
    _enquiry(db, org, _form(db, org))


#: What makes each item done, by its "Done when" of §18.15 b.
WRITERS = {
    "co.profile": lambda db, org, me: _w_profile(db, org, me),
    "co.members": lambda db, org, me: _seed_member(db, org, _addr(), status="invited"),
    "co.reporting_lines": lambda db, org, me: _lines(db, org),
    "co.member_mailboxes": lambda db, org, me: _w_email(db, org, me.upper()),
    "co.crm": lambda db, org, me: _deal(db, org),
    "co.website_form": lambda db, org, me: _enquired(db, org),
    "co.books": lambda db, org, me: _connect(db, org, "mcp:tally", meta={
        "transport": "link", "connector": {"kind": "tally"}}),
    "co.documents": lambda db, org, me: _source(db, org),
}


def _start(db) -> tuple[str, str, UserContext]:
    org, me = _new_org(db), _addr()
    _seed_member(db, org, me)
    return org, me, _admin(org, me)


async def _state(db, org: str, user: UserContext, item: str) -> tuple[str, bool]:
    async with tenant_engine_scope(_app_dsn(db)):
        got = (await _items(org, user))[item]
    return got["status"], got["attention"]


def test_the_writers_cover_every_company_row() -> None:
    from gateway.setup_status import COMPANY, rows_of

    assert list(WRITERS) == [s.id for s in rows_of(COMPANY)]


@pytest.mark.parametrize("item", list(WRITERS))
async def test_each_item_is_open_then_done_after_its_row_lands(db_ns, item) -> None:
    db = db_ns
    org, me, user = _start(db)
    async with tenant_engine_scope(_app_dsn(db)):
        before = await _items(org, user)
        WRITERS[item](db, org, me)
        after = await _items(org, user)
    assert {i: s["status"] for i, s in before.items()} == dict.fromkeys(WRITERS, "open")
    assert {i: s["status"] for i, s in after.items()} == {
        **dict.fromkeys(WRITERS, "open"), item: "done"}
    if item not in ("co.reporting_lines", "co.member_mailboxes", "co.books"):
        assert after[item]["done_at"] is not None


async def test_a_company_row_never_reaches_the_member_route(db_ns) -> None:
    from gateway.routes.shell.setup import get_setup

    db = db_ns
    org, me, user = _start(db)
    _w_profile(db, org, me)
    async with tenant_engine_scope(_app_dsn(db)):
        with _tenant(org):
            steps = (await get_setup(user=user))["steps"]
    assert steps and not [s for s in steps if s["id"].startswith("co.")]


# ── The near misses ─────────────────────────────────────────────────────────


async def test_the_reporting_lines_count_active_people_with_an_active_manager(db_ns) -> None:
    db = db_ns
    org, _, user = _start(db)

    async def _now() -> str:
        return (await _state(db, org, user, "co.reporting_lines"))[0]

    def _led_by(boss: str) -> None:
        _run(db, "UPDATE people SET manager_id = CAST(:b AS uuid) WHERE id = CAST(:i AS uuid)",
             b=boss, i=second)

    head = _head(db, org)
    assert await _now() == "open"  # one person
    # None of these is an active person, and none may lead one.
    others = [_person(db, org, boss=head, status="alumni"), _person(db, org, boss=head, status="invited"),
              _person(db, org, boss=head, kind="agent")]
    assert await _now() == "open"
    second = _person(db, org)
    for boss in (*others, second):  # and nobody leads themselves
        _led_by(boss)
        assert await _now() == "open"
    _led_by(head)
    assert await _now() == "done"  # `employment_type` is NULL here, and one person has no manager
    _person(db, org)
    assert await _now() == "open"  # two people with no manager


async def test_the_mailboxes_count_each_active_member_and_name_nobody(db_ns) -> None:
    db = db_ns
    org, me, user = _start(db)
    second, away = _addr(), _addr()
    _seed_member(db, org, second)
    _seed_member(db, org, away, status="suspended")
    _w_email(db, org, me)
    _w_email(db, org, away)
    async with tenant_engine_scope(_app_dsn(db)):
        half = (await _items(org, user))["co.member_mailboxes"]
        _w_email(db, org, second)
        whole = (await _items(org, user))["co.member_mailboxes"]
    assert (half["status"], half["have"], half["total"]) == ("open", 1, 2)
    assert (whole["status"], whole["have"], whole["total"]) == ("done", 2, 2)
    assert whole["href"] is None and "@" not in repr(whole)


async def test_a_shared_mailbox_is_not_a_mailbox_of_the_member(db_ns) -> None:
    db = db_ns
    org, me, user = _start(db)
    _w_email(db, org, me)
    async with tenant_engine_scope(_app_dsn(db)):
        assert (await _items(org, user))["co.member_mailboxes"]["status"] == "done"
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_accounts SET shared_since = now() "
                           "WHERE organization_id = CAST(:o AS uuid)"), {"o": org})
        got = (await _items(org, user))["co.member_mailboxes"]
    assert (got["status"], got["have"], got["total"]) == ("open", 0, 1)


@pytest.mark.parametrize(("status", "mode", "want"), [
    ("connected", "mirror", ("done", False)),
    ("needs_reconnect", "mirror", ("done", True)),   # it broke, and it stays done
    ("needs_reset", "mirror", ("done", True)),
    ("needs_reconnect", "native", ("done", False)),  # this org needs no Zoho
    ("disconnected", "mirror", ("open", False)),
])
async def test_a_crm_connection_counts_until_somebody_disconnects_it(
        db_ns, status, mode, want) -> None:
    db = db_ns
    org, _, user = _start(db)
    _mode(db, org, mode)
    _connect(db, org, "zoho", status, app="crm")
    assert await _state(db, org, user, "co.crm") == want


async def test_a_crm_connection_of_one_member_does_not_count(db_ns) -> None:
    db = db_ns
    org, me, user = _start(db)
    _connect(db, org, "zoho", app="crm", member=me)
    _connect(db, org, "github")
    assert await _state(db, org, user, "co.crm") == ("open", False)


async def test_a_form_needs_a_real_enquiry_and_a_live_form(db_ns) -> None:
    db = db_ns
    org, _, user = _start(db)

    async def _now() -> tuple[str, bool]:
        async with tenant_engine_scope(_app_dsn(db)):
            got = (await _items(org, user))["co.website_form"]
        return got["status"], got["live"]

    _form(db, org, "draft")
    assert await _now() == ("open", False)
    gone = _form(db, org, deleted=True)
    _enquiry(db, org, gone)
    assert await _now() == ("open", False)  # a deleted form and its enquiry do not count
    live = _form(db, org)
    assert await _now() == ("open", True)
    for outcome in ("failed", "retrying"):
        _enquiry(db, org, live, outcome)
    assert await _now() == ("open", True)
    for outcome in ("created", "linked", "needs_fix", "duplicate"):
        _run(db, "DELETE FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)", f=live)
        _enquiry(db, org, live, outcome)
        assert await _now() == ("done", True), outcome
    _run(db, "UPDATE crm_forms SET status = 'paused' WHERE id = CAST(:f AS uuid)", f=live)
    assert await _now() == ("open", False)


async def test_a_mirror_org_gets_no_form_row(db_ns) -> None:
    db = db_ns
    org, _, user = _start(db)
    _mode(db, org, "mirror")
    async with tenant_engine_scope(_app_dsn(db)):
        got = await _items(org, user)
        assert "co.website_form" not in got and "co.crm" in got
        _mode(db, org, "native")
        assert "co.website_form" in await _items(org, user)


async def test_the_documents_stay_done_through_a_new_discovery_and_a_broken_sign_in(db_ns) -> None:
    db = db_ns
    for state, discovered, want in (
        ("discovering", False, ("open", False)), ("failed", False, ("open", False)),
        ("ready", True, ("done", False)), ("discovering", True, ("done", False)),
        ("needs_reconnect", True, ("done", True)), ("disconnected", True, ("open", False)),
    ):
        org, _, user = _start(db)
        _source(db, org, state, discovered)
        assert await _state(db, org, user, "co.documents") == want, state


async def test_a_pairing_ticks_only_after_its_program_ran(db_ns) -> None:
    """The real write of the pairing, then each state that the run read writes."""
    from gateway.connections import mcp

    db = db_ns
    org, me, user = _start(db)
    async with tenant_engine_scope(_app_dsn(db)):
        with _tenant(org):
            async with tenant_session(org) as s:
                await mcp.save_link(s, org, name="tally", connected_by=me,
                                    connector={"kind": "tally", "machine": "office"})
        assert (await _items(org, user))["co.books"]["status"] == "open"
        for status, error, want in (
            ("connected", None, ("done", False)),
            ("needs_reconnect", "link_revoked", ("done", True)),
            ("disconnected", None, ("open", False)),
        ):
            _run(db, "UPDATE integration_connections SET status = :s, last_error = :e "
                     "WHERE organization_id = CAST(:o AS uuid)", s=status, e=error, o=org)
            got = (await _items(org, user))["co.books"]
            assert (got["status"], got["attention"]) == want, status


async def test_the_books_of_zoho_stay_done_when_the_sign_in_breaks(db_ns) -> None:
    db = db_ns
    org, _, user = _start(db)
    _connect(db, org, "api:zoho_books", "needs_reconnect", error="invalid_grant")
    assert await _state(db, org, user, "co.books") == ("done", True)
    other, _, theirs = _start(db)
    _connect(db, other, "mcp:other", meta={"transport": "link", "connector": {"kind": "forge"}})
    assert await _state(db, other, theirs, "co.books") == ("open", False)


# ── The CRM rule, a fault, and the two orgs ─────────────────────────────────


async def test_an_admin_whom_the_crm_refuses_gets_no_crm_row(db_ns) -> None:
    """The real gate. This admin holds no ``admin:access:manage``, and the org has
    no access rule, so the CRM admits admins only."""
    db = db_ns
    org, me, _ = _start(db)
    user = _admin(org, me, [g for g in GRANTS if g != "admin:access:manage"])
    async with tenant_engine_scope(_app_dsn(db)):
        got = await _items(org, user)
        assert not {"co.crm", "co.website_form"} & set(got) and "co.books" in got
        _run(db, "INSERT INTO crm_settings (organization_id, access) VALUES "
                 "(CAST(:o AS uuid), 'everyone')", o=org)
        got = await _items(org, user)
    assert (got["co.crm"]["can_fix"], got["co.crm"]["href"]) == (False, None)


async def test_a_fault_in_one_check_costs_that_row_only(db_ns, monkeypatch) -> None:
    """Each check has a savepoint. Without it, the first error aborts the rest."""
    from gateway import setup_company as sc

    db = db_ns
    org, me, user = _start(db)
    _w_email(db, org, me)
    real = sc._sql_of
    monkeypatch.setattr(sc, "_sql_of", lambda s: "SELECT 1/0" if s.id == "co.members" else real(s))
    async with tenant_engine_scope(_app_dsn(db)):
        got = {i: s["status"] for i, s in (await _items(org, user)).items()}
    assert got == {**dict.fromkeys(WRITERS, "open"),
                   "co.members": "unknown", "co.member_mailboxes": "done"}


@pytest.mark.parametrize("role", ["app", "owner"])
async def test_a_row_or_a_choice_of_org_b_never_reaches_org_a(db_ns, role) -> None:
    """``owner`` bypasses RLS, so the predicate of each statement is the only
    fence there."""
    db = db_ns
    org_a, _, in_a = _start(db)
    org_b, me_b, in_b = _start(db)
    items = [i for i in WRITERS if i != "co.members"]
    for item in items:
        WRITERS[item](db, org_b, me_b)
    # The admin of A has a mailbox in org B only.
    _w_email(db, org_b, in_a.email)
    async with tenant_engine_scope(_app_dsn(db) if role == "app" else _admin_dsn(db)):
        await _choose(org_b, in_b, "co.members", "skipped", True)
        a, b = await _items(org_a, in_a), await _items(org_b, in_b)
        assert {i["status"] for i in a.values()} == {"open"}
        assert {i for i, s in b.items() if s["status"] == "done"} == set(items)
        assert b["co.members"]["status"] == "skipped"
        # A write in A makes a row of A, and the row of B stays.
        before = _stored(db, org_b)
        await _choose(org_a, in_a, "co.crm", "skipped", True)
    assert _stored(db, org_b) == before
    assert set(_stored(db, org_a)["items"]) == {"co.crm"}


# ── The store, and two admins ───────────────────────────────────────────────


def _ahead(days: int) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).replace(microsecond=0).isoformat()


def _stored(db, org: str) -> dict:
    [(value,)] = _q(db, "SELECT value FROM org_settings WHERE key = 'setup' "
                        "AND organization_id = CAST(:o AS uuid)", o=org)
    return value


def _seed(db, org: str, value: object) -> None:
    _run(db, "INSERT INTO org_settings (organization_id, key, value) VALUES "
             "(CAST(:o AS uuid), 'setup', CAST(:v AS jsonb))", o=org, v=json.dumps(value))


def _two(db) -> tuple[str, UserContext, UserContext]:
    org, _, first = _start(db)
    return org, first, _admin(org, _addr())


async def test_a_snooze_by_one_admin_shows_for_the_other(db_ns) -> None:
    db = db_ns
    org, first, second = _two(db)
    end = _ahead(30)
    async with tenant_engine_scope(_app_dsn(db)):
        saved = await _choose(org, first, "co.crm", "snoozed_until", end)
        seen = (await _items(org, second))["co.crm"]
        assert (seen["status"], seen["snoozed_until"], seen["by"]) == ("open", end, first.email)
        assert saved["by"] == first.email and saved["skipped_at"] is None
        # The other admin wakes it, and both see that.
        await _choose(org, second, "co.crm", "snoozed_until", None)
        assert "snoozed_until" not in (await _items(org, first))["co.crm"]
        # "We do not use this", and Undo.
        await _choose(org, second, "co.crm", "skipped", True)
        skipped = (await _items(org, first))["co.crm"]
        assert (skipped["status"], skipped["by"]) == ("skipped", second.email)
        assert skipped["skipped_at"] == skipped["at"]
        await _choose(org, first, "co.crm", "skipped", False)
        assert (await _items(org, second))["co.crm"]["status"] == "open"
    [(by,)] = _q(db, "SELECT updated_by FROM org_settings WHERE key = 'setup' "
                     "AND organization_id = CAST(:o AS uuid)", o=org)
    assert by == first.email


@pytest.mark.parametrize("start", [
    None,                                            # no row: the inserts race
    {}, "junk", {"items": []}, {"items": {"co.crm": "junk"}},
    {"items": {"co.crm": {"shown_from": STAMP}, "co.later": {"x": 1}}, "later": [1]},
])
async def test_writes_at_the_same_time_lose_nothing(db_ns, start) -> None:
    """Ten writes of two admins, each of its own item or field."""
    db = db_ns
    org, first, second = _two(db)
    if start is not None:
        _seed(db, org, start)
    end = _ahead(7)
    ids = ["co.crm", "co.members", "co.books", "co.profile", "co.documents"]
    async with tenant_engine_scope(_app_dsn(db)):
        await asyncio.gather(
            *(_choose(org, first, i, "snoozed_until", end) for i in ids),
            *(_choose(org, second, i, "skipped", True) for i in ids))
    stored = _stored(db, org)
    for item in ids:
        assert stored["items"][item]["snoozed_until"] == end, item
        assert stored["items"][item]["skipped_at"], item
        assert stored["items"][item]["by"] in (first.email, second.email), item
    # A field, an item and a key that this slice does not know survive.
    if isinstance(start, dict) and "later" in start:
        assert stored["later"] == [1] and stored["items"]["co.later"] == {"x": 1}
        assert stored["items"]["co.crm"]["shown_from"] == STAMP


async def test_a_write_merges_what_committed_while_it_waited(db_ns) -> None:
    """The proof that no write reads and then writes. A second connection holds
    the row and adds a choice. The write waits, and then keeps that choice."""
    db = db_ns
    org, first, _ = _two(db)
    end = _ahead(7)
    _seed(db, org, {"items": {}})
    async with tenant_engine_scope(_app_dsn(db)):
        holder = db.admin_engine.connect()
        try:
            tx = holder.begin()
            holder.execute(text(
                "UPDATE org_settings SET value = CAST(:v AS jsonb) WHERE key = 'setup' "
                "AND organization_id = CAST(:o AS uuid)"),
                {"o": org, "v": json.dumps({"items": {
                    "co.crm": {"skipped_at": STAMP}, "co.books": {"skipped_at": STAMP}}})})
            task = asyncio.create_task(_choose(org, first, "co.crm", "snoozed_until", end))
            for _ in range(200):
                waiting = _q(db, "SELECT 1 FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                                 "AND datname = current_database() "
                                 "AND query LIKE '%INSERT INTO org_settings%'")
                if waiting:
                    break
                assert not task.done(), "the write did not wait for the row lock"
                await asyncio.sleep(0.05)
            assert waiting, "the write never waited on the row lock"
            tx.commit()
        finally:
            holder.close()
        await asyncio.wait_for(task, 10)
    items = _stored(db, org)["items"]
    assert items["co.books"] == {"skipped_at": STAMP}
    assert (items["co.crm"]["skipped_at"], items["co.crm"]["snoozed_until"]) == (STAMP, end)
