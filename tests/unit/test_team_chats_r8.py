"""TC-2a: the store of Team chats (task 6036, D271).

Spec: ``project-docs/specs/team_chats.md`` §3, §4, §5 and §7.1. Code:
``gateway/team_channels/store.py``, ``ingest.py``, ``chat_read.py`` and
``flags.py``, and the purge of ``routes/admin/members.py``. The migration is
found by CONTENT and never by number (R1).

Two halves.

* **Hermetic** (no database): the migration text, the structure of the
  package, the flag and the export adapter.
* **R8** (a REAL Postgres): the phase-4 catalog of
  ``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role.
  ``tenant_engine_scope`` points ``acb_common.db`` at that role, so each call
  runs through ``tenant_session`` under FORCE RLS, on asyncpg. Org B is the
  second org. It holds the same source key and the same provider id.

Each item of §7.1 has a test named ``test_dw<N>_...``. Item 13 is the green
run of ``test_tenant_coverage.py``, ``test_org_purge_tenant.py`` and
``test_admin_member_purge.py``.

Mutation table (R7). Each row names a mutation and the test that it breaks.
The build ran each one on 2026-12-11, and each one went red. The tests that list
the Python files of the platform are in ``test_team_chats_structure.py``.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``chat_read`` drops ``u.status = 'active'`` | ``test_dw5_a_member_who_is_not_active_reads_nothing`` |
| M2 | ``chat_read`` takes a holder of the role ``owner`` too | ``test_dw5_an_owner_who_is_not_named_reads_nothing`` |
| M3 | ``chat_read`` takes a holder of ``data:org:read`` too | ``test_dw5_a_holder_of_data_org_read_reads_nothing`` |
| M4 | ``chat_read`` drops ``c.state = 'active'`` | ``test_dw8_an_archived_channel_opens_nothing_with_its_reader_row`` |
| M5 | ``ingest_messages`` commits after each batch | ``test_dw4_a_failure_after_batch_50_leaves_no_row`` |
| M6 | ``ingest_messages`` drops the ``keep_days`` check | ``test_dw3_a_message_older_than_the_period_is_not_stored`` |
| M7 | ``ingest_messages`` lets the database error go up | ``test_dw11_a_failed_import_shows_no_text_name_or_phone`` |
| M8 | ``ingest_messages`` takes no row lock | ``test_dw8_a_remove_waits_for_an_import_that_runs`` |
| M9 | ``ingest_messages`` updates a repeat | ``test_dw2_each_message_comes_in_once`` |
| M10 | ``clean_text`` keeps a NUL | ``test_dw2_a_long_text_a_long_name_and_a_nul_are_cut_and_stored`` |
| M11 | ``set_readers`` drops no one | ``test_dw6_a_reader_who_is_taken_off_the_list_loses_the_read`` |
| M12 | ``_people`` takes a member who is not active | ``test_dw1_a_bad_reader_list_is_a_typed_error_and_writes_nothing`` |
| M13 | ``archive_channel`` deletes nothing | ``test_dw8_a_remove_deletes_the_rows_and_archives_the_channel`` |
| M14 | The purge drops ``forget_importer`` | ``test_dw9_a_purge_keeps_the_messages_and_forgets_the_member`` |
| M15 | The migration drops the newest index | ``test_dw10_the_newest_20000_rows_use_the_index`` |
| M16 | The policy of the messages reads every org | ``test_dw7_a_second_org_reads_and_changes_no_row`` |
| M17 | ``update_member`` drops no naming | ``test_dw6_a_member_who_comes_back_must_be_named_again``, and ``test_team_chats_structure.py`` |
| M18 | ``remove_member_rows`` drops no naming | ``test_dw6_a_member_who_is_removed_must_be_named_again``, and ``test_team_chats_structure.py`` |
| M19 | ``_PEOPLE_SQL`` takes no lock | ``test_dw6_a_naming_waits_for_a_suspension_that_runs`` |
| M20 | ``ingest_messages`` ignores ``repeat_edge`` | ``test_dw2_a_second_cut_inside_the_same_minute_adds_nothing`` |
| M21 | ``_without_held_edges`` asks again for each batch | ``test_dw2_the_equal_messages_of_one_first_import_all_come_in`` |
| M22 | ``_INSERT_SQL`` inserts in the opposite order | ``test_dw2_the_messages_of_one_minute_keep_the_order_of_the_file`` |
| M23 | ``NEWEST_FIRST`` orders by ``id`` after the time | ``test_dw2_the_messages_of_one_minute_keep_the_order_of_the_file``, ``test_dw10_the_newest_20000_rows_use_the_index`` |
| M24 | ``_digits`` reads a LID as a phone | ``test_dw2_a_lid_is_never_a_phone`` |
| M25 | ``archive_channel`` keeps the provider id | ``test_dw8_a_removed_group_gives_its_provider_id_back`` |
| M26 | ``chat_read`` matches the email with LIKE | ``test_dw5_an_address_with_a_wildcard_reads_nothing`` |
| M27 | ``chat_read`` takes a participant of the channel too | ``test_dw5_a_participant_who_is_not_named_reads_nothing`` |
| M28 | ``set_readers`` takes no lock on the channel | ``test_dw6_two_reader_lists_take_turns`` |
| M29 | The PATCH back to ``active`` drops no naming | ``test_dw6_the_way_back_to_active_ends_the_naming_too`` |
| M30 | ``_execute`` lets the database error go up | ``test_dw11_a_naming_that_times_out_shows_no_address``, ``test_dw11_a_refused_import_record_shows_no_address`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import ast
import asyncio
import json
import logging
import re
import traceback
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.team_channels", reason="gateway not installed")

import structlog
from gateway.team_channels import add_participant, channel_audience, ingest
from gateway.team_channels.chat_read import NEWEST_FIRST, readable_channels
from gateway.team_channels.ingest import (
    IngestCounts,
    IngestError,
    SourceMessage,
    from_export,
    ingest_messages,
    record_import,
)
from gateway.team_channels.store import (
    ReaderError,
    TeamChannel,
    TeamChannelError,
    TeamStoreError,
    archive_channel,
    create_channel,
    rename_channel,
    set_keep_days,
    set_readers,
)
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import HARNESS_POLICY, tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_PACKAGE = _ROOT / "apps" / "services" / "gateway" / "gateway" / "team_channels"
#: The order of the counts of ``_of``.
_TABLES = ("team_channel_messages", "team_channel_readers", "team_channel_imports")
_NEW_MODULES = ("ingest.py", "chat_read.py")
TAG = uuid.uuid4().hex[:8]

#: Words that no log line and no error may hold (item 11).
SECRET_TEXT = "the price of the Pune order is 4711"
SECRET_NAME = "Arun Example"
SECRET_PHONE = "919812345678"
SECRET_ID = "98765432109876@lid"


# ── The messages of the tests ───────────────────────────────────────────────

def _now() -> datetime:
    """The time, to the second. Each test reads it once, when it runs."""
    return datetime.now(UTC).replace(microsecond=0)


def _message(key: str, *, at: datetime | None = None, **over: Any) -> SourceMessage:
    return SourceMessage(**{"source_key": key, "sent_at": at or _now() - timedelta(hours=1),
                            "kind": "text", "body": f"text of {key}", **over})


def _batch(n: int, prefix: str = "k", now: datetime | None = None) -> Iterator[SourceMessage]:
    """*n* messages, one for each second back from *now*."""
    last = now or _now()
    return (_message(f"{prefix}{i}", at=last - timedelta(seconds=i)) for i in range(n))


def _secret_message(key: str, **over: Any) -> SourceMessage:
    return _message(key, **{"sender_label": SECRET_NAME, "sender_address": f"+{SECRET_PHONE}",
                            "sender_id": SECRET_ID, "body": SECRET_TEXT, **over})


def _leaks(shown: str) -> list[str]:
    return [s for s in (SECRET_TEXT, SECRET_NAME, SECRET_PHONE, SECRET_ID) if s in shown]


# ── Hermetic: the migration and the structure ──────────────────────────────

def _migration() -> Path:
    hits = [
        p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
        if "CREATE TABLE IF NOT EXISTS team_channel_messages (" in p.read_text(encoding="utf-8")
    ]
    assert len(hits) == 1, f"expected one TC-2a migration, found {hits}"
    return hits[0]


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is off (CIV-33c-2)."""
    assert "tests/unit/test_team_chats_r8.py" in r8_lists.must_run()


