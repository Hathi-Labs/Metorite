"""CH-TEAM-2d-2 — Mira's offer of the next level on a real Postgres (task 6327). R8.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-2d,
D131.5 and the owner answer 4a90cff3 (``after_edit``). Code:
``routes/workflows/channel_post_offer.py``, ``team_channels/posts.py`` (the
ledger half), ``park.post_streak_broken`` and migration 791
(``team_channel_posts.offered_at``). The hermetic half is
``tests/unit/test_workflow_channel_post_offer.py``.

The world is the world of ``test_workflow_channel_post_r8.py`` and of
``test_workflow_channel_post_ladder_r8.py``: the phase-4 catalog as its
NOSUPERUSER NOBYPASSRLS role, under FORCE RLS, with two orgs. Each approved
run is a real run: ``service.start_run`` parks, the owner answers, the scan
resumes, ``channel_post.run_post`` sends through the real email adapter and
then calls the offer. Only the decrypt and the mail provider are fakes.

⚠️ The daily cap of one channel is 10 posts (``posts.DAILY_CAP``). The
longest test sends 10.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_workflow_channel_post_offer_r8.py -v -rs

Without the database each test SKIPS, and the run reads green. A skip is not
a pass.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

from gateway.routes.workflows import channel_post_offer as offer
from gateway.routes.workflows import park
from gateway.team_channels import post_levels
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_workflow_channel_post_ladder_r8 import (  # noqa: F401
    _cap,
    _reports,
    _version,
    lw,
)
from tests.unit.test_workflow_channel_post_r8 import (  # noqa: F401
    OWNER,
    TEXT,
    _admin_rows,
    _admin_sql,
    _answer,
    _on_app,
    _park,
    _park_yes_scan,
    _posts,
    _run,
    _scan,
    _serialized,
    _set_snapshot_text,
    w,
    world,
)

pytestmark = _DB_GATE


@pytest.fixture
def ow(lw):  # noqa: F811 - the fixture of the ladder tests
    """The world of the ladder tests: no level, no cap, no extra version."""
    return lw

#: The start of the title of an offer task (``offer.offer_title``).
OFFER = 'Let "'
EDITED = TEXT + " Now with the new prices."


async def _approved_runs(ws: Any, n: int, serialized: dict | None = None) -> list[str]:
    """*n* runs, each parked, approved by the owner and sent."""
    runs = []
    for _ in range(n):
        run_id = await _park_yes_scan(ws, **({"serialized": serialized} if serialized else {}))
        assert _run(ws, run_id).status == "succeeded", _run(ws, run_id)
        runs.append(run_id)
    return runs


def _offers(ws: Any) -> list[Any]:
    return _reports(ws, OFFER)


def _marked(ws: Any) -> list[Any]:
    return [r for r in _posts(ws) if r.offered_at is not None]


def _level_row(ws: Any) -> Any:
    rows = _admin_rows(ws.p, ws.a, "SELECT * FROM workflow_channel_post_levels")
    return rows[0] if rows else None


# ── The shape of migration 791 ─────────────────────────────────────────────

def test_offered_at_is_a_nullable_time_on_the_ledger(ow) -> None:
    row = _admin_sql(ow.p, ow.a,
                     "SELECT data_type, is_nullable, column_default FROM "
                     "information_schema.columns WHERE table_name = 'team_channel_posts' "
                     "AND column_name = 'offered_at'")
    assert row is not None, "migration 791 did not run"
    assert (row.data_type, row.is_nullable, row.column_default) == (
        "timestamp with time zone", "YES", None)


# ── Done-when 1: five approved runs in a row bring ONE offer ───────────────

async def test_ac1_five_approved_runs_file_one_offer_and_a_sixth_files_none(ow) -> None:
    await _cap(ow, post_levels.ACT_AND_REPORT)
    await _approved_runs(ow, 4)
    assert _offers(ow) == [], "four runs are not five"
    await _approved_runs(ow, 1)
    [made] = _offers(ow)
    assert made.title == 'Let "Weekly post" post with no ask?'
    assert TEXT in made.description and "Act and report" in made.description
    rows = _posts(ow)
    assert [r.offered_at is not None for r in rows] == [False] * 4 + [True]
    await _approved_runs(ow, 1)
    assert len(_offers(ow)) == 1, "a sixth post filed a second offer"
    assert len(_marked(ow)) == 1
    assert _level_row(ow) is None, "the offer moved the level"


# ── Done-when 2: a break or a new digest inside the five files none ────────

@pytest.mark.parametrize("brk", ["reject", "expire", "refused"])
async def test_ac2_a_break_inside_the_five_files_no_offer(ow, brk: str) -> None:
    """One approved run, then the break, then four approved runs. The five
    newest sent rows hold one digest, but the break is inside them. One more
    approved run moves the break out of the row, and Mira offers."""
    await _cap(ow, post_levels.ACT_AND_REPORT)
    await _approved_runs(ow, 1)
    if brk == "reject":
        run_id, made = await _park(ow)
        await _answer(ow, made.id, "no")
        await _scan(ow)
        assert _run(ow, run_id).status == "cancelled", _run(ow, run_id)
    elif brk == "expire":
        _admin_sql(
            ow.p, ow.a,
            "INSERT INTO pm_decisions (organization_id, subject_id, decider, options, "
            "question, asked_by, source, payload, created_at, expires_at) VALUES "
            "(CAST(:o AS uuid), gen_random_uuid(), :d, CAST(:op AS jsonb), 'Post?', "
            "'system:workflow:x', 'auto', CAST(:pl AS jsonb), now() - interval '10 ms', "
            "now() - interval '5 ms')",
            d=OWNER, op=json.dumps([dict(o) for o in park.OPTIONS]),
            pl=json.dumps({"run_id": str(uuid.uuid4()), "pause_id": str(uuid.uuid4()),
                          "node_id": "gate", "workflow_id": ow.wf,
                          park.POST_DIGEST: "0" * 64}))
    else:
        run_id, made = await _park(ow)
        _set_snapshot_text(ow, run_id, EDITED)
        await _answer(ow, made.id)
        await _scan(ow)
        assert _run(ow, run_id).status == "failed", _run(ow, run_id)
    await _approved_runs(ow, 4)
    assert _offers(ow) == [], f"the {brk} inside the five did not break the row"
    assert _marked(ow) == []
    await _approved_runs(ow, 1)
    assert len(_offers(ow)) == 1


async def test_ac2_a_new_digest_inside_the_five_files_no_offer(ow) -> None:
    await _cap(ow, post_levels.ACT_AND_REPORT)
    await _approved_runs(ow, 3)
    edited = _serialized(ow.ch, [ow.t1, ow.t2], EDITED)
    _version(ow, edited)
    await _approved_runs(ow, 2, edited)
    assert len({r.post_digest for r in _posts(ow)}) == 2
    assert _offers(ow) == []
    await _approved_runs(ow, 2, edited)
    assert _offers(ow) == [], "four runs of the new text are not five"


# ── Done-when 3: after an edit and five new approved runs, ONE more offer ──

async def test_ac3_after_an_edit_and_five_new_runs_mira_offers_once_again(ow) -> None:
    await _cap(ow, post_levels.ACT_AND_REPORT)
    await _approved_runs(ow, 5)
    assert len(_offers(ow)) == 1
    edited = _serialized(ow.ch, [ow.t1, ow.t2], EDITED)
    _version(ow, edited)
    await _approved_runs(ow, 4, edited)
    assert len(_offers(ow)) == 1, "an offer came before five runs of the new text"
    await _approved_runs(ow, 1, edited)
    offers = _offers(ow)
    assert len(offers) == 2
    assert EDITED in offers[1].description
    assert len(_marked(ow)) == 2


async def test_ac3_an_edit_and_an_edit_back_is_an_edit(ow) -> None:
    """Text A five times (one offer), then text B once, then text A again.
    The last edit gives A after B, so five new runs of A bring a second
    offer. The first five rows move to yesterday, so the daily cap of the
    channel does not stop the test."""
    await _cap(ow, post_levels.ACT_AND_REPORT)
    await _approved_runs(ow, 5)
    assert len(_offers(ow)) == 1
    _admin_sql(ow.p, ow.a, "UPDATE team_channel_posts SET created_at = created_at - "
                           "interval '1 day'")
    edited = _serialized(ow.ch, [ow.t1, ow.t2], EDITED)
    _version(ow, edited)
    await _approved_runs(ow, 1, edited)
    _admin_sql(ow.p, ow.a,
               "INSERT INTO workflow_versions (workflow_id, version, serialized, published_by, "
               "organization_id) VALUES (:w, 3, CAST(:s AS jsonb), 'seed', CAST(:o AS uuid))",
               w=ow.wf, s=json.dumps(ow.serialized))
    _admin_sql(ow.p, ow.a, "UPDATE workflows SET latest_version = 3 WHERE id = :w", w=ow.wf)
    await _approved_runs(ow, 4)
    assert len(_offers(ow)) == 1
    await _approved_runs(ow, 1)
    assert len(_offers(ow)) == 2, "the edit back to the old text was not an edit"


# ── Done-when 4 on a real database: the cap of Ask each run ────────────────

async def test_ac4_a_cap_of_ask_each_run_files_no_offer(ow) -> None:
    await _approved_runs(ow, 5)
    assert _offers(ow) == [] and _marked(ow) == []


# ── A fault files nothing, and the run still succeeds ──────────────────────

async def test_a_fault_in_the_offer_files_nothing_and_the_run_succeeds(ow, monkeypatch) -> None:
    """The report raises after the mark. The transaction rolls back, so the
    mark goes too. The next approved run offers."""
    real = park.file_owner_report

    async def boom(*_a: Any, **_k: Any) -> str:
        raise RuntimeError("the task store is down")

    await _cap(ow, post_levels.ACT_AND_REPORT)
    monkeypatch.setattr(park, "file_owner_report", boom)
    await _approved_runs(ow, 5)
    assert _offers(ow) == [] and _marked(ow) == []
    monkeypatch.setattr(park, "file_owner_report", real)
    await _approved_runs(ow, 1)
    assert len(_offers(ow)) == 1 and len(_marked(ow)) == 1


# ── R8: org B never sees the offer of org A ────────────────────────────────

async def test_r8_org_b_never_sees_the_offer_of_org_a(ow, app_engine) -> None:  # noqa: F811
    await _cap(ow, post_levels.ACT_AND_REPORT)
    await _approved_runs(ow, 5)
    assert len(_offers(ow)) == 1
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ow.b})
        assert c.execute(text("SELECT count(*) FROM team_channel_posts")).scalar() == 0
        assert c.execute(text("SELECT count(*) FROM pm_tasks WHERE title LIKE :t"),
                         {"t": f"{OFFER}%"}).scalar() == 0

    async def as_b() -> Any:
        return await offer._offer(
            org=ow.b, workflow_id=ow.wf, node_id="post", gate="gate",
            digest=_posts(ow)[-1].post_digest, channel_id=ow.ch, text=TEXT)

    assert await _on_app(ow, as_b) is None, "org B reached the ledger of org A"
    assert len(_offers(ow)) == 1
