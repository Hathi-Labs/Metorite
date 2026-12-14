"""CH-TEAM-2d-2 — Mira's offer of the next level (task 6327). Hermetic.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-2d,
D131.5 and the owner answer 4a90cff3 (``after_edit``). Code:
``routes/workflows/channel_post_offer.py`` (the offer),
``team_channels/posts.py`` (``approved_streak``, ``offered_since_edit``,
``mark_offered``), ``park.post_streak_broken``, the call in
``channel_post.run_post``, and migration 786.

This file needs no database. The R8 half, with real runs, a second org, the
reject, the expiry and the edit, is
``tests/unit/test_workflow_channel_post_offer_r8.py``.

Done-when → test:

| # | Here | R8 file |
|---|---|---|
| 1 | ``test_five_approved_rows_with_one_digest_are_a_streak`` | ``test_ac1_five_approved_runs_file_one_offer_and_a_sixth_files_none`` |
| 2 | ``test_a_break_or_a_new_digest_is_no_streak`` | ``test_ac2_a_break_inside_the_five_files_no_offer``, ``test_ac2_a_new_digest_inside_the_five_files_no_offer`` |
| 3 | — | ``test_ac3_after_an_edit_and_five_new_runs_mira_offers_once_again``, ``test_ac3_an_edit_and_an_edit_back_is_an_edit`` |
| 4 | ``test_ac4_a_cap_of_ask_each_run_files_no_offer`` | ``test_ac4_a_cap_of_ask_each_run_files_no_offer`` |
| fault | ``test_a_fault_in_the_offer_never_fails_the_run``, ``test_a_slow_offer_files_nothing``, ``test_a_send_that_uses_the_budget_skips_the_offer_and_the_run_succeeds``, ``test_the_offer_ends_inside_the_budget_that_is_left`` | ``test_a_fault_in_the_offer_files_nothing_and_the_run_succeeds`` |
| R8 | — | ``test_r8_org_b_never_sees_the_offer_of_org_a`` |

**Mutations.** Each was run, and each turned the named test red. Then it was
reverted exactly.

| # | Mutant | Red |
|---|---|---|
| O1 | ``approved_streak`` takes four rows in place of ``OFFER_RUNS`` | ``test_five_approved_rows_with_one_digest_are_a_streak``, R8 ``test_ac1_*`` |
| O2 | ``post_streak_broken`` always answers False | R8 ``test_ac2_a_break_inside_the_five_files_no_offer[reject]`` and ``[expire]`` |
| O2b | ``approved_streak`` drops the rule of one digest | ``test_a_break_or_a_new_digest_is_no_streak[new-digest]`` |
| O3 | ``offered_since_edit`` finds any offer of the step | R8 ``test_ac3_after_an_edit_and_five_new_runs_mira_offers_once_again``, R8 ``test_ac3_an_edit_and_an_edit_back_is_an_edit`` |
| O3b | ``offered_since_edit`` drops the clause of the last edit | R8 ``test_ac3_an_edit_and_an_edit_back_is_an_edit`` |
| O4 | ``_offer`` drops the ``_up_facts`` call | ``test_ac4_a_cap_of_ask_each_run_files_no_offer``, R8 ``test_ac4_a_cap_of_ask_each_run_files_no_offer`` |
| O5 | ``offer_next_level`` waits ``OFFER_TIMEOUT`` and has no window | ``test_a_send_that_uses_the_budget_skips_the_offer_and_the_run_succeeds``, ``test_the_offer_ends_inside_the_budget_that_is_left`` |
"""

from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.workflows import channel_post, park, service, unattended
from gateway.routes.workflows import channel_post_offer as offer
from gateway.routes.workflows.engine import handlers
from gateway.routes.workflows.engine.graph import compile_graph
from gateway.team_channels import post_levels, posts

from tests.unit import _r8_lists as r8_lists

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_MIGRATIONS = _ROOT / "infra" / "postgres"

ORG = "0d4b8f5e-0000-4000-8000-0000000000e1"
CHANNEL = "6b2f1c3a-0000-4000-8000-0000000000e2"
TASK = "7c3e2d4b-0000-4000-8000-0000000000e3"
WID = "8d4f3e5c-0000-4000-8000-0000000000e4"
OWNER = "asha@offer.test"
TEXT = "The weekly price list is out."


def _node(nid: str, ntype: str, config: dict | None = None) -> dict:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": nid, "config": config or {}}}


