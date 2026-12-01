"""R8 (P-3i, task 3959): the cutover, settings and record name tools of the
CRM agent, on the real ``/crm`` router and a real database.

Five tools of ``apps/agents/agent-crm/agents.py``, each through the tool
transport, as the member, on the app role, with two organizations:

1. ``crm_rename_records``: the names on the card are the names that the route
   writes in ``crm_settings.labels`` of org A. The stored name of another type
   stays, and the route logs one Change history row in org A
   that says ``chat``. Org B keeps its
   own names and gets no row.
2. A member who is no admin gets words and no card, and no row changes.
3. A CRM in Mirror mode gets words and no card, and no row changes.
4. The four reads answer from the real routes, and print no token.

No test touches a real Zoho connection (CLAUDE.md §3a rule 3). The connection
row of the seed has no blob.

Mutation: build the body from the arguments of the model and not the stored
names, or write in the wrong org -> the card and the rows differ -> red.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._crm_agent_fakes import approve, load_agent_module
from tests.unit._crm_rules_views_fakes import said
from tests.unit.test_crm_answer_first_r8 import _through_the_crm
from tests.unit.test_crm_questions_r8 import (  # noqa: F401
    _user,
    mirror,
    module_row,
    q_env,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_M = load_agent_module("crm_assistant_setup_admin_tools_r8")

TOKEN = "t3959-test-internal-token-0123456789abcdef"

#: The stored name of Contacts in org A before the rename.
_SITES = {"contacts": {"label": "Existing Sites", "singular_label": "Existing Site"}}
#: The stored name of Leads in org B. No write of org A may touch it.
_ENQUIRIES = {"leads": {"label": "Enquiries", "singular_label": "Enquiry"}}


def _native(p: Any, org: str, labels: dict[str, Any]) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_settings (organization_id, mode, access, labels) "
            "VALUES (CAST(:o AS uuid), 'native', 'everyone', CAST(:l AS jsonb)) "
            "ON CONFLICT (organization_id) DO UPDATE SET mode = 'native', "
            "access = 'everyone', labels = CAST(:l AS jsonb)"),
            {"o": org, "l": json.dumps(labels)})


@pytest.fixture
def sa(q_env, monkeypatch):
    """Org A and org B in Native mode, each with one stored name. The change
    rows go after the test."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "crm_cutover_orgs", "*", raising=False)
    p = q_env
    _native(p, p.org_a, _SITES)
    _native(p, p.org_b, _ENQUIRIES)
    yield p
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            for table in ("crm_change_log", "crm_sync_runs"):
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                          {"o": org})


async def _as_tool(p: Any, user: Any, monkeypatch: Any, fn: Any) -> Any:
    async def run() -> Any:
        monkeypatch.setattr(_M, "_current_user_email", lambda: user.email)
        monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", TOKEN)
        return await fn()

    return await _through_the_crm(p, user, monkeypatch, run)


