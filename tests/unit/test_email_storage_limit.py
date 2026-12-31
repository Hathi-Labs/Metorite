"""WS-17 EM-T6c — the storage meter, the limit, and "remove older mail from
Metorite".

Spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.7, the part
"EM-T6c". Owner decision D-EM-14 and the owner answers Q1 to Q4 (§10.2).

R7 fences named here:

* ``email-storage-meter``: the meter sums ``pg_column_size`` of each column
  of variable length, and of nothing else. It never uses ``octet_length`` or
  the size of a whole row. The R8 half compares the columns that it names
  with ``pg_attribute``, so a new column of variable length fails here.
* ``email-storage-limit-import``: after the batch that takes the meter to the
  limit, the import fetches no next batch, and a first import ends at
  ``import_phase = 'limit'`` (R8).
* ``email-storage-limit-q2``: at the limit, the next poll still writes new
  mail (R8).
* ``email-storage-limit-q3``: at the limit, phases (e) and (f) make no
  provider call and no model call.
* ``email-storage-limit-q4``: at the limit, an open shows the body and writes
  no body to the row (R8).
* ``email-storage-removal``: a removal deletes the older mail of ONE mailbox
  and its rule history, keeps the rules and the guidance, and moves
  ``import_since`` (R8).
* ``email-storage-no-provider``: ``email_ingestion/storage.py`` and the route
  module ``transport/storage.py`` import no provider and call none. A
  companion test proves that the fence can fail.
* ``email-storage-no-commit``: ``email_ingestion/storage.py`` opens no session
  and never commits. The route module never commits.

The fences of the port (2026-10-04, the gaps G1 to G5 of §10.4.7):

* ``email-storage-g1-drafts``: the preview counts no draft, and the removal
  keeps each draft (R8, and the SQL of both statements).
* ``email-storage-g2-hydrate``: at the limit, ``hydrate_message_body``
  returns the body and writes none (R8).
* ``email-storage-g3-lock``: the removal holds the mailbox lock of the sync.
  It answers 409 while a sync holds the mailbox, and its first block under
  the lock moves ``import_since`` before any delete. It waits with no block
  open.
* ``email-storage-g4-phase``: a removal that takes the meter under the limit
  ends the ``limit`` phase, and one that does not keeps it (R8).
* ``email-storage-g5-ai-drafts``: the removal deletes the orphan rows of
  ``email_ai_drafts`` and keeps the others. A patched Mem0 client gets no
  call (R8).
* ``email-storage-multi-inbox``: a removal in mailbox A of a member leaves
  mailbox B of the same member unchanged (R8).
* ``email-storage-no-provider-reach``: a walk of the calls from each route,
  through ``email_ingestion/storage.py``, ``scheduler.py`` and ``core.py``,
  reaches no provider method and no provider builder. A companion test
  proves that the walk can fail.

The fences of review round 1 (2026-10-04, §10.4.7 EM-T6c):

* ``email-storage-rr1-load-older``: at the limit, "Load older" writes no
  row, builds no provider and answers ``exhausted``. Under it, it writes as
  before (R8).
* ``email-storage-rr1-onboarding``: a removal on a mailbox from before EM-T6
  writes ``onboarding_done_at``. A mailbox in its guided setup keeps it NULL
  (R8).
* ``email-storage-rr1-gap``: a removal ends the ``limit`` phase only when no
  gap is left below ``import_reached_at`` (R8).
* ``email-storage-rr1-lock-key``: each form of one UUID takes one mailbox
  lock, and a route answers 404 for an id that is not a UUID.
* ``email-storage-rr1-orphans``: the two orphan deletes take only the
  threads that the removal emptied, in the mailbox of the removal (R8).

The fences of EM-T6f (2026-11-04), the resume of an import at the limit:

* ``email-storage-t6f-rule``: ``storage.import_resumes`` is true only in the
  phase ``limit``, with a meter, under the limit and with
  ``import_reached_at``. ``storage.resume_import`` writes nothing otherwise.
* ``email-storage-t6f-resume``: a loop cycle of such a mailbox runs the
  import with ``until = import_reached_at`` and the count that it reached.
  It reads no newer mail again (R8).
* ``email-storage-t6f-stays``: a mailbox at or over the limit, with no
  meter, with no point, or in another phase keeps its row, and its loop
  cycle runs no import (R8).
* ``email-storage-t6f-once``: the conditional write fires once, also for two
  writers at the same time, and never for a changed meter or another
  organization (R8).
* ``email-storage-t6f-no-flap``: after a resume, the import stops at the
  limit again, and the next loop cycle does not resume it (R8).
* ``email-storage-t6f-pace``: one mailbox resumes in each
  ``STORAGE_RESUME_GAP_SECS`` of a process, and a write that finds no row
  gives the turn back.

The fences of EM-T6f review round 1 (2026-11-04):

* ``email-storage-t6f-meter-bound`` (P1): a run of the import makes at most
  ``storage.IMPORT_FULL_METERS`` full meters, and a cycle at most one more.
  Each other batch adds the growth of its rows, and that sum equals the
  full meter on a real database (R8).
* ``email-storage-t6f-cap`` (P2): an import that goes on from a point reads
  at most ``RESUME_CYCLE_MAILS`` in a cycle. It pauses, the sweep of the
  cycle writes the new mail, and the next cycle goes on (R8). The first
  import of a new mailbox reads to the end as before.
* ``email-storage-t6f-margin`` (P3a): a resume needs the meter under the
  limit by ``storage.resume_margin_bytes()``. One byte under the limit
  stays stopped (R8).

The R8 tests run as the non-privileged role ``acb_app_h3rls`` (NOSUPERUSER,
NOBYPASSRLS) on the phase-4-promoted two-org catalog of
``test_h3_rls_promotion_rehearsal``.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_storage_limit.py -v -rs
"""
from __future__ import annotations

import ast
import asyncio
import base64
import inspect
import logging
import os
import re
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.email_embeddings as email_embeddings
import email_ingestion.scheduler as sched
from acb_auth.roles import UserContext, UserRole
from acb_common.db import bind_tenant, clear_tenant, release_tenant, tenant_session
from acb_common.settings import Settings, get_settings
from email_ingestion import storage
from email_ingestion.providers.base import EmailAddress, EmailMessage, SyncResult
from fastapi import HTTPException
from gateway.routes.email import core
from gateway.routes.email.transport import accounts, messages
from gateway.routes.email.transport import storage as storage_routes
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_scheduler_tenancy import (
    _assert_non_priv,
    _commits_and_session_opens,
    _full,
    _purge,
    _seed_account,
    _Store,
)

# ``promoted`` and ``app_engine`` are used by name for fixture injection, so
# the import is load-bearing even though it reads as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_REPO = Path(__file__).resolve().parents[2]
_INGEST_STORAGE = _REPO / "apps/services/email_ingestion/email_ingestion/storage.py"
_ROUTE_STORAGE = (
    _REPO / "apps/services/gateway/gateway/routes/email/transport/storage.py")
_ORG = "11111111-2222-3333-4444-555555555555"
_MB = 1_048_576


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", False,
                        raising=False)
    monkeypatch.setattr(get_settings(), "email_mailbox_storage_limit_mb", 500,
                        raising=False)
    # EM-T6f: each test starts with no resume in this process.
    monkeypatch.setattr(sched, "_storage_resume_at", None)


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _flat(stmt) -> str:
    return " ".join(str(stmt).split())


def _random_b64(chars: int) -> str:
    """``chars`` characters of random base64. Postgres cannot compress it, so
    its stored size is its length."""
    return base64.b64encode(os.urandom(chars)).decode()[:chars]


# ── 1. The setting and the limit (hermetic) ─────────────────────────────────


def test_the_setting_is_2048_mb() -> None:
    # 2 GB for each mailbox: the owner's word of 2026-11-04 (D-EM-14).
    assert Settings.model_fields["email_mailbox_storage_limit_mb"].default == 2048
    assert storage.BYTES_PER_MB == _MB


def test_the_limit_in_bytes_follows_the_setting(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "email_mailbox_storage_limit_mb", 3)
    assert storage.storage_limit_bytes() == 3 * _MB


def test_at_the_limit_means_at_or_over_it(monkeypatch) -> None:
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 1000)
    assert storage.at_limit(None) is False, "no meter yet is not the limit"
    assert storage.at_limit(999) is False
    assert storage.at_limit(1000) is True
    assert storage.at_limit(5000) is True


# ── 2. The SQL of the meter (hermetic) ──────────────────────────────────────


@pytest.mark.parametrize("stmt", [storage._MEASURE, storage._PREVIEW,
                                  storage._BATCH_BYTES,
                                  storage._ADD_BATCH_GROWTH],
                         ids=["meter", "preview", "batch", "batch_growth"])
def test_the_sql_sums_pg_column_size_of_each_column_only(stmt) -> None:
    """R7 fence ``email-storage-meter`` (items 2 and 3). Each column is inside
    its own ``pg_column_size``. Nothing takes the size of a whole row, and
    nothing reads a value with ``octet_length``. The two sums of one import
    batch (EM-T6f review P1) use the same columns."""
    # The draft filter of the preview reads ``em.folder`` on purpose (G1), and
    # the batch filter reads ``em.provider_message_id``. Each is a short WHERE
    # test, never a size, so the check leaves them out.
    sql = (_flat(stmt).replace(storage.KEPT_FOLDERS_SQL, "")
           .replace(storage.BATCH_ROWS_SQL, ""))
    for alias, cols in (("em", storage.MESSAGE_COLUMNS),
                        ("ea", storage.ATTACHMENT_COLUMNS),
                        ("ee", storage.EMBEDDING_COLUMNS)):
        for col in cols:
            assert f"pg_column_size({alias}.{col})" in sql, (alias, col)
            # A bare read of the column would fetch the value.
            assert sql.count(f"{alias}.{col}") == sql.count(
                f"pg_column_size({alias}.{col})"), f"{alias}.{col} read bare"
    assert "octet_length" not in sql.lower()
    assert not re.search(r"pg_column_size\(\s*\w+\s*(\.\s*\*)?\s*\)", sql), (
        "the meter takes the size of a whole row")
    assert ".*" not in sql


# ── 3. The fences of the module (hermetic) ──────────────────────────────────

#: The names that reach the provider.
_PROVIDER_NAMES = frozenset({
    "build_provider", "provider_session", "_instantiate_provider",
    "_provider_for_message", "_provider_for_account",
    "_provider_for_account_any",
})