def _serialized() -> dict:
    nodes = [_node("start", "trigger", {"kind": "schedule"}), _node("gate", "approval"),
             _node("post", "channel_post", {"channel_id": CHANNEL, "text": TEXT,
                                            "refs": [{"kind": "task", "id": TASK}]}),
             _node("done", "output", {"value": "end"})]
    edges = [{"id": f"{a}->{b}", "source": a, "target": b}
             for a, b in (("start", "gate"), ("gate", "post"), ("post", "done"))]
    return compile_graph({"nodes": nodes, "edges": edges})


def _digest() -> str:
    return channel_post.post_digest(CHANNEL, TEXT, [("task", TASK)], OWNER)


def _row(state: str = posts.SENT, digest: str | None = None,
         level: str = post_levels.ASK_EACH_RUN, decision: bool = True) -> Any:
    return SimpleNamespace(id=str(uuid.uuid4()), state=state, level=level,
                           decision_id=str(uuid.uuid4()) if decision else None,
                           post_digest=digest or _digest(), offered_at=None)


def _flags(monkeypatch: pytest.MonkeyPatch, org: str = ORG) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "team_channels_orgs", org, raising=False)
    monkeypatch.setattr(settings, "decisions_orgs", org, raising=False)
    monkeypatch.setattr(unattended, "get_settings",
                        lambda: SimpleNamespace(workflow_unattended_orgs=org))


# ── The suite lists and the migration ──────────────────────────────────────


def test_the_r8_half_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_workflow_channel_post_offer_r8.py" in r8_lists.must_run()


def test_migration_786_adds_one_nullable_column_and_nothing_else() -> None:
    """R6: expand only. The file is found by CONTENT, so a renumber at merge
    keeps the fence."""
    found = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
             if "ALTER TABLE team_channel_posts ADD COLUMN IF NOT EXISTS offered_at"
             in " ".join(p.read_text(encoding="utf-8").split())]
    assert len(found) == 1, found
    sql = found[0].read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    assert "ADD COLUMN IF NOT EXISTS offered_at TIMESTAMPTZ NULL" in body
    assert "SET LOCAL lock_timeout" in body
    assert body.count("ALTER TABLE") == 1
    for word in ("NOT NULL", "DEFAULT", "DROP ", "RENAME", "UPDATE ", "DELETE "):
        assert word not in body.upper(), word


# ── Done-when 1 and 2: the pure streak ─────────────────────────────────────


def test_five_approved_rows_with_one_digest_are_a_streak() -> None:
    rows = [_row() for _ in range(posts.OFFER_RUNS)]
    streak = posts.approved_streak(rows)
    assert streak is not None
    assert streak.post_id == rows[0].id, "the newest row takes the mark"
    assert streak.digest == _digest()
    assert streak.decision_ids == tuple(r.decision_id for r in rows)
    assert posts.approved_streak(rows[:4]) is None, "four rows are not five"
    assert posts.OFFER_RUNS == 5


@pytest.mark.parametrize("bad", [
    pytest.param(_row(state=posts.REFUSED), id="refused"),
    pytest.param(_row(state=posts.FAILED), id="failed"),
    pytest.param(_row(state=posts.UNSURE), id="unsure"),
    pytest.param(_row(level=post_levels.ACT_AND_REPORT, decision=False), id="act-and-report"),
    pytest.param(_row(decision=False), id="no-decision"),
    pytest.param(_row(digest="a" * 64), id="new-digest"),
])
def test_a_break_or_a_new_digest_is_no_streak(bad: Any) -> None:
    for at in range(posts.OFFER_RUNS):
        rows = [_row() for _ in range(posts.OFFER_RUNS)]
        rows[at] = bad
        assert posts.approved_streak(rows) is None, at


# ── The offer with a fake session ──────────────────────────────────────────


