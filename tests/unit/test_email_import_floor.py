"""WS-17 EM-T6a — the import floor and the range choice (backend).

Spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.7, the part
"EM-T6a". Owner decisions D-EM-10, D-EM-11 and D-EM-13 (§10.2).

R7 fences named here:

* ``email-import-floor``: ``_sync_account`` passes the floor to the provider
  on every sync, deep or shallow. An explicit ``since`` of a member act binds
  when it is newer than the ceiling. Otherwise ``import_since`` binds. The
  ceiling of 180 days binds every floor.
* ``email-outlook-floor-every-sweep``: the recurring poll of Outlook sends
  ``receivedDateTime ge <floor>`` on the first page of each folder.
* ``email-floor-backstop``: the core drops a message older than the floor
  before phase (c), unless its row is already stored (R8).
* ``email-import-range-on-connect``: the callback writes ``import_since`` for a
  NEW mailbox only, and a reconnect keeps the sync point (R8, FORCE RLS).
* ``email-onboarding-done``: the PATCH writes ``onboarding_done_at`` under the
  owner predicate, and the account reads return the two new fields (R8).
* ``email-import-migration``: the migration applies to a fresh ladder and to a
  promoted catalog, and a second run changes nothing (R8).
* WS-MIQ MIQ-9s (task 6572): ``held_from`` is the one rule of how far back the
  imported mail goes. An import that is not finished never counts as complete.
* WS-17 HIST-1 (§14.6.6, task 5262), section 10: ``window_policy`` is the one
  owner of ``max_days``. A mailbox with ``window_chosen_at`` NULL keeps the
  rolling floor of 180 days, and a member act never reaches past the window
  of its mailbox. Section 11 holds its R8 half.

The signed state and the authorize leg are fenced in
``test_email_oauth_state.py``.

The R8 tests run the REAL handlers as the non-privileged role
``acb_app_h3rls`` (NOSUPERUSER, NOBYPASSRLS) on the phase-4-promoted two-org
catalog of ``test_h3_rls_promotion_rehearsal``.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_import_floor.py -v -rs
"""
from __future__ import annotations

import ast
import json
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs, urlparse

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from acb_auth.roles import UserContext, UserRole
from acb_common import get_settings
from acb_common.db import bind_tenant, clear_tenant, release_tenant
from email_ingestion import import_window
from email_ingestion.providers.base import (
    EmailAddress,
    EmailFolder,
    EmailMessage,
    SyncResult,
)
from email_ingestion.providers.outlook import OutlookProvider
from fastapi import HTTPException
from gateway.routes.email.transport import accounts, oauth, signing
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit._email_fakes import bind_db
from tests.unit._tenant_ladder import (
    _exec_file,
    create_scratch_db,
    exec_ladder_files,
    ladder,
    owner_parity,
    tenant_engine_scope,
)

# ``promoted`` and ``app_engine`` are used by name for fixture injection, so
# the import is load-bearing even though it reads as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    _URL,
    _apply_generated_phase,
    app_engine,
    promoted,
)

REPO = Path(__file__).resolve().parents[2]
_MIGRATIONS = REPO / "infra/postgres"
_SECRET = "em-t6a-test-secret"
_ORG = "11111111-2222-3333-4444-555555555555"
#: The tolerance of every time comparison, in seconds (the spec says 5).
_TOL = 5.0
_DAY = 86400.0

#: The eight columns of the migration, and the type of each.
_COLUMNS = {
    "import_since": "timestamp with time zone",
    "import_reached_at": "timestamp with time zone",
    "import_phase": "text",
    "import_count": "integer",
    "import_estimate": "integer",
    "stored_bytes": "bigint",
    "stored_bytes_at": "timestamp with time zone",
    "onboarding_done_at": "timestamp with time zone",
}


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "gateway_session_secret", _SECRET, raising=False)
    monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", False,
                        raising=False)
    monkeypatch.setenv("WORKBENCH_PUBLIC_URL", "https://app.example.test")
    # The callback asks resolve_identity for the organization of the member.
    # Under FORCE RLS only the cutover read can answer an unbound question.
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")


def _now() -> datetime:
    return datetime.now(UTC)


def _near(a: datetime, b: datetime, tol: float = _TOL) -> bool:
    return abs((a - b).total_seconds()) <= tol


def _migration() -> Path:
    """Found by CONTENT, never by number: R1 can renumber it at merge."""
    found = [
        p for p in _MIGRATIONS.glob("[0-9]*_*.sql")
        if "EM-T6" in p.read_text(encoding="utf-8")
        and "ADD COLUMN IF NOT EXISTS import_since" in p.read_text(encoding="utf-8")
    ]
    assert len(found) == 1, f"expected one EM-T6a migration, got {found}"
    return found[0]


# ── 1. The rules of the window ─────────────────────────────────────────────


NOW = datetime(2026, 10, 2, 12, 0, tzinfo=UTC)


def test_the_ceiling_is_six_months_of_thirty_days() -> None:
    assert import_window.DAYS_PER_MONTH == 30
    assert import_window.CEILING_DAYS == 180
    assert import_window.ceiling(NOW) == NOW - timedelta(days=180)


@pytest.mark.parametrize("months", range(0, 7))
def test_a_range_becomes_thirty_days_a_month(months: int) -> None:
    assert import_window.since_for_months(months, NOW) == NOW - timedelta(days=30 * months)


@pytest.mark.parametrize("bad", [7, -1, True, False, "1", 1.0, None])
def test_a_range_outside_zero_to_six_is_refused(bad) -> None:
    assert not import_window.is_import_months(bad)
    with pytest.raises(ValueError):
        import_window.since_for_months(bad, NOW)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("since_days", "import_days", "want_days"),
    [
        (None, 30, 30),     # the choice of the member binds
        (None, None, 180),  # a mailbox from before EM-T6: the ceiling alone
        (365, 30, 180),     # an explicit since older than the ceiling
        (10, 30, 10),       # an explicit since newer than it wins
        (None, 400, 180),   # a stored range older than the ceiling
        (0, 30, 0),         # an explicit since of now
    ],
)
def test_the_floor_rule(since_days, import_days, want_days) -> None:
    def ago(days):
        return None if days is None else NOW - timedelta(days=days)

    got = import_window.sync_floor(
        since=ago(since_days), import_since=ago(import_days), now=NOW)
    assert got == NOW - timedelta(days=want_days)


def test_a_naive_date_is_read_as_utc() -> None:
    naive = (NOW - timedelta(days=10)).replace(tzinfo=None)
    assert import_window.sync_floor(since=naive, import_since=None, now=NOW) == (
        NOW - timedelta(days=10))
    assert import_window.below_floor(naive, NOW)
    assert not import_window.below_floor(None, NOW)


SINCE, REACHED, OLDEST = (NOW - timedelta(days=n) for n in (300, 90, 700))


