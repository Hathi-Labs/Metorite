"""CH-TEAM-2c — the climb to Act and report on a real Postgres (task 6009). R8.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3
``CH-TEAM-2c``. The hermetic half, with the pure choice, the route refusals,
the source scans and the mutation table, is
``tests/unit/test_workflow_channel_post_ladder.py``.

The world is the world of ``test_workflow_channel_post_r8.py``: the phase-4
catalog as its NOSUPERUSER NOBYPASSRLS role, under FORCE RLS, with two orgs.
Org A holds Asha (the workflow owner), Ben and Dora, and one email channel.
Org B holds Bob and its own channel. The real seams run: the level route,
the cap store, ``service.start_run``, ``_execute_run``,
``channel_post.run_post``, ``team_channels.posts``, ``send_to_channel`` and
the real email adapter. Only the decrypt and the mail provider are fakes, so
no mail leaves the test.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_workflow_channel_post_ladder_r8.py -v -rs

Without the database each test SKIPS, and the run reads green. A skip is not
a pass.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access
from fastapi import HTTPException
from gateway.routes.workflows import channel_post
from gateway.routes.workflows import channel_post_level as route
from gateway.routes.workflows.engine.handlers import NodeExecutionError
from gateway.team_channels import post_levels
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_workflow_channel_post_r8 import (  # noqa: F401
    OWNER,
    TEXT,
    _admin_rows,
    _admin_sql,
    _channel,
    _decisions,
    _email,
    _node,
    _on_app,
    _posts,
    _run,
    _serialized,
    _start,
    _use_adapter,
    _workflow,
    w,
    world,
)

pytestmark = _DB_GATE

BEN = _email("ben")


@pytest.fixture
def lw(w):  # noqa: F811 - the fixture of the post tests
    """The world of the post tests, with no level, no cap and no extra
    version left from the last test."""
    for org in (w.a, w.b):
        with w.p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM workflow_channel_post_levels"))
            c.execute(text("DELETE FROM org_settings WHERE key = :k"),
                      {"k": post_levels.CAP_KEY})
            c.execute(text("DELETE FROM workflow_versions WHERE workflow_id = :w "
                           "AND version > 1"), {"w": w.wf})
            c.execute(text("UPDATE workflows SET latest_version = 1, status = 'published' "
                           "WHERE id = :w"), {"w": w.wf})
            c.execute(text("UPDATE team_channels SET state = 'active', archived_at = NULL "
                           "WHERE created_by = 'maker@channel-post-r8.test'"))
    return w


# ── The steps of a test ────────────────────────────────────────────────────

def _user(email: str, org: str, *rights: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:workflows", *rights]),
                       organization_id=org)


class _Request:
    def __init__(self, body: Any) -> None:
        self.body = body

    async def json(self) -> Any:
        return self.body


async def _as(ws: Any, org: str, call: Any) -> Any:
    """Run one route call with *org* bound, as a request binds it."""
    from acb_common.db import bind_tenant, release_tenant

    async def body() -> Any:
        token = bind_tenant(org)
        try:
            return await call()
        finally:
            release_tenant(token)

    return await _on_app(ws, body)


async def _put(ws: Any, user: UserContext, level: Any, wid: str | None = None,
               node: str = "post") -> Any:
    payload = level if isinstance(level, dict) else {"level": level}
    return await _as(ws, user.organization_id, lambda: route.put_channel_post_level(
        wid or ws.wf, node, _Request(payload), user))


async def _get(ws: Any, user: UserContext, wid: str | None = None) -> Any:
    return await _as(ws, user.organization_id, lambda: route.get_channel_post_level(
        wid or ws.wf, "post", user))


async def _cap(ws: Any, level: str, org: str | None = None) -> None:
    from gateway.db import tenant_session

    async def body() -> Any:
        async with tenant_session(org or ws.a) as db:
            return await post_levels.set_cap(db, level=level, by="admin@a.test")

    await _on_app(ws, body)


async def _climb(ws: Any) -> dict[str, Any]:
    """The admin allows Act and report, and Asha moves the step up."""
    await _cap(ws, post_levels.ACT_AND_REPORT)
    done = await _put(ws, _user(OWNER, ws.a), post_levels.ACT_AND_REPORT)
    assert done["level"] == post_levels.ACT_AND_REPORT, done
    return done


def _level(ws: Any, org: str | None = None) -> Any:
    rows = _admin_rows(ws.p, org or ws.a, "SELECT * FROM workflow_channel_post_levels")
    return rows[0] if rows else None


def _reports(ws: Any, start: str) -> list[Any]:
    return _admin_rows(
        ws.p, ws.a,
        "SELECT t.title, t.description FROM pm_tasks t JOIN pm_projects p "
        "ON p.id = t.project_id WHERE p.personal_owner = :ow AND t.source = 'automation' "
        "AND t.title LIKE :s ORDER BY t.created_at", ow=OWNER, s=f"{start}%")


def _version(ws: Any, serialized: dict) -> None:
    """Publish version 2 of the workflow with *serialized*."""
    _admin_sql(ws.p, ws.a,
               "INSERT INTO workflow_versions (workflow_id, version, serialized, published_by, "
               "organization_id) VALUES (:w, 2, CAST(:s AS jsonb), 'seed', CAST(:o AS uuid))",
               w=ws.wf, s=json.dumps(serialized))
    _admin_sql(ws.p, ws.a, "UPDATE workflows SET latest_version = 2 WHERE id = :w", w=ws.wf)


# ── RLS and the shape ──────────────────────────────────────────────────────

def test_the_level_table_is_tenant_scoped_under_force_rls(lw, app_engine) -> None:  # noqa: F811
    _admin_sql(lw.p, lw.a,
               "INSERT INTO workflow_channel_post_levels (organization_id, workflow_id, node_id, "
               "channel_id, level, config_digest, version, set_by) VALUES (CAST(:o AS uuid), "
               "CAST(:w AS uuid), 'post', CAST(:c AS uuid), 'act_and_report', :d, 1, :b)",
               w=lw.wf, c=lw.ch, d="0" * 64, b=OWNER)
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": lw.b})
        assert c.execute(text("SELECT count(*) FROM workflow_channel_post_levels")).scalar() == 0
    with pytest.raises(Exception, match="row-level security"), app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": lw.a})
        c.execute(text(
            "INSERT INTO workflow_channel_post_levels (organization_id, workflow_id, node_id, "
            "channel_id, config_digest, version, set_by) VALUES (CAST(:b AS uuid), "
            "CAST(:w AS uuid), 'x', gen_random_uuid(), :d, 1, 'x@y.test')"),
            {"b": lw.b, "w": lw.wf, "d": "0" * 64})


def test_a_post_row_with_no_decision_must_be_act_and_report(lw) -> None:
    """Migration 785: the CHECK ``team_channel_posts_decision_or_level``."""
    insert = ("INSERT INTO team_channel_posts (organization_id, channel_id, workflow_id, "
              "run_id, node_id, reader, decision_id, post_digest, level) VALUES "
              "(CAST(:o AS uuid), CAST(:c AS uuid), CAST(:w AS uuid), gen_random_uuid(), "
              "'post', :r, NULL, :d, :lv)")
    with pytest.raises(Exception, match="team_channel_posts_decision_or_level"):
        _admin_sql(lw.p, lw.a, insert, c=lw.ch, w=lw.wf, r=OWNER, d="0" * 64,
                   lv="ask_each_run")
    _admin_sql(lw.p, lw.a, insert, c=lw.ch, w=lw.wf, r=OWNER, d="0" * 64, lv="act_and_report")
    assert [(r.level, r.decision_id) for r in _posts(lw)] == [("act_and_report", None)]


# ── Done-when 2: Act and report sends with no park, and reports ────────────

async def test_ac2_act_and_report_sends_with_no_park_and_reports(lw) -> None:
    done = await _climb(lw)
    assert (done["channel_id"], done["version"], done["set_by"]) == (lw.ch, 1, OWNER)
    run_id = await _start(lw)
    assert _run(lw, run_id).status == "succeeded", _run(lw, run_id)
    assert _decisions(lw, run_id) == []
    assert len(lw.state["sends"]) == 1
    [row] = _posts(lw)
    assert (row.state, row.level, row.decision_id) == ("sent", "act_and_report", None)
    [report] = _reports(lw, "Posted to")
    assert TEXT in report.description and f"/projects?task={lw.t1}" in report.description
    assert _level(lw).level == post_levels.ACT_AND_REPORT
    audit = _admin_rows(lw.p, lw.a, "SELECT user_email, detail FROM app_audit "
                                    "WHERE app_id = :w ORDER BY id DESC", w=lw.wf)[0]
    detail = audit.detail if isinstance(audit.detail, dict) else json.loads(audit.detail)
    assert audit.user_email == OWNER and detail["op"] == route.LEVEL_OP
    assert (detail["from"], detail["to"]) == ("ask_each_run", "act_and_report")
    got = await _get(lw, _user(BEN, lw.a))
    assert (got["level"], got["cap"]) == ("act_and_report", "act_and_report")


# ── Done-when 1: DW4, a post to another channel parks ──────────────────────

async def test_dw4_a_post_to_another_channel_parks_and_files_no_row(lw) -> None:
    await _climb(lw)
    other = _channel(lw.p, lw.a, "Other floor", [_email("asha"), _email("ben")])
    run_id = await _start(lw, serialized=_serialized(other, [lw.t1]))
    assert _run(lw, run_id).status == "paused", _run(lw, run_id)
    assert len(_decisions(lw, run_id)) == 1
    assert _posts(lw) == [] and lw.state["sends"] == []
    level = _level(lw)
    assert (level.level, level.reason) == ("ask_each_run", post_levels.CONFIG_CHANGED)
    [report] = _reports(lw, "Each post of")
    assert "(config_changed)" in report.description


# ── Done-when 3: three events set the level back ───────────────────────────

@pytest.mark.parametrize("change", ["text", "ref"])
async def test_ac3_a_changed_text_or_ref_in_a_new_version_sets_the_level_back(
    lw, change: str,
) -> None:
    await _climb(lw)
    serialized = (_serialized(lw.ch, [lw.t1, lw.t2], TEXT + " Also the old one.")
                  if change == "text" else _serialized(lw.ch, [lw.t1]))
    _version(lw, serialized)
    run_id = await _start(lw, serialized=serialized)
    assert _run(lw, run_id).status == "paused", _run(lw, run_id)
    assert _posts(lw) == [] and lw.state["sends"] == []
    assert (_level(lw).level, _level(lw).reason) == ("ask_each_run", "config_changed")


async def test_ac3_a_failed_run_sets_the_level_back(lw) -> None:
    from gateway.team_channels.adapters import ChannelSendRefused

    async def refuse() -> None:
        raise ChannelSendRefused("no_mailbox")

    await _climb(lw)
    _use_adapter(refuse)
    run_id = await _start(lw)
    assert _run(lw, run_id).status == "failed", _run(lw, run_id)
    assert (_level(lw).level, _level(lw).reason) == ("ask_each_run", post_levels.RUN_FAILED)
    [report] = _reports(lw, "Each post of")
    assert "(run_failed)" in report.description
    assert _reports(lw, "Posted to") == []


def _audits(ws: Any) -> int:
    return len(_admin_rows(ws.p, ws.a, "SELECT 1 FROM app_audit WHERE app_id = :w", w=ws.wf))


async def test_ac3_the_owner_undo_sets_the_level_back_and_the_next_run_parks(lw) -> None:
    before = _audits(lw)
    await _climb(lw)
    done = await _put(lw, _user(OWNER, lw.a), post_levels.ASK_EACH_RUN)
    assert (done["level"], done["reason"]) == ("ask_each_run", post_levels.OWNER_UNDO)
    assert _reports(lw, "Each post of") == [], "the owner did the Undo, so no report"
    run_id = await _start(lw)
    assert _run(lw, run_id).status == "paused"
    assert _posts(lw) == [] and lw.state["sends"] == []
    assert _audits(lw) - before == 2, "one audit row for each move"


# ── Done-when 4: the admin cap ─────────────────────────────────────────────

@pytest.mark.parametrize("cap", [None, post_levels.ASK_EACH_RUN])
async def test_ac4_a_put_above_the_cap_answers_409(lw, cap: str | None) -> None:
    if cap is not None:
        await _cap(lw, cap)
    with pytest.raises(HTTPException) as refused:
        await _put(lw, _user(OWNER, lw.a), post_levels.ACT_AND_REPORT)
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == route.ABOVE_CAP
    assert _level(lw) is None


async def test_ac4_a_lower_cap_parks_the_next_run(lw) -> None:
    await _climb(lw)
    await _cap(lw, post_levels.ASK_EACH_RUN)
    run_id = await _start(lw)
    assert _run(lw, run_id).status == "paused", _run(lw, run_id)
    assert _posts(lw) == [] and lw.state["sends"] == []
    assert _level(lw).level == post_levels.ACT_AND_REPORT, "the cap parks, the level stays"


async def test_the_cap_of_org_a_never_opens_org_b(lw) -> None:
    from gateway.db import tenant_session

    await _cap(lw, post_levels.ACT_AND_REPORT)

    async def read_b() -> str:
        async with tenant_session(lw.b) as db:
            return (await post_levels.read_cap(db)).level

    assert await _on_app(lw, read_b) == post_levels.ASK_EACH_RUN


@pytest.mark.parametrize("fact", ["disabled", "archived"])
async def test_an_up_move_needs_a_published_workflow_and_an_active_channel(
    lw, fact: str,
) -> None:
    await _cap(lw, post_levels.ACT_AND_REPORT)
    if fact == "disabled":
        _admin_sql(lw.p, lw.a, "UPDATE workflows SET status = 'disabled' WHERE id = :w",
                   w=lw.wf)
    else:
        _admin_sql(lw.p, lw.a, "UPDATE team_channels SET state = 'archived', archived_at = now() "
                               "WHERE id = CAST(:c AS uuid)", c=lw.ch)
    with pytest.raises(HTTPException) as refused:
        await _put(lw, _user(OWNER, lw.a), post_levels.ACT_AND_REPORT)
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == (
        route.NOT_PUBLISHED if fact == "disabled" else route.NO_CHANNEL)
    assert _level(lw) is None


# ── Done-when 5: only the owner moves up, in its own org ───────────────────

async def test_ac5_a_member_who_is_not_the_owner_gets_403(lw) -> None:
    await _cap(lw, post_levels.ACT_AND_REPORT)
    for user in (_user(BEN, lw.a), _user(BEN, lw.a, route.ACCESS_MANAGE)):
        with pytest.raises(HTTPException) as refused:
            await _put(lw, user, post_levels.ACT_AND_REPORT)
        assert refused.value.status_code == 403
    assert _level(lw) is None


async def test_ac5_an_admin_moves_the_level_down_and_the_owner_is_told(lw) -> None:
    await _climb(lw)
    done = await _put(lw, _user(BEN, lw.a, route.ACCESS_MANAGE), post_levels.ASK_EACH_RUN)
    assert (done["level"], done["reason"], done["set_by"]) == (
        "ask_each_run", post_levels.ADMIN_DOWN, BEN)
    [report] = _reports(lw, "Each post of")
    assert "(admin_down)" in report.description


async def test_ac5_a_workflow_of_org_b_answers_404(lw) -> None:
    wf_b = _workflow(lw.p, lw.b, _email("bob"), "B post", _serialized(lw.ch_b, []))
    await _cap(lw, post_levels.ACT_AND_REPORT)
    for call in (lambda: _put(lw, _user(OWNER, lw.a), post_levels.ACT_AND_REPORT, wf_b),
                 lambda: _get(lw, _user(OWNER, lw.a), wf_b)):
        with pytest.raises(HTTPException) as refused:
            await call()
        assert refused.value.status_code == 404
    with pytest.raises(HTTPException) as dark:
        await _as(lw, lw.b, lambda: route.require_channel_post_flag(_user(_email("bob"), lw.b)))
    assert dark.value.status_code == 404, "org B is off the flag"
    assert _level(lw, lw.b) is None


async def test_ac5_a_body_that_names_an_owner_answers_422(lw) -> None:
    await _cap(lw, post_levels.ACT_AND_REPORT)
    with pytest.raises(HTTPException) as refused:
        await _put(lw, _user(BEN, lw.a), {"level": "act_and_report", "owner_email": BEN})
    assert refused.value.status_code == 422
    assert _level(lw) is None


# ── Done-when 6: a level that moves down before the claim stops the send ───

@pytest.mark.parametrize("move", ["undo", "cap"])
async def test_ac6_a_down_move_between_the_gate_and_the_claim_stops_the_send(
    lw, move: str,
) -> None:
    from gateway.routes.workflows import service

    await _climb(lw)
    grant = channel_post.LevelGrant(
        node_id="post", gate="gate", channel_id=lw.ch,
        digest=channel_post.post_digest(lw.ch, TEXT, [("task", lw.t1), ("task", lw.t2)],
                                        OWNER))
    if move == "undo":
        await _put(lw, _user(OWNER, lw.a), post_levels.ASK_EACH_RUN)
    else:
        await _cap(lw, post_levels.ASK_EACH_RUN)
    run_id = str(uuid.uuid4())

    async def post() -> Any:
        return await channel_post.run_post(
            organization_id=lw.a, run_id=run_id, workflow_id=lw.wf, node_id="post",
            serialized=lw.serialized, parked=None, test_run=False,
            owner_of=service._workflow_owner, spent=set(), levels={"post": grant})

    with pytest.raises(NodeExecutionError, match=r"\(level_changed\)"):
        await _on_app(lw, post)
    assert lw.state["sends"] == []
    [row] = _posts(lw)
    assert (row.state, row.reason, row.level, row.decision_id) == (
        "refused", channel_post.LEVEL_CHANGED, "act_and_report", None)


# ── Review P1: the grant clears the post and nothing else (D131.3) ─────────

def _with_hook(ws: Any, where: str) -> dict:
    """The graph of the world with an ``http.request`` step under the gate:
    beside the post (``beside``) or after it (``after``). Publish accepts
    each shape."""
    from gateway.routes.workflows.engine.graph import compile_graph

    post = {"channel_id": ws.ch, "text": TEXT,
            "refs": [{"kind": "task", "id": r} for r in (ws.t1, ws.t2)]}
    nodes = [_node("start", "trigger", {"kind": "schedule"}), _node("gate", "approval"),
             _node("post", "channel_post", post),
             _node("done", "output", {"value": "end"}),
             _node("hook", "tool", {"action": "http.request",
                                    "args": {"method": "POST",
                                             "url": "https://example.test/hook"}})]
    pairs = [("start", "gate"), ("gate", "post"), ("post", "done")]
    pairs.append(("gate", "hook") if where == "beside" else ("post", "hook"))
    edges = [{"id": f"{a}->{b}", "source": a, "target": b} for a, b in pairs]
    return compile_graph({"nodes": nodes, "edges": edges})


def _spy_tools(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each tool the run calls, and no tool leaves the test."""
    from gateway.routes.workflows import service

    called: list[str] = []

    async def _tool(action: str, args: dict, actor: str) -> dict:
        called.append(action)
        return {"ok": True}

    async def _http(args: dict, actor: str, *, organization_id: str | None) -> dict:
        return await _tool("http.request", args, actor)

    monkeypatch.setattr(service, "execute_tool", _tool)
    monkeypatch.setattr(service, "http_request", _http)
    return called


