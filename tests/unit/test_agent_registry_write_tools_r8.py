"""R8 for PAR-10b-1 (task 4018): the chat's skills write changes only the member's org.

``agent_registry_tools.agent_registry_set_skills`` sends ``PUT /agent/{name}/skills``
as the verified member. This suite runs the tool end to end. Its requests go
to the REAL route functions of ``gateway.routes.agent_skills``, bound to the
org of the member, as the non-privileged role of the phase-4 rehearsal
(``acb_app_h3rls``: no superuser, no BYPASSRLS), on a catalog with two
organizations. A hermetic fake would agree with any SQL it is handed.

The member of the run belongs to org A. Org B holds its own switch of the same
agent. The fences (R7):

* the write lands in org A, with the reason that org A had kept, and the row
  of org B stays the same, byte for byte. Mutation: the route opens an
  unbound session, or the DELETE of the route loses its tenant -> red;
* the card shows the off list that the route then writes for org A. A write
  of org B between the card and the approve changes nothing for org A, so the
  tool still sends. Mutation: the read of the card takes rows of org B -> red;
* a write of org A between the card and the approve sends nothing. Mutation:
  drop the read after the approve -> red.
* KNOWN GAP, pinned on purpose: the key of ``agent_skill_setting`` has no
  org. So org A cannot turn off a family that org B holds for the same agent.
  The PUT fails with a 500, no row of either org changes, and the tool answers
  in plain words. This test FAILS when a migration keys the table by tenant.
  Then the write succeeds, and the test must change to say so.

Run::

    ~/lanes/r8run timeout 600 uv run pytest tests/unit/test_agent_registry_write_tools_r8.py -q -rs
"""
from __future__ import annotations

import contextlib
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_common import bind_run_context, get_settings, run_context_scope
from acb_common.db import bind_tenant, release_tenant
from fastapi import HTTPException
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

MEMBER = "ana@par10b-r8.test"
OTHER = "cy@par10b-r8.test"
TOKEN = "internal-token-par10b"


def _agent() -> str:
    return f"par10b-{uuid.uuid4().hex[:8]}"


@contextlib.contextmanager
def _tenant(org: str):
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


@contextlib.contextmanager
def _run():
    """The binding of one chat run of MEMBER, as the hermetic suite binds it."""
    from acb_skills.memory_tools import _bind_memory_user_id, _unbind_memory_user_id
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    with run_context_scope(), artifact_context_scope():
        bind_run_context(run_id="r-par10b", user=MEMBER, member_verified=True)
        bind_artifact_context(session_id="par10b-chat", member=MEMBER, batch_thread=False,
                              agent_name="orchestrator", run_id="r-par10b")
        binding = _bind_memory_user_id(MEMBER)
        try:
            yield
        finally:
            _unbind_memory_user_id(binding)


async def _route_put(org: str, name: str, settings: list[dict], by: str) -> dict:
    from gateway.routes.agent_skills import (
        SkillSettingEntry,
        SkillSettingsRequest,
        set_agent_skills,
    )

    req = SkillSettingsRequest(settings=[SkillSettingEntry(**s) for s in settings])
    with _tenant(org):
        return await set_agent_skills(name, req, admin=SimpleNamespace(email=by))


async def _route_get(org: str, name: str) -> dict:
    from gateway.routes.agent_skills import get_agent_skills

    with _tenant(org):
        return await get_agent_skills(name, user=SimpleNamespace(email=MEMBER))


