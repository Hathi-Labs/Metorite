"""CH-TEAM-1a — the team channel record and the audience check (task 2442).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-1 and
``project-docs/specs/front_office_apps.md`` §2.7 rule 7. Code:
``gateway/team_channels/``. Migration 647, found by CONTENT and never by
number (R1).

Two halves.

* **Hermetic** (no database): the migration text, the address rules, and a
  structural check that the package opens no connection (R5).
* **R8** (a REAL Postgres): the phase-4 catalog of
  ``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role.
  ``tenant_engine_scope`` points ``acb_common.db`` at that role, so every
  call of the module goes through ``tenant_session`` under FORCE RLS.

The acceptance of the slice, one test or more for each:

* A1. A channel of another org never resolves. A session bound to org B
  reads no row of org A, and a participant that names org A's channel from
  org B is refused.
* A2. Asha and Ben (each with an active link) and one phone with no link:
  the channel is paused, the reason is ``outsider``, and the allowed set is
  empty.
* A3. A revoked link, a link active only in another org, an email that is
  not a member and a suspended member each make an outsider.
* A4. Each add or remove raises ``participants_version`` in the same
  transaction.
* A5. One (kind, provider_id) binds one org only.
* A6. Both tables hold FORCE RLS with a two-sided policy.

Mutation table (R7). Each row names a mutation and a test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | The migration and phase 4 drop FORCE and the policy | ``test_a6_both_tables_hold_force_rls_with_a_two_sided_policy``, ``test_a1_a_channel_of_another_org_never_resolves`` |
| M2 | The participant FK names ``channel_id`` only, not the org | ``test_a1_a_participant_of_another_orgs_channel_is_refused`` |
| M3 | ``_AUDIENCE_SQL`` drops ``l.status = 'active'`` | ``test_a3_each_case_makes_an_outsider[revoked_link]`` |
| M4 | ``_AUDIENCE_SQL`` drops ``l.organization_id = c.organization_id`` (RLS still hides it, so the org predicate is defence in depth) | none: RLS alone keeps it out. Recorded here so no one reads the gap as a test |
| M5 | ``_AUDIENCE_SQL`` drops ``u.status = 'active'`` | ``test_a3_each_case_makes_an_outsider[suspended_member_email]`` |
| M6 | ``channel_audience`` keeps ``allowed`` with an outsider | ``test_a2_one_unlinked_phone_pauses_the_channel`` |
| M7 | ``add_participant`` skips ``_bump`` | ``test_a4_each_add_and_remove_raises_the_version`` |
| M8 | The provider index holds ``organization_id`` | ``test_a5_one_provider_id_binds_one_org_only`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_channel_audience.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import ast
import random
import re
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.team_channels", reason="gateway not installed")

from gateway.team_channels import (
    ADDRESS_KINDS,
    CHANNEL_KINDS,
    Outsider,
    TeamChannelError,
    add_participant,
    channel_audience,
    normalise_address,
    remove_participant,
    resolve_channel,
)
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import HARNESS_POLICY, tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_PACKAGE = _ROOT / "apps" / "services" / "gateway" / "gateway" / "team_channels"
_TABLES = ("team_channels", "team_channel_participants")
TAG = uuid.uuid4().hex[:8]


def _migration() -> Path:
    """The CH-TEAM-1a migration, found by CONTENT and never by number (R1)."""
    hits = [
        p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
        if "CREATE TABLE IF NOT EXISTS team_channels (" in p.read_text(encoding="utf-8")
    ]
    assert len(hits) == 1, f"expected one CH-TEAM-1a migration, found {hits}"
    return hits[0]


def _table_body(sql: str, table: str) -> str:
    start = sql.index(f"CREATE TABLE IF NOT EXISTS {table} (")
    return sql[start:sql.index("\n);", start)]


def _check_values(body: str, column: str) -> set[str]:
    """The values of ``CHECK (<column> IN (...))`` in one table body."""
    m = re.search(rf"CHECK \({column} IN \(([^)]*)\)\)", body)
    assert m, f"no IN check on {column}"
    return set(re.findall(r"'([^']+)'", m.group(1)))


# ── Hermetic: the migration ────────────────────────────────────────────────

def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is off (CIV-33c-2)."""
    assert "tests/unit/test_team_channel_audience.py" in r8_lists.must_run()