def provider_reach(source: str) -> list[str]:
    """Each place in *source* that imports the providers or names a call that
    builds one. Docstrings do not count, so a module can say what it must not
    do."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names
                      if a.name.startswith("email_ingestion.providers")]
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod.startswith("email_ingestion.providers"):
                found.append(mod)
            found += [f"{mod}.{a.name}" for a in node.names
                      if a.name in _PROVIDER_NAMES
                      or (mod == "email_ingestion" and a.name == "providers")]
        elif isinstance(node, ast.Name) and node.id in _PROVIDER_NAMES:
            found.append(node.id)
        elif isinstance(node, ast.Attribute) and node.attr in _PROVIDER_NAMES:
            found.append(node.attr)
        elif (isinstance(node, ast.Call) and node.args
              and isinstance(node.args[0], ast.Constant)
              and isinstance(node.args[0].value, str)
              and node.args[0].value.startswith("email_ingestion.providers")):
            found.append(node.args[0].value)
    return found


@pytest.mark.parametrize("path", [_INGEST_STORAGE, _ROUTE_STORAGE],
                         ids=lambda p: p.parent.name + "/" + p.name)
def test_the_removal_never_reaches_the_provider(path) -> None:
    """R7 fence ``email-storage-no-provider`` (item 13, D-EM-14). The two
    handlers live in ``transport/storage.py``, so the fence reads the whole
    module."""
    assert provider_reach(path.read_text(encoding="utf-8")) == [], (
        f"{path.name} reaches the provider. A removal deletes Metorite's copy "
        "only, and never touches the mailbox in Outlook (D-EM-14).")


@pytest.mark.parametrize("planted", [
    "from email_ingestion.providers.factory import build_provider\n",
    "import email_ingestion.providers.outlook\n",
    "from email_ingestion import providers\n",
    "from gateway.routes.email.core import provider_session\n",
    "async def f(db):\n    async with core.provider_session(db, 'u'):\n        pass\n",
    "def f():\n    return _instantiate_provider('microsoft', {})\n",
    "import importlib\nimportlib.import_module('email_ingestion.providers.gmail')\n",
])
def test_the_provider_fence_can_fail(planted) -> None:
    assert provider_reach(planted), planted


def test_a_clean_source_passes_the_provider_fence() -> None:
    clean = ('"""It never calls build_provider or email_ingestion.providers."""\n'
             "from email_ingestion import storage\n")
    assert provider_reach(clean) == []


def test_the_storage_steps_open_no_session_and_never_commit() -> None:
    """R7 fence ``email-storage-no-commit`` (done-when: no ``.commit()`` in
    ``storage.py``). The steps take the session of the caller, so each chunk
    is one block of the caller. The companion of this fence is
    ``test_the_sync_step_fence_is_not_vacuous``, on the same helper."""
    commits, opens = _commits_and_session_opens(
        _INGEST_STORAGE.read_text(encoding="utf-8"))
    assert commits == [] and opens == [], (commits, opens)
    route_commits, _ = _commits_and_session_opens(
        _ROUTE_STORAGE.read_text(encoding="utf-8"))
    assert route_commits == [], "the route module calls .commit()"


# ── 4. The cutoff of a request (hermetic) ───────────────────────────────────


#: A sentinel for "five minutes from now". The test body computes the date,
#: because a value computed at collection is a past date on a slow run.
_FIVE_MINUTES_AHEAD = "<now + 5 minutes>"


@pytest.mark.parametrize("value", [
    "", "x", "2026-13-01", _FIVE_MINUTES_AHEAD, "2999-01-01",
])
def test_a_before_that_is_not_a_past_date_answers_400(value) -> None:
    if value == _FIVE_MINUTES_AHEAD:
        value = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    with pytest.raises(HTTPException) as err:
        storage_routes._cutoff(value)
    assert err.value.status_code == 400


def test_a_before_with_no_zone_is_utc() -> None:
    assert storage_routes._cutoff("2026-01-02") == datetime(2026, 1, 2, tzinfo=UTC)
    assert storage_routes._cutoff("2026-01-02T05:00:00+05:00") == datetime(
        2026, 1, 2, tzinfo=UTC)


# ── 5. The sync core (hermetic) ─────────────────────────────────────────────


class _Res:
    def __init__(self, row=None, rows=(), value=None) -> None:
        self.row = row
        self.rows = list(rows)
        self.value = value

    def fetchone(self):
        return self.row

    def fetchall(self):
        return list(self.rows)

    def scalar(self):
        return self.value


def _account_row(**over) -> SimpleNamespace:
    now = _now()
    base = dict(id="acc-1", provider="microsoft", credentials_encrypted="x",
                last_history_id=None, sync_interval_secs=300,
                initial_sync_done=True, import_since=now - timedelta(days=30),
                import_reached_at=None, import_count=None,
                last_synced_at=now - timedelta(minutes=5), created_at=now,
                db_now=now, categories=[])
    base.update(over)
    return SimpleNamespace(**base)


def _sessions(row, log: list, *, meter, body_rows=(), embed_rows=()):
    """A ``tenant_session`` stand-in. ``meter`` is a list of values that the
    meter returns in turn, and the last one repeats."""
    readings = list(meter)

    @asynccontextmanager
    async def _ts(org=None):
        class _Db:
            async def execute(self, stmt, params=None, *_a, **_k):
                sql = _flat(stmt)
                log.append(sql)
                if "SET stored_bytes" in sql:
                    value = readings.pop(0) if len(readings) > 1 else readings[0]
                    return _Res(value=value)
                if "(body_text IS NULL OR body_text = '')" in sql:
                    return _Res(rows=body_rows)
                if "LEFT JOIN email_embeddings" in sql:
                    return _Res(rows=embed_rows)
                return _Res(row=row)

        yield _Db()
    return _ts


class _Provider:
    """A provider that counts the batches it fetches and the bodies and
    sweeps that the core asks for."""

    import_full_snapshot = True

    def __init__(self, batches=(), recurring=()) -> None:
        self.batches = list(batches)
        self.recurring = list(recurring)
        self.fetched = 0
        self.bodies: list[str] = []
        self.sweeps = 0

    async def authenticate(self) -> bool:
        return True

    def credentials_dirty(self) -> bool:
        return False

    def export_credentials(self) -> dict:
        return {}

    async def import_batches(self, *, since, until=None, size=100,
                             on_estimate=None):
        if on_estimate is not None:
            await on_estimate(None)
        for batch in self.batches:
            self.fetched += 1
            yield batch

    async def sync_messages(self, **_kw) -> SyncResult:
        self.sweeps += 1
        return SyncResult(messages=list(self.recurring), new_history_id=None)

    async def get_message(self, provider_message_id):
        self.bodies.append(provider_message_id)
        return _full(provider_message_id)


def _msg(pid: str, at: datetime | None, body: str = "body") -> EmailMessage:
    return EmailMessage(provider_message_id=pid, thread_id=f"t-{pid}",
                        folder="inbox", subject=f"s {pid}", body_text=body,
                        from_address=EmailAddress(name="S", email="s@x.test"),
                        received_at=at)


@pytest.fixture()
def core_run(monkeypatch):
    """Run ``_sync_account`` on fake sessions whose meter is scripted."""
    from acb_llm import key_store

    embeds: list[int] = []
    reconciles: list[int] = []

    async def _noop(*_a, **_k):
        return None

    async def _embed(texts, model):
        embeds.append(len(texts))
        return [[0.5] for _ in texts]

    async def _reconcile(*_a, **_k):
        reconciles.append(1)

    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    monkeypatch.setattr(sched, "upsert_message", _noop)
    monkeypatch.setattr(sched, "run_label_learn_hook", _noop)
    # On main the reconcile of a member-act import is ``_reconcile_import``,
    # which takes the provider (EM-T6b fix round 3).
    monkeypatch.setattr(sched, "_reconcile_import", _reconcile)
    monkeypatch.setattr(email_embeddings, "_embed_batch", _embed)
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 1000)

    async def _run(provider, row, *, meter, body_rows=(), embed_rows=(), **kw):
        log: list[str] = []
        monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
        monkeypatch.setattr(sched, "tenant_session", _sessions(
            row, log, meter=meter, body_rows=body_rows, embed_rows=embed_rows))
        res = await sched._sync_account("acc-1", organization_id=_ORG, **kw)
        return res, log

    return SimpleNamespace(run=_run, embeds=embeds, reconciles=reconciles)


@pytest.mark.parametrize(("meter", "stops"), [(999, False), (1000, True),
                                               (5000, True)])
async def test_phases_e_and_f_stop_at_the_limit(core_run, monkeypatch,
                                                meter, stops) -> None:
    """R7 fence ``email-storage-limit-q3`` (item 6). At or over the limit,
    the body backfill makes no provider call, and the embeddings make no
    model call. Under it, both run as before."""
    monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", True)
    provider = _Provider()
    res, log = await core_run.run(
        provider, _account_row(), meter=[meter],
        body_rows=[SimpleNamespace(id="m-1", provider_message_id="pm-1")],
        embed_rows=[SimpleNamespace(id="m-1", subject="s", body_text="b")])
    assert "error" not in res, res
    assert provider.sweeps == 1, "the recurring sweep did not run (Q2)"
    if stops:
        assert provider.bodies == [], "phase (e) called the provider"
        assert core_run.embeds == [], "phase (f) called the model"
        assert not any("(body_text IS NULL OR body_text = '')" in s for s in log)
    else:
        assert provider.bodies == ["pm-1"]
        assert core_run.embeds == [1]


async def test_the_meter_runs_in_phase_d_after_the_new_mail(core_run) -> None:
    """Item 4. The meter runs at the end of each sync, in the block of phase
    (d), after the account and log rows."""
    res, log = await core_run.run(_Provider(recurring=[_msg("n1", _now())]),
                                  _account_row(), meter=[10])
    assert "error" not in res, res
    meters = [i for i, s in enumerate(log) if "SET stored_bytes" in s]
    success = [i for i, s in enumerate(log) if "SET status = 'success'" in s]
    assert len(meters) == 1 and success and meters[0] > success[0]


async def test_a_first_import_stops_after_the_batch_at_the_limit(core_run) -> None:
    """Item 5, on the core. The meter after batch 2 is at the limit, so the
    import fetches no batch 3 and ends at ``import_phase = 'limit'``."""
    now = _now()
    batches = [[_msg(f"m{b}{i}", now - timedelta(hours=b * 10 + i))
                for i in range(2)] for b in range(1, 5)]
    provider = _Provider(batches)
    res, log = await core_run.run(provider, _account_row(initial_sync_done=False),
                                  meter=[400, 1000, 1200])
    assert provider.fetched == 2, "the import fetched a batch after the limit"
    assert res.get("limit") is True, res
    assert any("import_phase = 'limit'" in s and "initial_sync_done = true" in s
               for s in log)
    assert not any("import_phase = 'done'" in s for s in log)
    assert provider.sweeps == 1, "new mail did not sync after the limit (Q2)"


async def test_a_deep_sync_at_the_limit_stops_and_skips_its_reconcile(
    core_run,
) -> None:
    """Item 5. A deep sync of a member act stops in the same way. It writes no
    progress, and it does not reconcile a snapshot that it did not finish."""
    now = _now()
    batches = [[_msg(f"d{b}", now - timedelta(hours=b))] for b in range(1, 5)]
    provider = _Provider(batches)
    res, log = await core_run.run(provider, _account_row(), meter=[1000],
                                  deep=True)
    assert provider.fetched == 1
    assert res.get("limit") is True, res
    assert core_run.reconciles == [], "a stopped import ran the reconcile"
    # Phase (a) reads ``import_phase`` for the resume of EM-T6f. No UPDATE
    # writes it.
    assert not any(s.startswith("UPDATE") and "import_phase" in s for s in log)


async def test_under_the_limit_the_result_has_no_limit_key(core_run) -> None:
    now = _now()
    provider = _Provider([[_msg("u1", now)], [_msg("u2", now - timedelta(hours=1))]])
    res, _ = await core_run.run(provider, _account_row(), meter=[10], deep=True)
    assert provider.fetched == 2
    assert "limit" not in res
    assert core_run.reconciles == [1]


# ── 6. R8 helpers ───────────────────────────────────────────────────────────


def _seed_msg(admin, *, account_id: str, org: str, received_at: datetime | None,
              body: str | None = None, thread_id: str | None = None,
              pid: str | None = None, folder: str = "inbox") -> str:
    with admin.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            "thread_id, folder, from_address, to_addresses, subject, body_text, "
            "received_at, organization_id) VALUES (CAST(:a AS uuid), :p, :t, "
            ":f, '{}'::jsonb, '[]'::jsonb, 'subject', :b, :r, "
            "CAST(:o AS uuid)) RETURNING id"),
            {"a": account_id, "p": pid or f"pm-{uuid.uuid4().hex[:12]}",
             "t": thread_id, "b": body, "r": received_at, "o": org,
             "f": folder}).scalar_one())


def _set(admin, account_id: str, **cols) -> None:
    sets = ", ".join(f"{k} = :{k}" for k in cols)
    with admin.begin() as c:
        c.execute(text(f"UPDATE email_accounts SET {sets} "
                       "WHERE id = CAST(:a AS uuid)"), {"a": account_id, **cols})


def _one(admin, sql: str, **params):
    with admin.connect() as c:
        return c.execute(text(sql), params).one()


def _scalar(admin, sql: str, **params):
    with admin.connect() as c:
        return c.execute(text(sql), params).scalar()


def _wipe(admin, account_ids: list[str]) -> None:
    with admin.begin() as c:
        for aid in account_ids:
            for table in ("email_thread_status", "email_rule_guidance",
                          "email_executed_rules", "email_embeddings",
                          "email_ai_drafts"):
                c.execute(text(f"DELETE FROM {table} WHERE account_id = "
                               "CAST(:a AS uuid)"), {"a": aid})
            c.execute(text("DELETE FROM email_messages WHERE account_id = "
                           "CAST(:a AS uuid)"), {"a": aid})
    _purge(admin, account_ids)


async def _measure(account_id: str, org: str) -> int | None:
    async with tenant_session(org) as db:
        return await storage.measure_stored_bytes(db, account_id)


def _dsn(p) -> str:
    return p.app_url.render_as_string(hide_password=False)


class _Offers:
    """A provider that offers fixed mail. Its import honours ``since`` unless
    ``ignore_since`` is set, and it reads the meter before each next batch.
    Its recurring sweep returns ``recurring``."""

    def __init__(self, mail, *, admin=None, account_id=None, recurring=(),
                 ignore_since=False) -> None:
        self.mail = list(mail)
        self.admin = admin
        self.account_id = account_id
        self.recurring = list(recurring)
        self.ignore_since = ignore_since
        self.fetched = 0
        self.meter_before_fetch: list[int | None] = []
        self.bodies: list[str] = []

    async def authenticate(self) -> bool:
        return True

    def credentials_dirty(self) -> bool:
        return False

    def export_credentials(self) -> dict:
        return {}

    def _window(self, since, until):
        return sorted((m for m in self.mail
                       if self.ignore_since or (
                           m.received_at >= since
                           and (until is None or m.received_at <= until))),
                      key=lambda m: m.received_at, reverse=True)

    async def import_batches(self, *, since, until=None, size=100,
                             on_estimate=None):
        msgs = self._window(since, until)
        if on_estimate is not None:
            await on_estimate(len(msgs))
        for start in range(0, len(msgs), size):
            if start and self.admin is not None:
                # The block of the batch before has committed by now.
                self.meter_before_fetch.append(_scalar(
                    self.admin, "SELECT stored_bytes FROM email_accounts "
                    "WHERE id = CAST(:a AS uuid)", a=self.account_id))
            self.fetched += 1
            yield msgs[start:start + size]

    async def sync_messages(self, **_kw) -> SyncResult:
        return SyncResult(messages=list(self.recurring), new_history_id=None)

    async def get_message(self, provider_message_id):
        self.bodies.append(provider_message_id)
        return _full(provider_message_id)

    async def get_message_body(self, provider_message_id):
        """The default of ``EmailProvider``: the hydrate reads the body only
        (EM-T17 PR-A)."""
        return await self.get_message(provider_message_id)


def _letters(n: int, now: datetime, *, chars: int = 4096) -> list[EmailMessage]:
    tag = uuid.uuid4().hex[:8]
    return [_msg(f"pm-{tag}-{k:03d}", now - timedelta(hours=k + 1),
                 body=_random_b64(chars)) for k in range(n)]


# ── 7. R8 ───────────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheMeterOnARealDatabase:

    async def test_a_body_of_100_kb_raises_its_mailbox_and_no_other(
        self, promoted, app_engine,  # noqa: F811
    ):
        """Done-when: a body of 100 KB of random base64 raises the meter of
        mailbox X by 100,000 bytes or more, and the meter of Y not at all.
        Org A cannot measure the mailbox of org B."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"m-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        y = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        _seed_msg(p.admin_engine, account_id=y, org=p.org_b, received_at=_now(),
                  body="small")
        token = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                x0, y0 = await _measure(x, p.org_b), await _measure(y, p.org_b)
                _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                          received_at=_now(), body=_random_b64(100_000))
                x1, y1 = await _measure(x, p.org_b), await _measure(y, p.org_b)
                from_a = await _measure(x, p.org_a)
            assert x0 == 0
            assert x1 - x0 >= 100_000, (x0, x1)
            assert y1 == y0 and y0 > 0
            stored, at = _one(p.admin_engine,
                              "SELECT stored_bytes, stored_bytes_at FROM "
                              "email_accounts WHERE id = CAST(:a AS uuid)", a=x)
            assert stored == x1 and at is not None
            assert from_a is None, "org A measured a mailbox of org B"
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x, y])

    async def test_an_embedding_and_an_attachment_raise_the_meter(
        self, promoted, app_engine,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        p = promoted
        x = _seed_account(p.admin_engine, org=p.org_b, owner="e@em-t6c.test")
        mid = _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                        received_at=_now(), body="hello")
        token = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                before = await _measure(x, p.org_b)
                with p.admin_engine.begin() as c:
                    c.execute(text(
                        "INSERT INTO email_embeddings (message_id, account_id, "
                        "embedding, model, content_hash, organization_id) "
                        "VALUES (CAST(:m AS uuid), CAST(:a AS uuid), "
                        "CAST(:e AS vector), 'm', 'h', CAST(:o AS uuid))"),
                        {"m": mid, "a": x, "o": p.org_b,
                         "e": "[" + ",".join(["0.25"] * 1536) + "]"})
                with_embedding = await _measure(x, p.org_b)
                with p.admin_engine.begin() as c:
                    c.execute(text(
                        "INSERT INTO email_attachments (message_id, filename, "
                        "mime_type, provider_attachment_id, organization_id) "
                        "VALUES (CAST(:m AS uuid), 'report.pdf', "
                        "'application/pdf', 'att-1', CAST(:o AS uuid))"),
                        {"m": mid, "o": p.org_b})
                with_attachment = await _measure(x, p.org_b)
            assert with_embedding - before >= 1536 * 4, (before, with_embedding)
            assert with_attachment > with_embedding
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    def test_the_meter_names_every_column_of_variable_length(
        self, promoted,  # noqa: F811
    ):
        """R7 fence ``email-storage-meter``, R8 half. A column of variable
        length that the meter does not name fails here."""
        tables = (("email_messages", storage.MESSAGE_COLUMNS),
                  ("email_attachments", storage.ATTACHMENT_COLUMNS),
                  ("email_embeddings", storage.EMBEDDING_COLUMNS),
                  # WS-MIQ MIQ-2: the stored text of each file.
                  ("email_attachment_texts", storage.ATTACHMENT_TEXT_COLUMNS))
        with promoted.admin_engine.connect() as c:
            for table, named in tables:
                found = set(c.execute(text(
                    "SELECT attname FROM pg_attribute "
                    "WHERE attrelid = CAST(:t AS regclass) AND attnum > 0 "
                    "AND NOT attisdropped AND attlen = -1"),
                    {"t": table}).scalars())
                if table == "email_messages":
                    # KG-3a: derived search data is named but not counted.
                    found -= set(storage.MESSAGE_DERIVED_COLUMNS)
                assert found == set(named), (table, found ^ set(named))


