"""Hermetic fence — the chat edits the stages of one pipeline (CRM-M3c, task 2042).

The three stage tools take a ``pipeline``: ``crm_edit_status`` (add, and the
values), ``crm_delete_status`` (out of the pipeline) and
``crm_order_statuses``. Each reads first, shows one card, and writes through a
route of that pipeline. An org off ``CRM_STAGE_EDIT_ORGS`` gets words, no card
and no write. Spec: ``crm_conversational.md`` §8 "Built as (CRM-M3c)".
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from tests.unit._crm_agent_fakes import (
    FakeClient,
    FakeResponse,
    approve,
    deny,
    fake_gateway,
    load_agent_module,
    writes,
)

_M = load_agent_module("crm_assistant_stage_edit_chat")

_SALES, _RENEW = str(uuid4()), str(uuid4())
_OPEN, _PROPOSAL, _WON, _VISIT = (str(uuid4()) for _ in range(4))


def _stage(sid: str, name: str, kind: str, chance: int, **more: Any) -> dict[str, Any]:
    return {"id": sid, "name": name, "type": kind, "probability": chance,
            "max_dwell_days": None, "hidden": False, **more}


_ALL = [_stage(_OPEN, "Qualify", "open", 10), _stage(_PROPOSAL, "Proposal", "ongoing", 40),
        _stage(_VISIT, "Visit", "open", 20), _stage(_WON, "Won", "won", 100)]
_PIPELINES = [
    {"id": _SALES, "name": "Sales", "is_default": True, "stages": _ALL},
    {"id": _RENEW, "name": "Renewals", "is_default": False, "stages": [
        _stage(_PROPOSAL, "Proposal", "ongoing", 70), _stage(_OPEN, "Qualify", "open", 10),
        _stage(_WON, "Won", "won", 100)]},
]
_STATE: dict[str, Any] = {}


@pytest.fixture(autouse=True)
def _reset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")
    _STATE.clear()
    _STATE.update(mode={"mode": "native", "stage_edit": True}, total=0)


def _responder(call: dict) -> Any:
    path, method = call["path"], call["method"]
    if method == "GET" and path == "/crm/mode":
        return _STATE["mode"]
    if method == "GET" and path == "/crm/pipelines":
        return _PIPELINES
    if method == "GET" and path == "/crm/statuses/deal":
        return _ALL
    if method == "GET" and path == "/crm/deals":
        return {"rows": [], "total": _STATE["total"]}
    if method in ("POST", "PATCH", "DELETE", "PUT") and path.startswith("/crm/pipelines/"):
        return {}
    if method == "PUT" and path == "/crm/statuses/deal/order":
        return {}
    raise AssertionError(f"a tool reached an unexpected route: {method} {path}")


def _gateway(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    return fake_gateway(_M, monkeypatch, _responder, user="admin@example.test")


_CALLS = {
    "add": lambda: _M.crm_edit_status("deal", "add", "Visit", pipeline="renewals"),
    "change": lambda: _M.crm_edit_status(
        "deal", "change", "Proposal", probability=55, pipeline="Renewals"),
    "remove": lambda: _M.crm_delete_status("deal", "Qualify", pipeline="Renewals"),
    "order": lambda: _M.crm_order_statuses(
        "deal", ["Won", "Qualify", "Proposal"], pipeline="Renewals"),
}
_WRITES = {
    "add": ("POST", f"/crm/pipelines/{_RENEW}/stages", {"name": "Visit"}),
    "change": ("PATCH", f"/crm/pipelines/{_RENEW}/stages/{_PROPOSAL}", {"probability": 55}),
    "remove": ("DELETE", f"/crm/pipelines/{_RENEW}/stages/{_OPEN}", None),
    "order": ("PUT", f"/crm/pipelines/{_RENEW}/stages/order",
              {"ids": [_WON, _OPEN, _PROPOSAL], "seen": [_PROPOSAL, _OPEN, _WON]}),
}


@pytest.mark.parametrize("act", sorted(_CALLS))
async def test_each_act_shows_one_card_and_writes_one_pipeline(act: str, monkeypatch) -> None:
    """Mutation: send the write to ``/crm/statuses`` -> every pipeline moves -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _CALLS[act]()
    method, path, body = _WRITES[act]
    (sent,) = writes(calls)
    assert (sent["method"], sent["path"], sent["json"] or None) == (method, path, body)
    assert len(cards) == 1 and "Renewals" in cards[0]["title"]
    assert "This changes one pipeline only" in cards[0]["context"]
    assert "with Undo" in out