def test_the_migration_scopes_both_tables_to_the_tenant() -> None:
    sql = _migration().read_text(encoding="utf-8")
    assert "SET lock_timeout" in sql
    for table in _TABLES:
        body = _table_body(sql, table)
        assert "REFERENCES organization (id) ON DELETE CASCADE" in body
        assert "DEFAULT current_setting('app.tenant_id', true)::uuid" in body
        assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY;" in sql
        assert f"CREATE POLICY {table}_tenant_isolation ON {table}" in sql
    assert sql.count("WITH CHECK (organization_id = NULLIF(") == 2


def test_a_participant_names_its_channel_with_the_org() -> None:
    """The FK of a participant holds the org, so it can name a channel of
    its own org only. A foreign key check skips RLS (as in 612)."""
    body = _table_body(_migration().read_text(encoding="utf-8"), "team_channel_participants")
    assert re.search(
        r"FOREIGN KEY \(organization_id, channel_id\)\s+"
        r"REFERENCES team_channels \(organization_id, id\) ON DELETE CASCADE",
        body,
    )


def test_the_provider_index_holds_across_tenants() -> None:
    sql = _migration().read_text(encoding="utf-8")
    m = re.search(r"CREATE UNIQUE INDEX IF NOT EXISTS uq_team_channels_provider\s+"
                  r"ON team_channels \(([^)]*)\)\s+WHERE provider_id IS NOT NULL;", sql)
    assert m and m.group(1) == "kind, provider_id"


def test_a_participant_copies_no_link() -> None:
    """The mapping runs at read time. No column holds a member email."""
    body = _table_body(_migration().read_text(encoding="utf-8"), "team_channel_participants")
    assert "member_email" not in body
    assert "chat_session_participant" not in body


def test_the_module_kinds_match_the_migration() -> None:
    sql = _migration().read_text(encoding="utf-8")
    assert _check_values(_table_body(sql, "team_channels"), "kind") == set(CHANNEL_KINDS)
    assert _check_values(
        _table_body(sql, "team_channel_participants"), "address_kind") == set(ADDRESS_KINDS)
    assert _check_values(_table_body(sql, "team_channels"), "state") == {"active", "archived"}


# ── Hermetic: the address rules and the seam ───────────────────────────────

@pytest.mark.parametrize(("kind", "raw", "want"), [
    ("wa_id", "+91 98000 00000", "919800000000"),
    ("wa_id", "919800000000", "919800000000"),
    ("wa_id", "(91) 98000-00000", "919800000000"),
    ("email", "  Asha@Example.COM ", "asha@example.com"),
    ("slack_user", " U012AB3CD ", "U012AB3CD"),
])
def test_an_address_is_normalised(kind: str, raw: str, want: str) -> None:
    assert normalise_address(kind, raw) == want


@pytest.mark.parametrize(("kind", "raw"), [
    ("wa_id", "12345"),
    ("wa_id", "phone 919800000000"),
    ("wa_id", "+٩١٩٨٠٠٠٠٠٠٠٠"),
    ("email", "not-an-address"),
    ("email", "a@b@c"),
    ("slack_user", "   "),
    ("fax", "123456"),
])
def test_a_bad_address_is_refused(kind: str, raw: str) -> None:
    with pytest.raises(TeamChannelError):
        normalise_address(kind, raw)


_NO_CONNECTION_CALLS = {
    "get_db", "tenant_session", "get_session_factory", "get_engine",
    "create_engine", "create_async_engine", "connect",
}


def test_the_package_opens_no_connection() -> None:
    """R5: each function runs in the caller's session. The package imports
    no engine seam and calls no connection factory.

    Two names pass: ``current_tenant`` and ``session_actor`` of
    ``acb_common.db``, and nothing more. The first reads the ContextVar of the
    bound tenant. ``acts.park_act`` checks it before its first write
    (FO-43c-2a). The second names the asker of an act on the caller's own
    session (LOG-2). Neither opens a connection."""
    files = sorted(_PACKAGE.glob("*.py"))
    assert {p.name for p in files} >= {"__init__.py", "store.py", "audience.py"}
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mod = getattr(node, "module", None) or ""
                names = {a.name for a in node.names}
                if mod == "acb_common.db" and names <= {"current_tenant", "session_actor"}:
                    continue
                assert not mod.startswith(("acb_common.db", "gateway.db", "redis")), path
                assert "acb_common.db" not in names, path
            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                assert name not in _NO_CONNECTION_CALLS, f"{path.name} calls {name}"


