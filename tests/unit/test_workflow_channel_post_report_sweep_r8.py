"""CH-TEAM-2f — a restart never loses a report of Act and report, on a real Postgres (task 6333). R8.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3
``CH-TEAM-2f`` and D131.3. Code: ``team_channels/posts.py``
(``claim_report``, ``open_reports``), ``routes/workflows/channel_post.py``
(``_report_sent``, ``report_open_post``), ``routes/workflows/scheduler.py``
(``scan_channel_reports``) and migration 789
(``team_channel_posts.reported_at``). The hermetic half, with the mutation
table, is ``tests/unit/test_workflow_channel_post_report_sweep.py``.

The world is the world of ``test_workflow_channel_post_ladder_r8.py``: the
phase-4 catalog as its NOSUPERUSER NOBYPASSRLS role, under FORCE RLS, with
two orgs. The real seams run: ``service.start_run``, ``run_post``, the real
claim, the real report task store and the real sweep. Only the decrypt and
the mail provider are fakes, so no mail leaves the test.

A lost report is a run whose detached report never started
(``channel_post._spawn_report`` does nothing). That is what a hard crash
right after the node leaves behind. The tests age a row with a write of
``updated_at`` as the owner of the database.

Done-when → test:

| # | Test |
|---|---|
| 1 | ``test_dw1_a_lost_report_comes_once_from_the_sweep_after_the_grace`` |
| 2 | ``test_dw2_a_post_that_the_run_reported_gets_no_report_from_the_sweep``, ``test_dw2_a_run_and_a_sweep_at_the_same_time_file_one_report`` |
| 3 | ``test_dw3_an_org_off_the_lists_reads_no_row``, ``test_dw3_a_row_of_org_b_never_files_into_org_a`` |
| 4 | ``test_dw4_a_row_older_than_the_lookback_gets_no_report``, ``test_dw4_a_row_inside_the_grace_gets_no_report_yet`` |
| 5 | ``test_dw5_a_fault_rolls_back_the_claim_and_the_next_sweep_files``, ``test_dw5_a_fault_of_one_row_does_not_stop_the_other_rows``, ``test_dw5_a_fault_of_the_run_report_rolls_back_its_claim`` |
| 6 | ``test_dw6_a_cancel_whose_settle_failed_gets_one_unsure_report``, ``test_dw6_a_lost_cancel_report_of_a_sending_row_comes_from_the_sweep`` |
| 7 | ``test_dw7_a_row_from_before_789_gets_no_report`` |
| Reader gone | ``test_a_reader_who_left_the_org_gets_no_report_from_the_sweep`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_workflow_channel_post_report_sweep_r8.py -v -rs

Without the database each test SKIPS, and the run reads green. A skip is not
a pass.
"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.workflows import channel_post, park, scheduler
from gateway.team_channels import post_levels, posts
from sqlalchemy import text

from tests.unit._tenant_ladder import _exec_file_alone
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_workflow_channel_post_ladder_r8 import (  # noqa: F401
    _climb,
    _reports,
    lw,
)
from tests.unit.test_workflow_channel_post_r8 import (  # noqa: F401
    OWNER,
    TEXT,
    TITLE,
    _admin_rows,
    _admin_sql,
    _email,
    _on_app,
    _posts,
    _run,
    _start,
    _use_adapter,
    w,
    world,
)

pytestmark = _DB_GATE

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"
SENT_TITLE = "Posted to"
UNSURE_TITLE = "May have posted to"
BOB = _email("bob")


@pytest.fixture
def rw(lw):  # noqa: F811 - the fixture of the ladder tests
    """The world of the ladder tests: no level, no cap, no post, no report."""
    return lw


# ── The steps of a test ────────────────────────────────────────────────────

async def _sweep(ws: Any) -> int:
    return await _on_app(ws, scheduler.scan_channel_reports)


def _age(ws: Any, minutes: float, org: str | None = None) -> None:
    """Move ``updated_at`` of each ledger row of *org* back *minutes*."""
    _admin_sql(ws.p, org or ws.a,
               "UPDATE team_channel_posts SET updated_at = now() - make_interval(secs => :s)",
               s=float(minutes) * 60.0)


def _lose_the_report(monkeypatch: pytest.MonkeyPatch) -> None:
    """The detached report of the run never starts: a hard crash right
    after the node returned."""
    monkeypatch.setattr(channel_post, "_spawn_report", lambda *_a, **_k: None)


async def _lost_run(ws: Any, monkeypatch: pytest.MonkeyPatch, *, climb: bool = True) -> str:
    """One run at Act and report that sent its post and lost its report."""
    _lose_the_report(monkeypatch)
    if climb:
        await _climb(ws)
    run_id = await _start(ws)
    assert _run(ws, run_id).status == "succeeded", _run(ws, run_id)
    return run_id


def _seed_open(ws: Any, *, org: str | None = None, channel: str | None = None,
               reader: str = OWNER, state: str = posts.SENT) -> str:
    """One open row of Act and report with no run behind it. Returns its run."""
    run = str(uuid.uuid4())
    _admin_sql(ws.p, org or ws.a,
               "INSERT INTO team_channel_posts (organization_id, channel_id, workflow_id, "
               "run_id, node_id, reader, decision_id, post_digest, state, level) VALUES "
               "(CAST(:o AS uuid), CAST(:c AS uuid), gen_random_uuid(), CAST(:r AS uuid), "
               "'post', :rd, NULL, :d, :s, 'act_and_report')",
               c=channel or ws.ch, r=run, rd=reader, d="0" * 64, s=state)
    return run


def _rows_of(ws: Any, org: str) -> list[Any]:
    """The ledger rows of *org*. The owner of a scratch database can be a
    superuser that RLS does not bind, so the read names the org."""
    return _admin_rows(ws.p, org, "SELECT * FROM team_channel_posts WHERE organization_id = "
                                  "CAST(:o AS uuid) ORDER BY created_at")


def _reports_of(ws: Any, org: str, owner: str) -> list[Any]:
    return _admin_rows(
        ws.p, org,
        "SELECT t.title, t.description, t.organization_id::text AS org FROM pm_tasks t "
        "JOIN pm_projects p ON p.id = t.project_id WHERE p.personal_owner = :ow "
        "AND t.source = 'automation' AND t.organization_id = CAST(:o AS uuid) "
        "ORDER BY t.created_at", ow=owner)


def _both_orgs_on(ws: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    both = f"{ws.a},{ws.b}"
    settings = get_settings()
    monkeypatch.setattr(settings, "team_channels_orgs", both, raising=False)
    monkeypatch.setattr(settings, "decisions_orgs", both, raising=False)
    ws.listed = both


@pytest.fixture
def clean_b(rw):
    """Org B keeps no report task of these tests."""
    yield rw
    _admin_sql(rw.p, rw.b, "DELETE FROM pm_tasks WHERE source = 'automation'")
    _admin_sql(rw.p, rw.b, "DELETE FROM team_channel_posts")


# ── The shape of migration 789 ─────────────────────────────────────────────

def test_reported_at_is_a_nullable_time_on_the_ledger(rw) -> None:
    row = _admin_sql(rw.p, rw.a,
                     "SELECT data_type, is_nullable, column_default FROM "
                     "information_schema.columns WHERE table_name = 'team_channel_posts' "
                     "AND column_name = 'reported_at'")
    assert row is not None, "migration 789 did not run"
    assert (row.data_type, row.is_nullable, row.column_default) == (
        "timestamp with time zone", "YES", None)


# ── Done-when 1: a lost report comes once, after the grace ─────────────────

async def test_dw1_a_lost_report_comes_once_from_the_sweep_after_the_grace(
    rw, monkeypatch,
) -> None:
    await _lost_run(rw, monkeypatch)
    [row] = _posts(rw)
    assert (row.state, row.level, row.reported_at) == ("sent", "act_and_report", None)
    assert _reports(rw, SENT_TITLE) == []
    _age(rw, 11)
    assert await _sweep(rw) == 1
    [report] = _reports(rw, SENT_TITLE)
    assert report.title.startswith(f'{SENT_TITLE} "{TITLE}"')
    assert TEXT in report.description
    assert report.description.startswith(channel_post.REPORT_SENT_TEXT)
    assert _posts(rw)[0].reported_at is not None
    assert await _sweep(rw) == 0, "a second sweep filed a second report"
    assert len(_reports(rw, SENT_TITLE)) == 1


# ── Done-when 2: a reported post gets nothing, and a race files one ────────

async def test_dw2_a_post_that_the_run_reported_gets_no_report_from_the_sweep(rw) -> None:
    await _climb(rw)
    run_id = await _start(rw)
    assert _run(rw, run_id).status == "succeeded", _run(rw, run_id)
    assert len(_reports(rw, SENT_TITLE)) == 1
    [row] = _posts(rw)
    assert row.reported_at is not None, "the run filed its report with no claim"
    _age(rw, 11)
    assert await _sweep(rw) == 0
    assert len(_reports(rw, SENT_TITLE)) == 1


async def test_dw2_a_run_and_a_sweep_at_the_same_time_file_one_report(
    rw, monkeypatch,
) -> None:
    """The run's report and the sweep run at once. Each holds its claim for
    0.5 s before it files. The second UPDATE waits on the row lock, reads
    ``reported_at`` again and changes no row."""
    run_id = await _lost_run(rw, monkeypatch)
    _age(rw, 11)
    [row] = _posts(rw)
    real = park.file_owner_report

    async def slow(db: Any, **kw: Any) -> str:
        await asyncio.sleep(0.5)
        return await real(db, **kw)

    monkeypatch.setattr(park, "file_owner_report", slow)
    facts = posts.PostFacts(
        organization_id=rw.a, channel_id=rw.ch, workflow_id=rw.wf, run_id=run_id,
        node_id="post", reader=OWNER, decision_id=None, digest=row.post_digest,
        level=post_levels.ACT_AND_REPORT)
    post = channel_post.pinned_post(rw.serialized, "post")

    async def both() -> list[Any]:
        return list(await asyncio.gather(channel_post._report_sent(facts, post),
                                         scheduler.scan_channel_reports()))

    await _on_app(rw, both)
    assert len(_reports(rw, SENT_TITLE)) == 1
    assert _posts(rw)[0].reported_at is not None


# ── Done-when 3: two orgs ──────────────────────────────────────────────────

async def test_dw3_an_org_off_the_lists_reads_no_row(clean_b, monkeypatch) -> None:
    """Only org A is on the three lists. The sweep never opens a session of
    org B, so its open row stays open and Bob gets nothing."""
    rw = clean_b
    _seed_open(rw, org=rw.b, channel=rw.ch_b, reader=BOB)
    _age(rw, 11, org=rw.b)
    reads: list[str] = []
    real = posts.open_reports

    async def spy(db: Any, **kw: Any) -> list[Any]:
        bound = (await db.execute(text("SELECT current_setting('app.tenant_id', true)"))).scalar()
        reads.append(str(bound))
        return await real(db, **kw)

    monkeypatch.setattr(posts, "open_reports", spy)
    assert await _sweep(rw) == 0
    assert reads == [rw.a]
    [row_b] = _rows_of(rw, rw.b)
    assert row_b.reported_at is None
    assert _reports_of(rw, rw.b, BOB) == []


async def test_dw3_a_row_of_org_b_never_files_into_org_a(clean_b, monkeypatch) -> None:
    """Both orgs on the lists. A claim bound to org A never takes the row of
    org B. The sweep files each report in the org of its row, for the reader
    of its row."""
    rw = clean_b
    _both_orgs_on(rw, monkeypatch)
    run_a = _seed_open(rw)
    run_b = _seed_open(rw, org=rw.b, channel=rw.ch_b, reader=BOB)
    _age(rw, 11)
    _age(rw, 11, org=rw.b)
    from gateway.db import tenant_session

    async def claim_b_as_a() -> bool:
        async with tenant_session(rw.a) as db:
            return await posts.claim_report(db, run_b, "post")

    assert await _on_app(rw, claim_b_as_a) is False
    assert _rows_of(rw, rw.b)[0].reported_at is None
    assert await _sweep(rw) == 2
    [in_a] = _reports_of(rw, rw.a, OWNER)
    assert (in_a.org, in_a.title) == (rw.a, f'{SENT_TITLE} "{TITLE}" in the run {run_a[:8]}')
    assert run_b not in in_a.description
    [in_b] = _reports_of(rw, rw.b, BOB)
    assert (in_b.org, in_b.title) == (rw.b, f'{SENT_TITLE} "B floor" in the run {run_b[:8]}')
    assert _reports_of(rw, rw.a, BOB) == [] and _reports_of(rw, rw.b, OWNER) == []


# ── Done-when 4: the lookback and the grace ────────────────────────────────

async def test_dw4_a_row_older_than_the_lookback_gets_no_report(rw, monkeypatch) -> None:
    await _lost_run(rw, monkeypatch)
    _age(rw, 25 * 60)
    assert await _sweep(rw) == 0
    assert _reports(rw, SENT_TITLE) == []
    assert _posts(rw)[0].reported_at is None


async def test_dw4_a_row_inside_the_grace_gets_no_report_yet(rw, monkeypatch) -> None:
    await _lost_run(rw, monkeypatch)
    _age(rw, 9)
    assert await _sweep(rw) == 0
    assert _reports(rw, SENT_TITLE) == []
    _age(rw, 10)
    assert await _sweep(rw) == 1


# ── Done-when 5: a fault rolls back the claim ──────────────────────────────

async def test_dw5_a_fault_rolls_back_the_claim_and_the_next_sweep_files(
    rw, monkeypatch,
) -> None:
    await _lost_run(rw, monkeypatch)
    _age(rw, 11)
    real = park.file_owner_report
    calls = {"n": 0}

    async def flaky(db: Any, **kw: Any) -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("the task store is down")
        return await real(db, **kw)

    monkeypatch.setattr(park, "file_owner_report", flaky)
    assert await _sweep(rw) == 0
    assert _posts(rw)[0].reported_at is None, "the fault kept the claim"
    assert _reports(rw, SENT_TITLE) == []
    assert await _sweep(rw) == 1
    assert len(_reports(rw, SENT_TITLE)) == 1


async def test_dw5_a_fault_of_one_row_does_not_stop_the_other_rows(rw, monkeypatch) -> None:
    await _lost_run(rw, monkeypatch)
    await _lost_run(rw, monkeypatch, climb=False)
    assert len(_posts(rw)) == 2
    _age(rw, 11)
    real = park.file_owner_report
    calls = {"n": 0}

    async def first_fails(db: Any, **kw: Any) -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("the task store is down")
        return await real(db, **kw)

    monkeypatch.setattr(park, "file_owner_report", first_fails)
    assert await _sweep(rw) == 1
    assert sorted(r.reported_at is None for r in _posts(rw)) == [False, True]
    assert await _sweep(rw) == 1
    assert len(_reports(rw, SENT_TITLE)) == 2
    assert all(r.reported_at is not None for r in _posts(rw))


async def test_dw5_a_fault_of_the_run_report_rolls_back_its_claim(rw, monkeypatch) -> None:
    """The run's own report (``_report_sent``) fails in
    ``park.file_owner_report``. The fault rolls back the claim of the run, so
    ``reported_at`` stays NULL. The sweep after the grace files exactly ONE
    report. Mutant F8 goes red here."""
    await _climb(rw)
    real = park.file_owner_report
    calls = {"n": 0}

    async def first_fails(db: Any, **kw: Any) -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("the task store is down")
        return await real(db, **kw)

    monkeypatch.setattr(park, "file_owner_report", first_fails)
    run_id = await _start(rw)
    assert _run(rw, run_id).status == "succeeded", _run(rw, run_id)
    assert calls["n"] == 1, "the run did not try its report"
    [row] = _posts(rw)
    assert (row.state, row.reported_at) == ("sent", None), "the fault kept the run's claim"
    assert _reports(rw, SENT_TITLE) == []
    _age(rw, 11)
    assert await _sweep(rw) == 1
    assert len(_reports(rw, SENT_TITLE)) == 1
    assert _posts(rw)[0].reported_at is not None


# ── A reader who left the org ──────────────────────────────────────────────

async def test_a_reader_who_left_the_org_gets_no_report_from_the_sweep(
    rw, monkeypatch,
) -> None:
    """The reader leaves the org after the post went. The sweep files no
    report, and it closes the row, so a second sweep does nothing. Mutant F7
    goes red here."""
    await _lost_run(rw, monkeypatch)
    _admin_sql(rw.p, rw.a, "UPDATE app_user SET status = 'suspended' WHERE email = :e",
               e=OWNER)
    try:
        _age(rw, 11)
        assert await _sweep(rw) == 0
        assert _reports(rw, SENT_TITLE) == []
        assert _reports(rw, UNSURE_TITLE) == []
        [row] = _posts(rw)
        assert row.reported_at is not None, "the row of a gone reader stays open"
        assert await _sweep(rw) == 0
        assert _reports(rw, SENT_TITLE) == []
    finally:
        _admin_sql(rw.p, rw.a, "UPDATE app_user SET status = 'active' WHERE email = :e",
                   e=OWNER)


# ── Done-when 6: a cancel after the claim whose settle failed ──────────────

def _cancel_with_no_settle(monkeypatch: pytest.MonkeyPatch) -> None:
    """The engine cancels the send at the node timeout, and the last write
    of ``_settle_cancelled`` fails, so the row stays ``sending``."""
    from gateway.routes.workflows.engine import handlers

    async def hang() -> None:
        await asyncio.sleep(30)

    async def no_settle(*_a: Any, **_k: Any) -> None:
        return None

    _use_adapter(hang)
    monkeypatch.setitem(handlers.NODE_TIMEOUTS, "channel_post", 1.0)
    monkeypatch.setattr(channel_post, "_settle_cancelled", no_settle)


async def test_dw6_a_cancel_whose_settle_failed_gets_one_unsure_report(
    rw, monkeypatch,
) -> None:
    await _climb(rw)
    _cancel_with_no_settle(monkeypatch)
    run_id = await _start(rw)
    assert _run(rw, run_id).status == "failed", _run(rw, run_id)
    [row] = _posts(rw)
    assert (row.state, row.level) == ("sending", "act_and_report")
    assert row.reported_at is not None, "the cancel branch filed with no claim"
    [report] = _reports(rw, UNSURE_TITLE)
    assert "may have gone" in report.description
    _age(rw, 11)
    assert await _sweep(rw) == 0
    assert len(_reports(rw, UNSURE_TITLE)) == 1 and _reports(rw, SENT_TITLE) == []


async def test_dw6_a_lost_cancel_report_of_a_sending_row_comes_from_the_sweep(
    rw, monkeypatch,
) -> None:
    """The report of the cancel branch is lost too. After the grace, the
    sweep files ONE report with the unsure words and the post text."""

    async def lost(*_a: Any, **_k: Any) -> None:
        return None

    await _climb(rw)
    _cancel_with_no_settle(monkeypatch)
    monkeypatch.setattr(channel_post, "_report_sent", lost)
    run_id = await _start(rw)
    assert _run(rw, run_id).status == "failed", _run(rw, run_id)
    [row] = _posts(rw)
    assert (row.state, row.reported_at) == ("sending", None)
    assert _reports(rw, UNSURE_TITLE) == []
    _age(rw, 11)
    assert await _sweep(rw) == 1
    [report] = _reports(rw, UNSURE_TITLE)
    assert report.description.startswith(channel_post.REPORT_UNSURE_TEXT)
    assert TEXT in report.description
    assert _reports(rw, SENT_TITLE) == []
    assert await _sweep(rw) == 0


# ── Done-when 7: a row from before migration 789 ───────────────────────────

def _migration_789() -> str:
    [path] = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
              if "ADD COLUMN IF NOT EXISTS reported_at" in p.read_text(encoding="utf-8")]
    return str(path)


async def test_dw7_a_row_from_before_789_gets_no_report(clean_b) -> None:
    """An open row of each org, then the migration runs (again, as it is
    idempotent). The backfill binds each org, so both rows get
    ``reported_at = updated_at`` and the sweep files nothing. A row at Ask
    each run, or a ``refused`` row, keeps no mark."""
    rw = clean_b
    _seed_open(rw)
    _seed_open(rw, state=posts.UNSURE)
    _seed_open(rw, org=rw.b, channel=rw.ch_b, reader=BOB, state=posts.SENDING)
    _admin_sql(rw.p, rw.a,
               "INSERT INTO team_channel_posts (organization_id, channel_id, workflow_id, "
               "run_id, node_id, reader, decision_id, post_digest, state, level) VALUES "
               "(CAST(:o AS uuid), CAST(:c AS uuid), gen_random_uuid(), gen_random_uuid(), "
               "'post', :rd, gen_random_uuid(), :d, 'sent', 'ask_each_run')",
               c=rw.ch, rd=OWNER, d="0" * 64)
    _admin_sql(rw.p, rw.a,
               "INSERT INTO team_channel_posts (organization_id, channel_id, workflow_id, "
               "run_id, node_id, reader, decision_id, post_digest, state, level) VALUES "
               "(CAST(:o AS uuid), CAST(:c AS uuid), gen_random_uuid(), gen_random_uuid(), "
               "'post', :rd, NULL, :d, 'refused', 'act_and_report')",
               c=rw.ch, rd=OWNER, d="0" * 64)
    _age(rw, 11)
    _age(rw, 11, org=rw.b)
    _exec_file_alone(rw.p.admin_engine, _migration_789())
    rows = _rows_of(rw, rw.a) + _rows_of(rw, rw.b)
    marked = sorted((r.state, r.level) for r in rows if r.reported_at is not None)
    assert marked == [("sending", "act_and_report"), ("sent", "act_and_report"),
                      ("unsure", "act_and_report")]
    assert all(r.reported_at == r.updated_at for r in rows if r.reported_at is not None)
    assert await _sweep(rw) == 0
    assert _reports(rw, SENT_TITLE) == [] and _reports(rw, UNSURE_TITLE) == []
    before = {(r.id, r.reported_at) for r in _rows_of(rw, rw.a)}
    _exec_file_alone(rw.p.admin_engine, _migration_789())
    assert {(r.id, r.reported_at) for r in _rows_of(rw, rw.a)} == before


def test_dw7_the_backfill_binds_each_org_for_a_role_that_rls_binds(
    clean_b, app_engine,  # noqa: F811
) -> None:
    """The backfill block of 789, run as the NOSUPERUSER NOBYPASSRLS role.
    FORCE RLS binds it, so the block must bind each org in turn, or it
    changes no row and says nothing. A scratch owner is often a superuser,
    so the test above takes the other path of the block."""
    import re

    rw = clean_b
    _seed_open(rw)
    _seed_open(rw, org=rw.b, channel=rw.ch_b, reader=BOB, state=posts.UNSURE)
    sql = Path(_migration_789()).read_text(encoding="utf-8")
    block = re.search(r"DO \$backfill_reported_at\$.*?\$backfill_reported_at\$;", sql, re.S)
    assert block is not None
    with app_engine.begin() as c:
        assert c.execute(text("SELECT rolsuper OR rolbypassrls FROM pg_roles "
                              "WHERE rolname = current_user")).scalar() is False
        c.connection.cursor().execute(block.group(0))
    assert [r.reported_at is not None for r in _rows_of(rw, rw.a)] == [True]
    assert [r.reported_at is not None for r in _rows_of(rw, rw.b)] == [True]
