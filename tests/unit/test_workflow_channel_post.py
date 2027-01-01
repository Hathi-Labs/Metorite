"""CH-TEAM-2b — the workflow step ``channel.post`` at Ask each run (task 6008). Hermetic.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, the
CH-TEAM-2 block (decisions 1 to 8) and ``CH-TEAM-2b``. Code:
``routes/workflows/channel_post.py`` (the step), ``engine/graph.py`` (the node
type, its literal config and the approval shape), ``engine/handlers.py`` (the
seam), ``service._channel_poster``, ``service._park_channel_post``,
``service.start_run`` (the run door), ``catalog.node_types_for``,
``publish.refuse_channel_post``, ``park.PostPark`` and
``park.approved_post_digest``, ``team_channels/posts.py`` (the ledger and the
pause) and ``routes/admin/team_channel_posts.py`` (the pause route).

This file needs no database. The R8 half, with the park, the answer, the
resume and the fake mail provider on a real Postgres, is
``tests/unit/test_workflow_channel_post_r8.py``. The source scans live here,
so a change of a Python file does not select a slow database suite (CIV-3d).

Done-when → test (the R8 file holds the rest):

| # | Here | R8 file |
|---|---|---|
| 1 | — | ``test_dw1_a_published_run_parks_and_one_mail_goes_to_the_three`` |
| 2 | ``test_dw2_a_gate_above_a_post_never_takes_the_broker_door`` | ``test_dw2_an_attended_and_an_unattended_run_each_park_for_the_owner`` |
| 3 | ``test_dw3_the_digest_binds_each_part_of_the_post`` | ``test_dw3_a_changed_text_after_the_park_sends_nothing``, ``test_dw3_a_new_owner_after_the_park_sends_nothing`` |
| 4 | ``test_dw4_the_cap_words_name_the_cap`` | ``test_dw4_the_eleventh_post_of_the_day_stops_with_a_refused_row`` |
| 5 | — | ``test_dw5_a_post_parked_before_the_pause_stays_unsent`` |
| 6 | — | ``test_dw6_each_post_leaves_one_row_and_a_resume_sends_no_second_mail`` |
| 7 | ``test_dw7_*`` | ``test_dw7_an_org_off_the_flag_starts_no_run`` |
| 8 | ``test_dw8_*`` | ``test_dw8_a_template_in_the_pinned_text_sends_nothing`` |
| 9 | ``test_dw9_*`` | — |

**Mutations.** Each was run, and each turned the named test red. Then it was
reverted.

| # | Mutant | Red |
|---|---|---|
| M1 | ``graph.APPROVED_STEP_TYPES`` holds ``studio_write`` only | ``test_dw9_a_post_without_an_approval_directly_above_does_not_publish``, ``test_dw9_one_approval_clears_one_post`` |
| M2 | ``channel_post.pinned_post`` drops its ``{{`` check | ``test_dw8_a_template_in_the_pinned_graph_refuses_at_run_time`` |
| M3 | ``service._hold_at_gate`` drops the channel branch | ``test_dw2_a_gate_above_a_post_never_takes_the_broker_door`` |
| M4 | ``channel_post._claim`` drops ``approved != facts.digest`` | R8 ``test_dw3_a_changed_text_after_the_park_sends_nothing`` |
| M5 | ``posts.claim_post`` counts with ``> cap`` | R8 ``test_dw4_the_eleventh_post_of_the_day_stops_with_a_refused_row`` |
| M6 | ``posts.claim_post`` drops the pause read | R8 ``test_dw5_a_post_parked_before_the_pause_stays_unsent`` |
| M7 | ``channel_post.run_refusal`` always answers None | ``test_dw7_start_run_refuses_a_post_in_an_org_off_the_flag`` |
| M8 | ``catalog.node_types_for`` always adds the entry | ``test_dw7_the_catalog_lists_the_step_only_for_an_open_org`` |
| M9 | ``publish.refuse_channel_post`` returns at once | ``test_dw7_publish_refuses_a_post_in_an_org_off_the_flag`` |
| M10 | ``channel_post._claim`` drops the reader check | R8 ``test_a_reader_who_left_the_org_sends_nothing`` |
| M11 | ``posts.claim_post`` drops the check of the existing row and ``ON CONFLICT`` | R8 ``test_dw6_each_post_leaves_one_row_and_a_resume_sends_no_second_mail`` |
| M12 | ``posts.claim_post`` reads the channel with ``store.resolve_channel`` and takes no row lock | R8 ``test_two_claims_at_once_make_one_post_past_nine`` |
| M13 | ``posts.settle_state`` gives ``failed`` for each send that is not a whole success | ``test_a_send_where_mail_may_have_left_ends_in_a_counted_state``, R8 ``test_a_partial_send_counts_and_says_it_went`` |
| M14 | ``posts.COUNTED`` and the count SQL drop ``unsure`` | ``test_the_cap_counts_each_state_where_mail_may_have_gone``, R8 ``test_a_send_error_after_the_claim_counts`` |
| M15 | ``channel_post._send`` drops its cancel branch | R8 ``test_a_send_that_the_engine_cancels_ends_unsure_and_counts`` |
"""