@_DB_GATE
class TestTheLimitOnARealDatabase:

    async def test_the_import_stops_at_the_batch_that_reaches_64_kb(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """Done-when: with a limit of 64 KB, a fake provider offers 50
        messages with a body of 4 KB each. The import stops after the first
        batch that takes the meter to the limit, and fetches no next batch.
        It writes ``import_phase = 'limit'``. Each stored message is newer
        than each message that it did not store."""
        _assert_non_priv(app_engine)
        p = promoted
        limit = 64 * 1024
        now = _now()
        monkeypatch.setattr(storage, "storage_limit_bytes", lambda: limit)
        monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 5)
        x = _seed_account(p.admin_engine, org=p.org_b, owner="i@em-t6c.test")
        _set(p.admin_engine, x, import_since=now - timedelta(days=30))
        mail = _letters(50, now)
        provider = _Offers(mail, admin=p.admin_engine, account_id=x)

        from acb_llm import key_store

        monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
        monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
        token = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                res = await sched._sync_account(x, organization_id=p.org_b)
            assert "error" not in res, res
            assert res.get("limit") is True, res
            rows = _scalar(p.admin_engine, "SELECT count(*) FROM email_messages "
                           "WHERE account_id = CAST(:a AS uuid)", a=x)
            assert rows == 5 * provider.fetched
            assert 2 <= provider.fetched < 10, provider.fetched
            assert len(provider.meter_before_fetch) == provider.fetched - 1
            assert all(m is not None and m < limit
                       for m in provider.meter_before_fetch), (
                "the import fetched a batch after the meter reached the limit")
            phase, done, stored = _one(
                p.admin_engine, "SELECT import_phase, initial_sync_done, "
                "stored_bytes FROM email_accounts WHERE id = CAST(:a AS uuid)", a=x)
            assert (phase, done) == ("limit", True)
            assert stored >= limit
            with p.admin_engine.connect() as c:
                kept = set(c.execute(text(
                    "SELECT provider_message_id FROM email_messages "
                    "WHERE account_id = CAST(:a AS uuid)"), {"a": x}).scalars())
            stored_at = [m.received_at for m in mail if m.provider_message_id in kept]
            dropped_at = [m.received_at for m in mail
                          if m.provider_message_id not in kept]
            assert dropped_at and min(stored_at) > max(dropped_at)
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    async def test_a_resync_at_the_limit_stops_and_says_limit(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """Done-when: a Resync at the limit stops in the same way, and its
        result holds ``limit: true``. It changes no progress column."""
        _assert_non_priv(app_engine)
        p = promoted
        now = _now()
        monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 64 * 1024)
        monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 5)
        x = _seed_account(p.admin_engine, org=p.org_b, owner="r@em-t6c.test")
        _set(p.admin_engine, x, import_since=now - timedelta(days=30),
             initial_sync_done=True, import_phase="done", import_count=7)
        provider = _Offers(_letters(50, now))

        from acb_llm import key_store

        monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
        monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
        token = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                res = await sched._sync_account(
                    x, organization_id=p.org_b, deep=True, reset_cursor=True)
            assert res.get("limit") is True, res
            assert provider.fetched < 10
            phase, done, count = _one(
                p.admin_engine, "SELECT import_phase, initial_sync_done, "
                "import_count FROM email_accounts WHERE id = CAST(:a AS uuid)", a=x)
            assert (phase, done, count) == ("done", True, 7)
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    @pytest.mark.parametrize("full", [True, False], ids=["at_limit", "under"])
    async def test_at_the_limit_new_mail_syncs_and_e_and_f_stop(
        self, promoted, app_engine, monkeypatch, full,  # noqa: F811
    ):
        """Done-when (Q2): at the limit, the next poll still writes a new
        message. Done-when (Q3): at the limit, phases (e) and (f) make no
        provider call and no model call. Under the limit, both run."""
        _assert_non_priv(app_engine)
        p = promoted
        now = _now()
        monkeypatch.setattr(storage, "storage_limit_bytes",
                            lambda: 1 if full else 100 * _MB)
        monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", True)
        x = _seed_account(p.admin_engine, org=p.org_b, owner="q@em-t6c.test")
        _set(p.admin_engine, x, import_since=now - timedelta(days=30),
             initial_sync_done=True, import_phase="limit",
             last_synced_at=now - timedelta(minutes=5))
        _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                  received_at=now - timedelta(days=2), body="kept")
        header_only = _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                                received_at=now - timedelta(days=1))
        fresh = _msg(f"new-{uuid.uuid4().hex[:8]}", now, body="")
        provider = _Offers([], recurring=[fresh])
        embedded: list[int] = []

        async def _embed(texts, model):
            embedded.append(len(texts))
            return [[0.001] * 1536 for _ in texts]

        from acb_llm import key_store

        monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
        monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
        monkeypatch.setattr(email_embeddings, "_embed_batch", _embed)
        token = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                res = await sched._sync_account(x, organization_id=p.org_b)
            assert "error" not in res, res
            landed = _scalar(p.admin_engine,
                             "SELECT count(*) FROM email_messages WHERE "
                             "account_id = CAST(:a AS uuid) AND "
                             "provider_message_id = :p",
                             a=x, p=fresh.provider_message_id)
            assert landed == 1, "the poll did not write the new mail (Q2)"
            if full:
                assert provider.bodies == [], "phase (e) called the provider"
                assert embedded == [], "phase (f) called the model"
                assert _scalar(p.admin_engine, "SELECT body_text FROM "
                               "email_messages WHERE id = CAST(:m AS uuid)",
                               m=header_only) is None
            else:
                assert provider.bodies, "under the limit, phase (e) did not run"
                assert embedded, "under the limit, phase (f) did not run"
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    @pytest.mark.parametrize("full", [True, False], ids=["at_limit", "under"])
    async def test_an_open_at_the_limit_shows_the_body_and_stores_nothing(
        self, promoted, app_engine, monkeypatch, full,  # noqa: F811
    ):
        """Done-when (Q3, Q4): at the limit, a member who opens a message with
        no stored body gets the body, and the open writes no body to the row,
        so the meter does not change. Under the limit, the open stores the
        body as it does today."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"o-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        mid = _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                        received_at=_now(), pid="pm-open")
        monkeypatch.setattr(storage, "storage_limit_bytes",
                            lambda: 1 if full else 100 * _MB)
        provider = _Offers([])

        async def _for_message(db, message_id, user_email):
            assert user_email == owner
            return provider, "pm-open", x, _Store()

        monkeypatch.setattr(messages, "_provider_for_message", _for_message)
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                before = await _measure(x, p.org_b)
                shown = await messages.get_message(mid, user=me)
                after = await _measure(x, p.org_b)
            assert shown.body_text == "the body of pm-open"
            stored = _scalar(p.admin_engine, "SELECT body_text FROM email_messages "
                             "WHERE id = CAST(:m AS uuid)", m=mid)
            if full:
                assert stored is None, "the open stored a body at the limit (Q4)"
                assert after == before, "the open changed the meter at the limit"
            else:
                assert stored == "the body of pm-open"
                assert after > before
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])


@_DB_GATE
class TestTheRemovalOnARealDatabase:

    async def test_the_preview_counts_and_writes_nothing(
        self, promoted, app_engine,  # noqa: F811
    ):
        """Done-when: the preview returns the count and the bytes, and the
        count of ``email_messages`` rows does not change."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"p-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        now = _now()
        for days in (40, 50, 60):
            _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                      received_at=now - timedelta(days=days), body=_random_b64(2000))
        for days in (1, 2):
            _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                      received_at=now - timedelta(days=days), body="new")
        marked = datetime(2026, 1, 1, tzinfo=UTC)
        _set(p.admin_engine, x, stored_bytes=7, stored_bytes_at=marked)
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                preview = await storage_routes.preview_older_mail(
                    x, before=(now - timedelta(days=30)).isoformat(), user=me)
            assert preview.messages == 3
            assert preview.bytes >= 6000
            count, stored, at = _one(
                p.admin_engine, "SELECT (SELECT count(*) FROM email_messages "
                "WHERE account_id = CAST(:a AS uuid)), stored_bytes, "
                "stored_bytes_at FROM email_accounts WHERE id = CAST(:a AS uuid)",
                a=x)
            assert count == 5, "the preview removed mail"
            assert (stored, at) == (7, marked), "the preview wrote the meter"
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    async def test_a_removal_deletes_the_older_mail_of_one_mailbox(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """Done-when: a removal with ``before`` 30 days back deletes each
        message of the mailbox older than that date, and no message of
        another mailbox. It deletes their ``email_executed_rules`` rows and
        moves ``import_since`` to ``before``. With every provider seam patched
        to raise, it still succeeds. Each chunk is one block, bound to the
        organization of the row."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"d-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        y = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        now = _now()
        before = now - timedelta(days=30)
        _set(p.admin_engine, x, import_since=now - timedelta(days=90))
        old = [_seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                         received_at=now - timedelta(days=31 + k),
                         body=_random_b64(1500),
                         thread_id="t-old" if k < 3 else "t-mixed")
               for k in range(5)]
        new = [_seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                         received_at=now - timedelta(days=k + 1), body="new",
                         thread_id="t-mixed") for k in range(2)]
        undated = _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                            received_at=None, body="no date")
        other = _seed_msg(p.admin_engine, account_id=y, org=p.org_b,
                          received_at=now - timedelta(days=60), body="other box")
        with p.admin_engine.begin() as c:
            for mid in (old[0], new[0]):
                c.execute(text(
                    "INSERT INTO email_executed_rules (account_id, message_id, "
                    "organization_id) VALUES (CAST(:a AS uuid), CAST(:m AS uuid), "
                    "CAST(:o AS uuid))"), {"a": x, "m": mid, "o": p.org_b})
            c.execute(text(
                "INSERT INTO email_rule_guidance (account_id, guidance, "
                "message_id, organization_id) VALUES (CAST(:a AS uuid), "
                "'keep me', CAST(:m AS uuid), CAST(:o AS uuid))"),
                {"a": x, "m": old[1], "o": p.org_b})
            c.execute(text(
                "INSERT INTO email_embeddings (message_id, account_id, embedding, "
                "model, content_hash, organization_id) VALUES (CAST(:m AS uuid), "
                "CAST(:a AS uuid), CAST(:e AS vector), 'm', 'h', "
                "CAST(:o AS uuid))"),
                {"m": old[2], "a": x, "o": p.org_b,
                 "e": "[" + ",".join(["0.5"] * 1536) + "]"})
            c.execute(text(
                "INSERT INTO email_attachments (message_id, filename, "
                "provider_attachment_id, organization_id) VALUES "
                "(CAST(:m AS uuid), 'a.pdf', 'att-old', CAST(:o AS uuid))"),
                {"m": old[3], "o": p.org_b})
            for thread in ("t-old", "t-mixed"):
                c.execute(text(
                    "INSERT INTO email_thread_status (account_id, thread_id, "
                    "status, organization_id) VALUES (CAST(:a AS uuid), :t, "
                    "'FYI', CAST(:o AS uuid))"),
                    {"a": x, "t": thread, "o": p.org_b})

        def _raise(*_a, **_k):
            raise AssertionError("the removal reached the provider")

        from email_ingestion.providers import factory

        for target, name in ((factory, "build_provider"),
                             (sched, "build_provider"),
                             (core, "provider_session"),
                             (core, "_instantiate_provider"),
                             (core, "_provider_for_account"),
                             (core, "_provider_for_message")):
            monkeypatch.setattr(target, name, _raise)
        monkeypatch.setattr(storage, "REMOVE_CHUNK", 2)
        blocks: list[str | None] = []
        real_session = storage_routes._tenant_session

        @asynccontextmanager
        async def _counted(org=None):
            blocks.append(org)
            async with real_session(org) as db:
                yield db

        monkeypatch.setattr(storage_routes, "_tenant_session", _counted)
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                meter_before = await _measure(x, p.org_b)
                preview = await storage_routes.preview_older_mail(
                    x, before=before.isoformat(), user=me)
                blocks.clear()
                done = await storage_routes.remove_older_mail(
                    x, storage_routes.RemoveOlderRequest(before=before.isoformat()),
                    user=me)
                again = await storage_routes.remove_older_mail(
                    x, storage_routes.RemoveOlderRequest(
                        before=(now - timedelta(days=60)).isoformat()), user=me)
            assert done.removed == 5 and preview.messages == 5
            assert again.removed == 0
            # One read, the block of the floor (G3), three chunks of 2, 2 and
            # 1, and the last block.
            assert blocks[:6] == [None] + [p.org_b] * 5
            left = set(_one(p.admin_engine,
                            "SELECT array_agg(id::text) FROM email_messages "
                            "WHERE account_id = CAST(:a AS uuid)", a=x)[0])
            assert left == {*new, undated}, "the removal took the wrong mail"
            assert _scalar(p.admin_engine, "SELECT count(*) FROM email_messages "
                           "WHERE id = CAST(:m AS uuid)", m=other) == 1, (
                "the removal deleted mail of another mailbox")
            rules = _one(p.admin_engine,
                         "SELECT array_agg(message_id::text) FROM "
                         "email_executed_rules WHERE account_id = CAST(:a AS uuid)",
                         a=x)[0]
            assert rules == [new[0]], "the rule history of removed mail stayed"
            guidance = _one(p.admin_engine, "SELECT count(*), "
                            "count(message_id) FROM email_rule_guidance "
                            "WHERE account_id = CAST(:a AS uuid)", a=x)
            assert tuple(guidance) == (1, 0), "the guidance went, or kept its id"
            for table, col in (("email_embeddings", "message_id"),
                               ("email_attachments", "message_id")):
                assert _scalar(p.admin_engine,
                               f"SELECT count(*) FROM {table} WHERE {col} = "
                               "ANY(CAST(:ids AS uuid[]))", ids=old) == 0, table
            threads = _one(p.admin_engine,
                           "SELECT array_agg(thread_id) FROM email_thread_status "
                           "WHERE account_id = CAST(:a AS uuid)", a=x)[0]
            assert threads == ["t-mixed"]
            since, stored = _one(p.admin_engine,
                                 "SELECT import_since, stored_bytes FROM "
                                 "email_accounts WHERE id = CAST(:a AS uuid)", a=x)
            assert since == before, "import_since did not move to before"
            assert done.stored_bytes == again.stored_bytes == stored
            assert meter_before - stored == preview.bytes, (
                "the preview did not name the bytes that the removal freed")
            assert done.storage_limit_bytes == 500 * _MB
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x, y])

    async def test_after_a_removal_a_resync_writes_no_older_mail(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """Done-when: after the removal, a Resync writes no message older than
        ``before``, even from a provider that ignores ``since``."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"s-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        now = _now()
        before = now - timedelta(days=30)
        _set(p.admin_engine, x, import_since=now - timedelta(days=90),
             initial_sync_done=True, import_phase="done")
        for days in (5, 45, 80):
            _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                      received_at=now - timedelta(days=days), body="b")
        offered = [_msg(f"r-{d}-{uuid.uuid4().hex[:6]}", now - timedelta(days=d))
                   for d in (3, 20, 40, 70, 100)]
        provider = _Offers(offered, recurring=offered, ignore_since=True)

        from acb_llm import key_store

        monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
        monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                await storage_routes.remove_older_mail(
                    x, storage_routes.RemoveOlderRequest(before=before.isoformat()),
                    user=me)
                res = await sched._sync_account(
                    x, organization_id=p.org_b, deep=True, reset_cursor=True)
            assert "error" not in res, res
            oldest, rows = _one(p.admin_engine,
                                "SELECT min(received_at), count(*) FROM "
                                "email_messages WHERE account_id = CAST(:a AS uuid)",
                                a=x)
            # The mail of 5 days ago, and the two new ones of 3 and 20 days.
            assert rows == 3 and oldest >= before, (
                "a Resync wrote mail older than the removal")
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    async def test_a_member_who_does_not_own_the_mailbox_gets_404(
        self, promoted, app_engine,  # noqa: F811
    ):
        """Done-when: R8, for two organizations, a member who does not own the
        mailbox gets 404 from both routes, and nothing is removed."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"w-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        now = _now()
        _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                  received_at=now - timedelta(days=40), body="old")
        when = (now - timedelta(days=30)).isoformat()
        strangers = (
            (p.org_b, UserContext(email="colleague@em-t6c.test",
                                  role=UserRole.EMPLOYEE, organization_id=p.org_b)),
            (p.org_a, UserContext(email=owner, role=UserRole.EMPLOYEE,
                                  organization_id=p.org_a)),
        )
        try:
            async with tenant_engine_scope(_dsn(p)):
                for org, who in strangers:
                    token = bind_tenant(org)
                    try:
                        with pytest.raises(HTTPException) as seen:
                            await storage_routes.preview_older_mail(
                                x, before=when, user=who)
                        assert seen.value.status_code == 404
                        with pytest.raises(HTTPException) as gone:
                            await storage_routes.remove_older_mail(
                                x, storage_routes.RemoveOlderRequest(before=when),
                                user=who)
                        assert gone.value.status_code == 404
                    finally:
                        release_tenant(token)
            assert _scalar(p.admin_engine, "SELECT count(*) FROM email_messages "
                           "WHERE account_id = CAST(:a AS uuid)", a=x) == 1
        finally:
            _wipe(p.admin_engine, [x])

    async def test_the_three_account_reads_return_the_meter_and_the_limit(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """Item 14: ``EmailAccountModel`` gains ``stored_bytes`` and
        ``storage_limit_bytes``, and each account read returns them."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"a-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        _set(p.admin_engine, x, stored_bytes=12345, import_phase="limit")
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)

        async def _no_restart(*_a, **_k):
            return None

        monkeypatch.setattr(sched, "refresh_account_sync", _no_restart)
        monkeypatch.setattr(sched, "remove_account_sync", _no_restart)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                [listed] = await accounts.list_accounts(user=me)
                made = await accounts.set_default_account(x, user=me)
                patched = await accounts.update_account(
                    x, accounts.AccountUpdateModel(onboarding_done=True), user=me)
            for model in (listed, made, patched):
                assert model.stored_bytes == 12345
                assert model.storage_limit_bytes == 500 * _MB
                assert model.import_phase == "limit"
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])