@pytest.mark.parametrize(("synced", "phase", "since", "reached", "want"), [
    # An end: the date that was asked for is what the import read.
    (True, "done", SINCE, REACHED, (SINCE, "done", False)),
    (True, "done", SINCE, None, (SINCE, "done", False)),
    (True, None, SINCE, None, (SINCE, "done", False)),
    # From before ``import_since``: the oldest mail stands in.
    (True, None, None, None, (OLDEST, "done", True)),
    (True, "done", None, REACHED, (OLDEST, "done", True)),
    # An extend that runs has the NEW date in ``import_since``.
    (True, "history", SINCE, REACHED, (REACHED, "running", False)),
    (True, "history", SINCE, None, (None, "running", False)),
    # A first import, before and after its first batch.
    (False, None, SINCE, None, (None, "running", False)),
    (False, "counting", SINCE, None, (None, "running", False)),
    (False, "importing", SINCE, REACHED, (REACHED, "running", False)),
    (False, "importing", None, REACHED, (REACHED, "running", False)),
    (False, "done", SINCE, REACHED, (REACHED, "running", False)),
    (None, "done", SINCE, REACHED, (REACHED, "running", False)),
    (True, "limit", SINCE, REACHED, (REACHED, "limit", False)),
    (True, "limit", SINCE, None, (None, "limit", False)),
    # A removal of older mail moved ``import_since`` past the point it reached.
    (True, "limit", REACHED, SINCE, (REACHED, "limit", False)),
    (False, "importing", REACHED, SINCE, (REACHED, "running", False)),
    # A phase that this code does not know is not an end.
    (True, "awaiting_range", SINCE, REACHED, (REACHED, "running", False)),
    (True, "awaiting_range", SINCE, None, (None, "running", False)),
    (True, "awaiting_range", None, None, (None, "running", False)),
])
def test_the_start_of_each_phase(synced, phase, since, reached, want) -> None:
    """WS-MIQ MIQ-9s, D-EM-82."""
    assert import_window.held_from(
        initial_sync_done=synced, import_phase=phase, import_since=since,
        import_reached_at=reached, oldest_mail=OLDEST) == want


def test_an_ended_import_with_no_date_and_no_mail_has_no_start() -> None:
    assert import_window.held_from(
        initial_sync_done=True, import_phase=None, import_since=None,
        import_reached_at=None, oldest_mail=None) == (None, "done", False)


def test_no_initial_sync_days_remains() -> None:
    """Scope item 2: the constant of the year-long first sync is gone."""
    roots = [REPO / "apps/services/email_ingestion",
             REPO / "apps/services/gateway/gateway/routes/email"]
    hits = [str(p.relative_to(REPO)) for root in roots
            for p in root.rglob("*.py")
            if "INITIAL_SYNC_DAYS" in p.read_text(encoding="utf-8")]
    assert hits == []


# ── 2. The floor of every sync (hermetic) ──────────────────────────────────


class _Row:
    def __init__(self, row) -> None:
        self.row = row

    def fetchone(self):
        return self.row

    def fetchall(self):
        return []

    def scalar(self):
        return None


def _fake_sessions(row):
    class _Db:
        async def execute(self, *_a, **_k):
            return _Row(row)

    @asynccontextmanager
    async def _ts(org=None):
        yield _Db()

    return _ts


class _Store:
    def decrypt(self, raw: str) -> str:
        return json.dumps({"access_token": "at"})

    def encrypt(self, raw: str) -> str:
        return f"enc:{raw}"


class _Recorder:
    """A provider that records what the core asks for, and ignores it."""

    def __init__(self, messages: list[EmailMessage] | None = None) -> None:
        self.calls: list[dict] = []
        self.messages = messages or []

    async def authenticate(self) -> bool:
        return True

    def credentials_dirty(self) -> bool:
        return False

    def export_credentials(self) -> dict:
        return {}

    async def sync_messages(self, **kw) -> SyncResult:
        self.calls.append(kw)
        return SyncResult(messages=list(self.messages), new_history_id=None)

    async def import_batches(self, *, since, until=None, **_kw):
        """Since EM-T6b, the first import and a deep sync read the mail in
        batches before the recurring sweep."""
        self.calls.append({"import": True, "since": since, "until": until})
        if self.messages:
            yield list(self.messages)

    async def get_message(self, provider_message_id):
        raise RuntimeError("no body backfill here")


@pytest.fixture()
def core(monkeypatch):
    """Run ``_sync_account`` on a fake session with a recording provider."""
    from acb_llm import key_store

    provider = _Recorder()

    async def _noop(*_a, **_k):
        return None

    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
    monkeypatch.setattr(sched, "upsert_message", _noop)
    monkeypatch.setattr(sched, "run_label_learn_hook", _noop)

    async def _run(*, done: bool, import_since, window_chosen_at=None,
                   **kw) -> dict:
        row = SimpleNamespace(
            id="log-1", provider="microsoft", credentials_encrypted="x",
            last_history_id=None, sync_interval_secs=300,
            initial_sync_done=done, import_since=import_since,
            window_chosen_at=window_chosen_at)
        monkeypatch.setattr(sched, "tenant_session", _fake_sessions(row))
        res = await sched._sync_account("a0000000-0000-4000-8000-000000000001", organization_id=_ORG, **kw)
        assert "error" not in res, res
        # The first call: the import of EM-T6b when one runs, or else the
        # recurring sweep. Each call after an import is the recurring sweep.
        assert all(c.get("deep") is False for c in provider.calls[1:])
        return provider.calls[0]

    return _run


async def test_the_first_import_reads_back_to_the_chosen_range(core) -> None:
    chosen = _now() - timedelta(days=30)
    call = await core(done=False, import_since=chosen)
    assert call["import"] is True
    assert call["since"] == chosen


async def test_a_recurring_poll_passes_the_floor_too(core) -> None:
    chosen = _now() - timedelta(days=60)
    call = await core(done=True, import_since=chosen)
    assert call["deep"] is False
    assert call["since"] == chosen, "the shallow poll had no floor (D-EM-10)"


async def test_a_resync_takes_the_choice_of_the_member(core) -> None:
    """A Resync passes ``deep=True`` and no ``since`` (transport/sync.py)."""
    chosen = _now() - timedelta(days=90)
    call = await core(done=True, import_since=chosen, deep=True)
    assert call["import"] is True
    assert call["since"] == chosen


async def test_an_explicit_since_older_than_the_ceiling_stops_at_180_days(core) -> None:
    """Process past emails with "Last year": the provider gets 180 days."""
    call = await core(done=True, import_since=_now() - timedelta(days=30),
                      deep=True, since=_now() - timedelta(days=365))
    assert _near(call["since"], _now() - timedelta(days=180))


async def test_an_explicit_since_newer_than_the_ceiling_binds(core) -> None:
    """A member act wins over the range when it is inside the ceiling."""
    asked = _now() - timedelta(days=100)
    call = await core(done=True, import_since=_now() - timedelta(days=30),
                      deep=True, since=asked)
    assert call["since"] == asked


async def test_a_mailbox_from_before_em_t6_gets_the_ceiling(core) -> None:
    call = await core(done=True, import_since=None)
    assert _near(call["since"], _now() - timedelta(days=180))


# ── 3. Outlook applies the floor on every sweep (fake Graph) ───────────────


def _graph(value: list, next_link: str | None = None) -> MagicMock:
    r = MagicMock()
    r.raise_for_status = MagicMock()
    body: dict = {"value": value}
    if next_link:
        body["@odata.nextLink"] = next_link
    r.json = MagicMock(return_value=body)
    return r


async def test_a_recurring_poll_sends_the_floor_on_each_first_page() -> None:
    p = OutlookProvider({"access_token": "x", "refresh_token": "y"})
    gets: list[tuple[str, dict | None]] = []

    async def _get(url, params=None):
        gets.append((url, params))
        return _graph([], next_link="https://graph.microsoft.com/v1.0/next")

    client = AsyncMock()
    client.get = AsyncMock(side_effect=_get)
    p._get_client = AsyncMock(return_value=client)  # type: ignore[method-assign]
    p.list_folders = AsyncMock(return_value=[  # type: ignore[method-assign]
        EmailFolder(provider_folder_id="F-user", name="Projects", type="user"),
    ])
    floor = datetime(2026, 9, 2, 8, 30, 15, tzinfo=UTC)

    res = await p.sync_messages(deep=False, since=floor)

    firsts = [(url, params) for url, params in gets if params is not None]
    folders = sorted(url.split("/")[3] for url, _ in firsts)
    assert folders == sorted(["inbox", "sentitems", "drafts", "archive",
                              "junkemail", "deleteditems", "F-user"])
    for url, params in firsts:
        assert params["$filter"] == "receivedDateTime ge 2026-09-02T08:30:15Z", url
    # The page count of the recurring poll does not change in EM-T6a.
    assert len(gets) == len(firsts) * p.RECURRING_SYNC_MAX_PAGES
    assert res.full_snapshot is True