from __future__ import annotations

import ast
import asyncio
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.workflows import catalog, channel_post, park, service, tools, unattended
from gateway.routes.workflows import publish as publish_mod
from gateway.routes.workflows import search as search_mod
from gateway.routes.workflows.engine.graph import (
    CHANNEL_POST_REF_KINDS,
    CHANNEL_POST_TEXT_MAX,
    NODE_TYPES,
    compile_graph,
    runtime_gate_of,
    validate_graph,
)
from gateway.routes.workflows.engine.handlers import NodeExecutionError, NodeServices
from gateway.team_channels import posts
from gateway.team_channels.policy import CRM_KINDS
from gateway.team_channels.read_scope import TASK_KIND
from gateway.team_channels.send_check import typed_references

from tests.unit import _r8_lists as r8_lists

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_MIGRATIONS = _ROOT / "infra" / "postgres"

ORG = "0d4b8f5e-0000-4000-8000-0000000000e1"
CHANNEL = "6b2f1c3a-0000-4000-8000-0000000000e2"
TASK = "7c3e2d4b-0000-4000-8000-0000000000e3"
DEAL = "8d4f3e5c-0000-4000-8000-0000000000e4"


def _node(nid: str, ntype: str, config: dict | None = None) -> dict:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": nid, "config": config or {}}}


def _edges(*pairs: tuple[str, str]) -> list[dict]:
    return [{"id": f"{a}->{b}", "source": a, "target": b} for a, b in pairs]


def _post_config(**over: Any) -> dict:
    return {"channel_id": CHANNEL, "text": "The weekly price list is out.",
            "refs": [{"kind": "task", "id": TASK}], **over}


def _graph(config: dict | None = None) -> dict:
    """trigger -> gate -> post -> done."""
    nodes = [_node("start", "trigger", {"kind": "manual"}), _node("gate", "approval"),
             _node("post", "channel_post", config if config is not None else _post_config()),
             _node("done", "output", {"value": "end"})]
    return {"nodes": nodes,
            "edges": _edges(("start", "gate"), ("gate", "post"), ("post", "done"))}


def _codes(graph: dict) -> list[str]:
    return [i.code for i in validate_graph(graph)]


def _flags(monkeypatch: pytest.MonkeyPatch, *, team: str = ORG, decisions: str = ORG,
           unattended_orgs: str = ORG) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "team_channels_orgs", team, raising=False)
    monkeypatch.setattr(settings, "decisions_orgs", decisions, raising=False)
    monkeypatch.setattr(unattended, "get_settings",
                        lambda: SimpleNamespace(workflow_unattended_orgs=unattended_orgs))


# ── The suite lists ────────────────────────────────────────────────────────


