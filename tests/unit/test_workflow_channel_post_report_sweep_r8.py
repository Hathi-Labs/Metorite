"""CH-TEAM-2f — a restart never loses a report of Act and report, on a real Postgres (task 6333). R8.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3
``CH-TEAM-2f`` and D131.3. Code: ``team_channels/posts.py``
(``claim_report``, ``open_reports``), ``routes/workflows/channel_post.py``
(``_report_sent``, ``report_open_post``), ``routes/workflows/scheduler.py``
(``scan_channel_reports``) and migration 792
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
| 7 | ``test_dw7_a_row_from_before_792_gets_no_report`` |
| Reader gone | ``test_a_reader_who_left_the_org_gets_no_report_from_the_sweep`` |

CH-TEAM-3d (task 6437, migration 795 ``team_channel_posts.digest_text``):

| # | Test |
|---|---|
| 1 | ``test_3d_dw1_a_lost_standup_report_holds_the_exact_text`` |
| 2 | ``test_3d_dw2_a_literal_post_keeps_no_text_and_the_same_report`` |
| 3 | ``test_3d_dw3_digest_text_is_a_nullable_text_and_795_runs_again`` |
| 4 | ``test_3d_dw4_digest_text_has_the_readers_of_its_table`` |
| Old row | ``test_3d_a_standup_row_with_no_text_gets_the_report_with_no_text`` |
| Clear | ``test_3d_the_run_report_clears_the_text``, ``test_3d_the_sweep_report_clears_the_text``, ``test_3d_a_failed_send_clears_the_text``, ``test_3d_a_failed_run_report_keeps_the_text_for_the_sweep`` |
| Refused | ``test_3d_a_refused_standup_row_keeps_no_text`` |

CH-TEAM-3e (task 6450, no migration): the sweep clears the text of a row
older than the lookback.

| # | Test |
|---|---|
| 1 | ``test_3e_dw1_a_row_older_than_the_lookback_loses_its_text`` |
| 2 | ``test_3e_dw2_a_row_inside_the_lookback_keeps_its_text_for_the_report`` |
| Dark | ``test_3e_an_org_off_the_lists_keeps_its_text`` |

The standup of these tests is a second workflow of Asha with
``"digest": "standup"``. Its computation (``channel_post.compute_digest``)
gives a fixed text, because ``test_workflow_channel_post_digest_r8.py``
proves the real one. The claim, the ledger, the send and the sweep are real.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_workflow_channel_post_report_sweep_r8.py -v -rs

Without the database each test SKIPS, and the run reads green. A skip is not
a pass.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.workflows import channel_post, park, scheduler, service
from gateway.routes.workflows.engine.graph import compile_graph
from gateway.team_channels import digest, post_levels, posts
from sqlalchemy import text

from tests.unit._tenant_ladder import _exec_file_alone
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_workflow_channel_post_ladder_r8 import (  # noqa: F401
    _cap,
    _climb,
    _put,
    _reports,
    _user,
    lw,
)
from tests.unit.test_workflow_channel_post_r8 import (  # noqa: F401
    OWNER,
    TEXT,
    TITLE,
    _admin_rows,
    _admin_sql,
    _email,
    _node,
    _on_app,
    _posts,
    _run,
    _start,
    _use_adapter,
    _workflow,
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


# ── The shape of migration 792 ─────────────────────────────────────────────

def test_reported_at_is_a_nullable_time_on_the_ledger(rw) -> None:
    row = _admin_sql(rw.p, rw.a,
                     "SELECT data_type, is_nullable, column_default FROM "
                     "information_schema.columns WHERE table_name = 'team_channel_posts' "
                     "AND column_name = 'reported_at'")
    assert row is not None, "migration 792 did not run"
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


# ── Done-when 7: a row from before migration 792 ───────────────────────────

def _migration_792() -> str:
    [path] = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
              if "ADD COLUMN IF NOT EXISTS reported_at" in p.read_text(encoding="utf-8")]
    return str(path)


async def test_dw7_a_row_from_before_792_gets_no_report(clean_b) -> None:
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
    _exec_file_alone(rw.p.admin_engine, _migration_792())
    rows = _rows_of(rw, rw.a) + _rows_of(rw, rw.b)
    marked = sorted((r.state, r.level) for r in rows if r.reported_at is not None)
    assert marked == [("sending", "act_and_report"), ("sent", "act_and_report"),
                      ("unsure", "act_and_report")]
    assert all(r.reported_at == r.updated_at for r in rows if r.reported_at is not None)
    assert await _sweep(rw) == 0
    assert _reports(rw, SENT_TITLE) == [] and _reports(rw, UNSURE_TITLE) == []
    before = {(r.id, r.reported_at) for r in _rows_of(rw, rw.a)}
    _exec_file_alone(rw.p.admin_engine, _migration_792())
    assert {(r.id, r.reported_at) for r in _rows_of(rw, rw.a)} == before


def test_dw7_the_backfill_binds_each_org_for_a_role_that_rls_binds(
    clean_b, app_engine,  # noqa: F811
) -> None:
    """The backfill block of 792, run as the NOSUPERUSER NOBYPASSRLS role.
    FORCE RLS binds it, so the block must bind each org in turn, or it
    changes no row and says nothing. A scratch owner is often a superuser,
    so the test above takes the other path of the block."""
    import re

    rw = clean_b
    _seed_open(rw)
    _seed_open(rw, org=rw.b, channel=rw.ch_b, reader=BOB, state=posts.UNSURE)
    sql = Path(_migration_792()).read_text(encoding="utf-8")
    block = re.search(r"DO \$backfill_reported_at\$.*?\$backfill_reported_at\$;", sql, re.S)
    assert block is not None
    with app_engine.begin() as c:
        assert c.execute(text("SELECT rolsuper OR rolbypassrls FROM pg_roles "
                              "WHERE rolname = current_user")).scalar() is False
        c.connection.cursor().execute(block.group(0))
    assert [r.reported_at is not None for r in _rows_of(rw, rw.a)] == [True]
    assert [r.reported_at is not None for r in _rows_of(rw, rw.b)] == [True]


# ── CH-TEAM-3d: the stored text of a computed post (migration 795) ─────────

#: The text that the fixed computation gives: two lines, with task titles.
STANDUP_TEXT = ("Standup for 2026-12-22\n"
                "Asha — done: 1 (Ship the brochure), focus: none, blocked: none\n"
                "Ben — done: none, focus: 1 (Price list draft), blocked: none")


def _migration_795() -> str:
    [path] = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
              if "COMMENT ON COLUMN team_channel_posts.digest_text" in p.read_text(encoding="utf-8")]
    return str(path)


def _standup_serialized(channel: str) -> dict:
    nodes = [_node("start", "trigger", {"kind": "schedule"}), _node("gate", "approval"),
             _node("post", "channel_post", {"channel_id": channel, "digest": "standup"}),
             _node("done", "output", {"value": "end"})]
    edges = [{"id": f"{a}->{b}", "source": a, "target": b}
             for a, b in (("start", "gate"), ("gate", "post"), ("post", "done"))]
    return compile_graph({"nodes": nodes, "edges": edges})


def _fixed_standup(monkeypatch: pytest.MonkeyPatch, body: str = STANDUP_TEXT) -> list[str]:
    """The computation gives *body*. Returns the list of the readers."""
    readers: list[str] = []

    async def compute(_db: Any, post: Any, reader: str) -> Any:
        assert post.digest == digest.STANDUP
        readers.append(reader)
        return digest.DigestPost(day=date(2026, 12, 22), text=body)

    monkeypatch.setattr(channel_post, "compute_digest", compute)
    return readers


async def _standup_at_act_and_report(ws: Any) -> tuple[str, dict]:
    """A published standup workflow of Asha, moved up to Act and report."""
    serialized = _standup_serialized(ws.ch)
    wid = _workflow(ws.p, ws.a, OWNER, "Standup", serialized)
    await _cap(ws, post_levels.ACT_AND_REPORT)
    done = await _put(ws, _user(OWNER, ws.a), post_levels.ACT_AND_REPORT, wid=wid)
    assert done["level"] == post_levels.ACT_AND_REPORT, done
    return wid, serialized


async def _start_standup(ws: Any, wid: str, serialized: dict) -> str:
    async def body() -> str:
        return await service.start_run(
            workflow_id=wid, workflow_name="Standup", version=1, serialized=serialized,
            trigger_kind="schedule", trigger_payload={"x": 1}, started_by="scheduler",
            organization_id=ws.a)

    return await _on_app(ws, body)


async def _standup_ready(ws: Any, monkeypatch: pytest.MonkeyPatch, *,
                         lose: bool = True) -> tuple[str, dict, list[Any]]:
    """A standup of Asha at Act and report, with the fixed computation and
    a spy on the send. *lose* drops the detached report of the run. Returns
    the workflow, its graph, and the list that the spy fills with the
    ``digest_text`` of each row at the send."""
    _fixed_standup(monkeypatch)
    if lose:
        _lose_the_report(monkeypatch)
    wid, serialized = await _standup_at_act_and_report(ws)
    real = channel_post._deliver
    at_send: list[Any] = []

    async def deliver(facts: Any, post: Any) -> Any:
        at_send.extend(r.digest_text for r in _posts(ws))
        return await real(facts, post)

    monkeypatch.setattr(channel_post, "_deliver", deliver)
    return wid, serialized, at_send


async def _lost_standup(ws: Any, monkeypatch: pytest.MonkeyPatch, *,
                        lose: bool = True) -> list[Any]:
    """One standup at Act and report that sent its post. *lose* drops its
    report. Returns ``digest_text`` of the row, read at the send."""
    wid, serialized, at_send = await _standup_ready(ws, monkeypatch, lose=lose)
    run_id = await _start_standup(ws, wid, serialized)
    assert _run(ws, run_id).status == "succeeded", _run(ws, run_id)
    return at_send


async def test_3d_dw1_a_lost_standup_report_holds_the_exact_text(rw, monkeypatch) -> None:
    """The owner answer 5bdbbf8a: the report shows the exact text. The run
    sends the standup at Act and report, and the process stops before the
    report. The row held the text before the send. After the grace, the
    sweep files ONE report with that exact text. Mutants F9 and F10 go red
    here."""
    at_send = await _lost_standup(rw, monkeypatch)
    assert at_send == [STANDUP_TEXT], "the claim did not store the text before the send"
    [(_blob, sent)] = rw.state["sends"]
    assert STANDUP_TEXT in sent["body_text"]
    [row] = _posts(rw)
    assert (row.state, row.level, row.reported_at, row.digest_text) == (
        "sent", "act_and_report", None, STANDUP_TEXT)
    assert _reports(rw, SENT_TITLE) == []
    _age(rw, 11)
    assert await _sweep(rw) == 1
    [report] = _reports(rw, SENT_TITLE)
    assert report.title == channel_post.report_sent_title(TITLE, STANDUP_TEXT)
    assert report.description.startswith(channel_post.REPORT_SENT_TEXT)
    assert STANDUP_TEXT in report.description
    assert channel_post.REPORT_NO_DIGEST_TEXT not in report.description
    assert channel_post.DIGEST_LABELS["standup"] not in report.description
    assert await _sweep(rw) == 0
    assert len(_reports(rw, SENT_TITLE)) == 1


async def test_3d_a_standup_row_with_no_text_gets_the_report_with_no_text(
    rw, monkeypatch,
) -> None:
    """A row from before migration 795 holds no text. The sweep files the
    report of today: the channel, the run and the words of
    ``REPORT_NO_DIGEST_TEXT``."""
    await _lost_standup(rw, monkeypatch)
    _admin_sql(rw.p, rw.a, "UPDATE team_channel_posts SET digest_text = NULL")
    _age(rw, 11)
    assert await _sweep(rw) == 1
    [report] = _reports(rw, SENT_TITLE)
    assert report.title.startswith(f'{SENT_TITLE} "{TITLE}" in the run ')
    assert channel_post.REPORT_NO_DIGEST_TEXT in report.description
    assert STANDUP_TEXT not in report.description


async def test_3d_dw2_a_literal_post_keeps_no_text_and_the_same_report(
    rw, monkeypatch,
) -> None:
    """A literal post at Act and report keeps NULL, because its config
    holds the text. Its swept report is the report of CH-TEAM-2f: the text
    of the pinned graph, word for word. Mutant F11 goes red here."""
    await _lost_run(rw, monkeypatch)
    [row] = _posts(rw)
    assert (row.state, row.level, row.digest_text) == ("sent", "act_and_report", None)
    _age(rw, 11)
    assert await _sweep(rw) == 1
    [report] = _reports(rw, SENT_TITLE)
    post = channel_post.pinned_post(rw.serialized, "post")
    assert post is not None and post.digest is None
    assert report.title == channel_post.report_sent_title(TITLE, TEXT)
    assert report.description == channel_post.report_sent_detail(TITLE, post)


async def test_3d_dw3_digest_text_is_a_nullable_text_and_795_runs_again(
    rw, monkeypatch,
) -> None:
    """The ladder applied 795. A second run, after a row holds a text,
    changes no row and adds no column. Mutant F12 goes red here."""
    shape = _admin_sql(rw.p, rw.a,
                       "SELECT data_type, is_nullable, column_default FROM "
                       "information_schema.columns WHERE table_name = 'team_channel_posts' "
                       "AND column_name = 'digest_text'")
    assert shape is not None, "migration 795 did not run"
    assert (shape.data_type, shape.is_nullable, shape.column_default) == ("text", "YES", None)
    await _lost_standup(rw, monkeypatch)
    before = [(r.id, r.digest_text, r.updated_at) for r in _posts(rw)]
    _exec_file_alone(rw.p.admin_engine, _migration_795())
    assert [(r.id, r.digest_text, r.updated_at) for r in _posts(rw)] == before
    count = _admin_sql(rw.p, rw.a,
                       "SELECT count(*) AS n FROM information_schema.columns WHERE "
                       "table_name = 'team_channel_posts' AND column_name = 'digest_text'")
    assert count.n == 1


def test_3d_dw4_digest_text_has_the_readers_of_its_table(clean_b, app_engine) -> None:  # noqa: F811
    """The column widens no reader. It holds no column grant, so each role
    reads it exactly when it reads the table. The FORCE RLS of 784 binds
    it: the app role bound to org B reads no text of org A. Mutant F13 goes
    red here."""
    rw = clean_b
    with rw.p.admin_engine.begin() as c:
        acl = c.execute(text(
            "SELECT attacl FROM pg_attribute WHERE attrelid = 'team_channel_posts'::regclass "
            "AND attname = 'digest_text'")).scalar_one()
        assert acl is None, f"a column grant on digest_text: {acl}"
        wider = c.execute(text(
            "SELECT rolname FROM pg_roles WHERE "
            "has_column_privilege(oid, 'team_channel_posts', 'digest_text', 'SELECT') "
            "<> has_table_privilege(oid, 'team_channel_posts', 'SELECT')")).fetchall()
        assert wider == []
    run = _seed_open(rw)
    _admin_sql(rw.p, rw.a, "UPDATE team_channel_posts SET digest_text = :t "
                           "WHERE run_id = CAST(:r AS uuid)", t=STANDUP_TEXT, r=run)
    with app_engine.begin() as c:
        assert c.execute(text("SELECT rolsuper OR rolbypassrls FROM pg_roles "
                              "WHERE rolname = current_user")).scalar() is False
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": rw.b})
        in_b = c.execute(text("SELECT digest_text FROM team_channel_posts")).fetchall()
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": rw.a})
        in_a = c.execute(text("SELECT digest_text FROM team_channel_posts")).fetchall()
    assert STANDUP_TEXT not in [r.digest_text for r in in_b]
    assert [r.digest_text for r in in_a] == [STANDUP_TEXT]


# ── CH-TEAM-3d: the text lives only until the report (review P2) ──────────


async def test_3d_the_run_report_clears_the_text(rw, monkeypatch) -> None:
    """The run files its own report (CH-TEAM-2e) with the text that it
    holds in memory. The claim of that report sets ``digest_text`` to NULL,
    so the task titles do not stay in the ledger. Mutant F15 goes red
    here."""
    at_send = await _lost_standup(rw, monkeypatch, lose=False)
    assert at_send == [STANDUP_TEXT]
    [row] = _posts(rw)
    assert (row.state, row.reported_at is not None) == ("sent", True)
    assert row.digest_text is None, "the report of the run kept the text"
    [report] = _reports(rw, SENT_TITLE)
    assert report.title == channel_post.report_sent_title(TITLE, STANDUP_TEXT)
    assert STANDUP_TEXT in report.description


async def test_3d_the_sweep_report_clears_the_text(rw, monkeypatch) -> None:
    """The sweep reads the text before its claim, and the claim sets it to
    NULL. The report holds the exact text. Mutant F15 goes red here."""
    await _lost_standup(rw, monkeypatch)
    [row] = _posts(rw)
    assert row.digest_text == STANDUP_TEXT
    _age(rw, 11)
    assert await _sweep(rw) == 1
    [row] = _posts(rw)
    assert row.reported_at is not None
    assert row.digest_text is None, "the swept report kept the text"
    [report] = _reports(rw, SENT_TITLE)
    assert STANDUP_TEXT in report.description
    assert channel_post.REPORT_NO_DIGEST_TEXT not in report.description


async def test_3d_a_failed_send_clears_the_text(rw, monkeypatch) -> None:
    """The adapter refuses before the send starts, so the row ends
    ``failed``. That row gets no report, so the finish sets the text to
    NULL. The claim stored it first. Mutant F16 goes red here."""
    from gateway.team_channels.adapters import ChannelSendRefused

    async def refuse() -> None:
        raise ChannelSendRefused("no_mailbox")

    wid, serialized, at_send = await _standup_ready(rw, monkeypatch)
    _use_adapter(refuse)
    run_id = await _start_standup(rw, wid, serialized)
    assert _run(rw, run_id).status == "failed", _run(rw, run_id)
    assert at_send == [STANDUP_TEXT], "the claim did not store the text before the send"
    [row] = _posts(rw)
    assert (row.state, row.reason, row.level, row.reported_at) == (
        "failed", "no_mailbox", "act_and_report", None)
    assert row.digest_text is None, "a failed row kept the text"
    _age(rw, 11)
    assert await _sweep(rw) == 0
    assert _reports(rw, SENT_TITLE) == [] and _reports(rw, UNSURE_TITLE) == []


async def test_3d_a_failed_run_report_keeps_the_text_for_the_sweep(rw, monkeypatch) -> None:
    """The report of the run fails in ``park.file_owner_report``. The fault
    rolls back the claim and its clear together, so the row keeps the text.
    The sweep after the grace files ONE report with that text, and then
    the text is NULL."""
    wid, serialized, _at_send = await _standup_ready(rw, monkeypatch, lose=False)
    real = park.file_owner_report
    calls = {"n": 0}

    async def first_fails(db: Any, **kw: Any) -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("the task store is down")
        return await real(db, **kw)

    monkeypatch.setattr(park, "file_owner_report", first_fails)
    run_id = await _start_standup(rw, wid, serialized)
    assert _run(rw, run_id).status == "succeeded", _run(rw, run_id)
    assert calls["n"] == 1, "the run did not try its report"
    [row] = _posts(rw)
    assert (row.state, row.reported_at, row.digest_text) == ("sent", None, STANDUP_TEXT)
    assert _reports(rw, SENT_TITLE) == []
    _age(rw, 11)
    assert await _sweep(rw) == 1
    [report] = _reports(rw, SENT_TITLE)
    assert report.title == channel_post.report_sent_title(TITLE, STANDUP_TEXT)
    assert STANDUP_TEXT in report.description
    [row] = _posts(rw)
    assert (row.reported_at is not None, row.digest_text) == (True, None)


async def test_3d_a_refused_standup_row_keeps_no_text(rw, monkeypatch) -> None:
    """Review P3. An admin pauses the posts. The standup at Act and report
    computes its text, and the claim writes a ``refused`` row. That row
    sent nothing, so it keeps NULL."""
    from gateway.db import tenant_session

    wid, serialized, at_send = await _standup_ready(rw, monkeypatch)

    async def pause() -> Any:
        async with tenant_session(rw.a) as db:
            return await posts.set_pause(db, paused=True, by="admin@a.test")

    await _on_app(rw, pause)
    run_id = await _start_standup(rw, wid, serialized)
    run = _run(rw, run_id)
    assert run.status == "failed" and "(paused)" in run.error, run
    assert at_send == [] and rw.state["sends"] == []
    [row] = _posts(rw)
    assert (row.state, row.reason, row.level, row.digest_text) == (
        "refused", posts.PAUSED, "act_and_report", None)


# ── CH-TEAM-3e: the text of a row older than the lookback (task 6450) ─────

def _age_run(ws: Any, run_id: str, minutes: float, org: str | None = None) -> None:
    """Move ``updated_at`` of the ledger row of *run_id* back *minutes*."""
    _admin_sql(ws.p, org or ws.a,
               "UPDATE team_channel_posts SET updated_at = now() - make_interval(secs => :s) "
               "WHERE run_id = CAST(:r AS uuid)", s=float(minutes) * 60.0, r=run_id)


def _seed_text(ws: Any, run_id: str, org: str | None = None) -> None:
    _admin_sql(ws.p, org or ws.a,
               "UPDATE team_channel_posts SET digest_text = :t WHERE run_id = CAST(:r AS uuid)",
               t=STANDUP_TEXT, r=run_id)


async def test_3e_dw1_a_row_older_than_the_lookback_loses_its_text(rw, monkeypatch) -> None:
    """A standup sent at Act and report and lost its report. The row is 25 h
    old, so the sweep files no report. One pass sets its text to NULL, and
    it leaves ``updated_at``, the state and ``reported_at`` as they were.
    Mutant F19 goes red here."""
    await _lost_standup(rw, monkeypatch)
    _age(rw, 25 * 60)
    [before] = _posts(rw)
    assert before.digest_text == STANDUP_TEXT
    assert await _sweep(rw) == 0
    [row] = _posts(rw)
    assert row.digest_text is None, "the row older than the lookback kept its text"
    assert (row.state, row.reported_at, row.updated_at) == (
        before.state, None, before.updated_at)
    assert _reports(rw, SENT_TITLE) == []
    assert await _sweep(rw) == 0
    assert _posts(rw)[0].digest_text is None


async def test_3e_dw2_a_row_inside_the_lookback_keeps_its_text_for_the_report(
    rw, monkeypatch,
) -> None:
    """Three open rows of one org, each with a text: one 5 min old (inside
    the grace, so no report this pass), one 23 h old and one 25 h old. One
    pass files the report of the 23 h row with its exact text, clears the
    text of the 25 h row, and leaves the text of the 5 min row for the
    report of a later pass. Mutant F18 goes red here, on the 5 min row."""
    fresh = _seed_open(rw)
    young = _seed_open(rw)
    old = _seed_open(rw)
    for run in (fresh, young, old):
        _seed_text(rw, run)
    _age_run(rw, fresh, 5)
    _age_run(rw, young, 23 * 60)
    _age_run(rw, old, 25 * 60)
    texts: list[Any] = []
    real = posts.open_reports

    async def spy(db: Any, **kw: Any) -> list[Any]:
        got = await real(db, **kw)
        texts.extend((r.run_id, r.digest_text) for r in got)
        return got

    monkeypatch.setattr(posts, "open_reports", spy)
    await _sweep(rw)
    assert texts == [(young, STANDUP_TEXT)], "the sweep read the old row or lost the text"
    by_run = {str(r.run_id): r for r in _posts(rw)}
    assert by_run[old].digest_text is None and by_run[old].reported_at is None
    assert by_run[young].reported_at is not None
    assert by_run[young].digest_text is None, "the claim of the report kept the text"
    assert (by_run[fresh].digest_text, by_run[fresh].reported_at) == (STANDUP_TEXT, None), \
        "the clear took the text of a row inside the lookback"


async def test_3e_an_org_off_the_lists_keeps_its_text(clean_b, monkeypatch) -> None:
    """Only org A is on the lists. An old row of org B keeps its text,
    because the sweep opens no session of org B. The old row of org A loses
    its text in the same pass."""
    rw = clean_b
    run_b = _seed_open(rw, org=rw.b, channel=rw.ch_b, reader=BOB)
    _seed_text(rw, run_b, org=rw.b)
    _age(rw, 25 * 60, org=rw.b)
    run_a = _seed_open(rw)
    _seed_text(rw, run_a)
    _age(rw, 25 * 60)
    await _sweep(rw)
    [row_b] = _rows_of(rw, rw.b)
    assert row_b.digest_text == STANDUP_TEXT
    [row_a] = _rows_of(rw, rw.a)
    assert row_a.digest_text is None