# ── 4. The backstop (hermetic) ─────────────────────────────────────────────


def _msg(pid: str, days_ago: float | None, subject: str = "s") -> EmailMessage:
    return EmailMessage(
        provider_message_id=pid, thread_id=f"t-{pid}", folder="inbox",
        from_address=EmailAddress(name="S", email="s@sender.test"),
        subject=subject,
        received_at=None if days_ago is None else _now() - timedelta(days=days_ago),
    )


class _StoredDb:
    def __init__(self, stored: set[str]) -> None:
        self.stored = stored
        self.queries: list[tuple[str, dict]] = []

    async def execute(self, stmt, params=None):
        self.queries.append((str(stmt), dict(params or {})))
        rows = [SimpleNamespace(provider_message_id=p)
                for p in params["pids"] if p in self.stored]
        return SimpleNamespace(fetchall=lambda: rows)


async def test_the_backstop_drops_old_mail_that_is_not_stored(caplog) -> None:
    floor = _now() - timedelta(days=30)
    messages = [_msg("new", 1), _msg("old-stored", 90), _msg("old-a", 100),
                _msg("old-b", 120), _msg("no-date", None)]
    db = _StoredDb({"old-stored"})
    with caplog.at_level(logging.INFO, logger=sched.logger.name):
        kept = await sched._drop_below_floor(db, "a0000000-0000-4000-8000-000000000001", messages, floor)
    assert [m.provider_message_id for m in kept] == ["new", "old-stored", "no-date"]
    assert len(db.queries) == 1, "the stored ids take ONE query"
    assert sorted(db.queries[0][1]["pids"]) == ["old-a", "old-b", "old-stored"]
    assert any("sync.dropped_below_floor" in r.getMessage()
               and "count=2" in r.getMessage() for r in caplog.records)


async def test_the_backstop_makes_no_query_when_nothing_is_old() -> None:
    db = _StoredDb(set())
    messages = [_msg("new", 1), _msg("no-date", None)]
    kept = await sched._drop_below_floor(
        db, "a0000000-0000-4000-8000-000000000001", messages, _now() - timedelta(days=30))
    assert kept == messages
    assert db.queries == []


# ── 5. R8: the migration ───────────────────────────────────────────────────


def _columns(engine) -> dict[str, tuple[str, str, str | None]]:
    with engine.connect() as c:
        return {
            r.column_name: (r.data_type, r.is_nullable, r.column_default)
            for r in c.execute(text(
                "SELECT column_name, data_type, is_nullable, column_default "
                "FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'email_accounts' "
                "AND column_name = ANY(:cols)"), {"cols": list(_COLUMNS)})
        }


def _checks(engine) -> list[str]:
    with engine.connect() as c:
        return [r[0] for r in c.execute(text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid = 'email_accounts'::regclass AND contype = 'c'"))]


def _row(engine, account_id: str) -> dict:
    with engine.connect() as c:
        return dict(c.execute(text(
            "SELECT " + ", ".join(_COLUMNS) + " FROM email_accounts "
            "WHERE id = CAST(:a AS uuid)"), {"a": account_id}).mappings().one())


@pytest.fixture(scope="module")
def upgraded():
    """A PRIVATE promoted catalog that meets the migration last.

    The ladder without the migration, then the four generated phases (the
    shape of production), then one seeded mailbox, then the migration, then
    the migration again. Dropped at the end. It never touches the shared
    ladder database."""
    admin_url = make_url(_URL)
    name = f"{admin_url.database}_emt6a_{uuid.uuid4().hex[:8]}"
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with maint.connect() as c:
        create_scratch_db(c, name)
    maint.dispose()

    eng = create_engine(admin_url.set(database=name), future=True)
    try:
        mig = _migration()
        files = [p for p in ladder() if os.path.basename(p) != mig.name]
        with eng.begin() as conn:
            exec_ladder_files(conn, files, init_schema=True)
        for phase in ("01_add_columns.sql", "02_backfill.sql",
                      "03_constraints.sql", "04_policies.sql"):
            with eng.begin() as conn:
                _apply_generated_phase(conn, phase)
        with eng.begin() as conn:
            owner_parity(conn)  # the login seeds and reads below with no tenant bound
        before = _columns(eng)

        org = str(uuid.uuid4())
        with eng.begin() as conn:
            conn.execute(text(
                "INSERT INTO organization (id, slug, display_name) "
                "VALUES (:id, :s, :s)"), {"id": org, "s": f"t6a-{org[:8]}"})
            account = str(conn.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, organization_id) "
                "VALUES ('old@t6a.test', 'microsoft', 'old@t6a.test', 'x', "
                "CAST(:o AS uuid)) RETURNING id"), {"o": org}).scalar_one())

        with eng.begin() as conn:
            owner_parity(conn, drop=True)  # the runner meets the bound view, as in production
            _exec_file(conn, str(mig))
            owner_parity(conn)
        first = (_columns(eng), _row(eng, account), _checks(eng))
        with eng.begin() as conn:
            owner_parity(conn, drop=True)  # the runner meets the bound view, as in production
            _exec_file(conn, str(mig))
            owner_parity(conn)
        second = (_columns(eng), _row(eng, account), _checks(eng))

        yield SimpleNamespace(engine=eng, before=before, first=first,
                              second=second)
    finally:
        eng.dispose()
        maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with maint.connect() as c:
            c.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        maint.dispose()


def _assert_shape(cols: dict) -> None:
    assert set(cols) == set(_COLUMNS)
    for col, (dtype, nullable, default) in cols.items():
        assert dtype == _COLUMNS[col], col
        assert nullable == "YES", f"{col} must be nullable (R6)"
        assert default is None, f"{col} must have no default (R6)"


@_DB_GATE
class TestTheMigrationOnARealDatabase:

    def test_the_fresh_ladder_has_the_eight_columns(self, promoted) -> None:  # noqa: F811
        """The ``promoted`` fixture replays the WHOLE ladder on a fresh
        database, this migration in its place, and then promotes it."""
        _assert_shape(_columns(promoted.admin_engine))

    def test_the_promoted_catalog_had_none_before(self, upgraded) -> None:
        assert upgraded.before == {}

    def test_the_promoted_catalog_gets_the_eight_columns(self, upgraded) -> None:
        _assert_shape(upgraded.first[0])
        assert not any("import_" in c or "stored_bytes" in c or "onboarding" in c
                       for c in upgraded.first[2]), "the migration adds no CHECK"

    def test_an_existing_row_is_not_backfilled(self, upgraded) -> None:
        assert all(v is None for v in upgraded.first[1].values())

    def test_a_second_run_changes_nothing(self, upgraded) -> None:
        assert upgraded.second == upgraded.first


# ── 6. R8: the callback writes the range of a new mailbox ──────────────────


def _assert_non_priv(app_eng) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role — RLS is bypassed"
    )


def _seed_identity(admin_engine, *, org_id: str, email: str) -> None:
    with admin_engine.begin() as c:
        ident = str(c.execute(text(
            "INSERT INTO user_identity (email, display_name) VALUES (:e, :e) "
            "RETURNING id"), {"e": email}).scalar_one())
        c.execute(text(
            "INSERT INTO org_membership (organization_id, user_id, status) "
            "VALUES (CAST(:o AS uuid), CAST(:u AS uuid), 'active')"),
            {"o": org_id, "u": ident})