def _fake_offer(monkeypatch: pytest.MonkeyPatch, *, cap: str) -> dict[str, Any]:
    """The offer with each read faked, and the real ``_up_facts``. Returns
    what it wrote."""
    from gateway.routes.workflows import channel_post_level, publish
    from gateway.team_channels import store

    seen: dict[str, Any] = {"marked": [], "filed": [], "bumped": []}
    rows = [_row() for _ in range(posts.OFFER_RUNS)]
    wf = SimpleNamespace(id=WID, status="published", latest_version=1, owner_email=OWNER,
                         name="Weekly post")

    class _Db:
        async def execute(self, *_a: Any, **_k: Any) -> Any:  # the version read
            return SimpleNamespace(first=lambda: SimpleNamespace(serialized=_serialized()))

    @contextlib.asynccontextmanager
    async def _session(org: str) -> Any:
        assert org == ORG
        yield _Db()

    async def _recent(*_a: Any, **_k: Any) -> list[Any]:
        return rows

    async def _false(*_a: Any, **_k: Any) -> bool:
        return False

    async def _lock(_db: Any, _wid: str) -> Any:
        return wf

    async def _none(*_a: Any, **_k: Any) -> Any:
        return None

    async def _channel(*_a: Any, **_k: Any) -> Any:
        return SimpleNamespace(state="active", title="Sales floor", id=CHANNEL)

    async def _member(*_a: Any, **_k: Any) -> bool:
        return True

    async def _cap(*_a: Any, **_k: Any) -> Any:
        return post_levels.CapState(cap)

    async def _mark(_db: Any, post_id: str) -> bool:
        seen["marked"].append(post_id)
        return True

    async def _file(_db: Any, **kw: Any) -> str:
        seen["filed"].append(kw)
        return "task-1"

    async def _bump(org: str, owner: str) -> None:
        seen["bumped"].append(owner)

    monkeypatch.setattr(offer, "_tenant_session", _session)
    monkeypatch.setattr(posts, "recent_posts", _recent)
    monkeypatch.setattr(posts, "offered_since_edit", _false)
    monkeypatch.setattr(posts, "mark_offered", _mark)
    monkeypatch.setattr(park, "post_streak_broken", _false)
    monkeypatch.setattr(park, "_owner_in_org", _member)
    monkeypatch.setattr(park, "file_owner_report", _file)
    monkeypatch.setattr(park, "bump_owner_my_day", _bump)
    monkeypatch.setattr(publish, "_lock_workflow_or_404", _lock)
    monkeypatch.setattr(post_levels, "read_level", _none)
    monkeypatch.setattr(post_levels, "read_cap", _cap)
    monkeypatch.setattr(store, "resolve_channel", _channel)
    assert channel_post_level._up_facts is not None
    seen["rows"] = rows
    return seen


def _call_offer() -> bool:
    return asyncio.run(offer.offer_next_level(
        organization_id=ORG, workflow_id=WID, node_id="post", gate="gate", digest=_digest(),
        channel_id=CHANNEL, text=TEXT, started=time.monotonic()))


def test_the_offer_files_one_task_and_marks_the_newest_row(monkeypatch) -> None:
    """The control of done-when 4: a cap of Act and report files the offer."""
    seen = _fake_offer(monkeypatch, cap=post_levels.ACT_AND_REPORT)
    assert _call_offer() is True
    assert seen["marked"] == [seen["rows"][0].id]
    [filed] = seen["filed"]
    assert filed["owner"] == OWNER
    assert filed["title"] == 'Let "Weekly post" post with no ask?'
    assert TEXT in filed["description"] and "Sales floor" in filed["description"]
    assert seen["bumped"] == [OWNER]


def test_ac4_a_cap_of_ask_each_run_files_no_offer(monkeypatch) -> None:
    """Done-when 4. ``_up_facts`` refuses with ``above_cap``, so nothing is
    marked or filed. Mutant O4."""
    seen = _fake_offer(monkeypatch, cap=post_levels.ASK_EACH_RUN)
    assert _call_offer() is False
    assert seen["marked"] == [] and seen["filed"] == [] and seen["bumped"] == []


def test_a_step_at_act_and_report_gets_no_offer(monkeypatch) -> None:
    seen = _fake_offer(monkeypatch, cap=post_levels.ACT_AND_REPORT)

    async def _up(*_a: Any, **_k: Any) -> Any:
        return SimpleNamespace(level=post_levels.ACT_AND_REPORT)

    monkeypatch.setattr(post_levels, "read_level", _up)
    assert _call_offer() is False
    assert seen["marked"] == [] and seen["filed"] == []


def test_a_live_version_with_another_digest_gets_no_offer(monkeypatch) -> None:
    seen = _fake_offer(monkeypatch, cap=post_levels.ACT_AND_REPORT)
    assert asyncio.run(offer.offer_next_level(
        organization_id=ORG, workflow_id=WID, node_id="post", gate="gate", digest="b" * 64,
        channel_id=CHANNEL, text=TEXT, started=time.monotonic())) is False
    assert seen["marked"] == [] and seen["filed"] == []