# ── 8. The gaps of the port, G1 and G3 (hermetic) ───────────────────────────


@pytest.mark.parametrize("stmt", [storage._PREVIEW, storage._CHUNK_IDS],
                         ids=["preview", "chunk"])
def test_the_preview_and_the_removal_skip_the_drafts(stmt) -> None:
    """R7 fence ``email-storage-g1-drafts``, SQL half. Both statements carry
    the one draft filter. The R8 half is
    ``test_the_removal_keeps_each_draft``."""
    assert storage.KEPT_FOLDERS_SQL in _flat(stmt)
    assert "NOT IN ('drafts', 'draft')" in storage.KEPT_FOLDERS_SQL


def _me(email: str = "m@em-t6c.test") -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=_ORG)


class _RouteDb:
    """A session of the route. The ownership read finds the row."""

    def __init__(self, block: int, log: list) -> None:
        self.block = block
        self.log = log

    async def execute(self, stmt, params=None, *_a, **_k):
        self.log.append((self.block, _flat(stmt)))
        return _Res(row=SimpleNamespace(organization_id=_ORG))


def _route_sessions(blocks: list, log: list):
    """A ``_tenant_session`` stand-in that numbers each block and records the
    organization that the route binds."""

    @asynccontextmanager
    async def _ts(org=None):
        blocks.append(org)
        yield _RouteDb(len(blocks) - 1, log)
    return _ts


def _record_steps(monkeypatch, calls: list, *, gone=(0,), stored: int = 10,
                  fail_chunk: bool = False, tids: list | None = None) -> None:
    """Replace each step of ``email_ingestion/storage.py`` with a recorder.
    Each entry is ``(block, step, the mailbox lock is held)``. A chunk that
    removes mail returns the thread ``t-<block>``. ``tids`` gets the threads
    that the last block hands to each orphan delete."""
    left = list(gone)

    def _note(db, step: str, aid: str) -> None:
        calls.append((db.block, step, sched.sync_busy(aid)))

    async def advance(db, aid, before):
        _note(db, "advance_import_since", aid)

    async def chunk(db, aid, before, *, chunk):
        _note(db, "remove_older_chunk", aid)
        if fail_chunk:
            raise RuntimeError("the chunk failed")
        n = left.pop(0) if left else 0
        return storage.RemovedChunk(
            removed=n, thread_ids=frozenset({f"t-{db.block}"} if n else ()))

    async def thread_status(db, aid, thread_ids):
        _note(db, "delete_empty_thread_status", aid)
        if tids is not None:
            tids.append(("status", sorted(thread_ids)))
        return 0

    async def ai_drafts(db, aid, thread_ids):
        _note(db, "delete_orphan_ai_drafts", aid)
        if tids is not None:
            tids.append(("ai_drafts", sorted(thread_ids)))
        return 0

    async def measure(db, aid):
        _note(db, "measure_stored_bytes", aid)
        return stored

    async def end_phase(db, aid, value):
        _note(db, "end_limit_phase", aid)
        return False

    for name, fn in (("advance_import_since", advance),
                     ("remove_older_chunk", chunk),
                     ("delete_empty_thread_status", thread_status),
                     ("delete_orphan_ai_drafts", ai_drafts),
                     ("measure_stored_bytes", measure),
                     ("end_limit_phase", end_phase)):
        monkeypatch.setattr(storage, name, fn)


def _no_lock_left() -> bool:
    return sched._sync_locks == {} and sched._sync_lock_users == {}


#: The id of a mailbox in the hermetic route tests. A route answers 404 for
#: an id that is not a UUID (review round 1), so the tests use a real one.
_AID = "6f1c2d3e-4a5b-4c6d-8e9f-0a1b2c3d4e5f"


async def test_the_first_block_under_the_lock_moves_the_floor(monkeypatch) -> None:
    """R7 fence ``email-storage-g3-lock`` (G3). The ownership read runs with
    no lock. Then every step runs under the mailbox lock, and the first block
    moves ``import_since`` and does nothing else, before the first delete.
    The last block hands the threads of every chunk to both orphan deletes
    (review round 1, ``email-storage-rr1-orphans``)."""
    calls: list = []
    blocks: list = []
    log: list = []
    tids: list = []
    monkeypatch.setattr(storage_routes, "_tenant_session",
                        _route_sessions(blocks, log))
    monkeypatch.setattr(storage, "REMOVE_CHUNK", 2)
    _record_steps(monkeypatch, calls, gone=[2, 2, 1], tids=tids)
    done = await storage_routes.remove_older_mail(
        _AID.upper(), storage_routes.RemoveOlderRequest(before="2026-01-01"),
        user=_me())
    assert done.removed == 5
    assert [(b, s) for b, s, _ in calls] == [
        (1, "advance_import_since"),
        (2, "remove_older_chunk"), (3, "remove_older_chunk"),
        (4, "remove_older_chunk"),
        (5, "delete_empty_thread_status"), (5, "delete_orphan_ai_drafts"),
        (5, "measure_stored_bytes"), (5, "end_limit_phase"),
    ], "the floor did not move in the first block, before any delete"
    assert all(held for *_, held in calls), "a step ran without the lock"
    assert blocks == [None] + [_ORG] * 5
    assert [b for b, _ in log] == [0], "the ownership read is not block 0"
    assert "user_id = :uid" in log[0][1]
    assert tids == [("status", ["t-2", "t-3", "t-4"]),
                    ("ai_drafts", ["t-2", "t-3", "t-4"])], (
        "the last block did not get the threads of each chunk")
    assert _no_lock_left(), "the removal kept the mailbox lock"


async def test_a_removal_answers_409_while_a_sync_holds_the_mailbox(
    monkeypatch,
) -> None:
    """R7 fences ``email-storage-g3-lock`` (G3) and
    ``email-storage-rr1-lock-key`` (review round 1). A sync holds the
    mailbox for longer than the wait, so the removal answers 409 and writes
    nothing. It opens no block after the ownership read. The manual sync
    takes the id from the request, so here the sync names the mailbox in
    upper case with no hyphens, and the removal names it in canonical form.
    Both take one lock."""
    started, release = asyncio.Event(), asyncio.Event()

    async def _cycle(account_id, **_kw):
        started.set()
        await release.wait()
        return {"synced": 0, "history_id": None}

    calls: list = []
    blocks: list = []
    bare = _AID.replace("-", "").upper()
    monkeypatch.setattr(sched, "_sync_cycle", _cycle)
    monkeypatch.setattr(storage_routes, "REMOVAL_LOCK_WAIT_S", 0.05)
    monkeypatch.setattr(storage_routes, "_tenant_session",
                        _route_sessions(blocks, []))
    _record_steps(monkeypatch, calls)
    sync = asyncio.create_task(sched._sync_account(bare, organization_id=_ORG))
    await started.wait()
    try:
        with pytest.raises(HTTPException) as err:
            await storage_routes.remove_older_mail(
                _AID, storage_routes.RemoveOlderRequest(before="2026-01-01"),
                user=_me())
        assert sched.sync_busy(bare), "the sync lost its lock"
    finally:
        release.set()
        await sync
    assert err.value.status_code == 409
    assert err.value.detail == storage_routes.REMOVAL_BUSY_DETAIL
    assert calls == [], "the removal wrote while a sync held the mailbox"
    assert blocks == [None], "the removal opened a block after the read"
    assert _no_lock_left()


def test_the_lock_key_is_the_canonical_uuid() -> None:
    """R7 fence ``email-storage-rr1-lock-key`` (review round 1). Each form
    of one UUID gives one key. An id that is not a UUID keeps its text in
    lower case, and the key never raises."""
    forms = (_AID, _AID.upper(), _AID.replace("-", ""),
             _AID.replace("-", "").upper(), "{" + _AID + "}", f"  {_AID}  ")
    assert {sched._lock_key(f) for f in forms} == {_AID}
    assert sched._lock_key(" ACC-1 ") == "acc-1"
    assert sched._lock_key("") == ""
    assert sched._lock_key("not a uuid at all") == "not a uuid at all"


@pytest.mark.parametrize("bad", ["acc-1", "not-a-uuid", "1234", _AID + "0"])
async def test_an_id_that_is_not_a_uuid_answers_404_before_any_block(
    monkeypatch, bad,
) -> None:
    """R7 fence ``email-storage-rr1-lock-key`` (review round 1). Both
    routes answer 404 for an id that is not a UUID, and open no block, so a
    bad id never reaches Postgres as a 500. The removal takes no lock."""
    calls: list = []
    blocks: list = []
    monkeypatch.setattr(storage_routes, "_tenant_session",
                        _route_sessions(blocks, []))
    _record_steps(monkeypatch, calls)
    with pytest.raises(HTTPException) as gone:
        await storage_routes.remove_older_mail(
            bad, storage_routes.RemoveOlderRequest(before="2026-01-01"),
            user=_me())
    with pytest.raises(HTTPException) as seen:
        await storage_routes.preview_older_mail(bad, before="2026-01-01",
                                                user=_me())
    assert gone.value.status_code == seen.value.status_code == 404
    assert blocks == [] and calls == []
    assert _no_lock_left()


async def test_a_removal_runs_when_the_sync_ends_inside_the_wait(
    monkeypatch,
) -> None:
    """G3. The removal waits for the lock, and it runs when the sync ends
    inside the wait. A sync that tries to start during the removal skips."""
    started, release = asyncio.Event(), asyncio.Event()

    async def _cycle(account_id, **_kw):
        started.set()
        await release.wait()
        return {"synced": 0, "history_id": None}

    calls: list = []
    skipped: list = []
    monkeypatch.setattr(sched, "_sync_cycle", _cycle)
    monkeypatch.setattr(storage_routes, "REMOVAL_LOCK_WAIT_S", 5.0)
    monkeypatch.setattr(storage_routes, "_tenant_session",
                        _route_sessions([], []))
    _record_steps(monkeypatch, calls)

    async def advance(db, aid, before):
        calls.append((db.block, "advance_import_since", sched.sync_busy(aid)))
        skipped.append(await sched._sync_account(
            _AID.upper(), organization_id=_ORG, if_busy="skip"))

    monkeypatch.setattr(storage, "advance_import_since", advance)
    sync = asyncio.create_task(sched._sync_account(_AID, organization_id=_ORG))
    await started.wait()
    removal = asyncio.create_task(storage_routes.remove_older_mail(
        _AID, storage_routes.RemoveOlderRequest(before="2026-01-01"),
        user=_me()))
    await asyncio.sleep(0.05)
    assert calls == [], "the removal ran while the sync held the mailbox"
    release.set()
    await sync
    done = await removal
    assert done.removed == 0
    assert calls[0][1] == "advance_import_since"
    assert skipped == [sched.SYNC_SKIPPED_BUSY], (
        "a sync ran during the removal")
    assert _no_lock_left()


async def test_a_failed_removal_releases_the_lock(monkeypatch) -> None:
    """G3. The lock is released on every exit, a failure included."""
    calls: list = []
    monkeypatch.setattr(storage_routes, "_tenant_session",
                        _route_sessions([], []))
    _record_steps(monkeypatch, calls, fail_chunk=True)
    with pytest.raises(RuntimeError):
        await storage_routes.remove_older_mail(
            _AID, storage_routes.RemoveOlderRequest(before="2026-01-01"),
            user=_me())
    assert [s for _, s, _ in calls] == ["advance_import_since",
                                        "remove_older_chunk"]
    assert _no_lock_left()


def _call_name(node: ast.AST) -> str:
    if not isinstance(node, ast.Call):
        return ""
    return getattr(node.func, "id", getattr(node.func, "attr", ""))


def _lock_waits_inside_a_block(source: str) -> list[int]:
    """The line of each ``hold_mailbox`` call that runs while a session block
    is open: in the body of the block, or as a later item of the same
    ``async with``."""
    hits: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.AsyncWith):
            continue
        items = [item.context_expr for item in node.items]
        if not any(_call_name(e).endswith("tenant_session") for e in items):
            continue
        hits += [n.lineno for part in [*items, *node.body]
                 for n in ast.walk(part) if _call_name(n) == "hold_mailbox"]
    return sorted(set(hits))


def test_the_removal_waits_for_the_lock_with_no_block_open() -> None:
    """G3. The wait must not hold a pool slot: the route calls
    ``hold_mailbox`` outside each session block, and the helper opens no
    session itself."""
    source = _ROUTE_STORAGE.read_text(encoding="utf-8")
    assert "hold_mailbox(" in source
    assert _lock_waits_inside_a_block(source) == []
    helper = inspect.getsource(sched.hold_mailbox)
    for opener in ("tenant_session", "get_db", "get_session_factory"):
        assert opener not in helper, f"hold_mailbox opens a session ({opener})"