class RealGateway:
    """Each request of the tool, served by the REAL skills routes for the org
    of the member. ``/auth/me`` and the agent list are fakes: other suites
    fence them."""

    def __init__(self, org: str, agent: str) -> None:
        self.org = org
        self.agent = agent
        self.calls: list[tuple[str, str, Any]] = []
        self.faults: list[str] = []

    async def handler(self, request: httpx.Request) -> httpx.Response:
        import json

        path = request.url.path
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, path, body))
        assert request.headers["x-user-email"] == MEMBER
        assert "x-organization-id" not in request.headers
        if path == "/auth/me":
            return httpx.Response(200, json={
                "email": MEMBER, "features": ["agents"],
                "capabilities": ["admin:access:manage", "agents:manage"]})
        if path == "/agent":
            return httpx.Response(200, json=[{"name": self.agent, "display_name": ""}])
        name = path.split("/")[2]
        try:
            if request.method == "GET":
                return httpx.Response(200, json=await _route_get(self.org, name))
            if request.method == "PUT":
                return httpx.Response(
                    200, json=await _route_put(self.org, name, body["settings"], MEMBER))
        except HTTPException as exc:
            return httpx.Response(exc.status_code, json={"detail": exc.detail})
        except Exception as exc:  # FastAPI answers an unhandled error with a 500.
            self.faults.append(type(exc).__name__)
            return httpx.Response(500, json={"detail": "Internal Server Error"})
        raise AssertionError(f"no route for {request.method} {path}")


@pytest.fixture
def db(promoted, monkeypatch):  # noqa: F811 — a fixture
    """The promoted catalog, with this module's rows removed after."""
    from gateway.routes import agent_skills

    made: list[str] = []
    promoted.made = made
    # The registry and the audit writer are other seams with their own fences.
    monkeypatch.setattr(agent_skills, "_known_agent_names", lambda: None)
    monkeypatch.setattr(agent_skills, "_record_change", lambda *a, **k: None)
    monkeypatch.setattr(get_settings(), "gateway_internal_token", TOKEN, raising=False)
    yield promoted
    with promoted.admin_engine.begin() as c:
        for name in made:
            c.execute(text("DELETE FROM agent_skill_setting WHERE agent_name = :n"),
                      {"n": name})


def _wire(monkeypatch, gateway: RealGateway, answer) -> list[dict[str, Any]]:
    """The transport of the tool, and a card seam that runs *answer*."""
    from acb_skills import agent_registry_tools as ar
    from acb_skills import ask_tools, egress

    cards: list[dict[str, Any]] = []

    async def card(title: str, detail: str = "", context: str = "", **kw: Any) -> Any:
        cards.append({"title": title, "detail": detail, "context": context, **kw})
        return await answer()

    async def mark(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(ar, "_transport", lambda: httpx.MockTransport(gateway.handler))
    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(egress, "mark_untrusted_answer", mark)
    return cards


def _rows(ns, name: str) -> list[tuple[str, str, bool, str, str]]:
    """Every row for *name*, as the owner sees it."""
    with ns.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT coalesce(organization_id::text, 'NONE'), family, enabled, reason, "
            "       set_by || '@' || set_at::text "
            "FROM agent_skill_setting WHERE agent_name = :n ORDER BY 1, 2"),
            {"n": name})]


def _dsn(ns) -> str:
    return ns.app_url.render_as_string(hide_password=False)


async def test_the_chat_write_changes_only_the_members_org(db, monkeypatch) -> None:
    from acb_skills import agent_registry_tools as ar

    name = _agent()
    db.made.append(name)

    async def approve() -> bool:
        return True

    gateway = RealGateway(db.org_a, name)
    cards = _wire(monkeypatch, gateway, approve)
    async with tenant_engine_scope(_dsn(db)):
        await _route_put(db.org_a, name, [{"family": "email", "enabled": False,
                                           "reason": "a keeps"}], OTHER)
        await _route_put(db.org_b, name, [{"family": "documents", "enabled": False,
                                           "reason": "b keeps"}], OTHER)
        org_b_before = [r for r in _rows(db, name) if r[0] == db.org_b]
        with _run():
            out = await ar.agent_registry_set_skills(name, turn_off=["memory"])
        a = await _route_get(db.org_a, name)
        b = await _route_get(db.org_b, name)
    assert out["ok"] is True, out
    assert len(cards) == 1
    assert "Off after the save: memory, email" in cards[0]["context"]
    assert a["disabled_families"] == ["email", "memory"]
    assert {s["family"]: s["reason"] for s in a["settings"]} == {"email": "a keeps",
                                                                "memory": ""}
    assert {s["family"]: s["set_by"] for s in a["settings"]} == {"email": MEMBER,
                                                                "memory": MEMBER}
    assert b["disabled_families"] == ["documents"]
    assert [r for r in _rows(db, name) if r[0] == db.org_b] == org_b_before
    assert {r[0] for r in _rows(db, name)} == {db.org_a, db.org_b}
    assert [m for m, _p, _b in gateway.calls] == ["GET", "GET", "GET", "GET", "PUT"]