def test_the_r8_half_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence (CIV-33c-2)."""
    assert "tests/unit/test_workflow_channel_post_r8.py" in r8_lists.must_run()


# ── Done-when 9 and decision 2: the node type and the approval shape ───────


def test_the_node_type_exists_and_a_valid_graph_compiles() -> None:
    assert "channel_post" in NODE_TYPES
    assert _codes(_graph()) == []
    compiled = compile_graph(_graph())
    assert {b["id"]: b["type"] for b in compiled["blocks"]}["post"] == "channel_post"
    assert runtime_gate_of(compiled, "post") == "gate"
    assert channel_post.post_below(compiled, "gate") == "post"


def test_dw9_a_post_without_an_approval_directly_above_does_not_publish() -> None:
    nodes = [_node("start", "trigger"), _node("gate", "approval"),
             _node("mid", "set", {"assignments": {}}),
             _node("post", "channel_post", _post_config())]
    two_down = {"nodes": nodes,
                "edges": _edges(("start", "gate"), ("gate", "mid"), ("mid", "post"))}
    assert "channel_post_without_approval" in _codes(two_down)
    no_gate = {"nodes": [nodes[0], nodes[3]], "edges": _edges(("start", "post"))}
    assert "channel_post_without_approval" in _codes(no_gate)
    from gateway.routes.workflows.engine.graph import GraphValidationError

    with pytest.raises(GraphValidationError) as refused:
        compile_graph(no_gate)
    assert "channel_post_without_approval" in [i.code for i in refused.value.issues]


@pytest.mark.parametrize("other", ["channel_post", "studio_write"])
def test_dw9_one_approval_clears_one_post(other: str) -> None:
    """One approval clears one approved step, of either type."""
    second = _post_config() if other == "channel_post" else {
        "package_id": str(uuid.uuid4()), "action": "add", "data": {}}
    nodes = [_node("start", "trigger"), _node("gate", "approval"),
             _node("p1", "channel_post", _post_config()), _node("p2", other, second)]
    graph = {"nodes": nodes,
             "edges": _edges(("start", "gate"), ("gate", "p1"), ("gate", "p2"))}
    assert _codes(graph) == ["approval_clears_one_write"]
    run_model = {"blocks": [{"id": n["id"], "type": n["type"]} for n in nodes],
                 "connections": [{"source": e["source"], "target": e["target"]}
                                 for e in graph["edges"]]}
    assert runtime_gate_of(run_model, "p1") is None
    assert runtime_gate_of(run_model, "p2") is None
    assert channel_post.post_below(run_model, "gate") is None


# ── Done-when 8 and decision 5: literal text and typed refs only ───────────


@pytest.mark.parametrize(("config", "code"), [
    (_post_config(text="Hello {{trigger.name}}"), "templated_config"),
    (_post_config(channel_id="{{trigger.channel}}"), "templated_config"),
    (_post_config(refs=[{"kind": "task", "id": "{{agent.output}}"}]), "templated_config"),
    (_post_config(organization_id=ORG), "unknown_field"),
    (_post_config(reader="x@y.test"), "unknown_field"),
    (_post_config(channel_id="not-a-uuid"), "missing_config"),
    (_post_config(text=""), "missing_config"),
    (_post_config(text="   "), "missing_config"),
    (_post_config(text="x" * (CHANNEL_POST_TEXT_MAX + 1)), "missing_config"),
    (_post_config(refs=[{"kind": "mail", "id": TASK}]), "missing_config"),
    (_post_config(refs=[{"kind": "task", "id": "nope"}]), "missing_config"),
    (_post_config(refs=[{"kind": "task", "id": TASK, "x": 1}]), "missing_config"),
    (_post_config(refs=["task", TASK]), "missing_config"),
    (_post_config(refs=[{"kind": "task", "id": TASK}] * 21), "missing_config"),
])
def test_dw8_the_config_is_literal_and_names_three_keys(config: dict, code: str) -> None:
    assert code in _codes(_graph(config))


def test_dw8_a_post_with_no_refs_publishes() -> None:
    config = _post_config()
    del config["refs"]
    assert _codes(_graph(config)) == []


@pytest.mark.parametrize("over", [
    {"text": "Hello {{trigger.name}}"},
    {"refs": [{"kind": "task", "id": TASK}, {"kind": "deals", "id": "{{x}}"}]},
    {"channel_id": "{{trigger.channel}}"},
    {"extra": "x"},
])
def test_dw8_a_template_in_the_pinned_graph_refuses_at_run_time(over: dict) -> None:
    """A draft run never passes publish, and a stored version can predate a
    rule. The run reads its pinned graph through the same rule."""
    compiled = compile_graph(_graph())
    good = channel_post.pinned_post(compiled, "post")
    assert good is not None and good.text == "The weekly price list is out."
    for block in compiled["blocks"]:
        if block["id"] == "post":
            block["config"] = {**block["config"], **over}
    assert channel_post.pinned_post(compiled, "post") is None
    assert channel_post.precheck(organization_id=ORG, test_run=False,
                                 parked=SimpleNamespace(gate="gate"), serialized=compiled,
                                 node_id="post") in (channel_post.BAD_CONFIG,
                                                     channel_post.FLAG_OFF)


def test_the_ref_kinds_are_the_kinds_of_the_send_check_both_ways() -> None:
    """The engine keeps a copy of the kinds, because it imports no app.
    Mutation: add a kind to either side -> red."""
    assert set(CHANNEL_POST_REF_KINDS) == set(CRM_KINDS) | {TASK_KIND}


def test_each_ref_line_is_a_typed_reference_of_the_send_check() -> None:
    """Decision 4: one line for each ref, with its record URL, so the send
    check types each one again."""
    post = channel_post.PinnedPost(CHANNEL, "Hello team",
                                   (("task", TASK), ("deals", DEAL)))
    text = channel_post.post_text(post)
    lines = text.splitlines()
    assert lines[0] == "Hello team" and len(lines) == 3
    found = {(ref.kind, ref.id) for _i, ref in typed_references(text, {})}
    assert found == {("task", TASK), ("deals", DEAL)}
    for kind in CHANNEL_POST_REF_KINDS:
        rid = str(uuid.uuid4())
        link = channel_post.ref_link(kind, rid)
        assert [(r.kind, r.id) for _i, r in typed_references(link, {})] == [(kind, rid)]


# ── Done-when 3 and decision 1: the digest ─────────────────────────────────


def test_dw3_the_digest_binds_each_part_of_the_post() -> None:
    base = {"channel_id": CHANNEL, "text": "Hi", "refs": [("task", TASK)],
            "reader": "asha@a.test"}
    first = channel_post.post_digest(**base)
    assert len(first) == 64
    assert first == channel_post.post_digest(**{**base, "reader": " Asha@A.test "})
    for key, value in (("channel_id", str(uuid.uuid4())), ("text", "Hi "),
                       ("refs", [("task", DEAL)]), ("refs", []),
                       ("refs", [("deals", TASK)]), ("reader", "ben@a.test")):
        assert channel_post.post_digest(**{**base, key: value}) != first, key
    two = [("task", TASK), ("deals", DEAL)]
    assert channel_post.post_digest(**{**base, "refs": two}) != channel_post.post_digest(
        **{**base, "refs": list(reversed(two))}), "the order of the refs counts"


def test_the_card_names_the_channel_and_the_text_within_the_bounds() -> None:
    post = channel_post.PinnedPost(CHANNEL, "x" * 2000, (("task", TASK),))
    question = channel_post.post_question("Sales floor " * 20, post.text)
    assert len(question) <= park.QUESTION_MAX
    assert question.startswith('Post to "Sales floor') and question.endswith('"?')
    detail = channel_post.post_detail("Sales floor", post)
    assert "Channel: Sales floor" in detail and post.text in detail and TASK in detail


# ── Decision 1 and done-when 2: the park path ──────────────────────────────


def test_dw2_a_gate_above_a_post_never_takes_the_broker_door(monkeypatch) -> None:
    """An attended run with the flags off: the gate fails the run with plain
    words. It files no broker proposal and asks no decision of AUTO-7b."""
    _flags(monkeypatch, team="")
    seen: list[str] = []

    async def _park(**_k: Any) -> bool:
        seen.append("auto_park")
        return False

    async def _fail(run_id: str, org: Any, error: str) -> None:
        seen.append(f"failed:{error}")

    import action_broker.broker as broker

    async def _submit(_p: Any) -> dict:
        seen.append("broker")
        return {}

    monkeypatch.setattr(service, "_park_with_decision", _park)
    monkeypatch.setattr(service, "_fail_paused_run", _fail)
    monkeypatch.setattr(broker, "submit", _submit)
    held = asyncio.run(service._hold_at_gate(
        run_id=str(uuid.uuid4()), workflow_id=str(uuid.uuid4()), workflow_name="W",
        node_id="gate", serialized=compile_graph(_graph()), trigger_payload={},
        variables={}, started_by="ravi@a.test", organization_id=ORG))
    assert held is not None and held[0] == "failed"
    assert seen == [f"failed:{channel_post.refusal_words(channel_post.FLAG_OFF)}"]


def test_dw2_a_test_of_the_draft_never_parks(monkeypatch) -> None:
    _flags(monkeypatch)
    failed: list[str] = []

    async def _fail(run_id: str, org: Any, error: str) -> None:
        failed.append(error)

    async def _owner(*_a: Any) -> tuple[str, str]:
        raise AssertionError("the owner was read")

    monkeypatch.setattr(service, "_fail_paused_run", _fail)
    monkeypatch.setattr(service, "_workflow_owner", _owner)
    held = asyncio.run(service._hold_at_gate(
        run_id=str(uuid.uuid4()), workflow_id=str(uuid.uuid4()), workflow_name="W",
        node_id="gate", serialized=compile_graph(_graph()), trigger_payload={},
        variables={}, started_by="ravi@a.test", organization_id=ORG, test_run=True))
    assert held == ("failed", channel_post.refusal_words(channel_post.TEST_RUN))
    assert failed == [held[1]]


# ── The refusals of the seam before any read ───────────────────────────────

_PARKED = service.ParkedApproval(decision_id=str(uuid.uuid4()), pause_id=str(uuid.uuid4()),
                                 gate="gate")


def _poster(**over: Any) -> Any:
    kw: dict[str, Any] = {"run_id": str(uuid.uuid4()), "workflow_id": str(uuid.uuid4()),
                          "organization_id": ORG, "serialized": compile_graph(_graph()),
                          "parked": _PARKED, "test_run": False}
    kw.update(over)
    return service._channel_poster(**kw)


def _no_reads(monkeypatch) -> list[str]:
    seen: list[str] = []

    async def _owner(*_a: Any) -> tuple[str, str]:
        seen.append("owner")
        raise AssertionError("the owner was read")

    monkeypatch.setattr(service, "_workflow_owner", _owner)
    return seen


@pytest.mark.parametrize(("over", "code"), [
    ({"organization_id": None}, channel_post.NO_ORG),
    ({"organization_id": ""}, channel_post.NO_ORG),
    ({"test_run": True}, channel_post.TEST_RUN),
    ({"parked": None}, channel_post.NO_DECISION),
    ({"parked": service.ParkedApproval(decision_id=str(uuid.uuid4()),
                                       pause_id=str(uuid.uuid4()), gate="done")},
     channel_post.BAD_GATE),
])
def test_each_run_that_is_not_the_parked_path_refuses_before_any_read(
    monkeypatch, over: dict, code: str,
) -> None:
    _flags(monkeypatch)
    seen = _no_reads(monkeypatch)
    with pytest.raises(NodeExecutionError) as refused:
        asyncio.run(_poster(**over)("post"))
    assert str(refused.value) == channel_post.refusal_words(code)
    assert f"({code})" in str(refused.value)
    assert seen == []


@pytest.mark.parametrize("off", ["team", "decisions", "unattended_orgs"])
def test_each_of_the_three_lists_off_refuses(monkeypatch, off: str) -> None:
    _flags(monkeypatch, **{off: ""})
    seen = _no_reads(monkeypatch)
    with pytest.raises(NodeExecutionError) as refused:
        asyncio.run(_poster()("post"))
    assert "(flag_off)" in str(refused.value)
    assert seen == []


def test_one_decision_clears_one_post_in_one_execution(monkeypatch) -> None:
    _flags(monkeypatch)
    calls: list[str] = []

    async def _owner(*_a: Any) -> tuple[str, str]:
        calls.append("owner")
        raise RuntimeError("stop after the spend")

    monkeypatch.setattr(service, "_workflow_owner", _owner)
    poster = _poster()
    with pytest.raises(RuntimeError):
        asyncio.run(poster("post"))
    with pytest.raises(NodeExecutionError) as refused:
        asyncio.run(poster("post"))
    assert "(spent)" in str(refused.value)
    assert calls == ["owner"]


def test_the_node_without_a_seam_fails() -> None:
    from gateway.routes.workflows.engine.handlers import NODE_TIMEOUTS, execute_node

    async def _none(*_a: Any) -> Any:
        return None

    services = NodeServices(run_agent=_none, run_tool=_none, get_module_code=_none)
    with pytest.raises(NodeExecutionError):
        asyncio.run(execute_node({"id": "post", "type": "channel_post",
                                  "config": _post_config()}, {}, services))
    assert "channel_post" in NODE_TIMEOUTS


def test_dw4_the_cap_words_name_the_cap() -> None:
    words = channel_post.refusal_words(posts.CAP_REACHED)
    assert "daily cap" in words and f"({posts.CAP_REACHED})" in words
    assert posts.DAILY_CAP == 10
    assert "(paused)" in channel_post.refusal_words(posts.PAUSED)


# ── Done-when 7 and decision 7: the palette gate ───────────────────────────


def test_dw7_start_run_refuses_a_post_in_an_org_off_the_flag(monkeypatch) -> None:
    """The run door: each door calls ``start_run``. Nothing is written."""
    _flags(monkeypatch, team="")

    def _no_session(*_a: Any) -> Any:
        raise AssertionError("a run row was written")

    monkeypatch.setattr(service, "_run_session", _no_session)

    async def go(**over: Any) -> Any:
        kw = {"workflow_id": str(uuid.uuid4()), "workflow_name": "W", "version": 1,
              "serialized": compile_graph(_graph()), "trigger_kind": "manual",
              "trigger_payload": {}, "organization_id": ORG, **over}
        return await service.start_run(**kw)

    with pytest.raises(service.ChannelPostRefused) as refused:
        asyncio.run(go())
    assert "(flag_off)" in str(refused.value)
    assert isinstance(refused.value, service.RunRejected)
    _flags(monkeypatch)
    with pytest.raises(service.ChannelPostRefused) as refused:
        asyncio.run(go(test_run=True))
    assert "(test_run)" in str(refused.value)


def test_dw7_a_run_with_no_post_is_not_refused() -> None:
    graph = {"nodes": [_node("start", "trigger"), _node("done", "output", {"value": 1})],
             "edges": _edges(("start", "done"))}
    assert channel_post.run_refusal(compile_graph(graph), None, test_run=True) is None


def test_dw7_the_catalog_lists_the_step_only_for_an_open_org(monkeypatch) -> None:
    _flags(monkeypatch, team="")
    assert "channel_post" not in {m["type"] for m in catalog.node_types_for(ORG)}
    _flags(monkeypatch)
    types = [m["type"] for m in catalog.node_types_for(ORG)]
    assert types.count("channel_post") == 1
    other = str(uuid.uuid4())
    assert "channel_post" not in {m["type"] for m in catalog.node_types_for(other)}
    assert "channel_post" not in {m["type"] for m in catalog.node_types_for(None)}
    assert "channel_post" not in {m["type"] for m in catalog.NODE_TYPE_META}
    assert "channel_post" in catalog.UNOFFERED_NODE_TYPES
    assert "{{" not in catalog.CHANNEL_POST_META["description"]


def test_dw7_the_search_never_offers_the_step(monkeypatch) -> None:
    _flags(monkeypatch)
    monkeypatch.setattr(catalog, "_agent_entries", lambda: [])
    monkeypatch.setattr(catalog, "_integration_entries", lambda: [])
    monkeypatch.setattr(tools, "list_tools", lambda: [])

    async def _no_modules() -> list[Any]:
        return []

    monkeypatch.setattr(search_mod, "_module_entries", _no_modules)
    keys = {e.key for e in search_mod.collect_catalog_entries() if e.kind == "node"}
    assert "channel_post" not in keys


def test_dw7_publish_refuses_a_post_in_an_org_off_the_flag(monkeypatch) -> None:
    compiled = compile_graph(_graph())
    _flags(monkeypatch, team="")
    with pytest.raises(HTTPException) as refused:
        publish_mod.refuse_channel_post(compiled, ORG)
    assert refused.value.status_code == 422
    assert refused.value.detail["error"] == "graph_invalid"
    assert [i["code"] for i in refused.value.detail["issues"]] == [publish_mod.CHANNEL_POST_OFF]
    with pytest.raises(HTTPException):
        publish_mod.refuse_channel_post(compiled, None)
    _flags(monkeypatch)
    assert publish_mod.refuse_channel_post(compiled, ORG) is None
    _flags(monkeypatch, team="")
    graph = {"nodes": [_node("start", "trigger"), _node("done", "output", {"value": 1})],
             "edges": _edges(("start", "done"))}
    assert publish_mod.refuse_channel_post(compile_graph(graph), ORG) is None


def test_dw7_publish_and_rollback_call_the_refusal() -> None:
    code = (_GATEWAY / "routes" / "workflows" / "publish.py").read_text(encoding="utf-8")
    for name in ("publish_workflow", "rollback_workflow"):
        body = code.split(f"async def {name}(", 1)[1].split("\nasync def ", 1)[0]
        body = body.split("\n@router", 1)[0]
        assert "refuse_channel_post(" in body, name


def test_dw7_the_manual_door_answers_409_for_the_refusal() -> None:
    code = (_GATEWAY / "routes" / "workflows" / "runs.py").read_text(encoding="utf-8")
    body = code.split("async def run_workflow(", 1)[1].split("\n@router", 1)[0]
    assert body.index("except ChannelPostRefused") < body.index("except RunRejected")


# ── The ledger and the pause store, in the source ──────────────────────────


def _names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            out.update(a.name.rsplit(".", 1)[-1] for a in node.names)
            if isinstance(node, ast.ImportFrom) and node.module:
                out.add(node.module)
    return out


def test_posts_is_the_one_writer_of_the_ledger_and_the_one_namer_of_the_key() -> None:
    """Mutation: write ``team_channel_posts`` or name the pause key in another
    module -> red."""
    writers, namers = set(), set()
    for path in sorted(_GATEWAY.rglob("*.py")):
        code = path.read_text(encoding="utf-8")
        rel = path.relative_to(_GATEWAY).as_posix()
        flat = " ".join(code.split()).upper()
        if any(w in flat for w in ("INSERT INTO TEAM_CHANNEL_POSTS",
                                   "UPDATE TEAM_CHANNEL_POSTS",
                                   "DELETE FROM TEAM_CHANNEL_POSTS")):
            writers.add(rel)
        if "team_channel_posts_paused" in code:
            namers.add(rel)
    assert writers == {"team_channels/posts.py"}
    assert namers == {"team_channels/posts.py"}


def test_only_the_pause_route_calls_set_pause() -> None:
    callers = {path.relative_to(_GATEWAY).as_posix() for path in sorted(_GATEWAY.rglob("*.py"))
               if "set_pause" in _names(path)}
    assert callers == {"routes/admin/team_channel_posts.py"}


def test_the_step_files_no_broker_card_and_never_reads_the_session_access() -> None:
    """Decision 1 and D-CHT-2: the step, its store and its route never name
    the broker write, the actions inbox or ``resolve_session_access``."""
    for path in (_GATEWAY / "routes" / "workflows" / "channel_post.py",
                 _GATEWAY / "team_channels" / "posts.py",
                 _GATEWAY / "routes" / "admin" / "team_channel_posts.py"):
        used = _names(path)
        for word in ("_broker_write", "broker_write", "resolve_session_access", "propose",
                     "submit", "create_task_in"):
            assert word not in used, (path.name, word)
        assert not any(n.startswith(("gateway.routes.actions", "action_broker")) for n in used)


def test_the_step_is_no_tool_and_no_destructive_action() -> None:
    """Decision 2: the step is a node type, so the tool contract stays as it is."""
    assert "channel.post" not in {s.action for s in tools.list_tools()}
    assert "channel_post" not in {s.action for s in tools.list_tools()}
    assert not {"channel.post", "channel_post"} & tools.destructive_action_names()


def test_only_the_step_registers_the_email_adapter() -> None:
    """CH-TEAM-2b registers the adapter on first use. The step is the one
    caller of ``ensure_email_adapter``, and the call comes before the send."""
    callers = {path.relative_to(_GATEWAY).as_posix() for path in sorted(_GATEWAY.rglob("*.py"))
               if "ensure_email_adapter" in _names(path)}
    assert callers == {"routes/workflows/channel_post.py"}
    code = (_GATEWAY / "routes" / "workflows" / "channel_post.py").read_text(encoding="utf-8")
    body = code.split("async def _send(", 1)[1]
    assert (body.index("ensure_email_adapter()") < body.index("send_to_channel(db")
            < body.index("finish_send(checked)"))


def test_the_cap_counts_each_state_where_mail_may_have_gone() -> None:
    assert posts.COUNTED == (posts.SENDING, posts.SENT, posts.UNSURE)
    flat = " ".join(posts._COUNT_SQL.split())
    assert "state IN ('sending', 'sent', 'unsure')" in flat
    assert "AT TIME ZONE 'UTC'" in flat


@pytest.mark.parametrize(("sent", "reason", "state"), [
    (True, "", "sent"),
    (False, "partial_refused:1", "sent"),
    (False, "send_error:RuntimeError", "unsure"),
    (False, "cancelled", "unsure"),
    (False, "send_not_started:no_token", "failed"),
    (False, "not_delivered", "failed"),
    (False, "wrong_tenant", "failed"),
    (False, "no_mailbox", "failed"),
    (False, "no_channel", "failed"),
    (False, "no_allowed_recipient", "failed"),
])
def test_a_send_where_mail_may_have_left_ends_in_a_counted_state(sent, reason, state) -> None:
    """Review P2 of round 1. ``failed`` is only a refusal before the send
    started. Each other end counts toward the cap (B8)."""
    got = posts.settle_state(sent, reason)
    assert got == state
    assert (got in posts.COUNTED) is (state != "failed")


def test_the_words_of_a_partial_send_do_not_say_that_nothing_went() -> None:
    for code in ("partial_refused:2", "send_error:OSError"):
        words = channel_post.refusal_words(code)
        assert f"({code})" in words
        assert "Nothing was sent" not in words and "did not go" not in words
    assert "went to the channel" in channel_post.refusal_words("partial_refused:2")
    assert "may have gone" in channel_post.refusal_words("send_error:OSError")


@pytest.mark.parametrize(("value", "paused"), [
    ({"paused": False}, False), ({"paused": True}, True), ('{"paused": false}', False),
    ({}, True), ({"paused": "no"}, True), ([], True), ("x", True), (None, True),
])
def test_a_pause_value_of_another_shape_reads_as_paused(value: Any, paused: bool) -> None:
    assert posts._paused_value(value) is paused


def test_the_pause_route_is_dark_and_needs_the_access_right() -> None:
    from gateway.routes.admin import team_channel_posts as route
    from gateway.routes.admin._common import router
    from gateway.routes.admin.team_channel_policy import (
        require_policy_admin,
        require_team_channels_flag,
    )

    found = [r for r in router.routes if getattr(r, "path", "").endswith(route._PATH)]
    assert {m for r in found for m in r.methods} == {"GET", "PUT"}
    for r in found:
        deps = [d.call for d in r.dependant.dependencies]
        assert deps[0] is require_team_channels_flag, "the flag is the first dependency"
        assert require_policy_admin in deps
    with pytest.raises(Exception):  # noqa: B017 - pydantic raises its own error
        route.PauseIn.model_validate({"paused": "yes"})
    with pytest.raises(Exception):  # noqa: B017
        route.PauseIn.model_validate({"paused": True, "organization_id": ORG})


def test_the_migration_holds_the_ledger_shape() -> None:
    """R5 and decision 6: found by CONTENT, so a renumber at merge keeps it."""
    found = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
             if "CREATE TABLE IF NOT EXISTS team_channel_posts" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    sql = " ".join(found[0].read_text(encoding="utf-8").split())
    assert "ALTER TABLE team_channel_posts FORCE ROW LEVEL SECURITY" in sql
    assert "ON team_channel_posts (organization_id, run_id, node_id)" in sql
    assert "CHECK (state IN ('sending', 'sent', 'unsure', 'refused', 'failed'))" in sql
    assert "REFERENCES team_channels" not in sql, "the audit row outlives its channel"
    assert "TIMESTAMPTZ NULL" not in sql