def test_the_lock_block_check_can_fail() -> None:
    planted = (
        "async def f(a):\n"
        "    async with _tenant_session() as db:\n"
        "        async with hold_mailbox(a, wait_secs=5):\n"
        "            pass\n"
        "    async with _tenant_session(o) as db, hold_mailbox(a, wait_secs=5):\n"
        "        pass\n"
    )
    assert _lock_waits_inside_a_block(planted) == [3, 5]


# ── 9. No provider method is reachable from a route (hermetic) ─────────────

_SCHEDULER = _REPO / "apps/services/email_ingestion/email_ingestion/scheduler.py"
_CORE = _REPO / "apps/services/gateway/gateway/routes/email/core.py"
_BASE_PROVIDER = (
    _REPO / "apps/services/email_ingestion/email_ingestion/providers/base.py")

#: The modules that the walk reads. A name that one of them defines is
#: followed into its body. Any other name is a leaf.
_WALKED = (_ROUTE_STORAGE, _INGEST_STORAGE, _SCHEDULER, _CORE)


def _provider_methods() -> frozenset[str]:
    """Each method of ``BaseEmailProvider``, read from its source, so a new
    provider method joins the fence with no edit here."""
    tree = ast.parse(_BASE_PROVIDER.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "BaseEmailProvider":
            return frozenset(
                n.name for n in node.body
                if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
                and not n.name.startswith("__"))
    raise AssertionError("BaseEmailProvider is gone from providers/base.py")


def _defs(sources: list[str]) -> dict[str, list[ast.AST]]:
    found: dict[str, list[ast.AST]] = {}
    for source in sources:
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                found.setdefault(node.name, []).append(node)
    return found


def _names_in(fn: ast.AST) -> set[str]:
    """Each name that a function body reads or calls. Its docstring does not
    count, so a function can say what it must not do."""
    names: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.alias):
            names.add(node.asname or node.name.rsplit(".", 1)[-1])
    return names


def reachable(sources: list[str], roots: tuple[str, ...]) -> set[str]:
    """Each name reachable from ``roots`` through the functions that
    ``sources`` define. The walk goes by name, so it is wide on purpose: a
    name that two modules define is followed into both."""
    defs = _defs(sources)
    seen: set[str] = set()
    todo = list(roots)
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        for fn in defs.get(name, []):
            todo.extend(_names_in(fn) - seen)
    return seen


_FORBIDDEN = _PROVIDER_NAMES | _provider_methods()


def test_no_provider_method_is_reachable_from_a_route() -> None:
    """R7 fence ``email-storage-no-provider-reach`` (item 13, D-EM-14). The
    walk starts at both routes, and it follows the steps of
    ``email_ingestion/storage.py``, the lock of ``scheduler.py`` and the
    owner check of ``core.py``. No provider method and no provider builder
    is on the way."""
    sources = [p.read_text(encoding="utf-8") for p in _WALKED]
    reached = reachable(sources, ("remove_older_mail", "preview_older_mail"))
    # The walk is not vacuous: it reaches the lock, the steps and the check.
    assert {"hold_mailbox", "_leave_sync_lock", "remove_older_chunk",
            "end_limit_phase", "delete_orphan_ai_drafts",
            "_assert_account_owner"} <= reached
    assert reached & _FORBIDDEN == set(), sorted(reached & _FORBIDDEN)


def test_the_reach_fence_can_fail() -> None:
    """The companion: a provider call two calls deep is found."""
    planted = (
        "async def remove_older_mail(a):\n"
        "    await step(a)\n"
        "async def step(a):\n"
        "    p = make(a)\n"
        "    await p.trash_message(a)\n"
    )
    assert "trash_message" in reachable([planted], ("remove_older_mail",)) & _FORBIDDEN
    assert {"send_message", "modify_message", "move_to_folder",
            "build_provider", "provider_session"} <= _FORBIDDEN


# ── 10. The gaps of the port, on a real database ────────────────────────────


def _ai_draft(admin, *, account_id: str, org: str, thread_id: str) -> None:
    with admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_ai_drafts (account_id, thread_id, draft_text, "
            "organization_id) VALUES (CAST(:a AS uuid), :t, 'a draft', "
            "CAST(:o AS uuid))"), {"a": account_id, "t": thread_id, "o": org})


def _thread_status(admin, *, account_id: str, org: str, thread_id: str) -> None:
    with admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_thread_status (account_id, thread_id, status, "
            "organization_id) VALUES (CAST(:a AS uuid), :t, 'FYI', "
            "CAST(:o AS uuid))"), {"a": account_id, "t": thread_id, "o": org})


def _column(admin, sql: str, **params) -> list:
    with admin.connect() as c:
        return sorted(c.execute(text(sql), params).scalars())


def _mailbox_state(admin, account_id: str) -> dict:
    """Everything of one mailbox that a removal could change."""
    a = {"a": account_id}
    where = "WHERE account_id = CAST(:a AS uuid)"
    return {
        "messages": _column(admin, f"SELECT id::text FROM email_messages {where}", **a),
        "executed": _column(admin, "SELECT message_id::text FROM "
                            f"email_executed_rules {where}", **a),
        "threads": _column(admin, "SELECT thread_id FROM "
                           f"email_thread_status {where}", **a),
        "ai_drafts": _column(admin, "SELECT thread_id FROM "
                             f"email_ai_drafts {where}", **a),
        "account": tuple(_one(admin, "SELECT import_since, import_phase, "
                              "stored_bytes, stored_bytes_at, updated_at "
                              "FROM email_accounts WHERE id = CAST(:a AS uuid)",
                              **a)),
    }


@_DB_GATE
class TestTheGapsOnARealDatabase:

    async def test_the_removal_keeps_each_draft(
        self, promoted, app_engine,  # noqa: F811
    ):
        """R7 fence ``email-storage-g1-drafts`` (G1). An old message in the
        folder ``drafts`` stays, the preview does not count it, and its
        thread keeps its rows."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"g1-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        now = _now()
        before = now - timedelta(days=30)
        old_inbox = _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                              received_at=now - timedelta(days=40), body="old",
                              thread_id="t-gone")
        drafts = [_seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                            received_at=now - timedelta(days=50), body="unsent",
                            thread_id="t-draft", folder=folder)
                  for folder in ("drafts", "Drafts", "draft")]
        _thread_status(p.admin_engine, account_id=x, org=p.org_b,
                       thread_id="t-draft")
        _ai_draft(p.admin_engine, account_id=x, org=p.org_b, thread_id="t-draft")
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                preview = await storage_routes.preview_older_mail(
                    x, before=before.isoformat(), user=me)
                done = await storage_routes.remove_older_mail(
                    x, storage_routes.RemoveOlderRequest(before=before.isoformat()),
                    user=me)
            assert preview.messages == 1, "the preview counted a draft"
            assert done.removed == 1
            left = _column(p.admin_engine, "SELECT id::text FROM email_messages "
                           "WHERE account_id = CAST(:a AS uuid)", a=x)
            assert left == sorted(drafts), "the removal took a draft"
            assert old_inbox not in left
            state = _mailbox_state(p.admin_engine, x)
            assert state["threads"] == ["t-draft"]
            assert state["ai_drafts"] == ["t-draft"]
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    @pytest.mark.parametrize("full", [True, False], ids=["at_limit", "under"])
    async def test_hydrate_at_the_limit_returns_the_body_and_writes_none(
        self, promoted, app_engine, monkeypatch, full,  # noqa: F811
    ):
        """R7 fence ``email-storage-g2-hydrate`` (G2, Q4). The reply drafter
        and the follow-up path call ``hydrate_message_body``. At the limit
        it returns the body and writes none. Under the limit it stores the
        body as before. The meter of the account row decides."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"g2-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        _set(p.admin_engine, x, stored_bytes=5000)
        mid = _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                        received_at=_now(), pid="pm-hydrate")
        monkeypatch.setattr(storage, "storage_limit_bytes",
                            lambda: 5000 if full else 5001)
        provider = _Offers([])

        async def _for_message(db, message_id, user_email):
            assert user_email == owner
            return provider, "pm-hydrate", x, _Store()

        monkeypatch.setattr(core, "_provider_for_message", _for_message)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)), tenant_session(p.org_b) as db:
                body = await core.hydrate_message_body(db, mid, owner)
            assert body == "the body of pm-hydrate"
            assert provider.bodies == ["pm-hydrate"]
            stored = _scalar(p.admin_engine, "SELECT body_text FROM "
                             "email_messages WHERE id = CAST(:m AS uuid)", m=mid)
            if full:
                assert stored is None, "hydrate stored a body at the limit (G2)"
            else:
                assert stored == "the body of pm-hydrate"
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    @pytest.mark.parametrize("under", [True, False], ids=["under", "still_full"])
    async def test_a_removal_under_the_limit_ends_the_limit_phase(
        self, promoted, app_engine, monkeypatch, under,  # noqa: F811
    ):
        """R7 fence ``email-storage-g4-phase`` (G4). The last block writes
        ``import_phase = 'done'`` when the phase was ``limit`` and the new
        meter is under the limit. A meter still at the limit keeps
        ``limit``, so the notice of EM-T6e stays."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"g4-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        now = _now()
        _set(p.admin_engine, x, import_phase="limit", initial_sync_done=True,
             import_since=now - timedelta(days=90))
        for days in (40, 50, 60):
            _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                      received_at=now - timedelta(days=days),
                      body=_random_b64(3000))
        _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                  received_at=now - timedelta(days=1), body="new")
        # Under: about 9,000 bytes go, and a few hundred stay.
        monkeypatch.setattr(storage, "storage_limit_bytes",
                            lambda: 4000 if under else 1)
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                before_meter = await _measure(x, p.org_b)
                done = await storage_routes.remove_older_mail(
                    x, storage_routes.RemoveOlderRequest(
                        before=(now - timedelta(days=30)).isoformat()), user=me)
            assert before_meter >= 9000 and done.removed == 3
            phase, done_flag = _one(p.admin_engine, "SELECT import_phase, "
                                    "initial_sync_done FROM email_accounts "
                                    "WHERE id = CAST(:a AS uuid)", a=x)
            if under:
                assert done.stored_bytes < 4000
                assert phase == "done", "the limit phase stayed under the limit"
            else:
                assert phase == "limit", "the phase ended at the limit"
            assert done_flag is True
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    async def test_the_removal_deletes_the_orphan_ai_drafts_and_no_memory(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """R7 fence ``email-storage-g5-ai-drafts`` (G5, item 11). A draft of
        the AI whose thread has no message left goes. A draft of a thread
        with a message left stays. The Mem0 memories stay, and a patched
        Mem0 client gets no call."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"g5-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        now = _now()
        _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                  received_at=now - timedelta(days=40), body="old",
                  thread_id="t-old")
        _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                  received_at=now - timedelta(days=45), body="old",
                  thread_id="t-mixed")
        _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                  received_at=now - timedelta(days=2), body="new",
                  thread_id="t-mixed")
        for thread in ("t-old", "t-mixed"):
            _ai_draft(p.admin_engine, account_id=x, org=p.org_b, thread_id=thread)
        mem0_calls: list = []

        class _Mem0:
            def __getattr__(self, name):
                def _call(*a, **k):
                    mem0_calls.append(name)
                    raise AssertionError(f"the removal called Mem0 ({name})")
                return _call

        import acb_memory.mem0_client as mem0_client
        from gateway.routes.email import memory_purge

        monkeypatch.setattr(mem0_client, "get_memory_client",
                            lambda *a, **k: mem0_calls.append("get") or _Mem0())
        monkeypatch.setattr(memory_purge, "schedule_mailbox_memory_purge",
                            lambda *a, **k: mem0_calls.append("purge"))
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                done = await storage_routes.remove_older_mail(
                    x, storage_routes.RemoveOlderRequest(
                        before=(now - timedelta(days=30)).isoformat()), user=me)
            assert done.removed == 2
            assert _mailbox_state(p.admin_engine, x)["ai_drafts"] == ["t-mixed"]
            assert mem0_calls == [], "the removal reached Mem0"
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    async def test_a_removal_in_one_mailbox_leaves_the_other_unchanged(
        self, promoted, app_engine,  # noqa: F811
    ):
        """R7 fence ``email-storage-multi-inbox``. Member M has mailboxes A
        and B with the same kind of mail. A removal in A leaves each row of
        B as it was: messages, rule history, thread statuses, drafts of the
        AI, the floor, the phase and the meter."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"mi-{uuid.uuid4().hex[:6]}@em-t6c.test"
        a = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        b = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        now = _now()
        for box in (a, b):
            _set(p.admin_engine, box, import_phase="limit",
                 import_since=now - timedelta(days=90), initial_sync_done=True)
            old = _seed_msg(p.admin_engine, account_id=box, org=p.org_b,
                            received_at=now - timedelta(days=40),
                            body=_random_b64(1000), thread_id="t-shared")
            _seed_msg(p.admin_engine, account_id=box, org=p.org_b,
                      received_at=now - timedelta(days=1), body="new",
                      thread_id="t-new")
            with p.admin_engine.begin() as c:
                c.execute(text(
                    "INSERT INTO email_executed_rules (account_id, message_id, "
                    "organization_id) VALUES (CAST(:a AS uuid), "
                    "CAST(:m AS uuid), CAST(:o AS uuid))"),
                    {"a": box, "m": old, "o": p.org_b})
            _thread_status(p.admin_engine, account_id=box, org=p.org_b,
                           thread_id="t-shared")
            _ai_draft(p.admin_engine, account_id=box, org=p.org_b,
                      thread_id="t-shared")
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                await _measure(a, p.org_b)
                await _measure(b, p.org_b)
                b_before = _mailbox_state(p.admin_engine, b)
                done = await storage_routes.remove_older_mail(
                    a, storage_routes.RemoveOlderRequest(
                        before=(now - timedelta(days=30)).isoformat()), user=me)
            assert done.removed == 1
            a_after = _mailbox_state(p.admin_engine, a)
            assert a_after["threads"] == [] and a_after["ai_drafts"] == []
            assert a_after["account"][1] == "done"
            assert _mailbox_state(p.admin_engine, b) == b_before, (
                "a removal in mailbox A changed mailbox B")
            assert len(b_before["messages"]) == 2 and b_before["account"][1] == "limit"
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [a, b])


# ── 11. Review round 1, on a real database ──────────────────────────────────


class _OlderPages:
    """A provider for "Load older". It records each call, and it offers one
    page of mail that is newer than the ceiling."""

    def __init__(self, mail) -> None:
        self.mail = list(mail)
        self.calls: list[str] = []

    async def authenticate(self) -> bool:
        self.calls.append("authenticate")
        return True

    async def list_folders(self):
        self.calls.append("list_folders")
        return []

    async def list_messages(self, *, folder, max_results, page_token,
                            canonical_override):
        self.calls.append("list_messages")
        return list(self.mail), None

    def credentials_dirty(self) -> bool:
        return False


def _orphans(admin, account_id: str) -> dict:
    """The thread statuses and the drafts of the AI of one mailbox."""
    state = _mailbox_state(admin, account_id)
    return {"threads": state["threads"], "ai_drafts": state["ai_drafts"]}


@_DB_GATE
class TestReviewRoundOneOnARealDatabase:

    @pytest.mark.parametrize("full", [True, False], ids=["at_limit", "under"])
    async def test_load_older_at_the_limit_writes_nothing_and_calls_no_provider(
        self, promoted, app_engine, monkeypatch, full,  # noqa: F811
    ):
        """R7 fence ``email-storage-rr1-load-older`` (review round 1, P1).
        ``POST /email/accounts/{id}/backfill`` reads the meter with the owner
        predicate. At the limit it writes no row, builds no provider and
        answers ``exhausted``, so the list stops its paging and shows no
        error. Under the limit it writes the page as before."""
        from acb_llm import key_store
        from gateway.routes.email.transport import folders

        _assert_non_priv(app_engine)
        p = promoted
        owner = f"lo-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        _set(p.admin_engine, x, stored_bytes=5000)
        now = _now()
        tag = uuid.uuid4().hex[:6]
        pager = _OlderPages([_msg(f"lo-{tag}-{d}", now - timedelta(days=d))
                             for d in (20, 30)])
        built: list[str] = []

        def _build(name, creds):
            built.append(name)
            return pager

        monkeypatch.setattr(storage, "storage_limit_bytes",
                            lambda: 5000 if full else 5001)
        monkeypatch.setattr(folders, "_instantiate_provider", _build)
        monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                res = await folders.backfill_folder(
                    x, folders.BackfillRequest(folder="inbox"), user=me)
            rows = _scalar(p.admin_engine, "SELECT count(*) FROM email_messages "
                           "WHERE account_id = CAST(:a AS uuid)", a=x)
            if full:
                assert res == {"synced": 0, "next_page_token": None,
                               "exhausted": True}
                assert rows == 0, "Load older wrote mail at the limit"
                assert built == [] and pager.calls == [], (
                    "Load older reached the provider at the limit")
            else:
                assert res == {"synced": 2, "next_page_token": None,
                               "exhausted": True}
                assert rows == 2, "Load older under the limit wrote no mail"
                assert built == ["microsoft"]
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    @pytest.mark.parametrize("kind", ["before_em_t6", "in_setup"])
    async def test_a_removal_closes_the_setup_of_a_mailbox_from_before_em_t6(
        self, promoted, app_engine, kind,  # noqa: F811
    ):
        """R7 fence ``email-storage-rr1-onboarding`` (review round 1, P2). A
        mailbox from before EM-T6 has no ``import_since`` and no
        ``onboarding_done_at``. The removal gives it its first
        ``import_since``, and ``onboarding.ts`` would then open the rules
        step. So the same UPDATE writes ``onboarding_done_at``. A mailbox in
        its guided setup already has ``import_since``, and it keeps
        ``onboarding_done_at`` NULL."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"ob-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        now = _now()
        before = now - timedelta(days=30)
        cols: dict = {"initial_sync_done": True}
        if kind == "in_setup":
            cols["import_since"] = now - timedelta(days=90)
        _set(p.admin_engine, x, **cols)
        _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                  received_at=now - timedelta(days=40), body="old")
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                done = await storage_routes.remove_older_mail(
                    x, storage_routes.RemoveOlderRequest(before=before.isoformat()),
                    user=me)
            since, closed = _one(p.admin_engine, "SELECT import_since, "
                                 "onboarding_done_at FROM email_accounts "
                                 "WHERE id = CAST(:a AS uuid)", a=x)
            assert done.removed == 1 and since == before
            if kind == "before_em_t6":
                assert closed is not None, (
                    "the removal opened the guided setup of an old mailbox")
            else:
                assert closed is None, "the removal closed a running setup"
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    @pytest.mark.parametrize("gap", [True, False], ids=["gap_left", "no_gap"])
    async def test_the_limit_phase_ends_only_when_no_gap_is_left(
        self, promoted, app_engine, monkeypatch, gap,  # noqa: F811
    ):
        """R7 fence ``email-storage-rr1-gap`` (review round 1, P2). The
        import stopped at ``import_reached_at``. A removal with ``before``
        older than that point leaves a gap between the new floor and the
        point, so the phase stays ``limit``. A ``before`` newer than the
        point leaves no gap, and the phase ends. The meter is under the
        limit in both cases."""
        _assert_non_priv(app_engine)
        p = promoted
        owner = f"gp-{uuid.uuid4().hex[:6]}@em-t6c.test"
        x = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        now = _now()
        _set(p.admin_engine, x, import_phase="limit", initial_sync_done=True,
             import_since=now - timedelta(days=90),
             import_reached_at=now - timedelta(days=45))
        for days in (40, 44, 70):
            _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                      received_at=now - timedelta(days=days), body="mail")
        before = now - timedelta(days=60 if gap else 30)
        monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 10**9)
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                done = await storage_routes.remove_older_mail(
                    x, storage_routes.RemoveOlderRequest(before=before.isoformat()),
                    user=me)
            phase = _scalar(p.admin_engine, "SELECT import_phase FROM "
                            "email_accounts WHERE id = CAST(:a AS uuid)", a=x)
            assert done.stored_bytes is not None and done.stored_bytes < 10**9
            if gap:
                assert done.removed == 1
                assert phase == "limit", "the phase ended with a gap left"
            else:
                assert done.removed == 3
                assert phase == "done", "the phase stayed with no gap left"
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    async def test_the_orphan_deletes_touch_only_the_threads_of_this_removal(
        self, promoted, app_engine,  # noqa: F811
    ):
        """R7 fence ``email-storage-rr1-orphans`` (review round 1). The
        removal in mailbox A of member M empties the thread ``t-gone``, and
        its status and draft of the AI go. Three orphan rows of other causes
        stay: (a) a row of A for a thread that the removal did not touch,
        like the draft of a reply from A to mail of another mailbox, (b) a
        row of mailbox B of M for ``t-gone``, and (c) a row of a colleague's
        mailbox in the same organization for ``t-gone``. Without the
        binding to the mailbox, (b) and (c) go. Without the binding to the
        threads of the removal, (a) goes."""
        _assert_non_priv(app_engine)
        p = promoted
        tag = uuid.uuid4().hex[:6]
        owner = f"or-{tag}@em-t6c.test"
        a = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        b = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
        c = _seed_account(p.admin_engine, org=p.org_b,
                          owner=f"colleague-{tag}@em-t6c.test")
        now = _now()
        _seed_msg(p.admin_engine, account_id=a, org=p.org_b,
                  received_at=now - timedelta(days=40), body="old",
                  thread_id="t-gone")
        _seed_msg(p.admin_engine, account_id=a, org=p.org_b,
                  received_at=now - timedelta(days=1), body="new",
                  thread_id="t-new")
        rows = ((a, "t-gone"), (a, "t-untouched"), (b, "t-gone"),
                (c, "t-gone"))
        for box, thread in rows:
            _thread_status(p.admin_engine, account_id=box, org=p.org_b,
                           thread_id=thread)
            _ai_draft(p.admin_engine, account_id=box, org=p.org_b,
                      thread_id=thread)
        me = UserContext(email=owner, role=UserRole.EMPLOYEE,
                         organization_id=p.org_b)
        token = bind_tenant(p.org_b)
        try:
            async with tenant_engine_scope(_dsn(p)):
                done = await storage_routes.remove_older_mail(
                    a, storage_routes.RemoveOlderRequest(
                        before=(now - timedelta(days=30)).isoformat()), user=me)
            assert done.removed == 1
            assert _orphans(p.admin_engine, a) == {
                "threads": ["t-untouched"], "ai_drafts": ["t-untouched"]}, (
                "(a) a row of a thread that the removal did not touch went")
            for box, who in ((b, "(b) mailbox B of the member"),
                             (c, "(c) a colleague's mailbox")):
                assert _orphans(p.admin_engine, box) == {
                    "threads": ["t-gone"], "ai_drafts": ["t-gone"]}, (
                    f"{who} lost an orphan row")
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [a, b, c])