async def test_a_write_of_another_org_after_the_card_does_not_stop_the_write(
        db, monkeypatch) -> None:
    from acb_skills import agent_registry_tools as ar

    name = _agent()
    db.made.append(name)

    async def org_b_writes_then_approve() -> bool:
        await _route_put(db.org_b, name, [{"family": "coding", "enabled": False,
                                           "reason": "b now"}], OTHER)
        return True

    cards = _wire(monkeypatch, RealGateway(db.org_a, name), org_b_writes_then_approve)
    async with tenant_engine_scope(_dsn(db)):
        with _run():
            out = await ar.agent_registry_set_skills(name, turn_off=["memory"],
                                                     reason="budget")
        a = await _route_get(db.org_a, name)
        b = await _route_get(db.org_b, name)
    assert out["ok"] is True, out
    assert "Off after the save: memory" in cards[0]["context"]
    assert a["disabled_families"] == ["memory"]
    assert b["disabled_families"] == ["coding"]


async def test_a_write_of_the_same_org_after_the_card_sends_nothing(db, monkeypatch) -> None:
    from acb_skills import agent_registry_tools as ar

    name = _agent()
    db.made.append(name)

    async def org_a_writes_then_approve() -> bool:
        await _route_put(db.org_a, name, [{"family": "coding", "enabled": False,
                                           "reason": "other admin"}], OTHER)
        return True

    gateway = RealGateway(db.org_a, name)
    _wire(monkeypatch, gateway, org_a_writes_then_approve)
    async with tenant_engine_scope(_dsn(db)):
        with _run():
            out = await ar.agent_registry_set_skills(name, turn_off=["memory"])
        a = await _route_get(db.org_a, name)
    assert out == {"ok": False, "error": ar._SKILLS_CHANGED, "decision": "approved"}
    assert a["disabled_families"] == ["coding"]
    assert [m for m, _p, _b in gateway.calls if m == "PUT"] == []


async def test_a_family_that_another_org_holds_gets_a_plain_answer(db, monkeypatch) -> None:
    """KNOWN GAP (see the module doc, and ``test_agent_skills_per_org_r8.py``).
    Org B holds memory for the agent. Org A turns memory off. The insert fails
    on the old key, so nothing changes and the answer names where to go. When a
    migration keys the table by tenant, the write succeeds and this test fails:
    change it then to expect the write."""
    from acb_skills import agent_registry_tools as ar

    name = _agent()
    db.made.append(name)

    async def approve() -> bool:
        return True

    gateway = RealGateway(db.org_a, name)
    _wire(monkeypatch, gateway, approve)
    async with tenant_engine_scope(_dsn(db)):
        await _route_put(db.org_a, name, [{"family": "email", "enabled": False,
                                           "reason": "a keeps"}], OTHER)
        await _route_put(db.org_b, name, [{"family": "memory", "enabled": False,
                                           "reason": "b holds"}], OTHER)
        before = _rows(db, name)
        with _run():
            out = await ar.agent_registry_set_skills(name, turn_off=["memory"])
        a = await _route_get(db.org_a, name)
    # The gap: the old key refuses the row of org A. A tenant key flips this.
    assert gateway.faults == ["IntegrityError"], gateway.faults
    assert out == {"ok": False, "error": ar._SAVE_FAILED, "status": 500,
                   "decision": "approved"}
    assert "try again" not in out["error"].lower()
    assert _rows(db, name) == before
    assert [r for r in before if r[0] == db.org_b] == [
        (db.org_b, "memory", False, "b holds", r[4]) for r in before if r[0] == db.org_b]
    assert a["disabled_families"] == ["email"]