def _purge(admin_engine, *, email: str, mailbox: str) -> None:
    with admin_engine.begin() as c:
        c.execute(text("DELETE FROM email_accounts WHERE email_address = :m"),
                  {"m": mailbox})
        c.execute(text(
            "DELETE FROM org_membership m USING user_identity ui "
            " WHERE m.user_id = ui.id AND lower(ui.email) = lower(:e)"),
            {"e": email})
        c.execute(text("DELETE FROM user_identity WHERE lower(email) = lower(:e)"),
                  {"e": email})


def _account(admin_engine, mailbox: str) -> dict:
    with admin_engine.connect() as c:
        return dict(c.execute(text(
            "SELECT import_since, initial_sync_done, import_phase, "
            "last_synced_at, last_history_id, sync_status, "
            "credentials_encrypted, now() AS db_now "
            "FROM email_accounts WHERE email_address = :m"),
            {"m": mailbox}).mappings().one())


def _count_as(app_url, org: str, mailbox: str) -> int:
    eng = create_engine(app_url, future=True)
    try:
        with eng.connect() as c, c.begin():
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": org})
            return c.execute(text(
                "SELECT count(*) FROM email_accounts WHERE email_address = :m"),
                {"m": mailbox}).scalar_one()
    finally:
        eng.dispose()


class _CredStore:
    def __init__(self) -> None:
        self.n = 0

    def encrypt(self, raw: str) -> str:
        self.n += 1
        return f"enc-{self.n}:{raw}"


@pytest.fixture()
def connect(monkeypatch, promoted):  # noqa: F811
    """Run the REAL callback for one new member of org B, as the non-priv
    role. The provider legs are fake. The database legs are real."""
    from acb_llm import key_store

    p = promoted
    email = f"member-{uuid.uuid4().hex[:8]}@em-t6a.test"
    mailbox = f"box-{uuid.uuid4().hex[:8]}@contoso.test"
    _seed_identity(p.admin_engine, org_id=p.org_b, email=email)
    user = UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=p.org_b)

    async def _exchange(code, redirect_uri):
        return {"access_token": f"at-{code}", "refresh_token": f"rt-{code}"}

    async def _mailbox(provider, token):
        return mailbox

    async def _no_sync(account_id, organization_id=None):
        return None

    monkeypatch.setattr(oauth, "_exchange_msft_token", _exchange)
    monkeypatch.setattr(oauth, "_get_provider_email", _mailbox)
    monkeypatch.setattr(key_store, "get_key_store", lambda: _CredStore())
    monkeypatch.setattr(sched, "refresh_account_sync", _no_sync)
    app_dsn = p.app_url.render_as_string(hide_password=False)

    async def _run(state: str, code: str = "c1") -> str | None:
        async with tenant_engine_scope(app_dsn):
            resp = await oauth.oauth_callback(
                "microsoft", user=user, code=code, state=state, error=None)
        assert resp.status_code == 302
        return parse_qs(urlparse(resp.headers["location"]).query).get(
            "error", [None])[0]

    def _state(**over) -> str:
        kw = {"org": p.org_b, "member": email, "provider": "microsoft"}
        kw.update(over)
        return signing.sign_oauth_state(**kw)

    try:
        yield SimpleNamespace(run=_run, state=_state, mailbox=mailbox,
                              email=email, p=p)
    finally:
        _purge(p.admin_engine, email=email, mailbox=mailbox)


def _old_state(org: str, member: str) -> str:
    """A state as the signer of BEFORE EM-T6a wrote it: no ``import_months``."""
    payload = {
        "v": 1, "nonce": uuid.uuid4().hex, "org": org, "member": member,
        "provider": "microsoft", "redirect_after": "",
        "exp": int(_now().timestamp()) + 600,
    }
    body = signing._b64(json.dumps(payload, separators=(",", ":"),
                                   sort_keys=True).encode())
    return f"{body}.{signing._mac(_SECRET, signing.OAUTH_STATE_PURPOSE, body)}"


def _days_back(row: dict) -> float:
    return (row["db_now"] - row["import_since"]).total_seconds() / _DAY


@_DB_GATE
class TestTheCallbackWritesTheRange:

    async def test_two_months_in_org_b_and_org_a_reads_none_of_it(
        self, connect, app_engine,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        c = connect
        assert await c.run(c.state(import_months=2)) is None
        row = _account(c.p.admin_engine, c.mailbox)
        assert abs(_days_back(row) - 60) * _DAY <= _TOL
        assert row["initial_sync_done"] is False
        assert row["import_phase"] is None
        assert _count_as(c.p.app_url, c.p.org_b, c.mailbox) == 1
        assert _count_as(c.p.app_url, c.p.org_a, c.mailbox) == 0, (
            "org A read the mailbox row of org B"
        )

    async def test_zero_months_marks_the_import_done(self, connect):
        c = connect
        assert await c.run(c.state(import_months=0)) is None
        row = _account(c.p.admin_engine, c.mailbox)
        assert abs(_days_back(row)) * _DAY <= _TOL, "import_since is not now"
        assert row["initial_sync_done"] is True
        assert row["import_phase"] == "done"

    async def test_a_state_with_no_claim_gives_thirty_days(self, connect):
        """A state signed before the deploy completes, with the default."""
        c = connect
        assert await c.run(_old_state(c.p.org_b, c.email)) is None
        row = _account(c.p.admin_engine, c.mailbox)
        assert abs(_days_back(row) - 30) * _DAY <= _TOL

    async def test_a_reconnect_keeps_the_sync_point(self, connect):
        """D-EM-13: the reconnect writes the new credentials and nothing of
        the range or the cursor, whatever its ``import_months``."""
        c = connect
        assert await c.run(c.state(import_months=2), code="c1") is None
        synced_at = _now() - timedelta(hours=7)
        with c.p.admin_engine.begin() as conn:
            conn.execute(text(
                "UPDATE email_accounts SET last_synced_at = :t, "
                "last_history_id = 'h-keep', initial_sync_done = true, "
                "sync_status = 'error', sync_error = 'token revoked' "
                "WHERE email_address = :m"), {"t": synced_at, "m": c.mailbox})
        before = _account(c.p.admin_engine, c.mailbox)

        assert await c.run(c.state(import_months=5), code="c2") is None
        after = _account(c.p.admin_engine, c.mailbox)
        assert after["import_since"] == before["import_since"]
        assert after["initial_sync_done"] is True
        assert after["last_synced_at"] == before["last_synced_at"]
        assert after["last_history_id"] == "h-keep"
        assert after["sync_status"] == "idle"
        assert "at-c2" in after["credentials_encrypted"], (
            "the reconnect did not write the new credentials"
        )
        assert _count_as(c.p.app_url, c.p.org_b, c.mailbox) == 1

    async def test_a_reconnect_of_an_old_mailbox_with_zero_months_keeps_it_old(
        self, connect,
    ):
        """Fix round 1, item 3. A mailbox from before EM-T6 has no range and
        an import that is not done. A reconnect with ``import_months=0`` must
        not give it the "nothing old" shape of a NEW mailbox."""
        c = connect
        assert await c.run(c.state(import_months=2), code="c1") is None
        with c.p.admin_engine.begin() as conn:
            conn.execute(text(
                "UPDATE email_accounts SET import_since = NULL, "
                "initial_sync_done = false, import_phase = NULL "
                "WHERE email_address = :m"), {"m": c.mailbox})

        assert await c.run(c.state(import_months=0), code="c2") is None
        after = _account(c.p.admin_engine, c.mailbox)
        assert after["import_since"] is None
        assert after["initial_sync_done"] is False
        assert after["import_phase"] is None
        assert "at-c2" in after["credentials_encrypted"]


# ── 7. R8: the backstop on a real database ─────────────────────────────────


def _seed_account(admin_engine, *, org: str, owner: str,
                  import_since: datetime | None = None) -> str:
    with admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, initial_sync_done, import_since, "
            "organization_id) "
            "VALUES (:u, 'microsoft', :m, 'x', true, :since, CAST(:o AS uuid)) "
            "RETURNING id"),
            {"u": owner, "m": f"box-{uuid.uuid4().hex[:8]}@em-t6a.test",
             "since": import_since, "o": org}).scalar_one())


