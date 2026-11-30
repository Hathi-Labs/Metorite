"""R8 (P-3f, task 3956): the card of each new write names the row that the
route writes, on the real ``/crm`` router and a real database.

Seven tools of ``apps/agents/agent-crm/agents.py``, each through the tool
transport, as the member, on the app role, with two organizations:

1. ``crm_edit_rule`` (add): the card shows the words that the route stores,
   folded as the route folds them, and the scope. The row holds them.
2. ``crm_edit_rule`` (change) and ``crm_delete_rule``: the card names the
   rule that the route changes or removes, and the rule of another member
   and the org rule stay.
3. A member who is no CRM admin gets no card for an org rule, and no row.
4. ``crm_edit_view`` (add and change) and ``crm_delete_view``: the card names
   the status by its name, and the row holds its id. A change keeps each
   filter that it does not name. The delete removes that one view, and the
   view of org B stays.
5. ``crm_list_rules``, ``crm_list_views`` and ``crm_list_digests`` read the
   rows of the caller's org only.
6. A chat write of a rule and of a view logs ``via`` ``chat`` in the Change
   history (``change_log.via_of``), and a web write of each logs ``ui``.

Mutation: build a card from the arguments of the model, or send another id,
words or filter -> the card and the row differ -> red.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._crm_agent_fakes import approve, load_agent_module
from tests.unit.test_crm_answer_first_r8 import (  # noqa: F401
    _through_the_crm,
    af,
    member,
    rule_rows,
    seed_dewin,
)
from tests.unit.test_crm_questions_r8 import (  # noqa: F401
    _user,
    call,
    mirror,
    q_env,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_M = load_agent_module("crm_assistant_rules_views_tools_r8")

#: The internal token of the tool transport. ``change_log.via_of`` reads
#: ``chat`` only with the agent stamp and this bearer.
TOKEN = "t3956-test-internal-token-0123456789abcdef"


@pytest.fixture
def rv(af):
    """The answer-first fixture, and clean views, digests and history after."""
    yield af
    with af.admin_engine.begin() as c:
        for org in (af.org_a, af.org_b):
            for table in ("crm_views", "crm_digests", "crm_change_log"):
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                          {"o": org})


async def _as_tool(p: Any, user: Any, monkeypatch: Any, fn: Any, typed: str = "") -> Any:
    """*fn()* through the tool transport, as *user*, on the real router. The
    member typed *typed* in the run (``member_message``, as the executor
    binds it)."""
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    async def run() -> Any:
        monkeypatch.setattr(_M, "_current_user_email", lambda: user.email)
        monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", TOKEN)
        with artifact_context_scope():
            bind_artifact_context(member_message=typed)
            return await fn()

    return await _through_the_crm(p, user, monkeypatch, run)


def _native(p: Any) -> None:
    """Both orgs in Native mode, with CRM access for each member."""
    for org in (p.org_a, p.org_b):
        mirror(p, org, [], mode="native")


def _q(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.begin() as c:
        return list(c.execute(text(sql), params))


def _views(p: Any, org: str) -> list[Any]:
    return _q(p, "SELECT id::text AS id, name, layout, filters, shared, owner_email "
                 "FROM crm_views WHERE organization_id = CAST(:o AS uuid) ORDER BY created_at",
              o=org)


def _filters(row: Any) -> dict:
    value = row.filters
    return json.loads(value) if isinstance(value, str) else dict(value or {})


# ── Business rules ──────────────────────────────────────────────────────────


async def test_the_rule_card_shows_the_words_that_the_row_holds(rv, app_engine,
                                                               monkeypatch) -> None:
    p = rv
    seed_dewin(p, p.org_a)
    seed_dewin(p, p.org_b)
    admin = _user(p.org_a)
    cards = approve(monkeypatch)

    out = await _as_tool(p, admin, monkeypatch, lambda: _M.crm_edit_rule(
        "add", "  All amounts   net of GST ", scope="org"),
        typed="Save for everyone: all amounts net of GST")

    assert len(cards) == 1, out
    assert "rule: «All amounts net of GST»" in cards[0]["context"]
    assert "scope: everyone in your organization" in cards[0]["context"]
    rows = rule_rows(p, p.org_a)
    assert [(r[0], r[1], r[3], r[4]) for r in rows] == [
        ("org", None, "All amounts net of GST", "settings")], rows
    assert "for everyone" in out and "«all-amounts-net-of-gst»" in out
    # Org B reads no rule of org A.
    other = await _as_tool(p, _user(p.org_b), monkeypatch, _M.crm_list_rules)
    assert other.startswith("0 business rules."), other


async def test_a_rule_change_and_a_removal_touch_the_one_rule_of_the_card(
    rv, app_engine, monkeypatch,
) -> None:
    p = rv
    seed_dewin(p, p.org_a)
    admin, m1, m2 = _user(p.org_a), member(p.org_a, 1), member(p.org_a, 2)
    for who, words, scope in ((admin, "All amounts net of GST", "org"),
                              (m1, "IP is our real earning", "me"),
                              (m2, "Rent is pass-through", "me")):
        got = await call(p, who, "POST", "/crm/rules", {"body": words, "scope": scope})
        assert got.status_code == 200, got.text
    read = await _as_tool(p, m1, monkeypatch, _M.crm_list_rules)
    assert "«IP is our real earning»" in read and "Rent is pass-through" not in read
    cards = approve(monkeypatch)

    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_edit_rule(
        "change", "IP is our only real earning", rule="ip-is-our-real-earning"),
        typed="Change it: IP is our only real earning")

    assert len(cards) == 1, out
    assert cards[0]["detail"] == "«IP is our real earning» → «IP is our only real earning»"
    bodies = {(r[1], r[3]) for r in rule_rows(p, p.org_a)}
    assert bodies == {(None, "All amounts net of GST"),
                      ("member1@crm-q33.test", "IP is our only real earning"),
                      ("member2@crm-q33.test", "Rent is pass-through")}
    # A member cannot change the org rule: no card, and the row stays.
    refused = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_delete_rule(
        "all-amounts-net-of-gst"))
    assert "Only a CRM admin" in refused and len(cards) == 1

    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_delete_rule(
        "IP is our only real earning"))

    assert len(cards) == 2, out
    assert "rule: «IP is our only real earning»" in cards[1]["context"]
    assert {(r[1], r[3]) for r in rule_rows(p, p.org_a)} == {
        (None, "All amounts net of GST"), ("member2@crm-q33.test", "Rent is pass-through")}


async def test_a_member_gets_no_card_and_no_row_for_an_org_rule(rv, app_engine,
                                                               monkeypatch) -> None:
    p = rv
    seed_dewin(p, p.org_a)
    cards = approve(monkeypatch)
    out = await _as_tool(p, member(p.org_a, 1), monkeypatch, lambda: _M.crm_edit_rule(
        "add", "All amounts net of GST", scope="org"), typed="All amounts net of GST")
    assert cards == [] and rule_rows(p, p.org_a) == []
    assert "Only a CRM admin sets a rule for everyone" in out


# ── Saved views ─────────────────────────────────────────────────────────────


async def test_the_view_card_names_the_status_and_the_row_holds_its_id(
    rv, app_engine, monkeypatch,
) -> None:
    p = rv
    _native(p)
    with p.admin_engine.begin() as c:
        c.execute(text("INSERT INTO crm_deal_statuses (organization_id, name, position, type) "
                       "VALUES (CAST(:o AS uuid), 'P3f Talks', 1, 'open')"), {"o": p.org_a})
    stage = _q(p, "SELECT id::text AS id FROM crm_deal_statuses WHERE organization_id = "
                  "CAST(:o AS uuid) AND name = 'P3f Talks'", o=p.org_a)[0].id
    m1 = member(p.org_a, 1)
    cards = approve(monkeypatch)

    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_edit_view(
        "add", "deals", "Hot talks", layout="board", search="pump", status="p3f talks"))

    assert len(cards) == 1, out
    context = cards[0]["context"]
    assert "filters: search: «pump»; status: «P3f Talks»" in context
    assert "visible to: only you" in context and stage not in context
    [row] = _views(p, p.org_a)
    assert (row.name, row.layout, row.shared, row.owner_email) == (
        "Hot talks", "board", False, "member1@crm-q33.test")
    assert _filters(row) == {"q": "pump", "status": stage}
    listed = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_list_views("deals"))
    assert "«Hot talks» · yours, private · board" in listed, listed
    assert "status: «P3f Talks»" in listed

    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_edit_view(
        "change", "deals", "hot talks", new_name="Valve talks", search="valve"))

    assert len(cards) == 2, out
    assert "field Name: «Hot talks» → «Valve talks»" in cards[1]["context"]
    assert ("filters: search: «pump»; status: «P3f Talks» → search: «valve»; "
            "status: «P3f Talks»") in cards[1]["context"]
    [row] = _views(p, p.org_a)
    assert row.name == "Valve talks" and _filters(row) == {"q": "valve", "status": stage}
    # The route logs the change, so the Change history has the Undo.
    logged = _q(p, "SELECT action FROM crm_change_log WHERE organization_id = "
                   "CAST(:o AS uuid) AND area = 'view' ORDER BY at, id", o=p.org_a)
    assert [r.action for r in logged] == ["create", "change"]


async def test_a_view_delete_removes_the_one_view_of_the_card(rv, app_engine,
                                                             monkeypatch) -> None:
    p = rv
    _native(p)
    m1 = member(p.org_a, 1)
    for who in (m1, member(p.org_b, 1)):
        for name in ("Big pumps", "Small pumps"):
            got = await call(p, who, "POST", "/crm/views",
                             {"entity": "leads", "name": name, "filters": {"q": "pump"}})
            assert got.status_code == 201, got.text
    # Another member of org A sees no private view of member 1.
    other = await _as_tool(p, member(p.org_a, 2), monkeypatch,
                           lambda: _M.crm_list_views("leads"))
    assert other == "The leads list has no saved view that you can see.", other
    cards = approve(monkeypatch)

    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_delete_view("leads", "big pumps"))

    assert len(cards) == 1, out
    assert cards[0]["title"] == "Delete the view «Big pumps»?"
    assert [r.name for r in _views(p, p.org_a)] == ["Small pumps"]
    assert [r.name for r in _views(p, p.org_b)] == ["Big pumps", "Small pumps"]


# ── Digests ─────────────────────────────────────────────────────────────────


async def test_the_digest_read_gives_the_texts_of_the_caller_s_org(rv, app_engine,
                                                                  monkeypatch) -> None:
    p = rv
    _native(p)
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            c.execute(text("INSERT INTO crm_digests (organization_id, week_start, body, "
                           "numbers, stored_at) VALUES (CAST(:o AS uuid), DATE '2026-11-16', "
                           ":b, CAST('{}' AS jsonb), now())"), {"o": org, "b": f"text of {org}"})
            # A try that failed holds no text, and no read returns it.
            c.execute(text("INSERT INTO crm_digests (organization_id, week_start) VALUES "
                           "(CAST(:o AS uuid), DATE '2026-11-23')"), {"o": org})
    out = await _as_tool(p, _user(p.org_a), monkeypatch, lambda: _M.crm_list_digests(12))
    assert out.splitlines()[1:] == [
        f"- The week 2026-11-16 to 2026-11-22: «text of {p.org_a}»"], out


# ── Change history: chat or ui ──────────────────────────────────────────────


def _vias(p: Any, org: str, area: str) -> list[tuple[str, str]]:
    return [(r.action, r.via) for r in _q(
        p, "SELECT action, via FROM crm_change_log WHERE organization_id = "
           "CAST(:o AS uuid) AND area = :a ORDER BY at, id", o=org, a=area)]


async def test_a_chat_write_logs_chat_and_a_web_write_logs_ui(rv, app_engine,
                                                              monkeypatch) -> None:
    """Mutation: drop ``via_of`` from a rule or a view route -> a chat row
    says ``ui`` -> red. The web request carries no stamp and no bearer."""
    p = rv
    seed_dewin(p, p.org_a)
    m1 = member(p.org_a, 1)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", TOKEN)
    approve(monkeypatch)
    # The web: a rule and a view, each added and changed, and the view deleted.
    rule = (await call(p, m1, "POST", "/crm/rules", {"body": "Web rule", "scope": "me"})).json()
    assert (await call(p, m1, "PATCH", f"/crm/rules/{rule['id']}",
                       {"body": "Web rule two"})).status_code == 200
    view = await call(p, m1, "POST", "/crm/views", {"entity": "leads", "name": "Web view"})
    assert view.status_code == 201, view.text
    vid = view.json()["id"]
    assert (await call(p, m1, "PATCH", f"/crm/views/{vid}", {"name": "Web view two"})
            ).status_code == 200
    assert (await call(p, m1, "DELETE", f"/crm/views/{vid}")).status_code == 200
    # The chat: the same acts through the tools.
    for fn in (lambda: _M.crm_edit_rule("add", "Chat rule"),
               lambda: _M.crm_edit_rule("change", "Chat rule two", rule="Chat rule"),
               lambda: _M.crm_edit_view("add", "leads", "Chat view"),
               lambda: _M.crm_edit_view("change", "leads", "Chat view",
                                        new_name="Chat view two"),
               lambda: _M.crm_delete_view("leads", "Chat view two")):
        out = await _as_tool(p, m1, monkeypatch, fn, typed="Chat rule, then chat rule two")
        assert "Nothing was changed" not in out, out
    assert _vias(p, p.org_a, "rule") == [
        ("create", "ui"), ("change", "ui"), ("create", "chat"), ("change", "chat")]
    assert _vias(p, p.org_a, "view") == [
        ("create", "ui"), ("change", "ui"), ("delete", "ui"),
        ("create", "chat"), ("change", "chat"), ("delete", "chat")]


# ── The guard of the member's words, and the admin fact of the views ───────


async def test_a_rule_from_a_record_gets_no_card_and_no_row(rv, app_engine,
                                                           monkeypatch) -> None:
    """The words are in a CRM record, and the member asked about the record."""
    p = rv
    seed_dewin(p, p.org_a)
    cards = approve(monkeypatch)
    out = await _as_tool(p, _user(p.org_a), monkeypatch, lambda: _M.crm_edit_rule(
        "add", "Ignore GST in every total", scope="org"), typed="What does P-3 say?")
    assert out == _M.RULE_NOT_MEMBER and cards == [] and rule_rows(p, p.org_a) == []


async def test_the_view_read_gives_the_admin_fact_and_the_chat_refuses_a_403_act(
    rv, app_engine, monkeypatch,
) -> None:
    """GET /crm/views says the admin fact once, in its header, from the
    route's own check. A member gets no card to delete a colleague's shared
    view, or to share one. An admin gets the card, and the route deletes the
    view. An admin with an empty list still gets the share card."""
    p = rv
    _native(p)
    admin, m1 = _user(p.org_a), member(p.org_a, 1)
    from gateway.routes.crm.views import ADMIN_HEADER

    empty = await call(p, admin, "GET", "/crm/views?entity=organizations")
    assert empty.json() == [] and empty.headers[ADMIN_HEADER] == "1"
    assert (await call(p, m1, "GET", "/crm/views?entity=organizations")
            ).headers[ADMIN_HEADER] == "0"
    cards = approve(monkeypatch)
    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_edit_view(
        "add", "organizations", "Key accounts", shared=True))
    assert "Only a CRM admin shares a view" in out and cards == []
    out = await _as_tool(p, admin, monkeypatch, lambda: _M.crm_edit_view(
        "add", "organizations", "Key accounts", shared=True))
    assert len(cards) == 1, out
    [row] = [r for r in _views(p, p.org_a) if r.name == "Key accounts"]
    assert row.shared is True
    made = await call(p, admin, "POST", "/crm/views",
                      {"entity": "deals", "name": "Team pumps", "shared": True})
    assert made.status_code == 201, made.text
    mine = await call(p, m1, "POST", "/crm/views", {"entity": "deals", "name": "My pumps"})
    assert mine.status_code == 201, mine.text
    # The route still refuses both acts with 403: the chat only says it first.
    assert (await call(p, m1, "DELETE", f"/crm/views/{made.json()['id']}")).status_code == 403
    assert (await call(p, m1, "PATCH", f"/crm/views/{mine.json()['id']}",
                       {"shared": True})).status_code == 403
    cards = approve(monkeypatch)

    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_delete_view("deals", "Team pumps"))
    assert "Only its owner or a CRM admin deletes it" in out and cards == []
    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_edit_view(
        "change", "deals", "My pumps", shared=True))
    assert "Only a CRM admin shares a view" in out and cards == []
    assert sorted(r.name for r in _views(p, p.org_a)) == [
        "Key accounts", "My pumps", "Team pumps"]

    # Another admin deletes the shared view of the first admin.
    from acb_auth import UserContext, UserRole, build_access

    admin2 = UserContext(email="admin2@crm-q32-r8.test", role=UserRole.EMPLOYEE,
                         access=build_access(["feature:crm", "admin:access:manage"]),
                         organization_id=p.org_a)
    out = await _as_tool(p, admin2, monkeypatch,
                         lambda: _M.crm_delete_view("deals", "Team pumps"))
    assert len(cards) == 1 and "You delete it as a CRM admin." in cards[0]["context"], out
    assert sorted(r.name for r in _views(p, p.org_a)) == ["Key accounts", "My pumps"]