def _q(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.begin() as c:
        return list(c.execute(text(sql), params))


def _labels(p: Any, org: str) -> dict[str, Any]:
    [row] = _q(p, "SELECT labels FROM crm_settings WHERE organization_id = "
                  "CAST(:o AS uuid)", o=org)
    return dict(row.labels or {})


def _changes(p: Any, org: str) -> list[Any]:
    return _q(p, "SELECT area, via, after FROM crm_change_log WHERE organization_id = "
                 "CAST(:o AS uuid) ORDER BY at", o=org)


async def test_the_rename_card_names_the_labels_that_the_route_writes(
    sa, app_engine, monkeypatch,
) -> None:
    p = sa
    admin = _user(p.org_a)
    cards = approve(monkeypatch)

    out = await _as_tool(p, admin, monkeypatch, lambda: said(
        "Rename deals to Projects, and one is a Project",
        lambda: _M.crm_rename_records("deals", "Projects", "Project")))

    assert len(cards) == 1, out
    context = cards[0]["context"]
    assert cards[0]["title"] == "Rename Deals to «Projects»?"
    assert "field New names: «Projects» / «Project»" in context
    assert "field Other names stay: «Existing Sites» / «Existing Site»" in context
    # The card names exactly the names that org A now stores.
    assert _labels(p, p.org_a) == {
        "contacts": {"label": "Existing Sites", "singular_label": "Existing Site"},
        "deals": {"label": "Projects", "singular_label": "Project"},
    }
    assert _labels(p, p.org_b) == _ENQUIRIES
    [change] = _changes(p, p.org_a)
    assert change.area == "record_names"
    # The chat sent it, so the row says so. Mutation: drop ``via_of`` -> ``ui``.
    assert change.via == "chat"
    assert change.after["labels"]["deals"] == {"label": "Projects", "singular_label": "Project"}
    assert _changes(p, p.org_b) == []
    assert out.startswith("Deals now reads «Projects» / «Project» for every member."), out

    # The read of the mode now serves the new name to each member.
    member = _user(p.org_a, admin=False)
    listed = await _as_tool(p, member, monkeypatch, lambda: _M._get("/crm/mode"))
    assert listed["labels"]["deals"]["label"] == "Projects"


async def test_a_member_who_is_no_admin_gets_words_and_no_row_changes(
    sa, app_engine, monkeypatch,
) -> None:
    p = sa
    member = _user(p.org_a, admin=False)
    cards = approve(monkeypatch)

    out = await _as_tool(p, member, monkeypatch, lambda: said(
        "rename deals to Projects", lambda: _M.crm_rename_records("deals", "Projects")))

    assert cards == []
    assert out.startswith("Only a CRM admin can rename the record types."), out
    assert _labels(p, p.org_a) == _SITES
    assert _changes(p, p.org_a) == []
    for tool, act in (("crm_settings", "read the CRM settings"),
                      ("crm_record_counts", "read the record counts"),
                      ("crm_cutover_status", "read the cutover status")):
        words = await _as_tool(p, member, monkeypatch, getattr(_M, tool))
        assert words.startswith(f"Only a CRM admin can {act}."), (tool, words)


async def test_a_mirror_crm_gets_words_and_no_card(sa, app_engine, monkeypatch) -> None:
    p = sa
    mirror(p, p.org_a, [module_row("Invoices", singular="Invoice")])
    admin = _user(p.org_a)
    cards = approve(monkeypatch)

    out = await _as_tool(p, admin, monkeypatch, lambda: said(
        "rename deals to Projects", lambda: _M.crm_rename_records("deals", "Projects")))

    assert cards == []
    assert out.startswith("Zoho names these records in Mirror mode"), out
    assert _labels(p, p.org_a) == _SITES
    assert _changes(p, p.org_a) == []


async def test_the_four_reads_answer_from_the_real_routes(sa, app_engine, monkeypatch) -> None:
    p = sa
    admin = _user(p.org_a)
    settings = await _as_tool(p, admin, monkeypatch, _M.crm_settings)
    assert "CRM mode: native." in settings, settings
    assert "Who can open the CRM: every member of the organization." in settings
    counts = await _as_tool(p, admin, monkeypatch, _M.crm_record_counts)
    assert counts.startswith("Records of the CRM: Leads 0, Contacts 0, Companies 0, "
                             "Deals 0"), counts
    # A Native CRM has no cutover to preview.
    preview = await _as_tool(p, admin, monkeypatch, _M.crm_cutover_preview)
    assert preview.startswith("The cutover is for a CRM that mirrors Zoho"), preview
    status = await _as_tool(p, admin, monkeypatch, _M.crm_cutover_status)
    assert status.startswith("Cutover: "), status
    assert "Zoho connection: «none»." in status

    # In Mirror mode the preview reads the counts and the modules.
    mirror(p, p.org_a, [module_row("Invoices", singular="Invoice")])
    preview = await _as_tool(p, admin, monkeypatch, _M.crm_cutover_preview)
    assert preview.startswith("What moves to Native mode when this CRM leaves Zoho."), preview
    assert "Records:" in preview and "- «Deals»:" in preview
    for out in (settings, counts, preview, status):
        low = out.lower()
        assert "token" not in low and "secret" not in low and "consent" not in low, out
