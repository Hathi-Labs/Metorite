"""PAR-9b (task 4816) — the chat twin of the Install button, on a real
database (R8).

Spec: ``project-docs/specs/chat_parity.md`` §6.4, the PAR-9b row. Code:
``studio_install_package`` in ``packages/acb_skills/acb_skills/studio_tools.py``,
over ``GET .../install/consent`` and ``POST .../install`` of
``gateway/routes/studio/packages.py``. The hermetic twin is
``tests/unit/test_studio_install_tool.py``.

The tool runs as it does in a chat. It calls the routes over HTTP: an
``httpx.ASGITransport`` carries each request into a FastAPI app that holds the
REAL Studio router. The app reads the member from ``X-User-Email``, as the
internal bearer path of the gateway does, and the org of the run. Each
handler opens ``tenant_session()`` on a phase-4 promoted scratch database, as
the non-privileged app role, so FORCE RLS binds each statement. The world (the
members, the groups and the packages) is the world of
``test_studio_package_install_r8.py``: Owen owns each app and holds
``studio:publish``, Ana holds ``feature:studio`` only, Ben approves, and Zed
is in org B.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_install_tool_r8.py -v -rs -p no:randomly

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (PAR-9b).**

b. The POST carries the ``consent_hash`` and the ``version`` of the read of
   this call. The name row of the card is the name of the package in the
   database (review P2). The ``app_audit`` ``detail.consent_hash`` equals the hash on the
   card, and the scope and the version of the install row equal the card's.
c. A version that is published while the card is open gives 409
   ``version_changed``. Nothing is written, and no second card shows.
d. An org scope with an unapproved version gives 202 pending and no install
   row. The version waits as pending.
e. A member without ``studio:publish``, a personal scope, an unknown group,
   a member who does not own the app, and org B get the route's refusal, see
   no card, and nothing is written.

The card answers ``approved`` for the member, as in a chat where the member
picks Approve.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from acb_skills import ask_tools, egress
from acb_skills import studio_tools as st
from fastapi import FastAPI, Request
from gateway.package_host import studio_app
from gateway.routes.studio import packages
from gateway.routes.studio import router as studio_router

from tests.unit._studio_approval import approve_live
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_studio_package_install_r8 import (  # noqa: F401
    ANA,
    BEN,
    OPS,
    OWEN,
    PUBLISHER,
    STUDIO,
    TAG,
    ZED,
    _audits,
    _call,
    _live,
    _manifest,
    _review,
    _shared,
    world,
)

pytestmark = _DB_GATE

GRANTS = {OWEN: PUBLISHER, BEN: PUBLISHER, ANA: STUDIO, ZED: PUBLISHER}


class _Chat:
    """The member and the org of the run, as the run boundary binds them."""

    def __init__(self) -> None:
        self.email = OWEN
        self.org = ""


@pytest.fixture
def tool(world, monkeypatch):  # noqa: F811
    """The world of the install suite, with the package host on for both orgs,
    and the tool wired to the REAL router as the member of the chat. Each card
    answers Approve, and ``between`` runs while the card is open."""
    monkeypatch.setattr(get_settings(), "package_host_orgs", f"{world.a},{world.b}")
    chat = _Chat()
    app = FastAPI()
    app.include_router(studio_router)
    seen: list[tuple[str, str]] = []

    async def as_member(request: Request) -> UserContext:
        email = request.headers.get("X-User-Email", "")
        seen.append((request.method, request.url.path))
        return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=chat.org,
                           access=build_access(list(GRANTS.get(email, ()))))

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
        cards.append({"title": title, "context": str(context)})
        if hooks["between"] is not None:
            await hooks["between"]()
        return True  # the member picks Approve

    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    return SimpleNamespace(w=world, a=world.a, b=world.b, chat=chat, cards=cards,
                           hooks=hooks, seen=seen)


def _run(t: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(t.w.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


async def _as(t: Any, org: str, email: str, call: Awaitable[Any]) -> Any:
    """Run one tool *call* as *email* in *org*, with the org bound as the run
    boundary of a chat binds it."""
    t.chat.org, t.chat.email = org, email
    token = bind_tenant(org)
    try:
        return await call
    finally:
        release_tenant(token)


def _card_value(card: dict[str, Any], lead: str) -> str:
    [line] = [r for r in card["context"].split("\n") if r.startswith(lead)]
    return line[len(lead):]


def _db_name(t: Any, pid: str) -> str:
    """The name of *pid* in ``apps``, read as the superuser."""
    from sqlalchemy import text

    with t.w.p.admin_engine.connect() as c:
        return str(c.execute(text("SELECT name FROM apps WHERE id = CAST(:p AS uuid)"),
                             {"p": pid}).scalar_one())


def _mid_of(t: Any, pid: str) -> str:
    """The manifest id of *pid*, read as the superuser."""
    from sqlalchemy import text

    with t.w.p.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT manifest->>'id' FROM app_versions WHERE app_id = CAST(:p AS uuid) "
            "AND version = 1"), {"p": pid}).scalar_one())


# ── b. The card and the POST come from one read ───────────────────────────


def test_r8_a_group_install_carries_the_hash_and_the_version_of_the_card(tool) -> None:
    async def go() -> tuple[str, Any]:
        pid = await _live(tool.a, OWEN)
        return pid, await _as(tool, tool.a, OWEN, st.studio_install_package(pid, OPS.upper()))

    pid, out = _run(tool, go)
    assert out["ok"] is True and out["created"] is True, out
    [card] = tool.cards
    [row] = _shared(tool.w, pid)
    assert (row["kind"], row["subject"], row["version"], row["by"]) == (
        "group", OPS, 1, OWEN)
    assert _card_value(card, "Scope: the group ") == f"«{OPS.removeprefix('group:')}»"
    # Review P2: the name row is the name of the package in the database.
    assert _card_value(card, "App: ") == f"«{_db_name(tool, pid)}»"
    assert _card_value(card, "Package: ") == pid
    assert _card_value(card, "Version: install version ") == str(row["version"])
    [audit] = _audits(tool.w, pid)
    assert audit["detail"]["consent_hash"] == _card_value(card, "Terms hash: ")
    assert (audit["detail"]["scope"], audit["detail"]["version"]) == (OPS, 1)
    assert out["install"]["version"] == 1 and out["install"]["scope_subject"] == OPS

    # A second call finds the live version at the scope: no card, and nothing written.
    again = _run(tool, lambda: _as(tool, tool.a, OWEN, st.studio_install_package(pid, OPS)))
    assert again["ok"] is True and again["changed"] is False, again
    assert len(tool.cards) == 1 and len(_audits(tool.w, pid)) == 1


def test_r8_an_org_install_of_an_approved_version_goes_in(tool) -> None:
    async def go() -> tuple[str, Any]:
        pid = await _live(tool.a, OWEN)
        await approve_live(tool.a, OWEN, pid, BEN)
        return pid, await _as(tool, tool.a, OWEN, st.studio_install_package(pid, "org"))

    pid, out = _run(tool, go)
    assert out["ok"] is True and out["created"] is True, out
    [card] = tool.cards
    assert "Scope: the whole organization" in card["context"].split("\n")
    [row] = _shared(tool.w, pid)
    assert (row["kind"], row["subject"], row["version"]) == ("org", "org", 1)
    [audit] = _audits(tool.w, pid)
    assert audit["detail"]["consent_hash"] == _card_value(card, "Terms hash: ")


# ── c. A version published while the card is open ─────────────────────────


def test_r8_a_version_published_while_the_card_is_open_writes_nothing(tool) -> None:
    async def go() -> tuple[str, Any]:
        pid = await _live(tool.a, OWEN)
        mid = _mid_of(tool, pid)

        async def publish() -> None:
            assert (await _call("save_draft", tool.a, OWEN, pid,
                                _manifest(mid, "Field visits")))[0] == 200
            assert (await _call("publish", tool.a, OWEN, pid, payload={}))[0] == 200

        tool.hooks["between"] = publish
        return pid, await _as(tool, tool.a, OWEN, st.studio_install_package(pid, OPS))

    pid, out = _run(tool, go)
    assert out["ok"] is False and out["status"] == 409, out
    assert out["code"] == packages.VERSION_CHANGED and out["live_version"] == 2
    assert len(tool.cards) == 1
    assert _card_value(tool.cards[0], "Version: install version ") == "1"
    assert _shared(tool.w, pid) == [] and _audits(tool.w, pid) == []


# ── d. An org install of a version with no approval ───────────────────────


def test_r8_an_org_install_with_no_approval_is_pending_and_installs_nothing(tool) -> None:
    async def go() -> tuple[str, Any]:
        pid = await _live(tool.a, OWEN)
        return pid, await _as(tool, tool.a, OWEN, st.studio_install_package(pid, "org"))

    pid, out = _run(tool, go)
    assert out["ok"] is True and out["status"] == 202, out
    assert out["install"] is None and out["review_status"] == "pending"
    assert out["note"] == st._INS_PENDING
    assert len(tool.cards) == 1
    assert _shared(tool.w, pid) == [] and _audits(tool.w, pid) == []
    assert _review(tool.w, pid, 1) == "pending"


# ── e. The refusals of the route: no card, and nothing written ────────────


@pytest.mark.parametrize("case", ["no_right", "personal", "unknown_group", "not_owner",
                                  "org_b", "org_b_group"])
def test_r8_a_refused_install_shows_no_card_and_writes_nothing(tool, case: str) -> None:
    async def go() -> tuple[str, Any]:
        owner = ANA if case == "no_right" else OWEN
        pid = await _live(tool.a, owner)
        org, who, scope = {
            "no_right": (tool.a, ANA, OPS),
            "personal": (tool.a, OWEN, OWEN),
            "unknown_group": (tool.a, OWEN, f"group:nosuch{TAG}"),
            "not_owner": (tool.a, BEN, OPS),
            "org_b": (tool.b, ZED, "org"),
            "org_b_group": (tool.b, ZED, f"group:ext{TAG}"),
        }[case]
        return pid, await _as(tool, org, who, st.studio_install_package(pid, scope))

    pid, out = _run(tool, go)
    assert out["ok"] is False, out
    expected = {
        "no_right": (403, packages.NO_SHARE_RIGHT),
        "personal": (422, studio_app.BAD_SCOPE),
        "unknown_group": (403, packages.NO_SUCH_GROUP),
        "not_owner": (404, st._INS_NOT_FOUND),
        "org_b": (404, st._INS_NOT_FOUND),
        "org_b_group": (404, st._INS_NOT_FOUND),
    }[case]
    assert (out["status"], out["errors"][0]["message"]) == expected, out
    assert tool.cards == []
    assert _shared(tool.w, pid) == [] and _audits(tool.w, pid) == []
    # A personal scope sends nothing. Each other refusal is the read's, and no POST goes.
    assert ("POST", f"/studio/packages/{pid}/install") not in tool.seen
    if case == "personal":
        assert tool.seen == []