def _delete_account(admin_engine, account_id: str) -> None:
    with admin_engine.begin() as c:
        for table in ("email_messages", "email_sync_log"):
            c.execute(text(f"DELETE FROM {table} WHERE account_id = "
                           "CAST(:a AS uuid)"), {"a": account_id})
        c.execute(text("DELETE FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                  {"a": account_id})


@_DB_GATE
class TestTheBackstopOnARealDatabase:

    async def test_old_mail_lands_only_when_already_stored(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        p = promoted
        account_id = _seed_account(p.admin_engine, org=p.org_b,
                                   owner="b@em-t6a.test",
                                   import_since=_now() - timedelta(days=30))
        with p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, "
                "folder, from_address, to_addresses, subject, received_at, "
                "organization_id) VALUES (CAST(:a AS uuid), 'old-stored', "
                "'inbox', '{}'::jsonb, '[]'::jsonb, 'before', :r, "
                "CAST(:o AS uuid))"),
                {"a": account_id, "r": _now() - timedelta(days=90),
                 "o": p.org_b})

        from acb_llm import key_store

        ignores_since = _Recorder([
            _msg("old-stored", 90, subject="after"),
            _msg("old-new-1", 100),
            _msg("old-new-2", 120),
        ])
        monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
        monkeypatch.setattr(sched, "build_provider",
                            lambda name, creds: ignores_since)
        app_dsn = p.app_url.render_as_string(hide_password=False)
        token = clear_tenant()
        try:
            async with tenant_engine_scope(app_dsn):
                res = await sched._sync_account(account_id,
                                                organization_id=p.org_b)
            assert res.get("synced") == 1, res
            assert _near(ignores_since.calls[0]["since"],
                         _now() - timedelta(days=30), tol=60)
            with p.admin_engine.connect() as c:
                rows = dict(c.execute(text(
                    "SELECT provider_message_id, subject FROM email_messages "
                    "WHERE account_id = CAST(:a AS uuid)"),
                    {"a": account_id}).all())
            assert rows == {"old-stored": "after"}, (
                "the sync wrote mail older than the floor, or did not update "
                "the stored row"
            )
        finally:
            release_tenant(token)
            _delete_account(p.admin_engine, account_id)


# ── 8. R8: the guided setup and the account reads ──────────────────────────


@pytest.fixture()
def restarts(monkeypatch) -> list[str]:
    seen: list[str] = []

    async def _refresh(account_id, organization_id=None):
        seen.append(account_id)

    async def _remove(account_id):
        seen.append(account_id)

    monkeypatch.setattr(sched, "refresh_account_sync", _refresh)
    monkeypatch.setattr(sched, "remove_account_sync", _remove)
    return seen


def _onboarding_done_at(admin_engine, account_id: str):
    with admin_engine.connect() as c:
        return c.execute(text(
            "SELECT onboarding_done_at FROM email_accounts "
            "WHERE id = CAST(:a AS uuid)"), {"a": account_id}).scalar_one()


@_DB_GATE
class TestTheGuidedSetupFlag:

    async def test_the_owner_closes_it_and_another_member_gets_404(
        self, promoted, app_engine, restarts,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"owner-{uuid.uuid4().hex[:8]}@em-t6a.test"
        chosen = _now() - timedelta(days=60)
        account_id = _seed_account(p.admin_engine, org=p.org_b, owner=owner,
                                   import_since=chosen)
        me = UserContext(email=owner, role=UserRole.EMPLOYEE, organization_id=p.org_b)
        other = UserContext(email="other@em-t6a.test", role=UserRole.EMPLOYEE,
                            organization_id=p.org_b)
        app_dsn = p.app_url.render_as_string(hide_password=False)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(app_dsn):
                [before] = await accounts.list_accounts(user=me)
                assert before.onboarding_done is False
                assert datetime.fromisoformat(before.import_since) == chosen

                done = await accounts.update_account(
                    account_id, accounts.AccountUpdateModel(onboarding_done=True),
                    user=me)
                assert done.onboarding_done is True
                stamped = _onboarding_done_at(p.admin_engine, account_id)
                assert stamped is not None and _near(stamped, _now(), tol=60)
                assert restarts == [], "closing the setup restarted the sync loop"

                with pytest.raises(HTTPException) as exc:
                    await accounts.update_account(
                        account_id,
                        accounts.AccountUpdateModel(onboarding_done=False),
                        user=other)
                assert exc.value.status_code == 404
                assert _onboarding_done_at(p.admin_engine, account_id) == stamped

                [listed] = await accounts.list_accounts(user=me)
                assert listed.onboarding_done is True
                assert datetime.fromisoformat(listed.import_since) == chosen
                made = await accounts.set_default_account(account_id, user=me)
                assert made.onboarding_done is True
                assert datetime.fromisoformat(made.import_since) == chosen

                reopened = await accounts.update_account(
                    account_id, accounts.AccountUpdateModel(onboarding_done=False),
                    user=me)
                assert reopened.onboarding_done is False
                assert _onboarding_done_at(p.admin_engine, account_id) is None
        finally:
            release_tenant(token)
            _delete_account(p.admin_engine, account_id)

    async def test_a_mailbox_from_before_em_t6_reads_no_range(
        self, promoted, restarts,  # noqa: F811
    ):
        p = promoted
        owner = f"owner-{uuid.uuid4().hex[:8]}@em-t6a.test"
        account_id = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        me = UserContext(email=owner, role=UserRole.EMPLOYEE, organization_id=p.org_b)
        app_dsn = p.app_url.render_as_string(hide_password=False)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(app_dsn):
                [listed] = await accounts.list_accounts(user=me)
            assert listed.import_since is None
            assert listed.onboarding_done is False
        finally:
            release_tenant(token)
            _delete_account(p.admin_engine, account_id)


# ── 9. Fix round 1: every path, and the zone of the floor ──────────────────


async def test_clean_older_mail_with_no_date_reaches_back_180_days(
    core, monkeypatch,
) -> None:
    """Item 1. "Everything" sends no ``since_date``. The route maps it to the
    ceiling, so the provider reads back 180 days, never the 30 days of
    ``import_since``."""
    from fastapi import BackgroundTasks
    from gateway.routes.email.automation import cleanup as c

    monkeypatch.setattr(c, "_tenant_session", bind_db(AsyncMock()))
    monkeypatch.setattr(c, "_assert_account_owner", AsyncMock())
    bg = BackgroundTasks()
    try:
        res = await c.cleanup_backfill(
            c.CleanupBackfillRequest(account_id="a0000000-0000-4000-8000-0000000006a1"),
            background=bg, user=SimpleNamespace(email="u@x"))
    finally:
        c._SWEEP_JOBS.pop("a0000000-0000-4000-8000-0000000006a1", None)
    assert res["scheduled"] is True
    since = bg.tasks[0].args[1]
    assert since is not None and _near(since, _now() - timedelta(days=180))

    call = await core(done=True, import_since=_now() - timedelta(days=30),
                      deep=True, since=since)
    assert _near(call["since"], _now() - timedelta(days=180))


async def test_the_cleanup_job_with_no_since_passes_the_ceiling(monkeypatch) -> None:
    """Item 1, the job half: a direct caller with no ``since`` gets the
    ceiling too."""
    from gateway.routes.email.automation import cleanup as c

    seen: list = []

    async def _sync(account_id, *, organization_id=None, deep=None, since=None):
        seen.append(since)
        return {"synced": 0}

    db = AsyncMock()
    db.execute.return_value = MagicMock(fetchone=lambda: SimpleNamespace(n=0))
    monkeypatch.setattr(sched, "_sync_account", _sync)
    monkeypatch.setattr(c, "_tenant_session", bind_db(db))
    monkeypatch.setattr(c, "_mark_history_held_back", AsyncMock(return_value=0))
    monkeypatch.setattr(c, "sweep_uncategorized", AsyncMock(return_value={}))
    token = c._SWEEP_JOBS.start("acc-t6a-job", owner="u@x", status="running")
    try:
        await c._backfill_and_clean_job("acc-t6a-job", None, "u@x", token)
    finally:
        c._SWEEP_JOBS.pop("acc-t6a-job", None)
    assert len(seen) == 1
    assert seen[0] is not None and _near(seen[0], _now() - timedelta(days=180))


class _Pager:
    """A provider whose folder pages run newest first, one page per token."""

    def __init__(self, pages: list[list[EmailMessage]]) -> None:
        self.pages = pages
        self.asked: list[str | None] = []

    async def authenticate(self) -> bool:
        return True

    async def list_folders(self):
        return []

    async def list_messages(self, *, folder, max_results, page_token,
                            canonical_override):
        self.asked.append(page_token)
        i = 0 if page_token is None else int(page_token)
        more = str(i + 1) if i + 1 < len(self.pages) else None
        return list(self.pages[i]), more

    def credentials_dirty(self) -> bool:
        return False


async def test_load_older_writes_nothing_past_the_ceiling_and_stops(
    monkeypatch,
) -> None:
    """Item 2. ``POST /email/accounts/{id}/backfill`` drops each message older
    than 180 days, and the first page that reaches below the ceiling is the
    last page."""
    from acb_llm import key_store
    from gateway.routes.email.transport import folders

    pager = _Pager([
        [_msg("a", 10), _msg("b", 100)],
        [_msg("c", 170), _msg("d", 185), _msg("e", 200)],
        [_msg("f", 300)],
    ])
    written: list[str] = []

    async def _upsert(db, account_id, msg, *, reclaim=False):
        written.append(msg.provider_message_id)

    db = AsyncMock()
    db.execute.return_value = MagicMock(fetchone=lambda: SimpleNamespace(
        provider="microsoft", credentials_encrypted="x"))
    monkeypatch.setattr(folders, "_tenant_session", bind_db(db))
    monkeypatch.setattr(folders, "_instantiate_provider", lambda name, creds: pager)
    monkeypatch.setattr(folders, "_upsert_message", _upsert)
    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())

    res = await folders.backfill_folder(
        "a0000000-0000-4000-8000-000000000001", folders.BackfillRequest(folder="inbox", max_pages=10),
        user=SimpleNamespace(email="u@x"))

    assert written == ["a", "b", "c"], "the backfill wrote mail past the ceiling"
    assert pager.asked == [None, "1"], "paging went on past the ceiling"
    assert res == {"synced": 3, "next_page_token": None, "exhausted": True}


_IST = timezone(timedelta(hours=5, minutes=30))


def test_a_floor_in_another_zone_comes_back_in_utc() -> None:
    """Item 4. Outlook writes the wall time of the floor with a ``Z``, so a
    floor that kept +05:30 moved by five and a half hours."""
    since = datetime(2026, 9, 20, 10, 0, tzinfo=_IST)
    floor = import_window.sync_floor(since=since, import_since=None, now=NOW)
    assert floor == since
    assert floor.utcoffset() == timedelta(0)
    assert floor.strftime("%Y-%m-%dT%H:%M:%SZ") == "2026-09-20T04:30:00Z"
    stored = import_window.sync_floor(since=None, import_since=since, now=NOW)
    assert stored.utcoffset() == timedelta(0)


async def test_outlook_sends_the_utc_wall_time_of_a_non_utc_since(core) -> None:
    """Item 4, end to end: the core hands the provider a UTC floor, and the
    Graph ``$filter`` names that instant."""
    asked = (_now() - timedelta(days=12)).astimezone(_IST)
    call = await core(done=True, import_since=None, deep=True, since=asked)
    assert call["since"].utcoffset() == timedelta(0)
    assert call["since"] == asked

    p = OutlookProvider({"access_token": "x", "refresh_token": "y"})
    client = AsyncMock()
    client.get = AsyncMock(return_value=_graph([]))
    p._get_client = AsyncMock(return_value=client)  # type: ignore[method-assign]
    await p.list_messages(folder="inbox", since=call["since"])
    want = asked.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert client.get.await_args.kwargs["params"]["$filter"] == (
        f"receivedDateTime ge {want}")


# ── 10. HIST-1: one owner of max_days (§14.6.6, task 5262) ─────────────────
#
# Each fence imports CEILING_DAYS and MAX_WINDOW_DAYS from import_window and
# holds no window literal of its own.

from email_ingestion import window_policy  # noqa: E402

CEILING_DAYS = import_window.CEILING_DAYS
MAX_WINDOW_DAYS = import_window.MAX_WINDOW_DAYS
DAYS_PER_MONTH = import_window.DAYS_PER_MONTH


def _window_flags(monkeypatch, *, choice: bool, hot: bool) -> None:
    """The flag of the window, and the two flags of ``html_tier.hot_only``."""
    s = get_settings()
    monkeypatch.setattr(s, "email_sync_window_choice", choice, raising=False)
    monkeypatch.setattr(s, "email_html_from_provider", hot, raising=False)
    monkeypatch.setattr(s, "email_html_hot_only", hot, raising=False)


def _chosen(months: int, at: datetime | None = None) -> SimpleNamespace:
    """A row with a window of ``months`` months, chosen at ``at``."""
    at = at or _now()
    return SimpleNamespace(
        window_chosen_at=at,
        import_since=at - timedelta(days=DAYS_PER_MONTH * months))


def test_the_two_window_constants_are_named() -> None:
    assert (CEILING_DAYS, MAX_WINDOW_DAYS) == (6 * DAYS_PER_MONTH, 730)
    assert import_window.sync_floor.__kwdefaults__["max_days"] == CEILING_DAYS


def test_sync_floor_with_ceiling_days_clamps_twelve_months() -> None:
    twelve = NOW - timedelta(days=12 * DAYS_PER_MONTH)
    for since, stored in ((None, twelve), (twelve, None)):
        got = import_window.sync_floor(since=since, import_since=stored,
                                       now=NOW, max_days=CEILING_DAYS)
        assert got == NOW - timedelta(days=CEILING_DAYS)


def test_sync_floor_rolls_with_max_days() -> None:
    twelve = NOW - timedelta(days=12 * DAYS_PER_MONTH)
    wide = 12 * DAYS_PER_MONTH
    assert import_window.sync_floor(
        since=None, import_since=twelve, now=NOW, max_days=wide) == twelve
    # A start older than the window rolls with now, as the floor of today.
    old = NOW - timedelta(days=MAX_WINDOW_DAYS + 50)
    assert import_window.sync_floor(
        since=None, import_since=old, now=NOW, max_days=MAX_WINDOW_DAYS) == (
        NOW - timedelta(days=MAX_WINDOW_DAYS))


def test_the_days_of_an_open_import_count_from_the_choice() -> None:
    """EM-T6g part A. ``NOW`` rolls, and the floor of an open import does not."""
    chosen = NOW - timedelta(days=60)
    start = chosen - timedelta(days=CEILING_DAYS)
    row = SimpleNamespace(import_since=start, window_chosen_at=chosen,
                          created_at=NOW - timedelta(days=900))
    anchor = import_window.choice_anchor(row, NOW)
    assert anchor == chosen

    def floor(since, anchor):
        return import_window.sync_floor(
            since=None, import_since=since, now=NOW, anchor=anchor)

    assert floor(start, anchor) == start
    assert floor(start, None) == NOW - timedelta(days=CEILING_DAYS), "the sweep"
    # The bound still binds: 180 days and the day of margin before the choice.
    assert floor(start - timedelta(days=99), anchor) == start - timedelta(days=1)


def test_the_sweep_goes_back_to_the_last_good_sync() -> None:
    """EM-T6i (D-EM-86). A pause inside the window changes nothing."""
    def ago(days):
        return None if days is None else NOW - timedelta(days=days)

    def swept(watermark, *, floor=CEILING_DAYS, mark=None, start=None):
        return (NOW - import_window.sweep_floor(
            ago(floor), ago(mark), rolled=ago(CEILING_DAYS),
            watermark=ago(watermark), import_since=ago(start), now=NOW)).days

    assert [swept(w) for w in (None, 1, 179, 180)] == [CEILING_DAYS] * 4
    assert swept(40, floor=20) == 20
    assert swept(240) == 240
    assert swept(240, floor=20) == 240, "a member act does not cut the pause"
    assert swept(1095) == MAX_WINDOW_DAYS
    assert swept(240, start=100) == 100
    assert swept(240, start=300) == 240
    assert swept(240, start=300, mark=200) == 200


def test_the_day_of_the_choice() -> None:
    day = NOW - timedelta(days=50)
    old = NOW - timedelta(days=900)

    def anchor(**cols):
        return import_window.choice_anchor(SimpleNamespace(**cols), NOW)

    assert anchor(import_since=old, window_chosen_at=None, created_at=day) == day
    assert anchor(import_since=old, window_chosen_at=day, created_at=old) == day
    # No choice, or no day: the floor rolls.
    assert anchor(import_since=None, window_chosen_at=None, created_at=old) is None
    assert anchor(import_since=None, window_chosen_at=day, created_at=old) is None
    assert anchor(import_since=old) is None
    # Never in the future.
    assert anchor(import_since=old, window_chosen_at=NOW + timedelta(days=9)) == NOW
    # A new range of an IMAP mailbox writes ``import_since`` only (task 5225).
    # Its old day opens nothing, because the chosen start binds.
    start = NOW - timedelta(days=CEILING_DAYS)
    assert import_window.sync_floor(
        since=None, import_since=start, now=NOW,
        anchor=anchor(import_since=start, created_at=old)) == start


def test_only_an_import_gives_the_day_of_the_choice() -> None:
    callers = {path.name for path in _email_sources()
               if list(_calls(path, "choice_anchor"))}
    # A Hard resync is a new first import, down to the same start (EM-T6h).
    assert callers == {"scheduler.py", "hard_resync.py"}
    # A caller that passes ``anchor`` opens its floor.
    passers = {path.name for path in _email_sources()
               for call in _calls(path, "sync_floor")
               if any(kw.arg == "anchor" for kw in call.keywords)}
    assert passers == {"scheduler.py", "hard_resync.py", "imap.py"}


def test_window_max_days_is_the_ceiling_while_hot_only_is_false(monkeypatch) -> None:
    _window_flags(monkeypatch, choice=True, hot=False)
    assert window_policy.window_max_days(_chosen(12)) == CEILING_DAYS
    assert window_policy.window_max_days(_chosen(24)) == CEILING_DAYS


def test_window_max_days_is_the_ceiling_while_the_flag_is_off(monkeypatch) -> None:
    _window_flags(monkeypatch, choice=False, hot=True)
    assert window_policy.window_max_days(_chosen(12)) == CEILING_DAYS
    assert window_policy.window_max_days(None) == CEILING_DAYS


def test_window_max_days_of_a_row_with_no_choice_is_the_ceiling(monkeypatch) -> None:
    _window_flags(monkeypatch, choice=True, hot=True)
    no_choice = SimpleNamespace(window_chosen_at=None,
                                import_since=_now() - timedelta(days=400))
    assert window_policy.window_max_days(no_choice) == CEILING_DAYS
    # A row that a fake reads with no such column at all.
    assert window_policy.window_max_days(SimpleNamespace()) == CEILING_DAYS
    no_start = SimpleNamespace(window_chosen_at=_now(), import_since=None)
    assert window_policy.window_max_days(no_start) == CEILING_DAYS


def test_window_max_days_of_a_chosen_window(monkeypatch) -> None:
    _window_flags(monkeypatch, choice=True, hot=True)
    assert window_policy.window_max_days(_chosen(12)) == 12 * DAYS_PER_MONTH
    # Never below the ceiling, never above the bound.
    assert window_policy.window_max_days(_chosen(1)) == CEILING_DAYS
    assert window_policy.window_max_days(_chosen(30)) == MAX_WINDOW_DAYS
    # A part of a day rounds up.
    at = _now()
    part = SimpleNamespace(window_chosen_at=at,
                           import_since=at - timedelta(days=200, hours=1))
    assert window_policy.window_max_days(part) == 201


def test_window_max_days_with_no_row_is_the_bound_of_a_new_choice(monkeypatch) -> None:
    _window_flags(monkeypatch, choice=True, hot=True)
    assert window_policy.window_max_days(None) == MAX_WINDOW_DAYS
    _window_flags(monkeypatch, choice=True, hot=False)
    assert window_policy.window_max_days(None) == CEILING_DAYS


async def test_a_mailbox_with_no_choice_keeps_the_rolling_floor(core, monkeypatch) -> None:
    _window_flags(monkeypatch, choice=True, hot=True)
    call = await core(done=True, import_since=_now() - timedelta(days=400))
    assert _near(call["since"], _now() - timedelta(days=CEILING_DAYS))


async def test_a_chosen_window_of_twelve_months_reaches_its_start(core, monkeypatch) -> None:
    _window_flags(monkeypatch, choice=True, hot=True)
    row = _chosen(12)
    call = await core(done=True, import_since=row.import_since,
                      window_chosen_at=row.window_chosen_at)
    # The floor rolls: it is now - 360 days, a moment after the choice.
    assert _near(call["since"], row.import_since)
    assert _near(call["since"], _now() - timedelta(days=12 * DAYS_PER_MONTH))


async def test_the_flag_off_keeps_the_floor_of_today_for_a_chosen_window(
    core, monkeypatch,
) -> None:
    _window_flags(monkeypatch, choice=False, hot=True)
    row = _chosen(12)
    call = await core(done=True, import_since=row.import_since,
                      window_chosen_at=row.window_chosen_at)
    assert _near(call["since"], _now() - timedelta(days=CEILING_DAYS))


async def test_process_past_of_a_one_month_mailbox_stops_at_the_ceiling(
    core, monkeypatch,
) -> None:
    """A member act stays inside the window of its mailbox (§14.4.5 item 1)."""
    _window_flags(monkeypatch, choice=True, hot=True)
    row = _chosen(1)
    call = await core(done=True, import_since=row.import_since,
                      window_chosen_at=row.window_chosen_at, deep=True,
                      since=_now() - timedelta(days=12 * DAYS_PER_MONTH))
    assert _near(call["since"], _now() - timedelta(days=CEILING_DAYS))


async def test_the_imap_import_takes_the_window_of_the_scheduler() -> None:
    """The IMAP import clamps with ``window_max_days`` and no longer at 180."""
    from tests.unit.test_email_imap_import import DatedImap, _daily
    from tests.unit.test_email_imap_import import _provider as imap_provider

    def _read(max_days: int | None) -> list:
        server = DatedImap(_daily(400))
        p = imap_provider(server)
        if max_days is not None:
            p.window_max_days = max_days

        async def _all():
            return [m async for b in p.import_batches(
                _now() - timedelta(days=900)) for m in b]
        return _all()

    default = await _read(None)
    assert len(default) == CEILING_DAYS
    wide = await _read(12 * DAYS_PER_MONTH)
    assert len(wide) == 12 * DAYS_PER_MONTH


def _calls(path: Path, name: str):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            called = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
            if called == name:
                yield node


_EMAIL_TREES = (REPO / "apps/services/email_ingestion",
                REPO / "apps/services/gateway/gateway/routes/email")


def _email_sources() -> list[Path]:
    return [p for root in _EMAIL_TREES for p in root.rglob("*.py")]


def test_no_caller_picks_max_days_with_a_literal() -> None:
    """Only ``window_policy`` picks the value (§14.6.6, structural)."""
    bad: list[str] = []
    for path in _email_sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            for kw in node.keywords:
                if kw.arg == "max_days" and isinstance(kw.value, ast.Constant):
                    bad.append(f"{path.relative_to(REPO)}:{node.lineno}")
        for call in _calls(path, "sync_floor"):
            if len(call.args) > 0:
                bad.append(f"{path.relative_to(REPO)}:{call.lineno} positional")
    assert bad == [], bad


def test_only_the_scheduler_and_the_estimate_ask_window_policy() -> None:
    callers = sorted({
        str(path.relative_to(REPO)) for path in _email_sources()
        if path.name != "window_policy.py"
        and list(_calls(path, "window_max_days"))})
    assert callers == [
        # WS-17 EM-T6h: the start of a Hard resync is the one of a first import.
        "apps/services/email_ingestion/email_ingestion/hard_resync.py",
        "apps/services/email_ingestion/email_ingestion/scheduler.py",
        "apps/services/gateway/gateway/routes/email/transport/import_estimate.py",
        # WS-17 HIST-2: the bound of an extend (§14.4.5b).
        "apps/services/gateway/gateway/routes/email/transport/import_history.py",
    ]


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
    return {n.rsplit(".", 1)[-1] for n in names}


def test_import_window_and_html_tier_do_not_import_each_other() -> None:
    pkg = REPO / "apps/services/email_ingestion/email_ingestion"
    assert "html_tier" not in _imports(pkg / "import_window.py")
    assert "import_window" not in _imports(pkg / "html_tier.py")
    assert {"html_tier", "import_window"} <= _imports(pkg / "window_policy.py")


# ── 11. R8: the chosen window on a real database (HIST-1) ──────────────────


def _window_migration() -> Path:
    """Found by CONTENT, never by number: R1 can renumber it at merge."""
    found = [p for p in _MIGRATIONS.glob("[0-9]*_*.sql")
             if "ADD COLUMN IF NOT EXISTS window_chosen_at"
             in p.read_text(encoding="utf-8")]
    assert len(found) == 1, f"expected one window_chosen_at migration, got {found}"
    return found[0]


def test_the_window_migration_is_expand_only() -> None:
    sql = _window_migration().read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines()
                     if not line.lstrip().startswith("--"))
    assert "ALTER TABLE email_accounts" in body
    for word in ("DEFAULT", "NOT NULL", "CHECK", "UPDATE ", "DROP "):
        assert word not in body.upper(), word