# ── R8: the fixtures ────────────────────────────────────────────────────────

def _app_dsn(p: Any) -> str:
    return p.app_url.render_as_string(hide_password=False)


def _phone() -> str:
    return "91" + "".join(random.choice("0123456789") for _ in range(10))


def _email(name: str) -> str:
    return f"{name}.{TAG}.{uuid.uuid4().hex[:6]}@team-r8.test"


def _admin(p: Any, org: str, sql: str, **params: Any) -> Any:
    """A seed write as the owner, bound to *org* first. The owner of a
    managed database is not BYPASSRLS, so the bind keeps the seed honest."""
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.first() if result.returns_rows else None


def _member(p: Any, org: str, name: str, status: str = "active") -> str:
    email = _email(name)
    _admin(p, org, "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                   "VALUES (:e, :e, 'employee', :s, CAST(:o AS uuid))", e=email, s=status)
    return email


def _link(p: Any, org: str, email: str, wa_id: str, status: str = "active") -> None:
    _admin(p, org,
           "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, status, "
           "linked_at, revoked_at) VALUES (CAST(:o AS uuid), :e, :w, :s, now(), "
           "CASE WHEN :s = 'revoked' THEN now() END)", e=email, w=wa_id, s=status)


def _channel(p: Any, org: str, kind: str = "whatsapp_group", *, state: str = "active") -> str:
    provider = None if kind == "email" else f"grp-{uuid.uuid4().hex}"
    row = _admin(p, org,
                 "INSERT INTO team_channels (organization_id, kind, provider_id, title, "
                 "created_by, state, archived_at) VALUES (CAST(:o AS uuid), :k, :g, 'Team', "
                 "'maker@team-r8.test', :st, CASE WHEN :st = 'archived' THEN now() END) "
                 "RETURNING id::text", k=kind, g=provider, st=state)
    return row[0]


def _join(p: Any, org: str, cid: str, kind: str, address: str) -> None:
    _admin(p, org,
           "INSERT INTO team_channel_participants (organization_id, channel_id, address_kind, "
           "address, source) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :k, :a, 'event')",
           c=cid, k=kind, a=address)


@pytest.fixture
def p(promoted):  # noqa: F811 - a fixture
    """The promoted catalog. The rows of this suite go after each test."""
    yield promoted
    for org in (promoted.org_a, promoted.org_b):
        with promoted.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM team_channels WHERE created_by = 'maker@team-r8.test'"))
            c.execute(text("DELETE FROM whatsapp_member_links WHERE member_email LIKE :t"),
                      {"t": f"%.{TAG}.%"})
            c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}.%"})


async def _in(p: Any, org: str, fn: Any) -> Any:
    """Run *fn(db)* in one ``tenant_session`` of *org*, as the app role."""
    from acb_common.db import tenant_session

    async with tenant_engine_scope(_app_dsn(p)), tenant_session(org) as db:
        return await fn(db)


def _assert_non_priv(app_eng: Any) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1]


# ── R8: A6, the catalog ─────────────────────────────────────────────────────