@pytest.mark.parametrize("fact", ["offered", "broken"])
def test_an_old_offer_or_a_broken_row_gets_no_offer(monkeypatch, fact: str) -> None:
    seen = _fake_offer(monkeypatch, cap=post_levels.ACT_AND_REPORT)

    async def _true(*_a: Any, **_k: Any) -> bool:
        return True

    if fact == "offered":
        monkeypatch.setattr(posts, "offered_since_edit", _true)
    else:
        monkeypatch.setattr(park, "post_streak_broken", _true)
    assert _call_offer() is False
    assert seen["marked"] == [] and seen["filed"] == []


# ── A fault files nothing, and the run still succeeds ──────────────────────


def test_a_slow_offer_files_nothing(monkeypatch) -> None:
    async def _slow(**_k: Any) -> str:
        await asyncio.sleep(5)
        return OWNER

    monkeypatch.setattr(offer, "OFFER_TIMEOUT", 0.05)
    monkeypatch.setattr(offer, "_offer", _slow)
    assert _call_offer() is False


def _run_post(monkeypatch: pytest.MonkeyPatch, *, by_level: bool, send_s: float = 0.0,
              budget: float | None = None) -> tuple[Any, list[Any]]:
    """``run_post`` with the claim and the send faked. Returns the result
    and each call of the offer. *send_s* is the time of the send. With a
    *budget*, ``run_post`` runs under ``asyncio.wait_for``, as the runner
    runs a node."""
    _flags(monkeypatch)
    calls: list[Any] = []

    async def _claim(*_a: Any, **_k: Any) -> Any:
        return SimpleNamespace(may_send=True, post_id="post-1", reason="")

    async def _send(*_a: Any, **_k: Any) -> Any:
        await asyncio.sleep(send_s)
        return SimpleNamespace(sent=True, reason="", verdict=None)

    async def _owner(*_a: Any) -> tuple[str, str]:
        return "Weekly post", OWNER

    async def _report(*_a: Any, **_k: Any) -> None:
        return None

    async def _spy(**kw: Any) -> bool:
        calls.append(kw)
        return await real(**kw)

    real = offer.offer_next_level
    monkeypatch.setattr(channel_post, "_claim", _claim)
    monkeypatch.setattr(channel_post, "_claim_level", _claim)
    monkeypatch.setattr(channel_post, "_send", _send)
    monkeypatch.setattr(channel_post, "_report_sent", _report)
    monkeypatch.setattr(offer, "offer_next_level", _spy)
    grant = channel_post.LevelGrant(node_id="post", gate="gate", channel_id=CHANNEL,
                                    digest=_digest())
    parked = None if by_level else service.ParkedApproval(
        decision_id=str(uuid.uuid4()), pause_id=str(uuid.uuid4()), gate="gate")
    node = channel_post.run_post(
        organization_id=ORG, run_id=str(uuid.uuid4()), workflow_id=WID, node_id="post",
        serialized=_serialized(), parked=parked, test_run=False, owner_of=_owner,
        spent=set(), levels={"post": grant} if by_level else None)
    done = asyncio.run(node if budget is None else asyncio.wait_for(node, budget))
    return done, calls


