"""CH-TEAM-2d-1 (task 6314): the chat tool that moves a post level, on a real Postgres. R8.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-2d.
The hermetic half is ``tests/unit/test_studio_workflow_level_tool.py``.

The tool runs as it does in a chat. It calls the routes over HTTP: an
``httpx.ASGITransport`` carries each request into a FastAPI app that holds the
REAL workflows router. The app reads the member from ``X-User-Email``, as the
internal bearer path of the gateway does, and the org of the chat. Each
handler opens ``tenant_session()`` on the phase-4 promoted scratch database,
as the non-privileged app role, so FORCE RLS binds each statement.

The world is the world of ``test_workflow_channel_post_ladder_r8.py``: Asha
owns the workflow ``Weekly post`` in org A, with one email channel. Ben is a
member of org A who does not own it. Org B has no such workflow.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_workflow_level_tool_r8.py -v -rs

Without the database each test SKIPS, and the run reads green. A skip is not
a pass.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

import httpx
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from acb_skills import ask_tools, egress
from acb_skills import studio_tools as st
from fastapi import FastAPI, Request
from gateway.routes.workflows import channel_post_level as route
from gateway.routes.workflows import core, unattended
from gateway.team_channels import post_levels

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_workflow_channel_post_ladder_r8 import (  # noqa: F401
    BEN,
    _as,
    _audits,
    _cap,
    _level,
    _put,
    _user,
    _version,
    _with_hook,
    lw,
)
from tests.unit.test_workflow_channel_post_r8 import (  # noqa: F401
    OWNER,
    TEXT,
    TITLE,
    _admin_sql,
    _email,
    _node,
    _posts,
    _run,
    _serialized,
    _start,
    w,
    world,
)

pytestmark = _DB_GATE

BOB = _email("bob")


@pytest.fixture
def tool(lw, monkeypatch):  # noqa: F811 - the fixture of the ladder tests
    """The ladder world, with the tool wired to the REAL workflows router as
    the member of the chat. Each card answers Approve, and ``between`` runs
    while the card is open."""
    chat = SimpleNamespace(email=OWNER, org=lw.a)
    app = FastAPI()
    app.include_router(core.router)

    async def as_member(request: Request) -> UserContext:
        return UserContext(email=request.headers.get("X-User-Email", ""),
                           role=UserRole.EMPLOYEE, organization_id=chat.org,
                           access=build_access(["feature:workflows"]))

    app.dependency_overrides[get_current_user] = as_member
    real = httpx.AsyncClient
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.ASGITransport(app=app), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: chat.email)

    async def clear(ctx=None) -> bool:
        return False

    monkeypatch.setattr(egress, "write_must_show_card", clear)
    monkeypatch.setattr(egress, "chat_is_held", clear)
    cards: list[dict[str, Any]] = []
    hooks: dict[str, Any] = {"between": None}

    async def card(title, detail="", context="", **kw):
        cards.append({"title": title, "detail": detail, "context": str(context)})
        if hooks["between"] is not None:
            hooks["between"]()
        return True  # the member picks Approve

    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    return SimpleNamespace(w=lw, chat=chat, cards=cards, hooks=hooks, app=app)


async def _move(t: Any, level: str, *, email: str = OWNER, org: str | None = None) -> Any:
    """One call of the tool as *email* in *org*, with the org bound as the
    run boundary of a chat binds it."""
    t.chat.email, t.chat.org = email, org or t.w.a
    return await _as(t.w, t.chat.org, lambda: st.studio_workflow_post_level(
        t.w.wf, "post", level))


def _line(card: dict[str, Any], lead: str) -> str:
    [found] = [r for r in card["context"].split("\n") if r.startswith(lead)]
    return found[len(lead):]


# ── 2. The up-move: ONE card from the live version, ONE PUT ───────────────

async def test_r8_the_owner_moves_the_step_up_after_one_card(tool) -> None:
    await _cap(tool.w, post_levels.ACT_AND_REPORT)
    before = _audits(tool.w)
    out = await _move(tool, st.POST_LEVEL_ACT)
    assert out["ok"] is True and out["decision"] == "approved", out
    assert (out["level"], out["version"]) == (post_levels.ACT_AND_REPORT, 1)
    [card] = tool.cards
    assert _line(card, "Channel: ") == f"«{TITLE}»"
    assert _line(card, "Post text: ") == f"«{TEXT}»"
    assert _line(card, "Version: ") == "1, the live version."
    assert _line(card, "Links to records: ") == "2"
    row = _level(tool.w)
    assert (row.level, row.set_by, row.version) == (post_levels.ACT_AND_REPORT, OWNER, 1)
    assert _audits(tool.w) == before + 1  # ONE PUT, one audit row


async def test_r8_a_new_version_while_the_card_is_open_sends_nothing(tool) -> None:
    """The draft of a workflow can differ from its live version, so the card
    reads the version. A publish while the card is open changes it, and the
    tool sends no PUT."""
    await _cap(tool.w, post_levels.ACT_AND_REPORT)
    before = _audits(tool.w)
    tool.hooks["between"] = lambda: _version(
        tool.w, _serialized(tool.w.ch, [tool.w.t1], "Another text."))
    out = await _move(tool, st.POST_LEVEL_ACT)
    assert out["ok"] is False and out["decision"] == "approved", out
    assert out["errors"][0]["message"] == st._WFL_CHANGED
    assert len(tool.cards) == 1
    assert _level(tool.w) is None and _audits(tool.w) == before


async def test_r8_a_level_moved_while_the_card_is_open_sends_nothing(tool) -> None:
    await _cap(tool.w, post_levels.ACT_AND_REPORT)

    def moved() -> None:
        _admin_sql(tool.w.p, tool.w.a,
                   "INSERT INTO workflow_channel_post_levels (organization_id, workflow_id, "
                   "node_id, channel_id, level, config_digest, version, set_by) VALUES "
                   "(CAST(:o AS uuid), CAST(:w AS uuid), 'post', CAST(:c AS uuid), "
                   "'act_and_report', :d, 1, 'other@a.test')",
                   w=tool.w.wf, c=tool.w.ch, d="0" * 64)

    tool.hooks["between"] = moved
    out = await _move(tool, st.POST_LEVEL_ACT)
    assert out["errors"][0]["message"] == st._WFL_CHANGED, out
    assert _level(tool.w).set_by == "other@a.test"  # the tool wrote nothing


# ── 1. 403 and 404 show no card ───────────────────────────────────────────

async def test_r8_a_member_who_does_not_own_it_gets_the_403_and_no_card(tool) -> None:
    await _cap(tool.w, post_levels.ACT_AND_REPORT)
    out = await _move(tool, st.POST_LEVEL_ACT, email=BEN)
    assert (out["ok"], out["status"]) == (False, 403), out
    assert out["errors"][0]["message"] == st.ROUTE_NOT_OWNER_UP
    assert tool.cards == [] and _level(tool.w) is None


async def test_r8_the_route_itself_refuses_a_put_of_a_member_who_does_not_own_it(tool) -> None:
    """The tool check is a courtesy: the route is the gate. A PUT that skips
    the tool gets the same words."""
    from fastapi import HTTPException

    from tests.unit.test_workflow_channel_post_ladder_r8 import _put, _user

    await _cap(tool.w, post_levels.ACT_AND_REPORT)
    with pytest.raises(HTTPException) as refused:
        await _put(tool.w, _user(BEN, tool.w.a), post_levels.ACT_AND_REPORT)
    assert (refused.value.status_code, refused.value.detail) == (403, st.ROUTE_NOT_OWNER_UP)


async def test_r8_a_workflow_of_another_org_is_a_404_with_no_card(tool, monkeypatch) -> None:
    """Org B is on each flag, so the 404 is the one of FORCE RLS."""
    both = f"{tool.w.a},{tool.w.b}"
    settings = get_settings()
    monkeypatch.setattr(settings, "team_channels_orgs", both, raising=False)
    monkeypatch.setattr(settings, "decisions_orgs", both, raising=False)
    monkeypatch.setattr(unattended, "get_settings",
                        lambda: SimpleNamespace(workflow_unattended_orgs=both))
    out = await _move(tool, st.POST_LEVEL_ACT, email=BOB, org=tool.w.b)
    assert (out["ok"], out["status"]) == (False, 404), out
    assert out["errors"][0]["message"] == "Workflow not found"
    assert tool.cards == [] and _level(tool.w) is None


# ── 3. A 409 comes back with the words of the route ─────────────────────────

async def test_r8_a_wider_scope_gives_the_409_words_of_the_route_and_no_card(tool) -> None:
    await _cap(tool.w, post_levels.ACT_AND_REPORT)
    _version(tool.w, _with_hook(tool.w, "beside"))
    out = await _move(tool, st.POST_LEVEL_ACT)
    assert (out["status"], out["code"]) == (409, route.SCOPE_NOT_POST_ONLY), out
    assert out["errors"][0]["message"] == route._WORDS[route.SCOPE_NOT_POST_ONLY]
    assert tool.cards == [] and _level(tool.w) is None


async def test_r8_a_cap_below_the_level_gives_its_409_and_no_card(tool) -> None:
    out = await _move(tool, st.POST_LEVEL_ACT)  # no cap row: Ask each run
    assert (out["status"], out["code"]) == (409, route.ABOVE_CAP), out
    assert tool.cards == [] and _level(tool.w) is None


# ── 5. The down-move follows _must_ask ────────────────────────────────────

async def test_r8_the_owner_undo_in_a_clear_chat_sends_one_put_with_no_card(tool) -> None:
    await _cap(tool.w, post_levels.ACT_AND_REPORT)
    await _move(tool, st.POST_LEVEL_ACT)
    tool.cards.clear()
    out = await _move(tool, st.POST_LEVEL_ASK)
    assert out["ok"] is True and out["level"] == post_levels.ASK_EACH_RUN, out
    assert tool.cards == []
    row = _level(tool.w)
    assert (row.level, row.reason) == (post_levels.ASK_EACH_RUN, post_levels.OWNER_UNDO)


# ── The fix round of task 6314: the view, the Undo and the digest ──────────

async def _view(t: Any, email: str, org: str | None = None) -> httpx.Response:
    """``GET /workflows/{id}/channel-posts/post`` over HTTP, so each route
    dependency runs. The fixture routes ``httpx.AsyncClient`` into the app."""
    async def call() -> httpx.Response:
        async with httpx.AsyncClient(base_url="http://gw") as client:
            return await client.get(f"/workflows/{t.w.wf}/channel-posts/post",
                                    headers={"X-User-Email": email})

    t.chat.org = org or t.w.a
    return await _as(t.w, t.chat.org, call)


def _publish(ws: Any, version: int, serialized: dict) -> None:
    """Publish *version* of the workflow with *serialized*."""
    _admin_sql(ws.p, ws.a,
               "INSERT INTO workflow_versions (workflow_id, version, serialized, published_by, "
               "organization_id) VALUES (:w, :v, CAST(:s AS jsonb), 'seed', CAST(:o AS uuid))",
               w=ws.wf, v=version, s=json.dumps(serialized))
    _admin_sql(ws.p, ws.a, "UPDATE workflows SET latest_version = :v WHERE id = :w",
               w=ws.wf, v=version)


def _no_post_step() -> dict:
    from gateway.routes.workflows.engine.graph import compile_graph

    nodes = [_node("start", "trigger", {"kind": "schedule"}), _node("done", "output",
                                                                    {"value": "end"})]
    return compile_graph({"nodes": nodes,
                          "edges": [{"id": "start->done", "source": "start", "target": "done"}]})


async def test_r8_the_undo_of_a_step_that_the_live_version_dropped(tool) -> None:
    """Review P1. The owner moves the step up on v1. v2 drops the step, and
    the stored level stays Act and report. The chat Undo must still set it
    back. Else a rollback to the v1 snapshot posts with no ask, because the
    grant reads the stored level, the channel and the digest. Mutation: the
    view answers 404 for a dropped step -> red."""
    await _cap(tool.w, post_levels.ACT_AND_REPORT)
    assert (await _move(tool, st.POST_LEVEL_ACT))["ok"] is True
    _publish(tool.w, 2, _no_post_step())
    seen = await _view(tool, OWNER)
    assert seen.status_code == 200, seen.text
    assert (seen.json()["in_version"], seen.json()["post"]) == (False, None)
    tool.cards.clear()
    out = await _move(tool, st.POST_LEVEL_ASK)
    assert out["ok"] is True and out["level"] == post_levels.ASK_EACH_RUN, out
    assert tool.cards == []  # a clear chat: no card for a down-move
    row = _level(tool.w)
    assert (row.level, row.reason) == (post_levels.ASK_EACH_RUN, post_levels.OWNER_UNDO)
    _publish(tool.w, 3, tool.w.serialized)  # the rollback to the v1 snapshot
    run_id = await _start(tool.w)
    assert _run(tool.w, run_id).status == "paused", _run(tool.w, run_id)
    assert _posts(tool.w) == [] and tool.w.state["sends"] == []


async def test_r8_a_dropped_step_with_no_stored_level_is_a_404(tool) -> None:
    _publish(tool.w, 2, _no_post_step())
    seen = await _view(tool, OWNER)
    assert (seen.status_code, seen.json()["detail"]) == (404, "Step not found")


async def test_r8_a_member_who_may_not_move_it_reads_no_post(tool) -> None:
    """Review F1. Only the owner or an admin gets the post. Mutation: give
    the post to each member -> red."""
    await _cap(tool.w, post_levels.ACT_AND_REPORT)
    mine = (await _view(tool, OWNER)).json()
    assert mine["post"]["text"] == TEXT and mine["may_lower"] is True
    seen = await _view(tool, BEN)
    assert seen.status_code == 200, seen.text
    body = seen.json()
    assert (body["owner"], body["may_lower"], body["post"]) == (False, False, None)
    assert body["up_refusal"] is None  # only the owner moves it up
    assert TEXT not in seen.text and TITLE not in seen.text


async def test_r8_an_org_off_the_flag_reads_a_404(tool, monkeypatch) -> None:
    """Review F2. Mutation: depend on ``get_current_user`` and not on
    ``require_channel_post_flag`` -> red."""
    monkeypatch.setattr(get_settings(), "team_channels_orgs", "", raising=False)
    seen = await _view(tool, OWNER)
    assert (seen.status_code, seen.json()["detail"]) == (404, "Not Found")


async def test_r8_the_put_stores_the_digest_of_the_card(tool) -> None:
    await _cap(tool.w, post_levels.ACT_AND_REPORT)
    digest = (await _view(tool, OWNER)).json()["post"]["digest"]
    done = await _put(tool.w, _user(OWNER, tool.w.a),
                      {"level": post_levels.ACT_AND_REPORT, "digest": digest})
    assert done["level"] == post_levels.ACT_AND_REPORT
    assert _level(tool.w).config_digest == digest


async def test_r8_a_publish_after_the_read_gives_the_409_digest_changed(tool) -> None:
    """Review P2. A publish between the read of the card and the PUT changes
    the post. The PUT names the digest of the card, so the route refuses it
    under the workflow lock and stores nothing."""
    from fastapi import HTTPException

    await _cap(tool.w, post_levels.ACT_AND_REPORT)
    digest = (await _view(tool, OWNER)).json()["post"]["digest"]
    _version(tool.w, _serialized(tool.w.ch, [tool.w.t1], "Another text."))
    with pytest.raises(HTTPException) as refused:
        await _put(tool.w, _user(OWNER, tool.w.a),
                   {"level": post_levels.ACT_AND_REPORT, "digest": digest})
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == route.DIGEST_CHANGED
    assert _level(tool.w) is None