@pytest.mark.parametrize("where", ["beside", "after"])
async def test_p1_an_up_move_with_a_step_beside_or_after_the_post_answers_409(
    lw, where: str,
) -> None:
    await _cap(lw, post_levels.ACT_AND_REPORT)
    _version(lw, _with_hook(lw, where))
    with pytest.raises(HTTPException) as refused:
        await _put(lw, _user(OWNER, lw.a), post_levels.ACT_AND_REPORT)
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == route.SCOPE_NOT_POST_ONLY
    assert _level(lw) is None


async def test_p1_a_new_branch_under_the_gate_parks_and_sets_the_level_back(
    lw, monkeypatch,
) -> None:
    """Review P1. The owner moves the step up on a graph of the post only.
    Then version 2 adds an ``http.request`` beside the post, under the same
    gate. The post config is the same, so the digest is the same. The next
    run parks, the request does not run, and the level goes back
    (``scope_changed``) with one report for the owner. Mutant L7."""
    called = _spy_tools(monkeypatch)
    await _climb(lw)
    serialized = _with_hook(lw, "beside")
    _version(lw, serialized)
    run_id = await _start(lw, serialized=serialized)
    assert _run(lw, run_id).status == "paused", _run(lw, run_id)
    assert called == [], "the request ran with no approval"
    assert len(_decisions(lw, run_id)) == 1
    assert _posts(lw) == [] and lw.state["sends"] == []
    level = _level(lw)
    assert (level.level, level.reason) == ("ask_each_run", post_levels.SCOPE_CHANGED)
    [report] = _reports(lw, "Each post of")
    assert "(scope_changed)" in report.description
    assert _reports(lw, "Posted to") == []