# ── 12. EM-T6f: the resume of an import at the limit (hermetic) ─────────────

_REACHED = datetime(2026, 10, 1, tzinfo=UTC)


@pytest.mark.parametrize(("phase", "stored", "reached", "resumes"), [
    ("limit", 10, _REACHED, True),
    ("limit", 0, _REACHED, True),
    ("limit", 899, _REACHED, True),
    ("limit", 900, _REACHED, False),
    ("limit", 999, _REACHED, False),
    ("limit", 1000, _REACHED, False),
    ("limit", 5000, _REACHED, False),
    ("limit", None, _REACHED, False),
    ("limit", 10, None, False),
    ("done", 10, _REACHED, False),
    ("importing", 10, _REACHED, False),
    ("counting", 10, _REACHED, False),
    ("resyncing", 10, _REACHED, False),
    ("awaiting_range", 10, _REACHED, False),
    (None, 10, _REACHED, False),
], ids=["under", "empty", "margin_edge_under", "margin_edge", "just_under",
        "at_limit", "over", "no_meter", "no_point", "done", "importing",
        "counting", "resyncing", "awaiting_range", "no_phase"])
def test_the_resume_rule(monkeypatch, phase, stored, reached, resumes) -> None:
    """R7 fences ``email-storage-t6f-rule`` and ``email-storage-t6f-margin``
    (EM-T6f, review P3a). The import goes on only in the phase ``limit``,
    with a meter, under the limit by the margin, and with a point to go on
    from. At a limit of 1,000 bytes the margin is a tenth, 100 bytes, so 899
    resumes and 900 does not. ``at_limit(None)`` is false, so the null test
    is its own test. Each refused case is otherwise one that resumes."""
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 1000)
    assert storage.resume_margin_bytes() == 100
    assert storage.import_resumes(phase, stored, reached) is resumes


@pytest.mark.parametrize(("limit", "margin"), [
    (2048 * _MB, 2048 * _MB // 100),
    (500 * _MB, 20 * _MB),
    (100 * _MB, 10 * _MB),
    (1000, 100),
], ids=["2_gb", "500_mb", "100_mb", "1000_bytes"])
def test_the_margin_of_a_resume(monkeypatch, limit, margin) -> None:
    """R7 fence ``email-storage-t6f-margin`` (review P3a). The margin is the
    larger of 20 MB and 1% of the limit, and never more than a tenth of the
    limit. At 2 GB it is 20.48 MB."""
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: limit)
    assert storage.RESUME_MARGIN_MIN_BYTES == 20 * _MB
    assert storage.resume_margin_bytes() == margin


class _WriteDb:
    """A session that records each statement. ``rowcount`` is what each
    write reports. ``pause`` yields to the loop inside the write, so two
    callers can meet."""

    def __init__(self, rowcount: int = 1, *, pause: bool = False,
                 fail: bool = False) -> None:
        self.calls: list[tuple[str, dict | None]] = []
        self.rowcount = rowcount
        self.pause = pause
        self.fail = fail

    async def execute(self, stmt, params=None, *_a, **_k):
        self.calls.append((_flat(stmt), params))
        if self.pause:
            await asyncio.sleep(0)
        if self.fail:
            raise RuntimeError("the database went away")
        return SimpleNamespace(rowcount=self.rowcount)


async def test_resume_import_writes_only_when_the_rule_says_yes(monkeypatch) -> None:
    """R7 fence ``email-storage-t6f-rule``. A refused case sends no
    statement. A yes sends the one conditional UPDATE with the meter that it
    judged, and a write that finds no row returns False."""
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 1000)
    refused = [dict(phase="done", stored_bytes=10, reached_at=_REACHED),
               dict(phase="limit", stored_bytes=1000, reached_at=_REACHED),
               dict(phase="limit", stored_bytes=None, reached_at=_REACHED),
               dict(phase="limit", stored_bytes=10, reached_at=None)]
    for kwargs in refused:
        db = _WriteDb()
        assert await storage.resume_import(db, "acc-1", **kwargs) is False
        assert db.calls == [], kwargs
    db = _WriteDb()
    assert await storage.resume_import(db, "acc-1", phase="limit",
                                       stored_bytes=10, reached_at=_REACHED)
    assert db.calls == [(_flat(storage._RESUME_IMPORT),
                         {"aid": "acc-1", "stored": 10})]
    assert await storage.resume_import(_WriteDb(rowcount=0), "acc-1",
                                       phase="limit", stored_bytes=10,
                                       reached_at=_REACHED) is False


def test_the_resume_write_is_conditional_and_keeps_the_point() -> None:
    """R7 fence ``email-storage-t6f-rule``. The UPDATE writes the two columns
    that make ``_run_import`` go on. It keeps ``import_reached_at`` and
    ``import_count``, so the import resumes at the point that it reached and
    not from now. Its ``WHERE`` names the phase and the meter."""
    sql = _flat(storage._RESUME_IMPORT)
    sets, where = sql.split(" WHERE ")
    assert "initial_sync_done = false" in sets
    assert "import_phase = 'importing'" in sets
    assert "import_reached_at" not in sql and "import_count" not in sql
    assert "id = :aid" in where
    assert "import_phase = 'limit'" in where
    assert "stored_bytes = :stored" in where


def _resume_sessions(row, log: list, *, meter):
    """A ``tenant_session`` stand-in that keeps the state of one account
    row. The resume UPDATE changes ``row`` as Postgres would, so the second
    read of phase (a) sees it. ``meter`` is the value that the meter
    returns."""

    @asynccontextmanager
    async def _ts(org=None):
        class _Db:
            async def execute(self, stmt, params=None, *_a, **_k):
                sql = _flat(stmt)
                log.append((sql, params))
                if "SET initial_sync_done = false" in sql:
                    hit = (row.import_phase == "limit"
                           and row.stored_bytes == params["stored"])
                    if hit:
                        row.initial_sync_done = False
                        row.import_phase = "importing"
                    return SimpleNamespace(rowcount=1 if hit else 0)
                if "SET stored_bytes" in sql:
                    return _Res(value=meter)
                return _Res(row=row)

        yield _Db()
    return _ts


class _AskedProvider(_Provider):
    """``_Provider``, and it records the window of each import."""

    def __init__(self, *a, **k) -> None:
        super().__init__(*a, **k)
        self.asked: list[dict] = []

    async def import_batches(self, *, since, until=None, size=100,
                             on_estimate=None):
        self.asked.append({"since": since, "until": until})
        async for batch in super().import_batches(
                since=since, until=until, size=size, on_estimate=on_estimate):
            yield batch


def _limit_row(**over) -> SimpleNamespace:
    base = dict(import_phase="limit", stored_bytes=400,
                import_reached_at=_now() - timedelta(days=10), import_count=70)
    base.update(over)
    return _account_row(**base)