def test_the_migration_scopes_each_table_to_the_tenant() -> None:
    sql = _migration().read_text(encoding="utf-8")
    phase4 = (_ROOT / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8")
    assert "SET lock_timeout" in sql
    for table in _TABLES:
        start = sql.index(f"CREATE TABLE IF NOT EXISTS {table} (")
        body = sql[start:sql.index("\n);", start)]
        assert "REFERENCES organization (id) ON DELETE CASCADE" in body
        assert "DEFAULT current_setting('app.tenant_id', true)::uuid" in body
        assert re.search(
            r"FOREIGN KEY \(organization_id, channel_id\)\s+"
            r"REFERENCES team_channels \(organization_id, id\) ON DELETE CASCADE", body), table
        for source in (sql, phase4):
            assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY;" in source
            assert f"CREATE POLICY {table}_tenant_isolation ON {table}" in source
    assert sql.count("WITH CHECK (organization_id = NULLIF(") == 3


def _calls(path: Path) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call):
            fn = node.func
            out.add(fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", ""))
    return out


def _code(path: Path) -> str:
    """The source of *path* with no docstring and no comment."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if (isinstance(body, list) and body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            body[0] = ast.Pass()
    return ast.unparse(tree)


def test_the_new_modules_open_no_connection_and_take_no_org() -> None:
    """R5: each function runs in the caller's session, in a transaction that
    the caller owns, and no function takes an org."""
    banned = {"get_db", "tenant_session", "get_session_factory", "get_engine",
              "create_engine", "create_async_engine", "connect", "commit", "rollback",
              "begin", "begin_nested"}
    for name in (*_NEW_MODULES, "store.py"):
        path = _PACKAGE / name
        assert not _calls(path) & banned, name
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.AsyncFunctionDef):
                args = [a.arg for a in node.args.args + node.args.kwonlyargs]
                assert not any("org" in a for a in args), f"{name}:{node.name} takes {args}"


def test_the_read_rule_calls_no_resolver_and_reads_no_policy() -> None:
    """D-TCH-3. The read is the reader row, and nothing widens it."""
    code = _code(_PACKAGE / "chat_read.py")
    for word in ("resolve_session_access", "resolve_visibility", "has_permission",
                 "team_channel_policies", "org_group", "user_role", "data:org:read"):
        assert word not in code, word
    for name in (*_NEW_MODULES, "store.py"):
        assert "team_channel_policies" not in _code(_PACKAGE / name), name


def test_the_package_import_stays_light() -> None:
    """``__init__`` imports no module of this slice, and no parser."""
    src = (_PACKAGE / "__init__.py").read_text(encoding="utf-8")
    for name in ("ingest", "chat_read", "whatsapp_export", "flags"):
        assert f"team_channels.{name} import" not in src, name


def test_the_export_parser_feeds_the_store_through_one_adapter() -> None:
    from gateway.team_channels.whatsapp_export import parse_chat_text

    parsed = parse_chat_text(
        "13/10/26, 16:12 - Arun Example: Hello\n"
        "13/10/26, 16:13 - +91 98123 45678: IMG-1.jpg (file attached)\n",
        tz="Asia/Kolkata")
    first, second = [from_export(m) for m in parsed.messages]
    assert (first.source_key, first.sent_at, first.kind) == (
        parsed.messages[0].key, parsed.messages[0].sent_at, "text")
    assert (first.sender_label, first.body, first.sender_address) == (
        "Arun Example", "Hello", None)
    row = ingest._row(second)
    assert row["sender_address"] == "919812345678", "digits only"
    assert (row["kind"], row["media_name"]) == ("media", "IMG-1.jpg")


def test_a_message_in_a_log_shows_no_text_name_or_phone() -> None:
    shown = repr(_secret_message("k1", media_name=SECRET_TEXT))
    assert "k1" in shown
    assert not _leaks(shown)


# ── Hermetic: item 12, the flag ─────────────────────────────────────────────

def test_dw12_the_flag_is_off_by_default_and_reads_a_fault_as_off(monkeypatch) -> None:
    from acb_common import get_settings
    from acb_common.flag_registry import FlagRegistry
    from gateway.team_channels import flags

    assert FlagRegistry.model_fields["team_chats_orgs"].default == ""
    org = str(uuid.uuid4())
    # The two lists are apart: one never opens the other.
    monkeypatch.setattr(get_settings(), "team_channels_orgs", "*", raising=False)
    for value, want in (("", False), (f" {org.upper()} ,x", True), ("x", False), ("*", True)):
        monkeypatch.setattr(get_settings(), "team_chats_orgs", value, raising=False)
        assert flags.team_chats_allowed(org) is want, value
        assert flags.team_chats_allowed(None) is False
    monkeypatch.setattr(get_settings(), "team_channels_orgs", "", raising=False)
    assert not flags.team_channels_allowed(org)

    import acb_common

    def _boom() -> Any:
        raise RuntimeError("settings fault")

    monkeypatch.setattr(acb_common, "get_settings", _boom)
    assert not flags.team_chats_allowed(org), "a fault reads as off"


def test_dw12_only_the_owner_flips_the_flag() -> None:
    from acb_common import env_guard
    from acb_common.flag_registry import OWNER_ONLY_FLAGS

    assert "team_chats_orgs" in OWNER_ONLY_FLAGS
    assert '"TEAM_CHATS_ORGS"' in Path(env_guard.__file__).read_text(encoding="utf-8")
    assert "\n`TEAM_CHATS_ORGS` " in (_ROOT / "docs" / "flag_reload.md").read_text(
        encoding="utf-8")
    plan = (_ROOT / "project-docs" / "work_plan.md").read_text(encoding="utf-8")
    d4 = next(ln for ln in plan.splitlines() if ln.startswith("| **D4** |"))
    assert "`TEAM_CHATS_ORGS`" in d4


# ── R8: the world ───────────────────────────────────────────────────────────

def _admin(p: Any, org: str, sql: str, **params: Any) -> Any:
    """A seed write as the owner, bound to *org* first. The owner of a managed
    database is not BYPASSRLS, so the bind keeps the seed honest."""
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.first() if result.returns_rows else None


def _rows(p: Any, org: str, sql: str, **params: Any) -> list[tuple[Any, ...]]:
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        return [tuple(r) for r in c.execute(text(sql), {"o": org, **params}).all()]


def _email(key: str) -> str:
    return f"{key}.{TAG}@team-chats.test"


def _person(p: Any, org: str, key: str, status: str = "active") -> str:
    return _admin(p, org,
                  "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                  "VALUES (:e, :e, 'employee', :st, CAST(:o AS uuid)) RETURNING id::text",
                  e=_email(key), st=status)[0]


def _make_owner(p: Any, org: str, uid: str) -> None:
    """*uid* holds the role ``owner`` of *org*."""
    _admin(p, org, "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
                   "VALUES (CAST(:o AS uuid), 'owner', 'Owner', true, 0) ON CONFLICT DO NOTHING")
    _admin(p, org, "INSERT INTO user_role (user_id, role_id, organization_id) "
                   "SELECT CAST(:u AS uuid), id, CAST(:o AS uuid) FROM org_role "
                   "WHERE organization_id = CAST(:o AS uuid) AND slug = 'owner' "
                   "ON CONFLICT DO NOTHING", u=uid)


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    """Org A: Asha and Ben, an owner, a holder of ``data:org:read``, and one
    member for each status that is not active. Org B: Bea."""
    p = promoted
    a, b = p.org_a, p.org_b
    w = SimpleNamespace(
        p=p, a=a, b=b, uid={},
        dsn=p.app_url.render_as_string(hide_password=False))
    # Under LIKE, the address of "ash_" also fits the address of "asha".
    for key in ("asha", "ash_", "ben", "owner", "auditor"):
        w.uid[key] = _person(p, a, key)
    for status in ("suspended", "invited", "removed"):
        w.uid[status] = _person(p, a, status, status)
    w.uid["bea"] = _person(p, b, "bea")
    _make_owner(p, a, w.uid["owner"])
    _admin(p, a, "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
                 "set_by, organization_id) VALUES (CAST(:u AS uuid), 'data:org:read', 'allow', "
                 "'TC-2a R8', :by, CAST(:o AS uuid))", u=w.uid["auditor"], by=_email("owner"))
    yield w
    for org in (a, b):
        _admin(p, org, "DELETE FROM team_channels WHERE organization_id = CAST(:o AS uuid)")
        _admin(p, org, "DELETE FROM app_user WHERE email LIKE :t", t=f"%.{TAG}@%")


@pytest.fixture
def ns(world):
    yield world
    for org in (world.a, world.b):
        _admin(world.p, org, "DELETE FROM team_channels WHERE organization_id = CAST(:o AS uuid)")


@asynccontextmanager
async def _as(w: Any, org: str | None = None) -> AsyncIterator[Any]:
    """One transaction of *org* (org A by default), as the app role."""
    from acb_common.db import tenant_session

    async with tenant_engine_scope(w.dsn), tenant_session(org or w.a) as db:
        yield db


async def _make(w: Any, *readers: str, org: str | None = None, title: str = "Pune sales",
                keep_days: int | None = None, by: str = "owner") -> TeamChannel:
    async with _as(w, org) as db:
        return await create_channel(
            db, title=title, created_by=_email(by), keep_days=keep_days,
            readers=[_email(r) for r in readers])


async def _reads(w: Any, who: str, org: str | None = None) -> list[str]:
    """The ids that *who* reads, on a fresh session."""
    async with _as(w, org) as db:
        return [c.id for c in await readable_channels(db, _email(who))]


def _count(w: Any, org: str, table: str, where: str = "true", **params: Any) -> int:
    return int(_admin(w.p, org, f"SELECT count(*) FROM {table} "
                                f"WHERE organization_id = CAST(:o AS uuid) AND {where}",
                      **params)[0])


def _of(w: Any, channel: str, org: str | None = None) -> tuple[int, ...]:
    """(messages, readers, imports) of one channel, as the owner sees them."""
    return tuple(_count(w, org or w.a, t, "channel_id = CAST(:c AS uuid)", c=channel)
                 for t in _TABLES)


async def _add(w: Any, channel: str, messages: Any, *, org: str | None = None,
               source: str = "export", import_id: str | None = None) -> IngestCounts:
    async with _as(w, org) as db:
        return await ingest_messages(db, channel, source, messages, import_id=import_id)


def _tuple(c: IngestCounts) -> tuple[int, int, int, int]:
    return (c.read, c.added, c.skipped, c.too_old)


# ── R8: the catalog ─────────────────────────────────────────────────────────

def _catalog(admin_engine: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    with admin_engine.connect() as c:
        for table in (*_TABLES, "team_channels"):
            out[table] = {
                "rls": tuple(c.execute(text(
                    "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                    "WHERE oid = to_regclass(:t)"), {"t": table}).one()),
                "columns": [tuple(r) for r in c.execute(text(
                    "SELECT column_name, data_type, is_nullable, column_default "
                    "FROM information_schema.columns WHERE table_name = :t "
                    "ORDER BY column_name"), {"t": table})],
                "indexes": c.execute(text(
                    "SELECT indexname, indexdef FROM pg_indexes WHERE tablename = :t "
                    "ORDER BY indexname"), {"t": table}).all(),
                "constraints": c.execute(text(
                    "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conrelid = to_regclass(:t) ORDER BY conname"), {"t": table}).all(),
                "policies": c.execute(text(
                    "SELECT policyname, qual, with_check FROM pg_policies "
                    "WHERE tablename = :t AND policyname <> :h ORDER BY policyname"),
                    {"t": table, "h": HARNESS_POLICY}).all(),
            }
    return out


@_DB_GATE
def test_each_table_holds_force_rls_with_a_two_sided_policy(promoted) -> None:  # noqa: F811
    cat = _catalog(promoted.admin_engine)
    for table in _TABLES:
        assert cat[table]["rls"] == (True, True), table
        (name, qual, check), = cat[table]["policies"]
        assert name == f"{table}_tenant_isolation"
        assert "app.tenant_id" in qual and "app.tenant_id" in check
    # R6: the one new column of an old table is nullable, with no default.
    keep = [c for c in cat["team_channels"]["columns"] if c[0] == "keep_days"]
    assert keep == [("keep_days", "integer", "YES", None)]


@_DB_GATE
def test_a_second_run_of_the_migration_changes_nothing(promoted) -> None:  # noqa: F811
    before = _catalog(promoted.admin_engine)
    with promoted.admin_engine.connect() as c:
        with c.connection.dbapi_connection.cursor() as cur:
            cur.execute(_migration().read_text(encoding="utf-8"))
        c.connection.dbapi_connection.commit()
    assert _catalog(promoted.admin_engine) == before


# ── R8: item 1, make a group ────────────────────────────────────────────────

@_DB_GATE
async def test_dw1_create_makes_a_group_with_an_import_id_a_period_and_readers(ns) -> None:
    async with _as(ns) as db:
        made = await create_channel(
            db, title="  Pune sales  ", created_by=_email("owner").upper(),
            readers=[f" {_email('asha').upper()} ", _email("ben"), _email("asha")])
    assert (made.kind, made.title, made.state, made.keep_days) == (
        "whatsapp_group", "Pune sales", "active", 365)
    assert re.fullmatch(r"import:[0-9a-f-]{36}", made.provider_id or "")
    assert (made.organization_id, made.created_by) == (ns.a, _email("owner"))
    assert _of(ns, made.id) == (0, 2, 0)
    assert await _reads(ns, "asha") == [made.id]
    assert await _reads(ns, "ben") == [made.id]
    # This spec writes no policy row (§3).
    assert _count(ns, ns.a, "team_channel_policies") == 0


@_DB_GATE
@pytest.mark.parametrize("days", [30, 90, 365, None])
async def test_dw1_the_period_is_one_of_four(ns, days: int | None) -> None:
    assert (await _make(ns, "asha", keep_days=days)).keep_days == days


@_DB_GATE
@pytest.mark.parametrize(("readers", "code", "named"), [
    (["asha", "nobody"], "unknown_reader", ["nobody"]),
    # A member of org B is no member of org A.
    (["asha", "bea"], "unknown_reader", ["bea"]),
    (["asha", "suspended"], "inactive_reader", ["suspended"]),
    (["invited"], "inactive_reader", ["invited"]),
    (["removed"], "inactive_reader", ["removed"]),
    ([], "no_readers", []),
])
async def test_dw1_a_bad_reader_list_is_a_typed_error_and_writes_nothing(
        ns, readers: list[str], code: str, named: list[str]) -> None:
    with pytest.raises(ReaderError) as exc:
        await _make(ns, *readers)
    assert exc.value.code == code
    assert list(exc.value.emails) == [_email(n) for n in named]
    assert TAG not in str(exc.value), "the message holds no address"
    assert _count(ns, ns.a, "team_channels") == 0
    # The positive control: the same call with a good list passes.
    assert (await _make(ns, "asha")).id


@_DB_GATE
@pytest.mark.parametrize("readers", [["  "], ["not an address"], ["a\x00@x.test"]])
async def test_dw1_a_value_that_is_no_address_is_a_typed_error(ns, readers: list[str]) -> None:
    async with _as(ns) as db:
        with pytest.raises(ReaderError):
            await create_channel(db, title="x", created_by=_email("owner"), readers=readers)


@_DB_GATE
@pytest.mark.parametrize(("over", "code"), [
    ({"title": "   "}, "bad_title"), ({"title": "x" * 121}, "bad_title"),
    ({"title": "\x00 \x00"}, "bad_title"), ({"created_by": "a\x00@x.test"}, "bad_actor"),
    ({"keep_days": 31}, "bad_keep_days"), ({"keep_days": 0}, "bad_keep_days"),
    ({"keep_days": True}, "bad_keep_days"), ({"created_by": ""}, "bad_actor")])
async def test_dw1_a_bad_field_is_a_typed_error(ns, over: dict[str, Any], code: str) -> None:
    good: dict[str, Any] = {"title": "x" * 120, "created_by": _email("owner"),
                            "readers": [_email("asha")], "keep_days": 30}
    async with _as(ns) as db:
        with pytest.raises(TeamChannelError) as exc:
            await create_channel(db, **{**good, **over})
        assert exc.value.code == code
        assert (await create_channel(db, **good)).title == "x" * 120


@_DB_GATE
async def test_a_change_of_the_title_and_of_the_period(ns) -> None:
    made = await _make(ns, "asha")
    async with _as(ns) as db:
        renamed = await rename_channel(db, made.id, " Nashik ")
        kept = await set_keep_days(db, made.id, 90)
        ended = await set_keep_days(db, made.id, None)
        with pytest.raises(TeamChannelError):
            await set_keep_days(db, made.id, 7)
        with pytest.raises(TeamChannelError):
            await rename_channel(db, made.id, "")
        for bad in (str(uuid.uuid4()), "no uuid"):
            assert await rename_channel(db, bad, "x") is None
            assert await set_keep_days(db, bad, 30) is None
            assert await archive_channel(db, bad) is None
            assert await set_readers(db, bad, [_email("asha")],
                                     changed_by=_email("owner")) is None
    assert (renamed.title, kept.keep_days, ended.keep_days) == ("Nashik", 90, None)


# ── R8: item 2, each message once ───────────────────────────────────────────

@_DB_GATE
async def test_dw2_each_message_comes_in_once(ns) -> None:
    made = await _make(ns, "asha")
    assert _tuple(await _add(ns, made.id, _batch(2500))) == (2500, 2500, 0, 0)
    assert _tuple(await _add(ns, made.id, _batch(2500))) == (2500, 0, 2500, 0)
    # A later export of the same group adds only what is new.
    assert _tuple(await _add(ns, made.id, _batch(2510))) == (2510, 10, 2500, 0)
    assert _of(ns, made.id)[0] == 2510


@_DB_GATE
async def test_dw2_a_key_twice_in_one_batch_is_one_message(ns) -> None:
    made = await _make(ns, "asha")
    got = await _add(ns, made.id, [_message("same"), _message("same"), _message("other")])
    assert _tuple(got) == (3, 2, 1, 0)


@_DB_GATE
async def test_dw2_the_same_key_of_another_source_or_group_is_another_message(ns) -> None:
    one, two_ = await _make(ns, "asha"), await _make(ns, "asha", title="Nashik")
    assert (await _add(ns, one.id, [_message("k")])).added == 1
    assert (await _add(ns, one.id, [_message("k")], source="trial")).added == 1
    assert (await _add(ns, two_.id, [_message("k")])).added == 1


#: One group, as a phone exports it. Three people say the same in one minute.
_CHAT = ("13/10/26, 16:11 - Arun: Start", "13/10/26, 16:12 - Arun: ok",
         "13/10/26, 16:12 - Ben: ok", "13/10/26, 16:12 - Chitra: ok",
         "13/10/26, 16:13 - Arun: Done")


def _export(first: int) -> list[SourceMessage]:
    """The export of ``_CHAT`` that starts at line *first*, through the parser."""
    from gateway.team_channels.whatsapp_export import parse_chat_text

    parsed = parse_chat_text("\n".join(_CHAT[first:]) + "\n", tz="Asia/Kolkata")
    return [from_export(m) for m in parsed.messages]


@_DB_GATE
async def test_dw2_an_export_cut_inside_a_minute_adds_nothing(ns) -> None:
    made = await _make(ns, "asha")
    cut = _export(2)
    assert [m.repeat_edge for m in cut] == [True, True, False]
    assert _tuple(await _add(ns, made.id, _export(0))) == (5, 5, 0, 0)
    assert _tuple(await _add(ns, made.id, cut)) == (3, 0, 3, 0)


@_DB_GATE
async def test_dw2_a_second_cut_inside_the_same_minute_adds_nothing(ns) -> None:
    """The second cut starts earlier in the minute, so it holds one more "ok",
    with a key that the store does not know. A miss is better than a double."""
    made = await _make(ns, "asha")
    assert _tuple(await _add(ns, made.id, _export(2))) == (3, 3, 0, 0)
    assert [m.repeat_edge for m in _export(1)] == [True, True, True, False]
    assert _tuple(await _add(ns, made.id, _export(1))) == (4, 0, 4, 0)


@_DB_GATE
@pytest.mark.parametrize("batch", [1000, 2])
async def test_dw2_the_equal_messages_of_one_first_import_all_come_in(
        ns, monkeypatch, batch: int) -> None:
    """The rule reads what the group held before the call. The rows of an
    earlier batch of the same call do not count."""
    monkeypatch.setattr(ingest, "BATCH", batch)
    made = await _make(ns, "asha")
    assert _tuple(await _add(ns, made.id, _export(1))) == (4, 4, 0, 0)


@_DB_GATE
async def test_dw2_only_an_equal_message_of_the_group_and_the_minute_counts(ns) -> None:
    made, other = await _make(ns, "asha"), await _make(ns, "asha", title="Nashik")
    at = _now().replace(second=0) - timedelta(days=1)
    await _add(ns, other.id, [_message("a", at=at, body="ok")])
    await _add(ns, made.id, [
        _message("b", at=at - timedelta(seconds=1), body="ok"),
        _message("c", at=at + timedelta(seconds=60), body="ok"),
        _message("d", at=at, kind="media", body="ok"), _message("e", at=at, body="ok!")])
    edges = [_message(k, at=at + timedelta(seconds=n), body="ok", repeat_edge=True)
             for k, n in (("f", 0), ("g", 59))]
    assert _tuple(await _add(ns, made.id, edges)) == (2, 2, 0, 0)
    late = at + timedelta(seconds=30)
    # An equal one is held now, also for the trial source.
    for source in ("export", "trial"):
        got = await _add(ns, made.id, [_message("h", at=late, body="ok", repeat_edge=True)],
                         source=source)
        assert _tuple(got) == (1, 0, 1, 0), source
    # With no mark, the key alone decides.
    assert _tuple(await _add(ns, made.id, [_message("i", at=late, body="ok")])) == (1, 1, 0, 0)


def _minute(words: str) -> list[SourceMessage]:
    """An Android export that holds one message for each word, all in one
    minute."""
    from gateway.team_channels.whatsapp_export import parse_chat_text

    lines = [f"13/10/26, 16:12 - {'Arun' if n % 2 else 'Ben'}: {w}"
             for n, w in enumerate(words.split())]
    parsed = parse_chat_text("\n".join(lines) + "\n", tz="Asia/Kolkata")
    return [from_export(m) for m in parsed.messages]


async def _words(w: Any, channel: str) -> str:
    """The texts of the channel, oldest first, through the one order of a read."""
    async with _as(w) as db:
        rows = (await db.execute(text(
            "SELECT body FROM team_channel_messages WHERE channel_id = CAST(:c AS uuid) "
            f"ORDER BY {NEWEST_FIRST}"), {"c": channel})).scalars().all()
    return " ".join(reversed(rows))


@_DB_GATE
@pytest.mark.parametrize("batch", [1000, 2])
async def test_dw2_the_messages_of_one_minute_keep_the_order_of_the_file(
        ns, monkeypatch, batch: int) -> None:
    """An Android header has no seconds, so five messages hold one time. The
    order must also cross a batch border, and a later export of the group."""
    monkeypatch.setattr(ingest, "BATCH", batch)
    made = await _make(ns, "asha")
    five, seven = "send it now? No Yes", "send it now? No Yes ok done"
    messages = _minute(five)
    assert len({m.sent_at for m in messages}) == 1, "the premise: one time for all"
    assert (await _add(ns, made.id, messages)).added == 5
    assert await _words(ns, made.id) == five
    assert _tuple(await _add(ns, made.id, _minute(seven))) == (7, 2, 5, 0)
    assert await _words(ns, made.id) == seven
    # The app role needs no grant on the sequence of `seq`.
    sequence = _admin(ns.p, ns.a, "SELECT pg_get_serial_sequence("
                                  "'team_channel_messages', 'seq')")[0]
    role = ns.p.app_url.username
    _admin(ns.p, ns.a, f"REVOKE ALL ON SEQUENCE {sequence} FROM {role}")
    try:
        assert (await _add(ns, made.id, _minute(seven + " bye"))).added == 1
    finally:
        _admin(ns.p, ns.a, f"GRANT USAGE, SELECT ON SEQUENCE {sequence} TO {role}")
    assert await _words(ns, made.id) == seven + " bye"


@_DB_GATE
async def test_dw2_a_lid_is_never_a_phone(ns) -> None:
    made = await _make(ns, "asha")
    await _add(ns, made.id, [
        _message("a", sender_id="98765432109876@lid"),
        _message("b", sender_address="98765432109876@lid", sender_id="U02ABC\x00" + "x" * 300),
        _message("c", sender_address="+91 98123 45678"),
        _message("d", sender_address="919812345678:12@s.whatsapp.net"),
        _message("e", sender_address="98765432109876@hosted.lid"),
        _message("f", sender_address="98765432109876:3@LID"),
        _message("g", sender_address="120363041234567890@g.us"),
        _message("h", sender_address="U02ABC")], source="trial")
    rows = _rows(ns.p, ns.a, "SELECT sender_id, sender_address FROM team_channel_messages "
                             "WHERE channel_id = CAST(:c AS uuid) ORDER BY source_key", c=made.id)
    assert rows == [("98765432109876@lid", None), ("U02ABC" + "x" * 249, None),
                    (None, "919812345678"), (None, "919812345678"), (None, None),
                    (None, None), (None, None), (None, None)]
    note = _rows(ns.p, ns.a, "SELECT col_description('team_channel_messages'::regclass, attnum) "
                             "FROM pg_attribute WHERE attname = 'sender_id' "
                             "AND attrelid = 'team_channel_messages'::regclass")[0][0]
    assert "never a phone" in note


@_DB_GATE
async def test_dw2_a_row_holds_what_the_source_gave(ns) -> None:
    made = await _make(ns, "asha")
    at, iid = _now() - timedelta(days=1), str(uuid.uuid4())
    await _add(ns, made.id, [SourceMessage(
        "k1", at, "media", sender_label="Arun", sender_address="+91 98123-45678",
        sender_id="U02ABC", body="cap",
        media_name="a.jpg", edited=True, from_bot=True, reply_to_key="k0")], import_id=iid)
    row = _admin(ns.p, ns.a,
                 "SELECT source, source_key, sent_at, kind, sender_label, sender_address, "
                 "sender_id, body, media_name, edited, from_bot, reply_to_key, import_id::text "
                 "FROM team_channel_messages WHERE channel_id = CAST(:c AS uuid)", c=made.id)
    assert tuple(row) == ("export", "k1", at, "media", "Arun", "919812345678", "U02ABC", "cap", "a.jpg",
                          True, True, "k0", iid)


@_DB_GATE
async def test_dw2_a_long_text_a_long_name_and_a_nul_are_cut_and_stored(ns) -> None:
    made = await _make(ns, "asha")
    got = await _add(ns, made.id, [
        _message("long", body="\x00" + "é" * 70_000, sender_label="n" * 300,
                 media_name="m" * 300, sender_address="9" * 40),
        _message("nul", body="a\x00b\ud800", sender_label="\x00", media_name="x\x00y")])
    assert _tuple(got) == (2, 2, 0, 0)
    assert _rows(ns.p, ns.a,
                 "SELECT char_length(body), left(body, 4), char_length(sender_label), "
                 "char_length(media_name), sender_address FROM team_channel_messages "
                 "WHERE channel_id = CAST(:c AS uuid) ORDER BY source_key", c=made.id) == [
        (65_536, "éééé", 200, 255, None), (3, "ab?", None, 2, None)]


@_DB_GATE
@pytest.mark.parametrize(("bad", "code"), [
    ({"source_key": ""}, "bad_key"), ({"source_key": "k" * 256}, "bad_key"),
    ({"kind": "sticker"}, "bad_kind"), ({"sent_at": datetime(2026, 12, 1)}, "bad_time")])
async def test_a_message_that_the_store_cannot_hold_stops_the_import(
        ns, bad: dict[str, Any], code: str) -> None:
    made = await _make(ns, "asha")
    with pytest.raises(IngestError) as exc:
        await _add(ns, made.id, [_message("k1"), SourceMessage(**{
            "source_key": "k2", "sent_at": _now(), "kind": "text", **bad})])
    assert exc.value.code == code
    assert _of(ns, made.id)[0] == 0


@_DB_GATE
@pytest.mark.parametrize(("call", "code"), [
    ({"source": "slack"}, "bad_source"), ({"channel": "no uuid"}, "no_channel"),
    ({"channel": str(uuid.uuid4())}, "no_channel"), ({"import_id": "x"}, "bad_import")])
async def test_a_bad_call_is_a_typed_error(ns, call: dict[str, Any], code: str) -> None:
    made = await _make(ns, "asha")
    async with _as(ns) as db:
        with pytest.raises(TeamChannelError) as exc:
            await ingest_messages(db, call.get("channel", made.id), call.get("source", "export"),
                                  [_message("k")], import_id=call.get("import_id"))
    assert exc.value.code == code


# ── R8: item 3, the period ──────────────────────────────────────────────────

_AGES = {"fresh": 1, "in": 29, "out": 31, "ancient": 4000}


def _aged(now: datetime) -> list[SourceMessage]:
    return [_message(k, at=now - timedelta(days=d)) for k, d in _AGES.items()]


@_DB_GATE
async def test_dw3_a_message_older_than_the_period_is_not_stored(ns) -> None:
    made = await _make(ns, "asha", keep_days=30)
    now = _now()
    got = await _add(ns, made.id, _aged(now))
    assert _tuple(got) == (4, 2, 0, 2)
    # The dates of the result bound what the store holds.
    assert (got.first_sent_at, got.last_sent_at) == (
        now - timedelta(days=29), now - timedelta(days=1))
    # The same file again: an old message does not come back as added.
    assert _tuple(await _add(ns, made.id, _aged(now))) == (4, 0, 2, 2)
    # A longer period takes one more.
    async with _as(ns) as db:
        await set_keep_days(db, made.id, 90)
    assert _tuple(await _add(ns, made.id, _aged(now))) == (4, 1, 2, 1)


@_DB_GATE
async def test_dw3_a_period_with_no_end_stores_all(ns) -> None:
    made = await _make(ns, "asha", keep_days=None)
    assert _tuple(await _add(ns, made.id, _aged(_now()))) == (4, 4, 0, 0)


# ── R8: item 4, one transaction ─────────────────────────────────────────────

class _FailAfter:
    """The caller's session. The insert after *n* good ones fails in the
    database, as a lost server or a bad row does."""

    def __init__(self, db: Any, n: int, channel: str) -> None:
        self._db, self._n, self._channel = db, n, channel
        self.done = self.rows_before = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._db, name)

    async def execute(self, statement: Any, params: Any = None) -> Any:
        if "INSERT INTO team_channel_messages" in str(statement):
            if self.done == self._n:
                self.rows_before = (await self._db.execute(text(
                    "SELECT count(*) FROM team_channel_messages "
                    "WHERE channel_id = CAST(:c AS uuid)"), {"c": self._channel})).scalar_one()
                return await self._db.execute(text("SELECT 1 / 0"))
            self.done += 1
        return await self._db.execute(statement, params)


@_DB_GATE
async def test_dw4_a_failure_after_batch_50_leaves_no_row(ns) -> None:
    made = await _make(ns, "asha")
    seen: list[_FailAfter] = []
    with pytest.raises(IngestError) as exc:
        async with _as(ns) as db:
            seen.append(_FailAfter(db, 50, made.id))
            await ingest_messages(seen[0], made.id, "export", _batch(52_000))
    assert exc.value.code == "ingest_failed"
    assert _of(ns, made.id)[0] == 0
    assert (seen[0].done, seen[0].rows_before) == (50, 50_000), "the 50 batches were there"
    # The positive control: the same import with no failure stays.
    assert (await _add(ns, made.id, _batch(1500))).added == 1500
    assert _of(ns, made.id)[0] == 1500


# ── R8: items 5 and 6, who reads ────────────────────────────────────────────

@_DB_GATE
async def test_dw5_a_named_person_reads_the_group_and_no_other(ns) -> None:
    mine, other = await _make(ns, "asha"), await _make(ns, "ben", title="Nashik", keep_days=90)
    async with _as(ns) as db:
        got = await readable_channels(db, _email("asha").upper())
        assert await readable_channels(db, "") == ()
    assert [(c.id, c.title, c.kind, c.keep_days) for c in got] == [
        (mine.id, "Pune sales", "whatsapp_group", None)]
    assert got[0].reader_since.tzinfo is not None
    assert await _reads(ns, "ben") == [other.id]


@_DB_GATE
async def test_dw5_an_owner_who_is_not_named_reads_nothing(ns) -> None:
    """The role of the seed is real, and the owner made the group."""
    assert _rows(ns.p, ns.a, "SELECT r.slug FROM user_role ur JOIN org_role r "
                             "ON r.id = ur.role_id WHERE ur.user_id = CAST(:u AS uuid)",
                 u=ns.uid["owner"]) == [("owner",)]
    made = await _make(ns, "asha")
    assert made.created_by == _email("owner")
    assert await _reads(ns, "owner") == []
    # The positive control: the same person, now named.
    async with _as(ns) as db:
        await set_readers(db, made.id, [_email("owner")], changed_by=_email("owner"))
    assert await _reads(ns, "owner") == [made.id]


@_DB_GATE
async def test_dw5_an_address_with_a_wildcard_reads_nothing(ns) -> None:
    """``_`` is legal in an address, and LIKE reads it as any character."""
    made = await _make(ns, "asha")
    assert re.fullmatch(_email("ash_").replace("_", "."), _email("asha")), "the premise"
    assert await _reads(ns, "ash_") == []
    async with _as(ns) as db:
        await set_readers(db, made.id, [_email("ash_")], changed_by=_email("owner"))
    assert await _reads(ns, "ash_") == [made.id]
    assert await _reads(ns, "asha") == []


@_DB_GATE
@pytest.mark.parametrize("kind", ["whatsapp_group", "email"])
async def test_dw5_a_participant_who_is_not_named_reads_nothing(ns, kind: str) -> None:
    """Ben is in the group, and the org knows that it is Ben. The list of the
    people in a group decides a post (D-TCH-3), and never a read."""
    made = await _make(ns, "asha")
    phone = f"9198{uuid.uuid4().int % 10**8:08d}"
    if kind == "email":
        _admin(ns.p, ns.a, "UPDATE team_channels SET kind = 'email', provider_id = NULL "
                           "WHERE id = CAST(:c AS uuid)", c=made.id)
    _admin(ns.p, ns.a, "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, "
                       "status, linked_at) VALUES (CAST(:o AS uuid), :e, :w, 'active', now())",
           e=_email("ben"), w=phone)
    try:
        async with _as(ns) as db:
            await add_participant(
                db, made.id, source="maker", address_kind="email" if kind == "email" else "wa_id",
                address=_email("ben") if kind == "email" else phone)
            await ingest_messages(db, made.id, "trial", [
                _message("k", sender_label=_email("ben"), sender_address=phone)])
            audience = await channel_audience(db, made.id)
        assert audience.members == (_email("ben"),), "the premise: the org maps the address"
        assert await _reads(ns, "ben") == []
        assert await _reads(ns, "asha") == [made.id]
    finally:
        _admin(ns.p, ns.a, "DELETE FROM whatsapp_member_links WHERE wa_id = :w", w=phone)


@_DB_GATE
async def test_dw5_a_holder_of_data_org_read_reads_nothing(ns) -> None:
    assert _rows(ns.p, ns.a, "SELECT permission, effect FROM user_permission_override "
                             "WHERE user_id = CAST(:u AS uuid)",
                 u=ns.uid["auditor"]) == [("data:org:read", "allow")]
    made = await _make(ns, "asha")
    assert await _reads(ns, "auditor") == []
    async with _as(ns) as db:
        await set_readers(db, made.id, [_email("auditor")], changed_by=_email("owner"))
    assert await _reads(ns, "auditor") == [made.id]


@_DB_GATE
@pytest.mark.parametrize("status", ["suspended", "invited", "removed"])
async def test_dw5_a_member_who_is_not_active_reads_nothing(ns, status: str) -> None:
    made = await _make(ns, "ben")
    assert await _reads(ns, "ben") == [made.id]
    change = "UPDATE app_user SET status = :s WHERE id = CAST(:u AS uuid)"
    try:
        _admin(ns.p, ns.a, change, s=status, u=ns.uid["ben"])
        assert _of(ns, made.id)[1] == 1, "the reader row is still there"
        assert await _reads(ns, "ben") == []
    finally:
        _admin(ns.p, ns.a, change, s="active", u=ns.uid["ben"])
    assert await _reads(ns, "ben") == [made.id]


@_DB_GATE
async def test_dw5_a_policy_that_binds_a_group_opens_no_history(ns) -> None:
    """D-TCH-3: the bound group decides a post, and never a read."""
    made = await _make(ns, "asha")
    gid = _admin(ns.p, ns.a, "INSERT INTO org_group (organization_id, slug, display_name, "
                             "created_by) VALUES (CAST(:o AS uuid), :s, :s, 'seed') "
                             "RETURNING id::text", s=f"chat{TAG}")[0]
    try:
        _admin(ns.p, ns.a, "INSERT INTO org_group_member (group_id, user_id, role, added_by, "
                           "organization_id) VALUES (CAST(:g AS uuid), CAST(:u AS uuid), "
                           "'member', 'seed', CAST(:o AS uuid))", g=gid, u=ns.uid["ben"])
        _admin(ns.p, ns.a, "INSERT INTO team_channel_policies (organization_id, channel_id, "
                           "group_subject, updated_by) VALUES (CAST(:o AS uuid), "
                           "CAST(:c AS uuid), :s, :by)",
               c=made.id, s=f"group:chat{TAG}", by=_email("owner"))
        assert await _reads(ns, "ben") == []
        assert await _reads(ns, "asha") == [made.id]
    finally:
        _admin(ns.p, ns.a, "DELETE FROM org_group WHERE id = CAST(:g AS uuid)", g=gid)


@_DB_GATE
async def test_dw6_a_reader_who_is_taken_off_the_list_loses_the_read(ns) -> None:
    made = await _make(ns, "asha", "ben")
    assert await _reads(ns, "ben") == [made.id]
    async with _as(ns) as db:
        change = await set_readers(db, made.id, [_email("asha"), _email("auditor")],
                                   changed_by=_email("owner"))
    assert (change.added, change.removed) == ((_email("auditor"),), (_email("ben"),))
    assert await _reads(ns, "ben") == []
    assert await _reads(ns, "asha") == [made.id]
    assert await _reads(ns, "auditor") == [made.id]
    # The same list again changes nothing.
    async with _as(ns) as db:
        again = await set_readers(db, made.id, [_email("auditor"), _email("asha")],
                                  changed_by=_email("owner"))
    assert (again.added, again.removed) == ((), ())


@_DB_GATE
async def test_dw6_one_session_loses_the_read_between_two_calls(ns) -> None:
    """The read is not cached: the next call in the same session sees it."""
    made = await _make(ns, "asha", "ben")
    async with _as(ns) as db:
        assert len(await readable_channels(db, _email("ben"))) == 1
        await set_readers(db, made.id, [_email("asha")], changed_by=_email("owner"))
        assert await readable_channels(db, _email("ben")) == ()


@pytest.fixture
def quiet(monkeypatch):
    """The hops of a status change that leave Postgres."""
    from gateway.routes.admin import members

    async def _none(**_kw: Any) -> None:
        return None

    monkeypatch.setattr(members, "mirror_membership_status", _none)
    monkeypatch.setattr(members, "invalidate_for", lambda *_e: None)
    monkeypatch.setattr(members, "record_admin_change", lambda *a, **k: None)


async def _patch(w: Any, who: str, **change: Any) -> None:
    """``PATCH /admin/members/{email}`` by the owner of org A."""
    from acb_auth import UserContext, UserRole, build_access
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.admin import members

    owner = UserContext(email=_email("owner"), role=UserRole.EXECUTIVE, organization_id=w.a,
                        access=build_access(["admin:members:manage"], roles=["owner"]))
    async with tenant_engine_scope(w.dsn):
        token = bind_tenant(w.a)
        try:
            await members.update_member(_email(who), patch=members.MemberPatch(**change),
                                        admin=owner)
        finally:
            release_tenant(token)


def _set_status(w: Any, who: str, status: str) -> None:
    _admin(w.p, w.a, "UPDATE app_user SET status = :s WHERE id = CAST(:u AS uuid)",
           s=status, u=w.uid[who])


@_DB_GATE
@pytest.mark.parametrize("status", ["suspended", "invited", "removed"])
async def test_dw6_a_member_who_comes_back_must_be_named_again(ns, quiet, status: str) -> None:
    """"Only people I name can read." The lifecycle PATCH, both ways."""
    one = (await _make(ns, "asha", "ben")).id
    two_ = (await _make(ns, "ben", title="Nashik")).id
    assert sorted(await _reads(ns, "ben")) == sorted([one, two_])
    try:
        await _patch(ns, "ben", status=status)
        assert (_of(ns, one)[1], _of(ns, two_)[1]) == (1, 0), "only Asha's naming stays"
        await _patch(ns, "ben", status="active")
        assert await _reads(ns, "ben") == []
        async with _as(ns) as db:
            await set_readers(db, one, [_email("asha"), _email("ben")],
                              changed_by=_email("owner"))
        assert await _reads(ns, "ben") == [one], "named again"
    finally:
        _set_status(ns, "ben", "active")
    assert await _reads(ns, "asha") == [one]


@_DB_GATE
async def test_dw6_a_member_who_is_removed_must_be_named_again(ns) -> None:
    """The removal body, which the admin door and the operator door share."""
    from gateway.routes.admin._common import get_member
    from gateway.routes.admin.members import remove_member_rows

    made = await _make(ns, "asha", "ben")
    try:
        async with _as(ns) as db:
            await remove_member_rows(db, ns.a, await get_member(db, ns.a, _email("ben")),
                                     actor_email="admin@example.test")
        assert _of(ns, made.id)[1] == 1
        # The new invitation, and the first sign-in.
        _set_status(ns, "ben", "invited")
        _set_status(ns, "ben", "active")
        assert await _reads(ns, "ben") == []
    finally:
        _set_status(ns, "ben", "active")
    assert await _reads(ns, "asha") == [made.id]


@_DB_GATE
async def test_dw6_the_way_back_to_active_ends_the_naming_too(ns, quiet) -> None:
    """A suspension by hand-run SQL drops no row. The PATCH that ends it does."""
    made = await _make(ns, "ben")
    try:
        _set_status(ns, "ben", "suspended")
        assert _of(ns, made.id)[1] == 1, "the premise: the row is still there"
        await _patch(ns, "ben", status="active")
        assert _of(ns, made.id)[1] == 0
        assert await _reads(ns, "ben") == []
    finally:
        _set_status(ns, "ben", "active")


@_DB_GATE
async def test_dw6_two_reader_lists_take_turns(ns) -> None:
    """Two admins set the list at one time. The last one is the whole list.
    Without the lock, the second one reads the list before the first commits,
    so the auditor stays on it."""
    from acb_common.db import tenant_session

    made = await _make(ns, "asha")
    asha, auditor = _email("asha"), _email("auditor")

    async def second() -> Any:
        async with tenant_session(ns.a) as db:
            return await set_readers(db, made.id, [asha], changed_by=_email("owner"))

    async with tenant_engine_scope(ns.dsn):
        async with tenant_session(ns.a) as db:
            await set_readers(db, made.id, [asha, auditor], changed_by=_email("owner"))
            later = asyncio.create_task(second())
            done, _ = await asyncio.wait({later}, timeout=1)
            assert not done, "the second list did not wait"
        assert (await later).removed == (auditor,)
    assert await _reads(ns, "auditor") == []
    assert await _reads(ns, "asha") == [made.id]


@_DB_GATE
async def test_dw6_an_active_member_who_stays_active_keeps_the_naming(ns, quiet) -> None:
    made = await _make(ns, "ben")
    await _patch(ns, "ben", display_name="Ben the second")
    await _patch(ns, "ben", status="active")
    assert await _reads(ns, "ben") == [made.id]


@_DB_GATE
async def test_dw6_a_naming_waits_for_a_suspension_that_runs(ns) -> None:
    """An admin suspends Ben while another names him. Without the lock, the
    naming lands after the drop, and it opens the group when Ben comes back."""
    made = await _make(ns, "asha")

    async def name_ben() -> Any:
        async with _as(ns) as db:
            return await set_readers(db, made.id, [_email("asha"), _email("ben")],
                                     changed_by=_email("owner"))

    try:
        with ns.p.admin_engine.connect() as c, c.begin():
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.a})
            c.execute(text("UPDATE app_user SET status = 'suspended' "
                           "WHERE id = CAST(:u AS uuid)"), {"u": ns.uid["ben"]})
            naming = asyncio.create_task(name_ben())
            done, _ = await asyncio.wait({naming}, timeout=1)
            assert not done, "the naming did not wait"
        with pytest.raises(ReaderError) as exc:
            await naming
        assert exc.value.code == "inactive_reader"
        assert _of(ns, made.id)[1] == 1
    finally:
        _set_status(ns, "ben", "active")


@_DB_GATE
@pytest.mark.parametrize("readers", [[], ["nobody"], ["suspended"], ["bea"]])
async def test_dw6_a_bad_list_leaves_the_readers_as_they_were(ns, readers: list[str]) -> None:
    made = await _make(ns, "asha", "ben")
    async with _as(ns) as db:
        with pytest.raises(ReaderError):
            await set_readers(db, made.id, [_email(r) for r in readers],
                              changed_by=_email("owner"))
    assert await _reads(ns, "ben") == [made.id]
    assert await _reads(ns, "asha") == [made.id]


# ── R8: item 7, the second org ──────────────────────────────────────────────

@pytest.fixture
async def two(ns):
    """Org A and org B each hold one group with one message, one reader and one
    import. The source key, the import id of the message and the title are the
    same. The provider id is the same too, on another kind of channel, because
    one provider id of one kind binds one org only (migration 647)."""
    ns.key = f"wa1:{uuid.uuid4().hex}"
    iid = str(uuid.uuid4())
    ns.ca = (await _make(ns, "asha")).id
    ns.cb = (await _make(ns, "bea", org=ns.b, by="bea")).id
    for org, channel, who in ((ns.a, ns.ca, "asha"), (ns.b, ns.cb, "bea")):
        async with _as(ns, org) as db:
            counts = await ingest_messages(db, channel, "export", [_message(ns.key)],
                                           import_id=iid)
            await record_import(db, channel, import_id=uuid.uuid4(), imported_by=_email(who),
                                tz="Asia/Kolkata", counts=counts)
    provider = _admin(ns.p, ns.a, "SELECT provider_id FROM team_channels "
                                  "WHERE id = CAST(:c AS uuid)", c=ns.ca)[0]
    _admin(ns.p, ns.b, "UPDATE team_channels SET kind = 'slack', provider_id = :pid "
                       "WHERE id = CAST(:c AS uuid)", pid=provider, c=ns.cb)
    return ns


@_DB_GATE
async def test_dw7_two_orgs_hold_the_same_key_and_the_same_provider_id(two) -> None:
    assert _of(two, two.ca) == (1, 1, 1)
    assert _of(two, two.cb, two.b) == (1, 1, 1)
    ids = [_admin(two.p, org, "SELECT provider_id FROM team_channels WHERE id = CAST(:c AS uuid)",
                  c=c)[0] for org, c in ((two.a, two.ca), (two.b, two.cb))]
    assert ids[0] == ids[1]
    # One provider id of ONE kind binds one org (migration 647), still.
    with pytest.raises(IntegrityError):
        _admin(two.p, two.b, "UPDATE team_channels SET kind = 'whatsapp_group' "
                             "WHERE id = CAST(:c AS uuid)", c=two.cb)


@_DB_GATE
async def test_dw7_a_second_org_reads_and_changes_no_row(two, app_engine) -> None:  # noqa: F811
    """As the app role, with no predicate of the code: RLS alone."""
    touch = {"team_channel_messages": "body = 'x'", "team_channel_readers": "added_by = 'x@y.z'",
             "team_channel_imports": "tz = 'UTC'"}
    where = "WHERE channel_id = CAST(:c AS uuid)"
    for table, change in touch.items():
        with app_engine.begin() as c:
            assert tuple(c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )).one()) == (False, False)
            assert c.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, "unbound"
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": two.b})
            seen = {str(r[0]) for r in c.execute(text(f"SELECT channel_id FROM {table}"))}
            assert seen == {two.cb}, table
            assert c.execute(text(f"UPDATE {table} SET {change} {where}"),
                             {"c": two.ca}).rowcount == 0, table
            assert c.execute(text(f"DELETE FROM {table} {where}"), {"c": two.ca}).rowcount == 0
            # The positive control: its own row answers the same statements.
            assert c.execute(text(f"UPDATE {table} SET {change} {where}"),
                             {"c": two.cb}).rowcount == 1, table
            assert c.execute(text(f"DELETE FROM {table} {where}"), {"c": two.cb}).rowcount == 1
    assert _of(two, two.ca) == (1, 1, 1)
    assert _of(two, two.cb, two.b) == (0, 0, 0)


_FOREIGN = {
    "team_channel_messages": "INSERT INTO team_channel_messages (organization_id, channel_id, "
                             "source, source_key, sent_at, kind) VALUES (CAST(:o AS uuid), "
                             "CAST(:c AS uuid), 'export', 'x', now(), 'text')",
    "team_channel_readers": "INSERT INTO team_channel_readers (organization_id, channel_id, "
                            "user_id, added_by) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), "
                            "CAST(:u AS uuid), 'x@y.test')",
    "team_channel_imports": "INSERT INTO team_channel_imports (organization_id, channel_id, tz) "
                            "VALUES (CAST(:o AS uuid), CAST(:c AS uuid), 'UTC')",
}


@_DB_GATE
@pytest.mark.parametrize("table", _TABLES)
async def test_dw7_a_second_org_adds_no_row_to_a_group_of_the_first(
        two, app_engine, table: str) -> None:  # noqa: F811
    """Org B names the channel of org A: the key with the org refuses it.
    Org B names org A itself: the policy refuses it."""
    for org, error, words in ((two.b, IntegrityError, "foreign key"),
                              (two.a, DBAPIError, "row-level security")):
        with pytest.raises(error) as exc, app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": two.b})
            c.execute(text(_FOREIGN[table]), {"o": org, "c": two.ca, "u": two.uid["bea"]})
        assert words in str(exc.value)
    assert _of(two, two.ca) == (1, 1, 1)


@_DB_GATE
async def test_dw7_the_code_reaches_no_group_of_another_org(two) -> None:
    async with _as(two, two.b) as db:
        assert await readable_channels(db, _email("asha")) == ()
        assert [c.id for c in await readable_channels(db, _email("bea"))] == [two.cb]
        assert await rename_channel(db, two.ca, "stolen") is None
        assert await set_keep_days(db, two.ca, 30) is None
        assert await set_readers(db, two.ca, [_email("bea")], changed_by=_email("bea")) is None
        assert await archive_channel(db, two.ca) is None
        for refused in (
            ingest_messages(db, two.ca, "export", [_message("k")]),
            record_import(db, two.ca, import_id=uuid.uuid4(), imported_by=_email("bea"),
                          tz="UTC", counts=IngestCounts(0, 0, 0, 0)),
        ):
            with pytest.raises(TeamChannelError) as exc:
                await refused
            assert exc.value.code == "no_channel"
    assert await _reads(two, "bea") == [], "a member of org B reads nothing of org A"
    assert await _reads(two, "asha") == [two.ca]


@_DB_GATE
async def test_dw7_a_reader_row_that_names_a_person_of_another_org_opens_nothing(two) -> None:
    """A foreign key to ``app_user`` skips RLS, so the row can exist."""
    _admin(two.p, two.b, "INSERT INTO team_channel_readers (organization_id, channel_id, "
                         "user_id, added_by) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), "
                         "CAST(:u AS uuid), 'seed@x.test')", c=two.cb, u=two.uid["asha"])
    assert await _reads(two, "asha", two.b) == []
    assert await _reads(two, "asha") == [two.ca]


# ── R8: item 8, remove a group ──────────────────────────────────────────────

@_DB_GATE
async def test_dw8_a_remove_deletes_the_rows_and_archives_the_channel(two) -> None:
    keep = (await _make(two, "asha", title="Nashik")).id
    await _add(two, keep, [_message("k")])
    async with _as(two) as db:
        gone = await archive_channel(db, two.ca)
    assert (gone.channel_id, gone.messages, gone.imports, gone.readers) == (two.ca, 1, 1, 1)
    assert _of(two, two.ca) == (0, 0, 0)
    assert _rows(two.p, two.a, "SELECT state, archived_at IS NOT NULL FROM team_channels "
                               "WHERE id = CAST(:c AS uuid)", c=two.ca) == [("archived", True)]
    # The other group of the org and the group of org B keep their rows.
    assert _of(two, keep) == (1, 1, 0)
    assert _of(two, two.cb, two.b) == (1, 1, 1)
    assert await _reads(two, "asha") == [keep]
    # A removed group takes no message, no change and no second remove.
    with pytest.raises(TeamChannelError) as exc:
        await _add(two, two.ca, [_message("late")])
    assert exc.value.code == "no_channel"
    async with _as(two) as db:
        assert await archive_channel(db, two.ca) is None
        assert await rename_channel(db, two.ca, "x") is None
        assert await set_readers(db, two.ca, [_email("asha")], changed_by=_email("owner")) is None


@_DB_GATE
async def test_dw8_a_removed_group_gives_its_provider_id_back(ns) -> None:
    """An admin removes a group and adds it again. The unique index of 647
    reads no state, so the removed row must not hold the id."""
    live = f"12036{uuid.uuid4().int % 10**12}@g.us"
    take = "UPDATE team_channels SET provider_id = :pid WHERE id = CAST(:c AS uuid)"
    old, new = (await _make(ns, "asha")).id, (await _make(ns, "asha", title="Again")).id
    _admin(ns.p, ns.a, take, pid=live, c=old)
    with pytest.raises(IntegrityError):
        _admin(ns.p, ns.a, take, pid=live, c=new)
    async with _as(ns) as db:
        await archive_channel(db, old)
    _admin(ns.p, ns.a, take, pid=live, c=new)
    assert _rows(ns.p, ns.a, "SELECT id::text, provider_id FROM team_channels ORDER BY state",
                 ) == [(new, live), (old, f"removed:{old}")]


@_DB_GATE
async def test_dw8_an_email_channel_has_no_provider_id_to_give_back(ns) -> None:
    """An email channel holds none (647), and its remove must pass the check."""
    cid = _admin(ns.p, ns.a, "INSERT INTO team_channels (organization_id, kind, title, "
                             "created_by) VALUES (CAST(:o AS uuid), 'email', 'List', :by) "
                             "RETURNING id::text", by=_email("owner"))[0]
    async with _as(ns) as db:
        assert (await archive_channel(db, cid)).channel_id == cid


@_DB_GATE
async def test_dw8_an_archived_channel_opens_nothing_with_its_reader_row(ns) -> None:
    """The read rule checks the state itself, and not only the missing row."""
    made = await _make(ns, "asha")
    _admin(ns.p, ns.a, "UPDATE team_channels SET state = 'archived', archived_at = now() "
                       "WHERE id = CAST(:c AS uuid)", c=made.id)
    assert _of(ns, made.id)[1] == 1
    assert await _reads(ns, "asha") == []


@_DB_GATE
async def test_dw8_a_remove_waits_for_an_import_that_runs(ns) -> None:
    """The import locks the channel row, so the remove comes after it and takes
    its messages too. Without the lock those rows stay for good."""
    made = await _make(ns, "asha")

    def free() -> bool:
        try:
            _admin(ns.p, ns.a, "SELECT 1 FROM team_channels WHERE id = CAST(:c AS uuid) "
                               "FOR NO KEY UPDATE NOWAIT", c=made.id)
        except OperationalError:
            return False
        return True

    async with _as(ns) as db:
        assert free()
        # No message, so no foreign key check takes a lock here.
        await ingest_messages(db, made.id, "export", [])
        assert not free()
    assert free()


# ── R8: item 9, a purge of a member ─────────────────────────────────────────

@pytest.fixture
def purge(world, monkeypatch):
    """The member purge of org A, with the hops off Postgres stubbed, as
    ``test_studio_run_as_r8.py`` does."""
    from gateway.routes.admin import members
    from gateway.routes.crm import questions

    async def _no_keys(org: str, email: str) -> int:
        return 0

    monkeypatch.setattr(members, "record_admin_change", lambda *a, **k: None)
    monkeypatch.setattr(questions, "forget_member_keys", _no_keys)

    async def go(email: str) -> dict[str, int]:
        from gateway.routes.admin._common import get_member

        async with _as(world) as db:
            member = await get_member(db, world.a, email)
            deleted, _kept, _plans = await members.purge_member_rows(
                db, world.a, member, actor_email=_email("owner"))
        return deleted

    return go


@_DB_GATE
async def test_dw9_a_purge_keeps_the_messages_and_forgets_the_member(ns, purge) -> None:
    leaver = f"leaver-{uuid.uuid4().hex[:6]}"
    _person(ns.p, ns.a, leaver)
    made = await _make(ns, "asha", leaver)
    now = _now()
    for who in (leaver, "asha"):
        async with _as(ns) as db:
            iid = uuid.uuid4()
            counts = await ingest_messages(db, made.id, "export", _batch(3, who, now),
                                           import_id=iid)
            await record_import(db, made.id, import_id=iid, imported_by=_email(who).upper(),
                                tz="Asia/Kolkata", counts=counts)
    # The same address made an import in org B.
    other = (await _make(ns, "bea", org=ns.b, by="bea")).id
    async with _as(ns, ns.b) as db:
        await record_import(db, other, import_id=uuid.uuid4(), imported_by=_email(leaver),
                            tz="UTC", counts=IngestCounts(0, 0, 0, 0))
    assert _of(ns, made.id) == (6, 2, 2)

    deleted = await purge(_email(leaver))

    assert (deleted["team_chat_readers"], deleted["member_record"]) == (1, 1)
    assert _of(ns, made.id) == (6, 1, 2), "the messages and the imports stay"
    first, last = now - timedelta(seconds=2), now
    assert _rows(ns.p, ns.a,
                 "SELECT imported_by, tz, read, added, skipped, too_old, first_sent_at, "
                 "last_sent_at "
                 "FROM team_channel_imports WHERE channel_id = CAST(:c AS uuid) "
                 "ORDER BY imported_by NULLS LAST", c=made.id) == [
        (_email("asha"), "Asia/Kolkata", 3, 3, 0, 0, first, last),
        (None, "Asia/Kolkata", 3, 3, 0, 0, first, last)]
    assert _count(ns, ns.b, "team_channel_imports", "imported_by = :e", e=_email(leaver)) == 1
    assert await _reads(ns, "asha") == [made.id]


# ── R8: item 10, the index ──────────────────────────────────────────────────

#: ``NEWEST_FIRST`` names the two columns with no alias, and the read has one table.
_NEWEST = """
SELECT m.id, m.sent_at, m.kind, m.sender_label, m.body
  FROM team_channel_messages m
 WHERE m.organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)
   AND m.channel_id = {channel}
 ORDER BY {order}
 LIMIT 20000