def _seed_window(admin_engine, *, org: str, owner: str,
                 import_since: datetime | None,
                 window_chosen_at: datetime | None) -> str:
    with admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, initial_sync_done, import_since, "
            "window_chosen_at, organization_id) "
            "VALUES (:u, 'microsoft', :m, 'x', true, :since, :chosen, "
            "CAST(:o AS uuid)) RETURNING id"),
            {"u": owner, "m": f"box-{uuid.uuid4().hex[:8]}@hist-1.test",
             "since": import_since, "chosen": window_chosen_at,
             "o": org}).scalar_one())


def _db_row(admin_engine, account_id: str):
    with admin_engine.connect() as c:
        return c.execute(text(
            "SELECT window_chosen_at, import_since FROM email_accounts "
            "WHERE id = CAST(:a AS uuid)"), {"a": account_id}).one()


@_DB_GATE
class TestTheChosenWindowOnARealDatabase:

    def test_the_column_is_nullable_with_no_default(self, promoted):  # noqa: F811
        with promoted.admin_engine.connect() as c:
            col = c.execute(text(
                "SELECT data_type, is_nullable, column_default "
                "FROM information_schema.columns "
                "WHERE table_name = 'email_accounts' "
                "AND column_name = 'window_chosen_at'")).one()
        assert tuple(col) == ("timestamp with time zone", "YES", None)

    async def _sync(self, p, monkeypatch, account_id, recorder, **kw):
        from acb_llm import key_store

        monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
        monkeypatch.setattr(sched, "build_provider", lambda name, creds: recorder)
        app_dsn = p.app_url.render_as_string(hide_password=False)
        token = clear_tenant()
        try:
            async with tenant_engine_scope(app_dsn):
                return await sched._sync_account(
                    account_id, organization_id=p.org_b, **kw)
        finally:
            release_tenant(token)

    async def test_a_twelve_month_window_syncs_back_360_days_and_no_choice_keeps_180(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        _window_flags(monkeypatch, choice=True, hot=True)
        p = promoted
        chosen_at = _now()
        twelve = _seed_window(
            p.admin_engine, org=p.org_b, owner="b@hist-1.test",
            import_since=chosen_at - timedelta(days=12 * DAYS_PER_MONTH),
            window_chosen_at=chosen_at)
        plain = _seed_window(
            p.admin_engine, org=p.org_b, owner="b@hist-1.test",
            import_since=chosen_at - timedelta(days=12 * DAYS_PER_MONTH),
            window_chosen_at=None)
        try:
            assert window_policy.window_max_days(
                _db_row(p.admin_engine, twelve)) == 12 * DAYS_PER_MONTH
            assert window_policy.window_max_days(
                _db_row(p.admin_engine, plain)) == CEILING_DAYS

            wide = _Recorder()
            res = await self._sync(p, monkeypatch, twelve, wide)
            assert "error" not in res, res
            assert _near(wide.calls[0]["since"],
                         _now() - timedelta(days=12 * DAYS_PER_MONTH), tol=60)
            assert wide.window_max_days == 12 * DAYS_PER_MONTH

            kept = _Recorder()
            res = await self._sync(p, monkeypatch, plain, kept)
            assert "error" not in res, res
            assert _near(kept.calls[0]["since"],
                         _now() - timedelta(days=CEILING_DAYS), tol=60)
            assert kept.window_max_days == CEILING_DAYS
        finally:
            _delete_account(p.admin_engine, twelve)
            _delete_account(p.admin_engine, plain)

    async def test_process_past_of_a_one_month_mailbox_writes_no_older_row(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        _window_flags(monkeypatch, choice=True, hot=True)
        p = promoted
        chosen_at = _now()
        account_id = _seed_window(
            p.admin_engine, org=p.org_b, owner="b@hist-1.test",
            import_since=chosen_at - timedelta(days=DAYS_PER_MONTH),
            window_chosen_at=chosen_at)
        ignores_since = _Recorder([
            _msg("inside", CEILING_DAYS - 10),
            _msg("past-ceiling", CEILING_DAYS + 20),
            _msg("a-year-back", 12 * DAYS_PER_MONTH - 5),
        ])
        try:
            res = await self._sync(
                p, monkeypatch, account_id, ignores_since, deep=True,
                since=_now() - timedelta(days=12 * DAYS_PER_MONTH))
            assert "error" not in res, res
            assert _near(ignores_since.calls[0]["since"],
                         _now() - timedelta(days=CEILING_DAYS), tol=60)
            with p.admin_engine.connect() as c:
                stored = sorted(c.execute(text(
                    "SELECT provider_message_id FROM email_messages "
                    "WHERE account_id = CAST(:a AS uuid)"),
                    {"a": account_id}).scalars().all())
            assert stored == ["inside"], "a member act wrote mail past its window"
        finally:
            _delete_account(p.admin_engine, account_id)