@pytest.mark.parametrize("from_loop", [True, False], ids=["loop", "not_loop"])
async def test_a_loop_cycle_resumes_at_the_point_it_reached(
    core_run, monkeypatch, caplog, from_loop,
) -> None:
    """R7 fence ``email-storage-t6f-resume``, on the core. A loop cycle of a
    mailbox in the phase ``limit`` under the limit writes the resume in
    phase (a) and reads the row again. Its import then asks for
    ``until = import_reached_at`` and starts its count at the count that it
    reached. The log says ``sync.storage_resume``. A cycle that is not the
    loop (the manual sync, the webhook) resumes nothing."""
    row = _limit_row()
    reached = row.import_reached_at
    provider = _AskedProvider([[_msg("r1", reached - timedelta(hours=1)),
                                _msg("r2", reached - timedelta(hours=2))]])
    log: list = []
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
    monkeypatch.setattr(sched, "tenant_session",
                        _resume_sessions(row, log, meter=500))
    with caplog.at_level(logging.INFO, logger=sched.logger.name):
        res = await sched._sync_account("acc-1", organization_id=_ORG,
                                        from_loop=from_loop)
    assert "error" not in res, res
    sqls = [s for s, _ in log]
    lines = [r.getMessage() for r in caplog.records]
    if not from_loop:
        assert provider.asked == [], "a cycle that is not the loop resumed"
        assert not any("SET initial_sync_done = false" in s for s in sqls)
        assert not any("sync.storage_resume" in m for m in lines)
        return
    resume = [i for i, s in enumerate(sqls) if "SET initial_sync_done = false" in s]
    syncing = [i for i, s in enumerate(sqls) if "SET sync_status = 'syncing'" in s]
    assert len(resume) == 1 and syncing and resume[0] < syncing[0], (
        "the resume did not run in phase (a), before the syncing status")
    reads = [i for i, s in enumerate(sqls)
             if s.startswith("SELECT id, provider, credentials_encrypted")]
    assert len(reads) == 2 and reads[0] < resume[0] < reads[1], (
        "phase (a) did not read the row again after the resume")
    assert [a["until"] for a in provider.asked] == [reached], (
        "the import did not go on from import_reached_at")
    counting = [p for s, p in log if "SET import_phase = 'counting'" in s]
    assert counting == [{"id": "acc-1", "count": 70}], (
        "the import did not keep the count that it reached")
    assert any("import_phase = 'done'" in s for s in sqls)
    assert "sync.storage_resume account=acc-1 stored=400 limit=1000" in lines


async def test_a_deep_sync_from_the_loop_resumes_nothing(core_run, monkeypatch) -> None:
    """The resume is for the plain loop cycle only. A deep sync imports to
    the floor with no progress, so it writes no resume."""
    row = _limit_row()
    provider = _AskedProvider([])
    log: list = []
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
    monkeypatch.setattr(sched, "tenant_session",
                        _resume_sessions(row, log, meter=500))
    res = await sched._sync_account("acc-1", organization_id=_ORG,
                                    from_loop=True, deep=True)
    assert "error" not in res, res
    assert not any("SET initial_sync_done = false" in s for s, _ in log)
    assert row.import_phase == "limit" and row.initial_sync_done is True


def _resumable(**over) -> SimpleNamespace:
    base = dict(import_phase="limit", stored_bytes=10, import_reached_at=_REACHED)
    base.update(over)
    return SimpleNamespace(**base)


async def test_one_mailbox_resumes_in_each_gap(monkeypatch) -> None:
    """R7 fence ``email-storage-t6f-pace`` (load). The first mailbox takes
    the turn. A second one in the same gap writes nothing, and it goes on
    once the gap has passed. A refused rule takes no turn."""
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 1000)
    first, second = _WriteDb(), _WriteDb()
    assert await sched._resume_at_storage_limit(first, "a", _resumable())
    taken = sched._storage_resume_at
    assert taken is not None
    assert not await sched._resume_at_storage_limit(second, "b", _resumable())
    assert second.calls == [], "a second mailbox resumed inside the gap"
    assert not await sched._resume_at_storage_limit(
        _WriteDb(), "c", _resumable(import_phase="done"))
    assert sched._storage_resume_at == taken, "a refused rule took the turn"
    monkeypatch.setattr(sched, "_storage_resume_at",
                        taken - sched.STORAGE_RESUME_GAP_SECS - 1)
    assert await sched._resume_at_storage_limit(second, "b", _resumable())
    assert len(second.calls) == 1


async def test_a_write_that_finds_no_row_gives_the_turn_back(monkeypatch) -> None:
    """R7 fence ``email-storage-t6f-pace``. A conditional write that finds no
    row, or that raises, takes no turn. So the next mailbox does not wait a
    gap for a resume that did not happen."""
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 1000)
    assert not await sched._resume_at_storage_limit(
        _WriteDb(rowcount=0), "a", _resumable())
    assert sched._storage_resume_at is None
    with pytest.raises(RuntimeError):
        await sched._resume_at_storage_limit(_WriteDb(fail=True), "a",
                                             _resumable())
    assert sched._storage_resume_at is None
    assert await sched._resume_at_storage_limit(_WriteDb(), "b", _resumable())


async def test_two_loops_at_once_take_one_turn(monkeypatch) -> None:
    """R7 fence ``email-storage-t6f-pace``. After a release, each loop runs
    its first cycle at the same time. Each write yields to the loop, and
    still only one of two mailboxes resumes."""
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 1000)
    a, b = _WriteDb(pause=True), _WriteDb(pause=True)
    got = await asyncio.gather(
        sched._resume_at_storage_limit(a, "a", _resumable()),
        sched._resume_at_storage_limit(b, "b", _resumable()))
    assert sorted(got) == [False, True]
    assert len(a.calls) + len(b.calls) == 1


# ── 13. EM-T6f, on a real database ──────────────────────────────────────────


class _AskedOffers(_Offers):
    """``_Offers``, and it records the window of each import and each
    message that the import gave."""

    def __init__(self, *a, **k) -> None:
        super().__init__(*a, **k)
        self.asked: list[tuple] = []
        self.given: list[EmailMessage] = []

    async def import_batches(self, *, since, until=None, size=100,
                             on_estimate=None):
        self.asked.append((since, until))
        async for batch in super().import_batches(
                since=since, until=until, size=size, on_estimate=on_estimate):
            self.given.extend(batch)
            yield batch


def _import_state(admin, account_id: str) -> dict:
    row = _one(admin, "SELECT import_phase, initial_sync_done, import_count, "
               "import_reached_at, stored_bytes FROM email_accounts "
               "WHERE id = CAST(:a AS uuid)", a=account_id)
    return dict(row._mapping)


def _stopped_mailbox(admin, *, org: str, owner: str, now: datetime,
                     reached: datetime, count: int = 3) -> str:
    """A mailbox whose first import stopped at the limit at ``reached``. It
    holds ``count`` messages at or newer than that point, as the import left
    them."""
    x = _seed_account(admin, org=org, owner=owner)
    _set(admin, x, import_since=now - timedelta(days=30), initial_sync_done=True,
         import_phase="limit", import_reached_at=reached, import_count=count,
         last_synced_at=now - timedelta(minutes=5))
    for k in range(count):
        _seed_msg(admin, account_id=x, org=org,
                  received_at=reached + timedelta(hours=k), body="kept",
                  pid=f"pm-kept-{x[:8]}-{k}")
    return x


def _loop_env(monkeypatch, provider) -> None:
    from acb_llm import key_store

    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)


@_DB_GATE
class TestTheResumeOnARealDatabase:

    async def test_a_stopped_import_under_the_limit_goes_on_from_its_point(
        self, promoted, app_engine, monkeypatch, caplog,  # noqa: F811
    ):
        """R7 fence ``email-storage-t6f-resume`` (EM-T6f, acceptance 1). A
        loop cycle of a mailbox in the phase ``limit`` under the limit
        resumes its import. The import asks for ``until`` at
        ``import_reached_at``, and it gives no message newer than that
        point. It writes the older mail, adds to the count that it reached,
        and ends ``done``. The mail that the first import wrote is not
        written again."""
        _assert_non_priv(app_engine)
        p = promoted
        now = _now()
        reached = now - timedelta(days=10)
        x = _stopped_mailbox(p.admin_engine, org=p.org_b,
                             owner=f"t6f-{uuid.uuid4().hex[:6]}@em-t6f.test",
                             now=now, reached=reached)
        tag = uuid.uuid4().hex[:6]
        older = [_msg(f"old-{tag}-{k}", reached - timedelta(days=k + 1))
                 for k in range(6)]
        # Newer than the point. The point itself is read again by design
        # (the upsert makes that overlap harmless), so none sits on it.
        newer = [_msg(f"new-{tag}-{k}", reached + timedelta(hours=k + 1))
                 for k in range(3)]
        provider = _AskedOffers([*older, *newer])
        _loop_env(monkeypatch, provider)
        token = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                stored = await _measure(x, p.org_b)
                monkeypatch.setattr(storage, "storage_limit_bytes",
                                    lambda: stored + 10 * _MB)
                with caplog.at_level(logging.INFO, logger=sched.logger.name):
                    res = await sched._sync_account(
                        x, organization_id=p.org_b, from_loop=True)
            assert "error" not in res, res
            assert len(provider.asked) == 1
            since, until = provider.asked[0]
            assert until == reached, "the import did not go on from its point"
            assert since == now - timedelta(days=30)
            assert all(m.received_at <= reached for m in provider.given), (
                "the import read mail newer than the point it reached")
            assert {m.provider_message_id for m in provider.given} == {
                m.provider_message_id for m in older}
            state = _import_state(p.admin_engine, x)
            assert state["import_phase"] == "done"
            assert state["initial_sync_done"] is True
            assert state["import_count"] == 3 + 6, state
            assert state["import_reached_at"] == older[-1].received_at
            ids = _column(p.admin_engine, "SELECT provider_message_id FROM "
                          "email_messages WHERE account_id = CAST(:a AS uuid)",
                          a=x)
            assert len(ids) == 9 and not any(i.startswith("new-") for i in ids)
            lines = [r.getMessage() for r in caplog.records]
            assert (f"sync.storage_resume account={x} stored={stored} "
                    f"limit={stored + 10 * _MB}") in lines
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    @pytest.mark.parametrize("case", ["at_limit", "over", "just_under",
                                      "no_meter", "phase_done", "no_point"])
    async def test_a_mailbox_that_must_not_resume_keeps_its_row(
        self, promoted, app_engine, monkeypatch, case,  # noqa: F811
    ):
        """R7 fences ``email-storage-t6f-stays`` (acceptance 3) and
        ``email-storage-t6f-margin`` (review P3a). A meter at the limit or
        over it, a meter one byte under it (inside the margin), a meter that
        never ran, another phase, or no point to go on from: the loop cycle
        writes no resume and runs no import. The recurring sweep still
        runs."""
        _assert_non_priv(app_engine)
        p = promoted
        now = _now()
        reached = now - timedelta(days=10)
        x = _stopped_mailbox(p.admin_engine, org=p.org_b,
                             owner=f"t6s-{uuid.uuid4().hex[:6]}@em-t6f.test",
                             now=now, reached=reached)
        if case == "phase_done":
            _set(p.admin_engine, x, import_phase="done")
        if case == "no_point":
            _set(p.admin_engine, x, import_reached_at=None)
        provider = _AskedOffers([_msg(f"old-{uuid.uuid4().hex[:6]}",
                                      reached - timedelta(days=1))])
        _loop_env(monkeypatch, provider)
        token = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                stored = None if case == "no_meter" else await _measure(x, p.org_b)
                limit = {"at_limit": stored, "over": (stored or 0) - 1,
                         "just_under": (stored or 0) + 1}.get(case, 100 * _MB)
                monkeypatch.setattr(storage, "storage_limit_bytes", lambda: limit)
                before = _import_state(p.admin_engine, x)
                assert before["stored_bytes"] == stored
                res = await sched._sync_account(
                    x, organization_id=p.org_b, from_loop=True)
            assert "error" not in res, res
            assert provider.asked == [], f"{case}: the loop cycle ran an import"
            after = _import_state(p.admin_engine, x)
            for col in ("import_phase", "initial_sync_done", "import_count",
                        "import_reached_at"):
                assert after[col] == before[col], (case, col)
            assert sched._storage_resume_at is None, f"{case} took a turn"
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    async def test_the_conditional_write_fires_once(
        self, promoted, app_engine,  # noqa: F811
    ):
        """R7 fence ``email-storage-t6f-once`` (acceptance 4). Two writers
        with the same read at the same time, on two connections: one
        writes, and the other finds no row. A third with the same old read
        finds no row. A writer whose read of the meter is old finds no row.
        A writer bound to another organization finds no row (R5)."""
        _assert_non_priv(app_engine)
        p = promoted
        now = _now()
        reached = now - timedelta(days=10)
        x = _stopped_mailbox(p.admin_engine, org=p.org_b,
                             owner=f"t6o-{uuid.uuid4().hex[:6]}@em-t6f.test",
                             now=now, reached=reached)
        _set(p.admin_engine, x, stored_bytes=100)
        seen = dict(phase="limit", stored_bytes=100, reached_at=reached)

        async def _write(org: str, **over) -> bool:
            async with tenant_session(org) as db:
                return await storage.resume_import(db, x, **{**seen, **over})

        token = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                with pytest.MonkeyPatch.context() as mp:
                    mp.setattr(storage, "storage_limit_bytes", lambda: 1000)
                    from_a = await _write(p.org_a)
                    assert _import_state(p.admin_engine, x)["import_phase"] == "limit"
                    both = await asyncio.gather(_write(p.org_b), _write(p.org_b))
                    third = await _write(p.org_b)
                    _set(p.admin_engine, x, import_phase="limit",
                         initial_sync_done=True, stored_bytes=200)
                    stale = await _write(p.org_b)
            assert from_a is False, "org A resumed a mailbox of org B"
            assert sorted(both) == [False, True], both
            assert third is False, "a second write with an old read fired"
            assert stale is False, "a write with an old meter fired"
            state = _import_state(p.admin_engine, x)
            assert (state["import_phase"], state["initial_sync_done"]) == (
                "limit", True)
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    async def test_a_resumed_import_stops_at_the_limit_and_stays_stopped(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """R7 fence ``email-storage-t6f-no-flap`` (acceptance 5). The resumed
        import stops at the batch that takes the meter to the limit, and it
        writes ``import_phase = 'limit'`` again. The next loop cycle, with
        the turn free, writes no resume and runs no import."""
        _assert_non_priv(app_engine)
        p = promoted
        now = _now()
        reached = now - timedelta(days=10)
        x = _stopped_mailbox(p.admin_engine, org=p.org_b,
                             owner=f"t6n-{uuid.uuid4().hex[:6]}@em-t6f.test",
                             now=now, reached=reached)
        tag = uuid.uuid4().hex[:6]
        older = [_msg(f"big-{tag}-{k:02d}", reached - timedelta(hours=k + 1),
                      body=_random_b64(4096)) for k in range(30)]
        provider = _AskedOffers(older)
        _loop_env(monkeypatch, provider)
        monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 5)
        token = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                stored = await _measure(x, p.org_b)
                limit = stored + 30 * 1024
                monkeypatch.setattr(storage, "storage_limit_bytes", lambda: limit)
                first = await sched._sync_account(
                    x, organization_id=p.org_b, from_loop=True)
                stopped = _import_state(p.admin_engine, x)
                monkeypatch.setattr(sched, "_storage_resume_at", None)
                second = await sched._sync_account(
                    x, organization_id=p.org_b, from_loop=True)
            assert "error" not in first and "error" not in second
            assert first.get("limit") is True, first
            assert stopped["import_phase"] == "limit"
            assert stopped["initial_sync_done"] is True
            assert stopped["stored_bytes"] >= limit
            assert 3 < stopped["import_count"] < 3 + 30
            assert len(provider.asked) == 1, (
                "the next loop cycle resumed a mailbox at the limit")
            assert sched._storage_resume_at is None
            assert _import_state(p.admin_engine, x)["import_phase"] == "limit"
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])


# ── 14. EM-T6f review P1: the bound of the full meters ──────────────────────