# ── Review: a send that ends unsure at Act and report files a report ───────

async def test_an_unsure_send_at_act_and_report_files_one_report(lw) -> None:
    """A raise inside the adapter may come after the mail left. The row is
    ``unsure``, and the owner gets one report that says the mail may have
    gone, with the channel and the text. No report says it went."""

    async def boom() -> None:
        raise RuntimeError("the line dropped after the send")

    await _climb(lw)
    _use_adapter(boom)
    run_id = await _start(lw)
    assert _run(lw, run_id).status == "failed", _run(lw, run_id)
    [row] = _posts(lw)
    assert (row.state, row.level) == ("unsure", "act_and_report")
    [report] = _reports(lw, "May have posted to")
    assert "may have gone" in report.description and TEXT in report.description
    assert "Channel: " in report.description
    assert _reports(lw, "Posted to") == []


async def test_a_cancelled_send_at_act_and_report_files_one_report(lw, monkeypatch) -> None:
    """The engine cancels the node at its timeout, after the claim. The row
    is ``unsure`` (``cancelled``), and the owner gets the same report."""
    from gateway.routes.workflows.engine import handlers

    async def hang() -> None:
        await asyncio.sleep(30)

    await _climb(lw)
    _use_adapter(hang)
    monkeypatch.setitem(handlers.NODE_TIMEOUTS, "channel_post", 1.0)
    run_id = await _start(lw)
    assert _run(lw, run_id).status == "failed", _run(lw, run_id)
    [row] = _posts(lw)
    assert (row.state, row.level) == ("unsure", "act_and_report")
    [report] = _reports(lw, "May have posted to")
    assert "may have gone" in report.description