"""
#: The plain read, and the search of D-TCH-7 and §7.2 item 7, which reads the
#: groups one at a time. The number is the rows that each one gives.
_FORMS = {
    "one group": (_NEWEST.format(channel="CAST(:one AS uuid)", order=NEWEST_FIRST), 20_000),
    "lateral": (f"SELECT n.* FROM unnest(CAST(:ids AS uuid[])) AS g (id) "
                f"CROSS JOIN LATERAL ({_NEWEST.format(channel='g.id', order=NEWEST_FIRST)}) n",
                40_000),
}


def _nodes(plan: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield plan
    for child in plan.get("Plans", ()):
        yield from _nodes(child)


@_DB_GATE
async def test_dw10_the_newest_20000_rows_use_the_index(ns, app_engine) -> None:  # noqa: F811
    """As the app role under FORCE RLS. Two groups of org A and one of org B
    hold 25,000 messages each, in the order of an export.

    The row policy must not cost the read its index condition, and the index
    must give the order with no sort. No node type is off. The one setting is
    ``random_page_cost = 1.1``, the value of production (``pg_settings``,
    read on 2026-12-11). The scratch container has the default 4, and there
    the planner takes a bitmap scan and a sort for a group of this size.
    """
    ids = [(await _make(ns, "asha", title=f"g{i}")).id for i in range(2)]
    other = (await _make(ns, "bea", org=ns.b, by="bea")).id
    for org, channel in ((ns.a, ids[0]), (ns.b, other), (ns.a, ids[1])):
        _admin(ns.p, org,
               "INSERT INTO team_channel_messages (organization_id, channel_id, source, "
               "source_key, sent_at, kind, sender_label, body) SELECT CAST(:o AS uuid), "
               "CAST(:c AS uuid), 'export', 'k' || i, now() - (25001 - i) * interval '1 minute', "
               "'text', 'Arun', repeat('word ', 20) || i FROM generate_series(1, 25000) i",
               c=channel)
    _admin(ns.p, ns.a, "ANALYZE team_channel_messages")
    for form, (sql, rows) in _FORMS.items():
        with app_engine.begin() as c:
            assert tuple(c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )).one()) == (False, False)
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.a})
            c.execute(text("SET LOCAL random_page_cost = 1.1"))
            params = {"one": ids[0]} if form == "one group" else {"ids": ids}
            got = c.execute(text(f"EXPLAIN (ANALYZE, FORMAT JSON) {sql}"), params).scalar_one()
        plan = (got if isinstance(got, list) else json.loads(got))[0]
        nodes = list(_nodes(plan["Plan"]))
        scans = [n for n in nodes if n.get("Relation Name") == "team_channel_messages"]
        assert len(scans) == 1, plan
        assert scans[0]["Node Type"] in ("Index Scan", "Index Only Scan"), plan
        assert scans[0]["Index Name"] == "idx_team_channel_messages_newest", plan
        cond = scans[0]["Index Cond"]
        assert "organization_id" in cond and "channel_id" in cond, cond
        assert not [n for n in nodes if "Sort" in n["Node Type"]], "the index gives the order"
        assert plan["Plan"]["Actual Rows"] == rows
        print(f"EXPLAIN {form}: {scans[0]['Node Type']} using {scans[0]['Index Name']}, "
              f"Index Cond {cond}, rows {rows}, {plan['Execution Time']:.0f} ms")


# ── R8: item 11, no text in a log ───────────────────────────────────────────

@pytest.fixture
def logs(monkeypatch, caplog):
    """Each log line while the test runs, from structlog and from logging. The
    logger of the module is a new one, so a cached one cannot hide a line."""
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(ingest, "_log", structlog.get_logger("tc2a"))
    with structlog.testing.capture_logs() as events:
        yield lambda: "\n".join([*(json.dumps(e, default=str) for e in events),
                                 *(r.getMessage() for r in caplog.records)])


@_DB_GATE
async def test_dw11_an_import_logs_counts_and_ids_only(ns, logs) -> None:
    made = await _make(ns, "asha", title=f"{SECRET_NAME} group")
    iid = str(uuid.uuid4())
    await _add(ns, made.id, [_secret_message("k1"), _secret_message("k1"),
                             _secret_message("k2", media_name=SECRET_TEXT)], import_id=iid)
    shown = logs()
    assert "team_chats.ingested" in shown and made.id in shown and iid in shown
    assert '"read": 3' in shown and '"added": 2' in shown and '"skipped": 1' in shown
    assert not _leaks(shown), shown


@_DB_GATE
async def test_dw11_a_failed_import_shows_no_text_name_or_phone(ns, logs, monkeypatch) -> None:
    """The text of a database error holds the values of the statement, so it
    must not reach the log, the error or its traceback."""
    made = await _make(ns, "asha")
    raw: list[str] = []
    real = ingest._failure
    monkeypatch.setattr(ingest, "_failure", lambda exc: (raw.append(str(exc)), real(exc))[1])
    # A kind that the module lets through and the CHECK of the table refuses.
    monkeypatch.setattr(ingest, "KINDS", (*ingest.KINDS, "bogus"))
    with pytest.raises(Exception) as exc:
        await _add(ns, made.id, [_secret_message("k1"), _secret_message("k2", kind="bogus")])
    trace = "".join(traceback.format_exception(exc.value))
    assert not _leaks(trace), trace
    assert isinstance(exc.value, IngestError) and exc.value.code == "ingest_failed"
    assert exc.value.__context__ is None and exc.value.__cause__ is None
    assert raw and len(_leaks(raw[0])) == 4, "the database error does hold all four"
    shown = logs()
    assert "team_chats.ingest_failed" in shown and "IntegrityError:23514" in shown
    assert not _leaks(shown), shown
    assert _of(ns, made.id)[0] == 0


def _shows_no_address(error: BaseException) -> None:
    shown = "".join(traceback.format_exception(error))
    assert TAG not in shown, shown
    assert error.__context__ is None and error.__cause__ is None


@_DB_GATE
@pytest.mark.parametrize("what", ["make", "change"])
async def test_dw11_a_naming_that_times_out_shows_no_address(ns, what: str) -> None:
    """The naming waits for a change of the member. The text of the timeout
    holds the addresses of the statement."""
    made = await _make(ns, "asha")
    with ns.p.admin_engine.connect() as c, c.begin():
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.a})
        c.execute(text("UPDATE app_user SET display_name = 'x' WHERE id = CAST(:u AS uuid)"),
                  {"u": ns.uid["ben"]})
        with pytest.raises(TeamStoreError) as exc:
            async with _as(ns) as db:
                await db.execute(text("SET LOCAL lock_timeout = '200ms'"))
                if what == "make":
                    await create_channel(db, title="x", created_by=_email("owner"),
                                         readers=[_email("ben")])
                await set_readers(db, made.id, [_email("ben")], changed_by=_email("owner"))
    assert exc.value.code == "store_failed" and "55P03" in str(exc.value)
    _shows_no_address(exc.value)


@_DB_GATE
async def test_dw11_a_refused_import_record_shows_no_address(ns) -> None:
    made = await _make(ns, "asha")

    async def record(tz: str, read: int) -> None:
        async with _as(ns) as db:
            await record_import(db, made.id, import_id=uuid.uuid4(), imported_by=_email("asha"),
                                tz=tz, counts=IngestCounts(read, 0, 0, 0))

    for tz in ("", "x" * 65, "Asia\x00/Kolkata"):
        with pytest.raises(TeamChannelError) as exc:
            await record(tz, 0)
        assert exc.value.code == "bad_tz"
        _shows_no_address(exc.value)
    # A refusal by the database itself, through the CHECK of the counts.
    with pytest.raises(TeamStoreError) as refused:
        await record("Asia/Kolkata", -1)
    assert "IntegrityError:23514" in str(refused.value)
    _shows_no_address(refused.value)