class _MeterDb:
    """A session for ``ImportMeter``. ``full`` and ``adds`` are the values
    that the full meter and the growth UPDATE return, in turn. The last one
    of each repeats. It counts each kind of statement."""

    def __init__(self, *, full=(10,), adds=(10,), batch=7) -> None:
        self.full = list(full)
        self.adds = list(adds)
        self.batch = batch
        self.kinds: list[str] = []
        self.params: list[dict | None] = []

    async def execute(self, stmt, params=None, *_a, **_k):
        sql = _flat(stmt)
        self.params.append(params)
        if "stored_bytes_at = now()" in sql:
            self.kinds.append("full")
            return _Res(value=self.full.pop(0) if len(self.full) > 1 else self.full[0])
        if "SET stored_bytes = COALESCE(stored_bytes, 0)" in sql:
            self.kinds.append("add")
            return _Res(value=self.adds.pop(0) if len(self.adds) > 1 else self.adds[0])
        if sql.startswith("WITH scope AS") and "SELECT bytes FROM total" in sql:
            self.kinds.append("batch")
            return _Res(value=self.batch)
        raise AssertionError(f"an unexpected statement: {sql[:80]}")


async def test_the_import_meter_runs_the_full_meter_after_the_first_batch_only(
    monkeypatch,
) -> None:
    """R7 fence ``email-storage-t6f-meter-bound`` (EM-T6f review P1). Under
    the limit, a run of 30 batches makes ONE full meter, after its first
    batch. Each later batch reads its own rows before its write and adds
    the growth after it. The full meter used to run after each batch."""
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 10_000)
    db = _MeterDb(full=[100], adds=[200], batch=7)
    meter = storage.ImportMeter("acc-1")
    for _ in range(30):
        await meter.before_write(db, ["p1", "p2"])
        await meter.after_write(db, ["p1", "p2"])
    assert db.kinds.count("full") == 1 == meter.full_meters
    assert db.kinds[:1] == ["full"], "the first batch did not end with the full meter"
    assert db.kinds.count("batch") == 29 and db.kinds.count("add") == 29
    adds = [p for k, p in zip(db.kinds, db.params, strict=True) if k == "add"]
    assert all(p["before"] == 7 and p["pids"] == ["p1", "p2"] for p in adds)


async def test_near_the_limit_the_full_meter_decides_up_to_its_bound(
    monkeypatch,
) -> None:
    """R7 fence ``email-storage-t6f-meter-bound``. When the sum reaches the
    limit, the full meter runs and its value decides. A run makes at most
    ``IMPORT_FULL_METERS`` full meters. After that, the sum decides, so a sum
    that stays over the true value stops the import early, never late."""
    monkeypatch.setattr(storage, "storage_limit_bytes", lambda: 1000)
    # The full meter says 900 each time. The sum says 1000 each time.
    db = _MeterDb(full=[900], adds=[1000])
    meter = storage.ImportMeter("acc-1")
    got = []
    for _ in range(6):
        await meter.before_write(db, ["p"])
        got.append(await meter.after_write(db, ["p"]))
    assert meter.full_meters == storage.IMPORT_FULL_METERS == 3
    assert db.kinds.count("full") == 3
    assert got[:3] == [900, 900, 900], "the full meter did not decide"
    assert got[3:] == [1000, 1000, 1000], "after the bound, the sum must decide"


async def test_a_run_with_no_pids_reads_nothing_for_its_batch() -> None:
    db = _MeterDb()
    assert await storage.batch_bytes(db, "acc-1", []) == 0
    assert db.kinds == []


def _counting_sessions(row, counts: dict, *, full, adds):
    """``_resume_sessions``, and it counts the full meters and the growth
    UPDATEs of one cycle."""
    inner = _resume_sessions(row, [], meter=None)
    fulls, growth = list(full), list(adds)

    @asynccontextmanager
    async def _ts(org=None):
        async with inner(org) as base:
            class _Db:
                async def execute(self, stmt, params=None, *a, **k):
                    sql = _flat(stmt)
                    if "stored_bytes_at = now()" in sql:
                        counts["full"] = counts.get("full", 0) + 1
                        return _Res(value=fulls.pop(0) if len(fulls) > 1 else fulls[0])
                    if "SET stored_bytes = COALESCE(stored_bytes, 0)" in sql:
                        counts["add"] = counts.get("add", 0) + 1
                        return _Res(value=growth.pop(0) if len(growth) > 1 else growth[0])
                    if sql.startswith("WITH scope AS"):
                        return _Res(value=0)
                    return await base.execute(stmt, params, *a, **k)

            yield _Db()
    return _ts


async def test_a_resumed_cycle_makes_at_most_four_full_meters(
    core_run, monkeypatch,
) -> None:
    """R7 fence ``email-storage-t6f-meter-bound``, on the core. A resumed
    loop cycle that imports 20 batches under the limit makes two full
    meters: one after the first batch and one in phase (d). The bound for a
    cycle is ``IMPORT_FULL_METERS`` plus phase (d), so four."""
    row = _limit_row()
    reached = row.import_reached_at
    batches = [[_msg(f"b{b}-{i}", reached - timedelta(hours=b * 3 + i))
                for i in range(2)] for b in range(1, 21)]
    provider = _AskedProvider(batches)
    counts: dict = {}
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
    monkeypatch.setattr(sched, "tenant_session", _counting_sessions(
        row, counts, full=[400], adds=[500]))
    res = await sched._sync_account("acc-1", organization_id=_ORG, from_loop=True)
    assert "error" not in res, res
    assert provider.fetched == 20
    assert counts["full"] == 2, counts
    assert counts["full"] <= storage.IMPORT_FULL_METERS + 1
    assert counts["add"] == 19, counts


@_DB_GATE
class TestTheImportMeterOnARealDatabase:

    async def test_the_sum_of_the_batches_equals_the_full_meter(
        self, promoted, app_engine,  # noqa: F811
    ):
        """R7 fence ``email-storage-t6f-meter-bound``, R8 half. Three batches
        go through the real write of the import: new mail, a larger body for
        a stored message, and new mail with a body of 20 KB. After each one,
        the sum of the meter equals the full meter of the mailbox, so the
        bound costs no accuracy."""
        _assert_non_priv(app_engine)
        p = promoted
        now = _now()
        x = _seed_account(p.admin_engine, org=p.org_b,
                          owner=f"t6m-{uuid.uuid4().hex[:6]}@em-t6f.test")
        _seed_msg(p.admin_engine, account_id=x, org=p.org_b,
                  received_at=now - timedelta(days=1), body="kept")
        tag = uuid.uuid4().hex[:6]
        first = [_msg(f"m-{tag}-{k}", now - timedelta(hours=k + 2),
                      body=_random_b64(1000)) for k in range(4)]
        grown = [_msg(first[0].provider_message_id, first[0].received_at,
                      body=_random_b64(5000)),
                 _msg(f"m-{tag}-new", now - timedelta(hours=9),
                      body=_random_b64(300))]
        large = [_msg(f"m-{tag}-big", now - timedelta(hours=10),
                      body=_random_b64(20_000))]
        floor = now - timedelta(days=30)
        meter = storage.ImportMeter(x)
        sums, fulls = [], []
        token = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                for batch in (first, grown, large):
                    pids = [m.provider_message_id for m in batch]
                    async with tenant_session(p.org_b) as db:
                        await meter.before_write(db, pids)
                        await sched._write_messages(db, x, batch, floor)
                        sums.append(await meter.after_write(db, pids))
                    fulls.append(await _measure(x, p.org_b))
            assert meter.full_meters == 1, "a batch under the limit ran the full meter"
            assert sums == fulls, (sums, fulls)
            assert sums[1] - sums[0] >= 4000 and sums[2] - sums[1] >= 20_000
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])

    async def test_a_resumed_cycle_counts_its_full_meters(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """R7 fence ``email-storage-t6f-meter-bound``, R8 half. A resumed loop
        cycle imports eight batches of five under the limit. It makes two
        full meters, one after its first batch and one in phase (d). The old
        rule made nine."""
        _assert_non_priv(app_engine)
        p = promoted
        now = _now()
        reached = now - timedelta(days=10)
        x = _stopped_mailbox(p.admin_engine, org=p.org_b,
                             owner=f"t6c-{uuid.uuid4().hex[:6]}@em-t6f.test",
                             now=now, reached=reached)
        tag = uuid.uuid4().hex[:6]
        older = [_msg(f"old-{tag}-{k:02d}", reached - timedelta(hours=k + 1))
                 for k in range(40)]
        provider = _AskedOffers(older)
        _loop_env(monkeypatch, provider)
        monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 5)
        real = storage.measure_stored_bytes
        calls: list[str] = []

        async def _counted(db, account_id):
            calls.append(account_id)
            return await real(db, account_id)

        token = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                stored = await _full_measure(real, x, p.org_b)
                monkeypatch.setattr(storage, "storage_limit_bytes",
                                    lambda: stored + 10 * _MB)
                monkeypatch.setattr(storage, "measure_stored_bytes", _counted)
                res = await sched._sync_account(
                    x, organization_id=p.org_b, from_loop=True)
            assert "error" not in res, res
            assert provider.fetched == 8
            assert len(calls) == 2, calls
            assert len(calls) <= storage.IMPORT_FULL_METERS + 1
            assert _import_state(p.admin_engine, x)["import_phase"] == "done"
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])


async def _full_measure(fn, account_id: str, org: str) -> int | None:
    """The full meter, through ``fn``, in its own block."""
    async with tenant_session(org) as db:
        return await fn(db, account_id)


# ── 15. EM-T6f review P2: the cap of mails for each cycle ───────────────────


class _Capped(_AskedProvider):
    """``_AskedProvider`` with the cap of Gmail."""

    IMPORT_CYCLE_MAILS = 400


@pytest.mark.parametrize(("provider", "progress", "goes_on", "cap"), [
    (_AskedProvider(), True, True, 1000),
    (_AskedProvider(), True, False, None),
    (_AskedProvider(), False, True, None),
    (_Capped(), True, True, 400),
    (_Capped(), True, False, 400),
], ids=["outlook_goes_on", "outlook_from_now", "deep_sync", "gmail_goes_on",
        "gmail_from_now"])
def test_the_cap_of_each_cycle(provider, progress, goes_on, cap) -> None:
    """R7 fence ``email-storage-t6f-cap`` (EM-T6f review P2). An import that
    goes on from a point reads at most ``RESUME_CYCLE_MAILS`` in a cycle, for
    each provider, and a smaller cap of the provider wins. A first import
    from now keeps the cap of its provider, and a deep sync reads to the
    end."""
    assert sched.RESUME_CYCLE_MAILS == 1000
    assert sched._cycle_mails(provider, progress=progress, goes_on=goes_on) == cap


@pytest.mark.parametrize("goes_on", [True, False], ids=["resumed", "new_mailbox"])
async def test_a_resumed_outlook_cycle_pauses_at_the_cap_and_the_sweep_runs(
    core_run, monkeypatch, goes_on,
) -> None:
    """R7 fence ``email-storage-t6f-cap``, on the core. A resumed Outlook
    import (no cap of its own) reads up to the cap, pauses, and the
    recurring sweep of the same cycle runs. The result says
    ``resume_soon``, so the loop comes back after ``SYNC_RESUME_SECS``. The
    first import of a new mailbox (no ``import_reached_at``) reads to the
    end as before."""
    monkeypatch.setattr(sched, "RESUME_CYCLE_MAILS", 4)
    now = _now()
    if goes_on:
        row = _limit_row()
        top = row.import_reached_at
    else:
        row = _account_row(initial_sync_done=False, import_reached_at=None)
        top = now
    batches = [[_msg(f"c{b}-{i}", top - timedelta(hours=b * 3 + i))
                for i in range(2)] for b in range(1, 6)]
    provider = _AskedProvider(batches, recurring=[_msg("fresh", now)])
    log: list = []
    monkeypatch.setattr(sched, "build_provider", lambda name, creds: provider)
    monkeypatch.setattr(sched, "tenant_session",
                        _resume_sessions(row, log, meter=500))
    res = await sched._sync_account("acc-1", organization_id=_ORG, from_loop=True)
    assert "error" not in res, res
    assert provider.sweeps == 1, "the sweep did not run in the cycle (Q2)"
    sqls = [s for s, _ in log]
    if goes_on:
        assert provider.fetched == 2, "the resumed import read past the cap"
        assert res.get("resume_soon") is True, res
        assert not any("import_phase = 'done'" in s for s in sqls)
    else:
        assert provider.fetched == 5, "the first import of a new mailbox paused"
        assert "resume_soon" not in res
        assert any("import_phase = 'done'" in s for s in sqls)


@_DB_GATE
class TestTheCapOnARealDatabase:

    async def test_a_resumed_cycle_stops_at_the_cap_and_new_mail_lands(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """R7 fence ``email-storage-t6f-cap``, R8 half (EM-T6f review P2,
        owner answer Q2). With a cap of 10 and batches of 5, the resumed
        cycle writes 10 older mails, pauses, and the sweep writes the new
        mail of the same cycle. The phase stays ``importing``, and the next
        loop cycle goes on from the new ``import_reached_at``, with no
        second resume."""
        _assert_non_priv(app_engine)
        p = promoted
        now = _now()
        reached = now - timedelta(days=10)
        x = _stopped_mailbox(p.admin_engine, org=p.org_b,
                             owner=f"t6p-{uuid.uuid4().hex[:6]}@em-t6f.test",
                             now=now, reached=reached)
        tag = uuid.uuid4().hex[:6]
        older = [_msg(f"old-{tag}-{k:02d}", reached - timedelta(hours=k + 1))
                 for k in range(30)]
        fresh = _msg(f"fresh-{tag}", now)
        provider = _AskedOffers(older, recurring=[fresh])
        _loop_env(monkeypatch, provider)
        monkeypatch.setattr(sched, "IMPORT_BATCH_SIZE", 5)
        monkeypatch.setattr(sched, "RESUME_CYCLE_MAILS", 10)
        token = clear_tenant()
        try:
            async with tenant_engine_scope(_dsn(p)):
                stored = await _measure(x, p.org_b)
                monkeypatch.setattr(storage, "storage_limit_bytes",
                                    lambda: stored + 10 * _MB)
                first = await sched._sync_account(
                    x, organization_id=p.org_b, from_loop=True)
                paused = _import_state(p.admin_engine, x)
                landed = _scalar(p.admin_engine,
                                 "SELECT count(*) FROM email_messages WHERE "
                                 "account_id = CAST(:a AS uuid) AND "
                                 "provider_message_id = :p",
                                 a=x, p=fresh.provider_message_id)
                monkeypatch.setattr(sched, "_storage_resume_at", None)
                second = await sched._sync_account(
                    x, organization_id=p.org_b, from_loop=True)
            assert "error" not in first and "error" not in second
            assert first.get("resume_soon") is True, first
            assert landed == 1, "the new mail waited for the import (Q2)"
            assert (paused["import_phase"], paused["initial_sync_done"]) == (
                "importing", False)
            assert paused["import_count"] == 3 + 10
            assert paused["import_reached_at"] == older[9].received_at
            assert len(provider.asked) == 2
            assert provider.asked[1][1] == older[9].received_at, (
                "the next cycle did not go on from the point of the pause")
            after = _import_state(p.admin_engine, x)
            assert after["import_reached_at"] == older[18].received_at
            # Each share reads the point of the pause again (by design), and
            # the upsert keeps one row for it. The count holds it twice.
            assert after["import_count"] == 3 + 10 + 10
            assert sched._storage_resume_at is None, (
                "the second cycle wrote a second resume")
        finally:
            release_tenant(token)
            _wipe(p.admin_engine, [x])