@pytest.mark.parametrize("editor", [True, False])
async def test_the_order_of_all_stages_names_the_one_board_that_changes(
    editor: bool, monkeypatch,
) -> None:
    """With the editor each other pipeline keeps its own order, so the card
    says which board moves. Mutation: drop ``_lanes_board`` -> red."""
    _STATE["mode"] = {"mode": "native", **({"stage_edit": True} if editor else {})}
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_order_statuses("deal", ["Won", "Visit", "Qualify", "Proposal"])
    assert [c["path"] for c in writes(calls)] == ["/crm/statuses/deal/order"]
    assert ("Sales only. Each other pipeline" in cards[0]["context"]) is editor


@pytest.mark.parametrize("act", sorted(_CALLS))
async def test_a_declined_card_writes_nothing(act: str, monkeypatch) -> None:
    deny(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _CALLS[act]()
    assert writes(calls) == [] and "did not change" in out


@pytest.mark.parametrize("act", sorted(_CALLS))
@pytest.mark.parametrize(("mode", "words"), [
    ({"mode": "native"}, "not open to edit for this organization yet"),
    ({"mode": "mirror"}, "from Zoho"),
])
async def test_off_the_flag_and_in_mirror_no_card_shows(
    act: str, mode: dict[str, Any], words: str, monkeypatch,
) -> None:
    """Mutation: drop the check of ``stage_edit`` -> a card for a 404 -> red."""
    _STATE["mode"] = mode
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _CALLS[act]()
    assert writes(calls) == [] and cards == []
    assert words in out


async def test_a_stage_with_deals_is_refused_before_the_card(monkeypatch) -> None:
    """The read counts the deals of that pipeline only."""
    _STATE["total"] = 2
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _CALLS["remove"]()
    assert writes(calls) == [] and cards == []
    assert "holds 2 deals in Renewals" in out
    read = next(c for c in calls if c["path"] == "/crm/deals")
    assert read["params"]["pipeline_id"] == _RENEW


class _ChangedClient(FakeClient):
    """Another admin changed the stages: the write answers 409."""

    async def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        resp = await super().request(method, url, **kwargs)
        return resp if method.upper() == "GET" else FakeResponse(
            {"detail": {"code": "stages_changed", "message": "The stages changed."}}, 409)


async def test_the_words_of_a_refusal_reach_the_member(monkeypatch) -> None:
    approve(monkeypatch)
    fake_gateway(_M, monkeypatch, _responder, user="admin@example.test",
                 client_class=_ChangedClient)
    tool = next(t for t in _M._agent_tools()
                if getattr(t, "__name__", "") == "crm_order_statuses")
    out = await tool("deal", ["Won", "Qualify", "Proposal"], pipeline="Renewals")
    assert "The stages changed." in out and "are in the new order" not in out


@pytest.mark.parametrize(("call", "words"), [
    (lambda: _M.crm_edit_status("deal", "change", "Proposal", new_name="Quote",
                                pipeline="Renewals"), "same in every pipeline"),
    (lambda: _M.crm_edit_status("deal", "change", "Proposal", pipeline="Renewals"),
     "Give the win chance"),
    (lambda: _M.crm_edit_status("deal", "change", "Proposal", probability=70,
                                pipeline="Renewals"), "has those values already"),
    (lambda: _M.crm_edit_status("deal", "change", "Won", probability=10,
                                pipeline="Renewals"), "always has a win chance"),
    (lambda: _M.crm_edit_status("deal", "add", "Proposal", pipeline="Renewals"),
     "has a stage called"),
    (lambda: _M.crm_edit_status("deal", "change", "Proposal", warn_days=0,
                                pipeline="Renewals"), "whole number from 1 up"),
    (lambda: _M.crm_edit_status("deal", "change", "Proposal", warn_days=4), "needs a pipeline"),
    (lambda: _M.crm_edit_status("lead", "add", "Hot", pipeline="Renewals"), "deal pipeline"),
    (lambda: _M.crm_edit_status("deal", "reset_order", pipeline="Renewals"),
     "crm_order_statuses"),
    (lambda: _M.crm_edit_status("deal", "add", "X", pipeline="Nope"), "Nope"),
    (lambda: _M.crm_delete_status("deal", "Visit", pipeline="Renewals"), "no deal stage called"),
])
async def test_a_wrong_ask_is_refused_in_words(call: Any, words: str, monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await call()
    assert writes(calls) == [] and cards == []
    assert words in out


async def test_the_warning_days_and_a_new_stage(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_edit_status("deal", "change", "Proposal", warn_days=7, pipeline="Renewals")
    await _M.crm_edit_status("deal", "add", "Site check", status_type="open", probability=30,
                             warn_days=4, pipeline="Renewals")
    assert [c["json"] for c in writes(calls)] == [
        {"max_dwell_days": 7},
        {"name": "Site check", "type": "open", "probability": 30, "max_dwell_days": 4}]
    assert "never → 7" in cards[0]["context"] and "a new stage" in cards[1]["context"]
