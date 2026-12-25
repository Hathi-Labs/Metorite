"""WS-STU BRAIN-5e (task 6690) — the offer of the workflow helper on a real database.

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, slice 5e. The real rows, the real
route of the helper with a fake model, the real event door, card and write, as a
NOBYPASSRLS role with two organizations and two members of one organization. The fixtures
are those of ``test_studio_workflow_write_r8.py`` and of its file of values.

``Intake`` and ``Desk`` belong to the owner of the workflow. ``Slips`` belongs to another
member of the organization, who installed it for the organization.

Run: ``eval "$(bash scripts/dev_db.sh --export)"``, then
``uv run pytest tests/unit/test_workflows_record_offer_r8.py -v -rs``. A skip is no pass.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from gateway.routes.workflows import copilot, record_offer
from gateway.routes.workflows import search as search_mod
from gateway.routes.workflows.engine.graph import compile_graph

from tests.unit import test_studio_workflow_write_values_r8 as values
from tests.unit.test_studio_workflow_write_r8 import (  # noqa: F401
    _DB_GATE,
    OWNER_A,
    OWNER_B,
    _decisions_of,
    _edges,
    _flow,
    _node,
    _on_app_role,
    _one,
    _runs_of,
    _sql,
    c,
    w,
    world,
)
from tests.unit.test_studio_workflow_write_values_r8 import PUBLISHER, _record, v  # noqa: F401

#: The dedicated database of this file.
DB_SUFFIX = "studiowfo"
_START = {"nodes": [_node("start", "trigger", config={"kind": "event"})], "edges": []}


def _as(v: Any, member: str, org: str) -> Any:  # noqa: F811
    return SimpleNamespace(email=member, organization_id=org)


def _load(v: Any, *, owner: str = OWNER_A, member: str = "", org: str = "",  # noqa: F811
          bound: str = "") -> record_offer.Offer | None:
    """The offer of *member* on a workflow of *owner*, in a session of *bound*."""
    from gateway.db import tenant_session

    org = org or v.org_a

    async def body() -> Any:
        async with tenant_session(bound or org) as db:
            return await record_offer.load(
                db, SimpleNamespace(owner_email=owner, organization_id=org),
                _as(v, member or owner, org))

    return _on_app_role(v, body)


def _at(v: Any, offer: Any) -> dict[str, Any]:  # noqa: F811
    return {one.package_id: one for one in offer.lists}


def _draft(v: Any, wid: str, graph: dict) -> None:  # noqa: F811
    _sql(v, "UPDATE workflows SET graph = CAST(:g AS jsonb) WHERE id = CAST(:i AS uuid)",
         g=json.dumps(graph), i=wid)


def _ask(v: Any, monkeypatch: Any, wid: str, graph: dict | None,  # noqa: F811
         member: str = OWNER_A) -> tuple[dict, list]:
    """One turn of the helper on the stored workflow *wid*. The model answers *graph*."""
    from acb_common.db import bind_tenant, release_tenant

    prompts: list[Any] = []

    async def _model(messages: Any) -> dict[str, Any]:
        prompts.append([dict(m) for m in messages])
        return {"reply": "Done.", "graph": json.loads(json.dumps(graph)), "_model": "stub"}

    async def _no_modules() -> list[Any]:
        return []

    monkeypatch.setattr(copilot, "_call_copilot", _model)
    monkeypatch.setattr(search_mod, "_module_entries", _no_modules)

    async def body() -> Any:
        token = bind_tenant(v.org_a)
        try:
            return await copilot.workflow_copilot(
                wid, copilot.CopilotRequest(message="add an order for each request"),
                user=_as(v, member, v.org_a))
        finally:
            release_tenant(token)

    return _on_app_role(v, body), prompts


def _pair(v: Any, action: str = "add", **over: Any) -> dict:  # noqa: F811
    config = {"package_id": v.desk[0], "action": action,
              "source": {"package_id": v.intake[v.org_a][0], "object": "request"},
              "data": {"title": "{{trigger.record.need}}", "qty": "{{trigger.record.count}}"},
              **over}
    return {"nodes": [*_START["nodes"], _node("gate", "approval", config={"message": "ok"}),
                      _node("write", "studio_write", config=config)],
            "edges": _edges(("start", "gate"), ("gate", "write"))}


@_DB_GATE
class TestTheOfferOfTheHelperOnARealDatabase:
    def test_the_owner_gets_the_live_lists_of_the_owned_apps_only(self, v):  # noqa: F811
        offer = _load(v)
        mine = _at(v, offer)
        assert {v.desk[0], v.intake[v.org_a][0], v.shop[v.org_a][0]} <= set(mine)
        assert mine[v.desk[0]].action == "add" and mine[v.desk[0]].object == "order"
        assert [f.key for f in mine[v.desk[0]].fields] == [
            "title", "qty", "note", "urgent", "price", "state", "day", "extra"]
        # Another member's app that the organization installed, and an app of org B.
        for app in (v.slips[0], v.intake[v.org_b][0], v.shop[v.org_b][0]):
            assert app not in mine and app not in offer.text
        assert "Slips" not in offer.text and len(offer.text) <= record_offer.MAX_CHARS

    def test_no_hidden_name_and_no_value_of_a_record_reaches_the_offer(self, v):  # noqa: F811
        _record(v, v.intake[v.org_a], "request", {"need": "Quasar bolts", "count": 77})
        offer = _load(v)
        fields = [f.key for f in _at(v, offer)[v.intake[v.org_a][0]].fields]
        assert fields == ["need", "count", "info", "hurry", "cost", "state", "days"]
        for word in ("pay", "health", "door_pin", "twice", "who", "salary", "Quasar"):
            assert f'"{word}' not in offer.text, word

    def test_another_member_and_the_flag_off_get_no_offer(self, v, monkeypatch):  # noqa: F811
        assert _load(v, member=PUBLISHER) == record_offer.Offer(author=False)
        # The other member owns a workflow of her own: her app, and none of the owner.
        hers = _load(v, owner=PUBLISHER)
        assert set(_at(v, hers)) == {v.slips[0]} and v.desk[0] not in hers.text
        for listed in ("", v.org_b):
            monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", listed)
            assert _load(v) is None

    def test_a_session_of_a_second_organization_sees_no_app(self, v):  # noqa: F811
        assert set(_at(v, _load(v, owner=OWNER_B, org=v.org_b))) == {
            v.intake[v.org_b][0], v.shop[v.org_b][0], v.pkg_b}
        assert _load(v, bound=v.org_b).lists == ()

    def test_a_draft_action_is_not_offered_and_a_paused_app_neither(self, v):  # noqa: F811
        desk = v.desk[0]
        old = json.dumps(_one(v, "SELECT manifest FROM apps WHERE id = CAST(:p AS uuid)",
                              p=desk).manifest)
        draft = old.replace('"add"', '"draft_add"')
        assert draft != old
        put = "UPDATE apps SET manifest = CAST(:m AS jsonb) WHERE id = CAST(:p AS uuid)"
        try:
            _sql(v, put, m=draft, p=desk)
            assert _at(v, _load(v))[desk].action == "add"
            _sql(v, "UPDATE apps SET paused_at = now(), paused_by = :o WHERE id = CAST(:p AS uuid)",
                 o=OWNER_A, p=desk)
            assert desk not in _at(v, _load(v))
        finally:
            _sql(v, put, m=old, p=desk)
            _sql(v, "UPDATE apps SET paused_at = NULL, paused_by = NULL "
                    "WHERE id = CAST(:p AS uuid)", p=desk)

    def test_the_answer_of_the_helper_compiles_asks_and_writes(self, v, monkeypatch):  # noqa: F811
        """From the words of the member to the record, with the model faked."""
        app = v.intake[v.org_a]
        wid = _flow(v, serialized=compile_graph(_START), source=app[0], obj="request")
        _draft(v, wid, _START)
        out, prompts = _ask(v, monkeypatch, wid, _pair(v))
        assert len(prompts) == 1 and out["issues"] == [] and out["problems"] == []
        assert v.desk[0] in prompts[0][2]["content"]
        assert '"Intake" and the kind of record "Request"' in out["reply"]
        _sql(v, "UPDATE workflow_versions SET serialized = CAST(:s AS jsonb) "
                "WHERE workflow_id = CAST(:i AS uuid)",
             s=json.dumps(compile_graph(out["graph"], record_values=True)), i=wid)
        rec = _record(v, app, "request", {"need": "Bolts", "count": 12})
        values._fire(v, app, "request", rec)
        [run] = _runs_of(v, wid)
        [card] = _decisions_of(v, run.id)
        assert run.status == "paused" and values._written(v) == []
        done = values._yes(v, SimpleNamespace(card=card, run=run.id))
        assert done.status == "succeeded", done.error
        assert values._written(v) == [{"title": "Bolts", "qty": 12}]

    @pytest.mark.parametrize("bad", ["edit", "add_open", "app"])
    def test_a_bad_write_gives_no_graph(self, v, monkeypatch, bad):  # noqa: F811
        wid = _flow(v, serialized=compile_graph(_START))
        _draft(v, wid, _START)
        graph = _pair(v, bad) if bad != "app" else _pair(v, "say", package_id=v.slips[0])
        out, prompts = _ask(v, monkeypatch, wid, graph)
        assert len(prompts) == 2
        assert (out["graph"], out["reply"]) == (None, record_offer.REFUSED)

    def test_another_member_keeps_the_write_and_adds_none(self, v, monkeypatch):  # noqa: F811
        wid = _flow(v, serialized=compile_graph(_START))
        stored = _pair(v)
        _draft(v, wid, stored)
        out, prompts = _ask(v, monkeypatch, wid, stored, PUBLISHER)
        assert out["graph"] == stored and len(prompts) == 1 and len(prompts[0]) == 3
        out, _prompts = _ask(v, monkeypatch, wid, _START, PUBLISHER)
        assert out["graph"] == _START
        out, _prompts = _ask(v, monkeypatch, wid, _pair(v, data={"title": "Mine"}), PUBLISHER)
        assert (out["graph"], out["reply"]) == (None, record_offer.REFUSED_OTHER)
