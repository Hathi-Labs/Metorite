"""R8 — the Change history rows of the field map suggestions and of the
re-run of the AI analysis, on a real Postgres (task 3971).

Spec: ``project-docs/specs/crm_conversational.md`` §5 rule 1 and the
"Through what" rule of CRM-M2e. Each request runs as the NON-privileged
role of the phase-4 rehearsal, so RLS binds each read and each write.

What this proves, for each of the four routes (approve, undo and dismiss of
a suggestion, and the re-run):

* the call writes one row, with ``via=chat`` for a request with the agent
  stamp and the internal bearer, and ``via=ui`` for a plain one;
* the values before and after are right;
* a refused call writes no row;
* the row is in the org of the caller only, and no Undo of the history
  reverses it (no false Undo).
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_crm_analysis_rerun_r8 import fresh_scheduler  # noqa: F401
from tests.unit.test_crm_field_rules_r8 import (  # noqa: F401
    _admin_of,
    _imported,
    _member_of,
    _req,
    fr,
)
from tests.unit.test_crm_map_pipeline_r8 import (  # noqa: F401
    ROLE,
    TARGET,
    _insert_version,
    _no_deals,
    _seed_module,
    mp_env,
)
from tests.unit.test_crm_map_suggest_r8 import SUGGEST, _suggested
from tests.unit.test_crm_sync_engine_r8 import _q, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TOKEN = "t3971-test-internal-token-0123456789abcdef"
AGENT = {"X-Actor-Via": "chat:crm-assistant", "Authorization": f"Bearer {TOKEN}"}
RERUN = "/crm/analysis/rerun"


def _wipe(p: Any) -> None:
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            c.execute(text("DELETE FROM crm_change_log WHERE organization_id = "
                           "CAST(:o AS uuid)"), {"o": org})


@pytest.fixture
def hist(mp_env, monkeypatch):
    """``mp_env``, with the internal token set and the change rows cleaned."""
    p, a, b = mp_env
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", TOKEN)
    _wipe(p)
    yield p, a, b
    _wipe(p)


async def _send(user: Any, method: str, path: str, body: dict | None = None,
                headers: dict[str, str] | None = None) -> Any:
    """One request through the real ``/crm`` router, as *user*, with *headers*."""
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._crm_app import crm_app

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = crm_app()
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://crm.test",
        ) as client:
            return await client.request(method, path, json=body, headers=headers)
    finally:
        release_tenant(scope)


def _rows(p: Any, org: str, area: str) -> list[Any]:
    return _q(p, "SELECT actor_email, via, area, action, entity_id, before, after, "
                 "reversible, ladder_level FROM crm_change_log WHERE organization_id = "
                 "CAST(:o AS uuid) AND area = :a ORDER BY at, id", o=org, a=area)


def _all(p: Any, org: str) -> int:
    return len(_q(p, "SELECT id FROM crm_change_log WHERE organization_id = "
                     "CAST(:o AS uuid)", o=org))


async def _no_false_undo(p: Any, org: str) -> None:
    """The list offers no Undo of the rows, and the Undo route refuses them."""
    listed = await _req(_admin_of(org), "GET", "/crm/change-history")
    assert listed.status_code == 200, listed.text
    rows = listed.json()["rows"]
    assert rows and all(r["can_undo"] is False and r["reversible"] is False for r in rows)
    undo = await _req(_admin_of(org), "POST", f"/crm/change-history/{rows[0]['id']}/undo")
    assert undo.status_code == 409, undo.text
    assert undo.json()["detail"]["code"] == "not_reversible"


# ── Approve ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("headers", "via"), [(None, "ui"), (AGENT, "chat")])
async def test_an_approve_logs_one_row(hist, headers, via) -> None:
    p, a, _b = hist
    one = await _suggested(p, a)
    got = await _send(_admin_of(p.org_a), "POST", f"{SUGGEST}/deal/approve",
                      {"version": one["version"]}, headers)
    assert got.status_code == 200, got.text
    (row,) = _rows(p, p.org_a, "mapping_suggestion")
    assert (row.actor_email, row.via, row.action, row.entity_id) == (
        "admin@crm-sync.test", via, "change", "deal")
    assert row.before["module"] is None and row.after["module"] == "Commercials"
    assert row.after["version"] == got.json()["version"] != row.before["version"]
    assert (row.reversible, row.ladder_level) == (False, "company")
    assert _all(p, p.org_b) == 0, "org B has no row"
    other = await _req(_admin_of(p.org_b), "GET", "/crm/change-history")
    assert other.json()["total"] == 0
    await _no_false_undo(p, p.org_a)


# ── Undo ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("headers", "via"), [(None, "ui"), (AGENT, "chat")])
async def test_an_undo_logs_one_row(hist, headers, via) -> None:
    p, a, _b = hist
    one = await _suggested(p, a)
    approved = await _send(_admin_of(p.org_a), "POST", f"{SUGGEST}/deal/approve",
                           {"version": one["version"]})
    assert approved.status_code == 200, approved.text
    got = await _send(_admin_of(p.org_a), "POST", f"{SUGGEST}/deal/undo", None, headers)
    assert got.status_code == 200, got.text
    first, row = _rows(p, p.org_a, "mapping_suggestion")
    assert first.via == "ui"
    assert (row.via, row.action, row.entity_id, row.reversible) == (
        via, "change", "deal", False)
    assert row.before == {"slot": "deal", "module": "Commercials",
                          "version": approved.json()["version"]}
    assert row.after == {"slot": "deal", "module": None, "version": got.json()["version"]}
    assert _all(p, p.org_b) == 0
    await _no_false_undo(p, p.org_a)


# ── Dismiss ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("headers", "via"), [(None, "ui"), (AGENT, "chat")])
async def test_a_dismiss_logs_one_row(hist, headers, via) -> None:
    p, a, _b = hist
    one = await _suggested(p, a)
    got = await _send(_admin_of(p.org_a), "POST", f"{SUGGEST}/deal/dismiss",
                      {"version": one["version"]}, headers)
    assert got.status_code == 200, got.text
    (row,) = _rows(p, p.org_a, "mapping_suggestion")
    assert (row.via, row.action, row.entity_id, row.reversible) == (
        via, "change", "deal", False)
    assert row.before == {"slot": "deal", "module": "Commercials", "dismissed": False}
    assert row.after == {"slot": "deal", "module": "Commercials", "dismissed": True}
    assert _all(p, p.org_b) == 0
    await _no_false_undo(p, p.org_a)


# ── A refused call logs nothing ──────────────────────────────────────────────


async def test_a_refused_suggestion_call_logs_no_row(hist) -> None:
    p, a, _b = hist
    one = await _suggested(p, a)
    member = await _send(_member_of(p.org_a), "POST", f"{SUGGEST}/deal/approve",
                         {"version": one["version"]}, AGENT)
    assert member.status_code == 403, member.text
    old = _insert_version(p, p.org_a, "draft", [ROLE, TARGET], one["version"])
    moved = await _send(_admin_of(p.org_a), "POST", f"{SUGGEST}/deal/approve",
                        {"version": old}, AGENT)
    assert moved.status_code == 409, moved.text
    dismissed = await _send(_admin_of(p.org_a), "POST", f"{SUGGEST}/deal/dismiss",
                            {"version": old}, AGENT)
    assert dismissed.status_code == 409, dismissed.text
    none = await _send(_admin_of(p.org_a), "POST", f"{SUGGEST}/deal/undo", None, AGENT)
    assert none.status_code == 404 and none.json()["detail"]["code"] == "no_overlay"
    assert _all(p, p.org_a) == 0 and _all(p, p.org_b) == 0


# ── The re-run of the analysis ───────────────────────────────────────────────


async def test_a_rerun_logs_one_row_and_a_refused_or_running_press_none(
    hist, fresh_scheduler,
) -> None:
    p, a, b = hist
    for org, zoho in ((p.org_a, a), (p.org_b, b)):
        await _imported(p, org, zoho)
        _no_deals(p, org)
        _seed_module(p, org, "Commercials", "Commercials")

    member = await _send(_member_of(p.org_a), "POST", RERUN, None, AGENT)
    assert member.status_code == 403, member.text
    off = await _send(_admin_of(p.org_b), "POST", RERUN, None, AGENT)
    assert off.status_code == 404 and off.json()["detail"]["code"] == "analysis_off"
    assert _all(p, p.org_a) == 0 and _all(p, p.org_b) == 0

    made: list[tuple[str, str]] = []
    for headers, via in ((None, "ui"), (AGENT, "chat")):
        got = await _send(_admin_of(p.org_a), "POST", RERUN, None, headers)
        assert got.status_code == 202 and got.json()["started"] is True, got.text
        again = await _send(_admin_of(p.org_a), "POST", RERUN, None, headers)
        assert again.json()["started"] is False, "a running analysis logs nothing"
        made.append((got.json()["id"], via))
        run = fresh_scheduler.analysis_of(p.org_a)
        assert run is not None and run.task is not None
        await run.task

    rows = _rows(p, p.org_a, "analysis")
    assert [(r.entity_id, r.via) for r in rows] == made
    for r in rows:
        assert (r.action, r.before, r.reversible, r.ladder_level) == (
            "create", None, False, "company")
        assert r.after == {"state": "running", "steps": ["labels", "mapping", "questions"]}
    assert _all(p, p.org_b) == 0, "org B has no row"
    await _no_false_undo(p, p.org_a)
