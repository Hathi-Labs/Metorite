"""WS-STU BRAIN-4c (task 6719): the run-as answer of the chat, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-4.md``, act 2. The hermetic twin is
``test_studio_run_as_tool.py``. The world is that of ``test_studio_run_as_r8.py``: the real
handlers on a phase-4 promoted scratch database, as the app role, so FORCE RLS binds each
statement. Org A has Owen (the owner), Mia in ``ops`` and Ned in ``eng``. Org B has Zed. The tools
call the REAL router over ``httpx.ASGITransport``. Without the database each test SKIPS.

**The mutations (R7).**

* ``store._SET_RUN_AS_CONSENT_SQL``: drop the write of ``run_as_consented_at``.
  ``test_r8_only_the_named_member_moves_the_stamp_and_the_audit_row`` goes red.
* ``studio_tools._run_as_consents``: no second read.
  ``test_r8_a_new_name_behind_the_card_stops_the_consent`` goes red.
* ``packages.read_run_as_named``: drop the check of ``STUDIO_RUN_AS_CONSENT_ORGS``.
  ``test_r8_with_the_flag_off_nothing_moves`` goes red.
"""
from __future__ import annotations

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
from gateway.routes.studio import router as studio_router

from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE
from tests.unit.test_studio_run_as_r8 import (  # noqa: F401
    MIA,
    MIA_LOW,
    NED,
    OPS,
    OWEN,
    PUBLISHER,
    STUDIO,
    ZED,
    _consent_rows,
    _run,
    _set,
    _stamp,
    app_engine,
    promoted,
    world,
)

#: ``affected_tests.r8_files`` finds the file by this name, so a CI shard runs it.
pytestmark = _DB_GATE


@pytest.fixture
def chat(world, monkeypatch):  # noqa: F811
    """The tools as the member ``who`` of the org ``org``. Each card answers Approve."""
    monkeypatch.setattr(get_settings(), "studio_run_as_consent_orgs", "*")
    t = SimpleNamespace(w=world, who=MIA, org=world.a, cards=[], between=None)
    app = FastAPI()
    app.include_router(studio_router)

    async def as_member(request: Request) -> UserContext:
        email = request.headers.get("X-User-Email", "")
        return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=t.org,
                           access=build_access(list(PUBLISHER if email == OWEN else STUDIO)))

    app.dependency_overrides[get_current_user] = as_member
    real = httpx.AsyncClient
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.ASGITransport(app=app), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: t.who)

    async def clear(ctx: Any = None) -> bool:
        return False

    async def card(title: str, detail: str = "", context: str = "", **kw: Any) -> bool:
        t.cards.append(str(context))
        if t.between is not None:
            await t.between()
        return True

    monkeypatch.setattr(egress, "write_must_show_card", clear)
    monkeypatch.setattr(egress, "chat_is_held", clear)
    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    return t


async def _as(t: Any, who: str, org: str, call: Any) -> dict[str, Any]:
    t.who, t.org = who, org
    token = bind_tenant(org)
    try:
        return await call
    finally:
        release_tenant(token)


def _name(t: Any) -> None:
    async def go() -> None:
        assert (await _set(t.w, OPS, MIA, consent=False))[0] == 200
    _run(t.w, go)


def test_r8_only_the_named_member_moves_the_stamp_and_the_audit_row(chat) -> None:
    _name(chat)
    w = chat.w

    async def others() -> list[dict[str, Any]]:
        return [await _as(chat, who, org, st.studio_install_package(w.pid, OPS, act))
                for who, org in ((NED, w.a), (OWEN, w.a), (ZED, w.b))
                for act in ("consent", "withdraw")]

    outs = _run(w, others)
    assert all(o == outs[0] and o["ok"] is False for o in outs), outs
    assert chat.cards == [] and _stamp(w, w.ops) is None
    assert not [r for who in (NED, OWEN, ZED, MIA_LOW) for r in _consent_rows(w, who)]

    async def mia(act: str) -> dict[str, Any]:
        return await _as(chat, MIA, w.a, st.studio_install_package(w.pid, OPS, act))

    out = _run(w, lambda: mia("consent"))
    assert out["ok"] is True and out["consented"] is True, out
    assert _stamp(w, w.ops) is not None and _stamp(w, w.org_install) is None
    [card] = chat.cards
    assert f"Who named you: «{OWEN}»" in card and f"«{MIA_LOW}»" in card
    assert [r["consent"] for r in _consent_rows(w, MIA)] == [True]
    out = _run(w, lambda: mia("withdraw"))
    assert out["ok"] is True and out["consented"] is False, out
    assert _stamp(w, w.ops) is None
    assert sorted(r["consent"] for r in _consent_rows(w, MIA)) == [False, True]


def test_r8_a_member_with_no_publish_right_lists_the_waits(chat) -> None:
    _name(chat)
    w = chat.w

    async def go() -> tuple[dict[str, Any], dict[str, Any]]:
        return (await _as(chat, MIA, w.a, st.studio_list_approvals()),
                await _as(chat, NED, w.a, st.studio_list_approvals()))

    mia, ned = _run(w, go)
    assert mia["ok"] is True and mia["run_as_count"] == 1 and mia["approvals_refused"], mia
    assert w.pid in mia["run_as"] and '"answer":"waits"' in mia["run_as"]
    assert ned["ok"] is False and "run_as" not in ned


def test_r8_a_new_name_behind_the_card_stops_the_consent(chat) -> None:
    """Owen names Mia again while the card is open. The route itself would take the consent."""
    _name(chat)
    w = chat.w

    async def again() -> None:
        who, org = chat.who, chat.org
        assert (await _set(w, OPS, MIA, consent=False))[0] == 200
        chat.who, chat.org = who, org

    chat.between = again
    out = _run(w, lambda: _as(chat, MIA, w.a, st.studio_install_package(w.pid, OPS, "consent")))
    assert out["ok"] is False and out["errors"][0]["message"] == st._RUN_CHANGED, out
    assert _stamp(w, w.ops) is None and not _consent_rows(w, MIA)


def test_r8_a_new_time_behind_the_card_does_not_stop_the_withdraw(chat) -> None:
    """Mia consented. Her other tab consents again while the card is open, so the time moves."""
    _name(chat)
    w = chat.w

    async def mia(act: str) -> dict[str, Any]:
        return await _as(chat, MIA, w.a, st.studio_install_package(w.pid, OPS, act))

    assert _run(w, lambda: mia("consent"))["ok"] is True
    assert _stamp(w, w.ops) is not None

    async def again() -> None:
        assert (await st._send("POST", f"/studio/packages/{w.pid}/install/run-as/consent",
                               {"scope": OPS})).status == 200

    chat.between = again
    out = _run(w, lambda: mia("withdraw"))
    assert out["ok"] is True and _stamp(w, w.ops) is None, out


def test_r8_with_the_flag_off_nothing_moves(chat, monkeypatch) -> None:
    _name(chat)
    w = chat.w
    monkeypatch.setattr(get_settings(), "studio_run_as_consent_orgs", str(w.b))
    out = _run(w, lambda: _as(chat, MIA, w.a, st.studio_install_package(w.pid, OPS, "consent")))
    assert out["ok"] is False and chat.cards == [] and _stamp(w, w.ops) is None