# ── CH-TEAM-2e: a send that uses the budget keeps the run and the level ────

async def test_e1_a_send_that_uses_the_budget_succeeds_and_keeps_the_level(
    lw, monkeypatch,
) -> None:
    """CH-TEAM-2e (task 6332). The send uses most of the node budget at Act
    and report. The report runs after the node, so the node timeout cannot
    cut it. The run succeeds, the row is ``sent``, the level stays, and the
    owner gets exactly ONE report (D131.3). ``_start`` waits for the
    detached report task (``_drain``)."""
    from gateway.routes.workflows.engine import handlers

    async def slow() -> None:
        await asyncio.sleep(1.2)

    await _climb(lw)
    _use_adapter(slow)
    monkeypatch.setitem(handlers.NODE_TIMEOUTS, "channel_post", 2.0)
    run_id = await _start(lw)
    assert _run(lw, run_id).status == "succeeded", _run(lw, run_id)
    assert not channel_post._REPORT_TASKS, "a report task is still open"
    [row] = _posts(lw)
    assert (row.state, row.level) == ("sent", "act_and_report")
    assert _level(lw).level == post_levels.ACT_AND_REPORT
    [report] = _reports(lw, "Posted to")
    assert TEXT in report.description
    assert _reports(lw, "Each post of") == []