def _catalog(admin_engine: Any, table: str) -> dict[str, Any]:
    with admin_engine.connect() as c:
        return {
            "rls": tuple(c.execute(text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE oid = to_regclass(:t)"), {"t": table}).one()),
            "columns": c.execute(text(
                "SELECT column_name, data_type, is_nullable, column_default "
                "FROM information_schema.columns WHERE table_name = :t "
                "ORDER BY column_name"), {"t": table}).all(),
            "indexes": c.execute(text(
                "SELECT indexname, indexdef FROM pg_indexes "
                "WHERE tablename = :t ORDER BY indexname"), {"t": table}).all(),
            "constraints": c.execute(text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conrelid = to_regclass(:t) ORDER BY conname"), {"t": table}).all(),
            "policies": c.execute(text(
                "SELECT policyname, qual, with_check FROM pg_policies "
                "WHERE tablename = :t AND policyname <> :h ORDER BY policyname"),
                {"t": table, "h": HARNESS_POLICY}).all(),
        }


@_DB_GATE
@pytest.mark.parametrize("table", _TABLES)
def test_a6_both_tables_hold_force_rls_with_a_two_sided_policy(p, table: str) -> None:
    cat = _catalog(p.admin_engine, table)
    assert cat["rls"] == (True, True)
    (name, qual, check), = cat["policies"]
    assert name == f"{table}_tenant_isolation"
    assert "app.tenant_id" in qual and "app.tenant_id" in check


@_DB_GATE
def test_a_second_run_of_the_migration_changes_nothing(p) -> None:
    before = [_catalog(p.admin_engine, t) for t in _TABLES]
    with p.admin_engine.connect() as c:
        with c.connection.dbapi_connection.cursor() as cur:
            cur.execute(_migration().read_text(encoding="utf-8"))
        c.connection.dbapi_connection.commit()
    assert [_catalog(p.admin_engine, t) for t in _TABLES] == before


# ── R8: A1, another org ─────────────────────────────────────────────────────

@_DB_GATE
async def test_a1_a_channel_of_another_org_never_resolves(p, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    asha = _member(p, p.org_a, "asha")
    phone = _phone()
    _link(p, p.org_a, asha, phone)
    cid = _channel(p, p.org_a)
    _join(p, p.org_a, cid, "wa_id", phone)

    async def _look(db: Any) -> tuple[Any, ...]:
        channels = (await db.execute(text(
            "SELECT count(*) FROM team_channels WHERE id = CAST(:c AS uuid)"), {"c": cid})).scalar()
        people = (await db.execute(text(
            "SELECT count(*) FROM team_channel_participants WHERE channel_id = CAST(:c AS uuid)"),
            {"c": cid})).scalar()
        return (await resolve_channel(db, cid), await channel_audience(db, cid), channels, people)

    mine = await _in(p, p.org_a, _look)
    assert mine[0] is not None and mine[0].organization_id == p.org_a
    assert mine[1] is not None and mine[1].allowed == (asha,)
    assert mine[2:] == (1, 1)

    theirs = await _in(p, p.org_b, _look)
    assert theirs == (None, None, 0, 0)

    async def _write(db: Any) -> Any:
        return (await add_participant(db, cid, address_kind="wa_id", address=_phone(),
                                      source="event"),
                await remove_participant(db, cid, address_kind="wa_id", address=phone))

    assert await _in(p, p.org_b, _write) == (None, None)
    # Nothing changed in org A.
    after = await _in(p, p.org_a, lambda db: channel_audience(db, cid))
    assert after.participants_version == 0 and after.allowed == (asha,)

    # An unbound session of the app role reads no row at all.
    with app_engine.begin() as c:
        assert c.execute(text("SELECT count(*) FROM team_channels")).scalar() == 0
        assert c.execute(text("SELECT count(*) FROM team_channel_participants")).scalar() == 0


@_DB_GATE
async def test_a1_a_participant_of_another_orgs_channel_is_refused(p, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    cid = _channel(p, p.org_a)

    async def _insert_default_org(db: Any) -> None:
        # The org column takes its default, the bound org B. The composite
        # key then finds no channel (org B, cid), although a FK check skips RLS.
        await db.execute(text(
            "INSERT INTO team_channel_participants (channel_id, address_kind, address, source) "
            "VALUES (CAST(:c AS uuid), 'wa_id', '919800000009', 'event')"), {"c": cid})

    with pytest.raises(IntegrityError):
        await _in(p, p.org_b, _insert_default_org)

    async def _insert_stamped_a(db: Any) -> None:
        await db.execute(text(
            "INSERT INTO team_channel_participants (organization_id, channel_id, address_kind, "
            "address, source) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), 'wa_id', "
            "'919800000009', 'event')"), {"o": p.org_a, "c": cid})

    with pytest.raises(DBAPIError, match="row-level security"):
        await _in(p, p.org_b, _insert_stamped_a)

    with p.admin_engine.connect() as c:
        assert c.execute(text(
            "SELECT count(*) FROM team_channel_participants WHERE channel_id = CAST(:c AS uuid)"),
            {"c": cid}).scalar() == 0


# ── R8: A2, the outsider pause ──────────────────────────────────────────────

@_DB_GATE
async def test_a2_one_unlinked_phone_pauses_the_channel(p) -> None:
    asha, ben = _member(p, p.org_a, "asha"), _member(p, p.org_a, "ben")
    asha_phone, ben_phone, stranger = _phone(), _phone(), _phone()
    _link(p, p.org_a, asha, asha_phone)
    _link(p, p.org_a, ben, ben_phone)
    cid = _channel(p, p.org_a)
    for phone in (asha_phone, ben_phone, stranger):
        _join(p, p.org_a, cid, "wa_id", phone)

    seen = await _in(p, p.org_a, lambda db: channel_audience(db, cid))
    assert seen.paused is True
    assert seen.reason == "outsider"
    assert seen.allowed == ()
    assert seen.members == tuple(sorted((asha, ben)))
    assert seen.outsiders == (Outsider("wa_id", stranger),)

    # The positive control: the stranger leaves, and the pause ends.
    async def _leave_and_read(db: Any) -> Any:
        change = await remove_participant(db, cid, address_kind="wa_id", address=stranger)
        assert change is not None and change.changed
        return await channel_audience(db, cid)

    after = await _in(p, p.org_a, _leave_and_read)
    assert after.paused is False and after.reason is None
    assert after.allowed == tuple(sorted((asha, ben)))
    assert after.outsiders == ()


@_DB_GATE
async def test_an_archived_channel_is_paused(p) -> None:
    asha = _member(p, p.org_a, "asha")
    cid = _channel(p, p.org_a, "email", state="archived")
    _join(p, p.org_a, cid, "email", asha)
    seen = await _in(p, p.org_a, lambda db: channel_audience(db, cid))
    assert (seen.paused, seen.reason, seen.allowed) == (True, "archived", ())
    assert seen.members == (asha,)


# ── R8: A3, what makes an outsider ──────────────────────────────────────────

def _case_revoked_link(p: Any) -> tuple[str, str, str]:
    carl = _member(p, p.org_a, "carl")
    phone = _phone()
    _link(p, p.org_a, carl, phone, status="revoked")
    return "whatsapp_group", "wa_id", phone


def _case_link_in_other_org(p: Any) -> tuple[str, str, str]:
    dana = _member(p, p.org_b, "dana")
    phone = _phone()
    _link(p, p.org_b, dana, phone)
    return "whatsapp_group", "wa_id", phone


def _case_email_not_a_member(p: Any) -> tuple[str, str, str]:
    return "email", "email", _email("stranger")


def _case_suspended_member_email(p: Any) -> tuple[str, str, str]:
    return "email", "email", _member(p, p.org_a, "sue", status="suspended")


def _case_suspended_member_link(p: Any) -> tuple[str, str, str]:
    sue = _member(p, p.org_a, "sue", status="suspended")
    phone = _phone()
    _link(p, p.org_a, sue, phone)
    return "whatsapp_group", "wa_id", phone


def _case_member_of_other_org_by_email(p: Any) -> tuple[str, str, str]:
    return "email", "email", _member(p, p.org_b, "eve")


def _case_wa_user_id(p: Any) -> tuple[str, str, str]:
    return "whatsapp_group", "wa_user_id", f"IN.{uuid.uuid4().hex[:12]}"


_CASES = {
    "revoked_link": _case_revoked_link,
    "link_active_only_in_another_org": _case_link_in_other_org,
    "email_not_a_member": _case_email_not_a_member,
    "suspended_member_email": _case_suspended_member_email,
    "suspended_member_link": _case_suspended_member_link,
    "member_of_another_org_by_email": _case_member_of_other_org_by_email,
    "wa_user_id_maps_to_no_one": _case_wa_user_id,
}


@_DB_GATE
@pytest.mark.parametrize("case", sorted(_CASES))
async def test_a3_each_case_makes_an_outsider(p, case: str) -> None:
    kind, address_kind, address = _CASES[case](p)
    asha = _member(p, p.org_a, "asha")
    cid = _channel(p, p.org_a, kind)
    if kind == "email":
        _join(p, p.org_a, cid, "email", asha)
    else:
        phone = _phone()
        _link(p, p.org_a, asha, phone)
        _join(p, p.org_a, cid, "wa_id", phone)
    _join(p, p.org_a, cid, address_kind, address)

    seen = await _in(p, p.org_a, lambda db: channel_audience(db, cid))
    assert seen.members == (asha,)
    assert seen.outsiders == (Outsider(address_kind, address),)
    assert (seen.paused, seen.reason, seen.allowed) == (True, "outsider", ())


# ── R8: A4, the version ─────────────────────────────────────────────────────

class _Rollback(Exception):
    pass


@_DB_GATE
async def test_a4_each_add_and_remove_raises_the_version(p) -> None:
    asha = _member(p, p.org_a, "asha")
    cid = _channel(p, p.org_a, "email")

    def _version() -> int:
        with p.admin_engine.connect() as c:
            return c.execute(text(
                "SELECT participants_version FROM team_channels WHERE id = CAST(:c AS uuid)"),
                {"c": cid}).scalar_one()

    # Inside one transaction, the row and the new version show together.
    # A rollback takes both away.
    async def _add_then_fail(db: Any) -> None:
        change = await add_participant(db, cid, address_kind="email", address=asha.upper(),
                                       source="maker", added_by="Maker@Team-R8.test")
        assert change is not None and change.changed and change.participants_version == 1
        row = (await db.execute(text(
            "SELECT p.address, p.added_by, c.participants_version "
            "FROM team_channel_participants p JOIN team_channels c ON c.id = p.channel_id "
            "WHERE p.channel_id = CAST(:c AS uuid)"), {"c": cid})).one()
        assert tuple(row) == (asha, "maker@team-r8.test", 1)
        raise _Rollback

    with pytest.raises(_Rollback):
        await _in(p, p.org_a, _add_then_fail)
    assert _version() == 0

    steps = [
        (add_participant, {"source": "maker"}, True, 1),
        (add_participant, {"source": "event"}, False, 1),  # a repeat add
        (remove_participant, {}, True, 2),
        (remove_participant, {}, False, 2),  # gone already
        (add_participant, {"source": "event"}, True, 3),  # back again
    ]
    for fn, extra, changed, version in steps:
        async def _step(db: Any, fn: Any = fn, extra: dict = extra) -> Any:
            return await fn(db, cid, address_kind="email", address=asha, **extra)

        change = await _in(p, p.org_a, _step)
        assert (change.changed, change.participants_version) == (changed, version), fn.__name__
        assert _version() == version

    seen = await _in(p, p.org_a, lambda db: channel_audience(db, cid))
    assert seen.participants_version == 3 and seen.allowed == (asha,)
    with p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT left_at IS NULL FROM team_channel_participants "
            "WHERE channel_id = CAST(:c AS uuid) ORDER BY joined_at, left_at NULLS LAST"),
            {"c": cid}).scalars().all()
    assert sorted(rows) == [False, True]


@_DB_GATE
async def test_an_address_of_the_wrong_kind_is_refused(p) -> None:
    cid = _channel(p, p.org_a, "email")

    async def _add(db: Any) -> Any:
        return await add_participant(db, cid, address_kind="wa_id", address=_phone(),
                                     source="maker")

    with pytest.raises(TeamChannelError) as err:
        await _in(p, p.org_a, _add)
    assert err.value.code == "address_kind_mismatch"


# ── R8: A5, one provider id binds one org ───────────────────────────────────

@_DB_GATE
async def test_a5_one_provider_id_binds_one_org_only(p, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    provider = f"grp-{uuid.uuid4().hex}"

    def _insert(kind: str) -> Any:
        async def _go(db: Any) -> None:
            await db.execute(text(
                "INSERT INTO team_channels (kind, provider_id, title, created_by) "
                "VALUES (:k, :g, 'Team', 'maker@team-r8.test')"), {"k": kind, "g": provider})
        return _go

    await _in(p, p.org_a, _insert("whatsapp_group"))
    with pytest.raises(IntegrityError, match="uq_team_channels_provider"):
        await _in(p, p.org_b, _insert("whatsapp_group"))
    with pytest.raises(IntegrityError, match="uq_team_channels_provider"):
        await _in(p, p.org_a, _insert("whatsapp_group"))
    # Another kind is another provider, so the same id is free there.
    await _in(p, p.org_b, _insert("slack"))

    with p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT organization_id::text, kind FROM team_channels WHERE provider_id = :g "
            "ORDER BY kind"), {"g": provider}).all()
    assert [tuple(r) for r in rows] == [(p.org_b, "slack"), (p.org_a, "whatsapp_group")]


@_DB_GATE
async def test_an_email_channel_has_no_provider_id_and_others_need_one(p) -> None:
    async def _bad(db: Any, kind: str, provider: str | None) -> None:
        await db.execute(text(
            "INSERT INTO team_channels (kind, provider_id, title, created_by) "
            "VALUES (:k, :g, 'Team', 'maker@team-r8.test')"), {"k": kind, "g": provider})

    for kind, provider in (("email", "x"), ("whatsapp_group", None), ("slack", None)):
        with pytest.raises(IntegrityError, match="team_channels_provider_id"):
            await _in(p, p.org_a, lambda db, k=kind, g=provider: _bad(db, k, g))