def test_a_fault_in_the_offer_never_fails_the_run(monkeypatch) -> None:
    """The session of the offer raises. The post went, so ``run_post``
    answers ``sent`` as before."""

    @contextlib.asynccontextmanager
    async def _broken(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("the database is down")
        yield None  # pragma: no cover

    monkeypatch.setattr(offer, "_tenant_session", _broken)
    done, calls = _run_post(monkeypatch, by_level=False)
    assert done["sent"] is True and done["level"] == post_levels.ASK_EACH_RUN
    [call] = calls
    assert (call["organization_id"], call["workflow_id"], call["node_id"], call["gate"]) == (
        ORG, WID, "post", "gate")
    assert call["digest"] == _digest()


def _slow_check(monkeypatch: pytest.MonkeyPatch, seconds: float) -> dict[str, Any]:
    """The fakes of ``_offer`` with a cap of Act and report, so a check that
    ends files the offer. The read of the rows takes *seconds*."""
    seen = _fake_offer(monkeypatch, cap=post_levels.ACT_AND_REPORT)

    async def _slow_rows(*_a: Any, **_k: Any) -> list[Any]:
        await asyncio.sleep(seconds)
        return seen["rows"]

    monkeypatch.setattr(posts, "recent_posts", _slow_rows)
    return seen


def test_a_send_that_uses_the_budget_skips_the_offer_and_the_run_succeeds(monkeypatch) -> None:
    """The send uses 0.85 s of a node budget of 1 s. The offer does not run,
    so the node timeout does not cut it, the run answers ``sent``, and
    nothing is marked. Mutant O5: an offer with no window goes red."""
    monkeypatch.setitem(handlers.NODE_TIMEOUTS, "channel_post", 1.0)
    monkeypatch.setattr(offer, "OFFER_MARGIN", 0.1)
    monkeypatch.setattr(offer, "OFFER_MIN", 0.1)
    seen = _slow_check(monkeypatch, 0.5)
    done, calls = _run_post(monkeypatch, by_level=False, send_s=0.85, budget=1.0)
    assert done["sent"] is True
    assert len(calls) == 1
    assert seen["marked"] == [] and seen["filed"] == [] and seen["bumped"] == []


def test_the_offer_ends_inside_the_budget_that_is_left(monkeypatch) -> None:
    """The send uses 1 s of a node budget of 2 s. The check takes 5 s, so
    the window of 0.9 s cuts it. The run answers ``sent`` before the node
    timeout, and nothing is marked. Mutant O5 goes red here too."""
    monkeypatch.setitem(handlers.NODE_TIMEOUTS, "channel_post", 2.0)
    monkeypatch.setattr(offer, "OFFER_MARGIN", 0.1)
    monkeypatch.setattr(offer, "OFFER_MIN", 0.1)
    seen = _slow_check(monkeypatch, 5.0)
    done, _calls = _run_post(monkeypatch, by_level=False, send_s=1.0, budget=2.0)
    assert done["sent"] is True
    assert seen["marked"] == [] and seen["filed"] == []


def test_the_window_is_the_rest_of_the_node_budget() -> None:
    budget = handlers.NODE_TIMEOUTS["channel_post"]
    assert offer.offer_window(100.0, now=100.0) == offer.OFFER_TIMEOUT
    left = offer.offer_window(100.0, now=100.0 + budget - offer.OFFER_MARGIN - 2.0)
    assert left == pytest.approx(2.0)
    assert offer.offer_window(100.0, now=100.0 + budget) < offer.OFFER_MIN


def test_the_margin_keeps_ten_seconds_of_the_node_budget() -> None:
    """The real margin, not a patched one. With 9 s of the node budget left,
    the window is under ``OFFER_MIN``, so the offer does not run. A margin
    under 8 s goes red here."""
    budget = handlers.NODE_TIMEOUTS["channel_post"]
    assert offer.offer_window(0.0, now=budget - 9.0) < offer.OFFER_MIN
    assert offer.offer_window(0.0, now=budget - 12.0) == pytest.approx(2.0)


def test_a_skipped_offer_starts_no_check(monkeypatch) -> None:
    """Under ``OFFER_MIN`` the offer returns before ``_offer``: no read, no
    mark, no task. A removed ``OFFER_MIN`` check goes red here."""
    called: list[dict[str, Any]] = []

    async def _spy(**kwargs: Any) -> str:
        called.append(kwargs)
        return ""

    monkeypatch.setattr(offer, "_offer", _spy)
    budget = handlers.NODE_TIMEOUTS["channel_post"]
    started = time.monotonic() - budget + offer.OFFER_MARGIN + 0.5
    filed = asyncio.run(offer.offer_next_level(
        organization_id=ORG, workflow_id=WID, node_id="post", gate="gate",
        digest=_digest(), channel_id="ch", text="hello", started=started))
    assert filed is False
    assert called == []


def test_a_post_at_act_and_report_asks_for_no_offer(monkeypatch) -> None:
    done, calls = _run_post(monkeypatch, by_level=True)
    assert done["level"] == post_levels.ACT_AND_REPORT
    assert calls == []


# ── The source rules ───────────────────────────────────────────────────────


def test_the_offer_writes_no_ledger_row_and_no_level() -> None:
    """``posts.py`` stays the one writer of the ledger, and ``post_levels.py``
    the one writer of the level. The offer names neither table in a write."""
    code = (_GATEWAY / "routes" / "workflows" / "channel_post_offer.py").read_text(
        encoding="utf-8")
    flat = " ".join(code.split()).upper()
    for word in ("INSERT INTO", "UPDATE ", "DELETE FROM", "RAISE_LEVEL", "SET_BACK("):
        assert word not in flat, word
    assert "get_db(" not in code and "create_async_engine" not in code
