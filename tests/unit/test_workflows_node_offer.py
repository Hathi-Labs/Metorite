"""WFC-4a-1: the workflow editor offers the human step, and no node that cannot run.

Spec: ``project-docs/specs/ai_studio.md`` §14, row WFC-4a-1. Code:
``routes/workflows/catalog.py`` (``NODE_TYPE_META``, ``UNOFFERED_NODE_TYPES``),
``routes/workflows/search.py`` (``collect_catalog_entries``),
``routes/workflows/copilot.py`` (``COPILOT_SYSTEM_PROMPT``) and the form rules of
``workbench/control_plane/src/app/workflows/lib/humanStep.ts``.

The editor is not a security boundary. Publish and the run doors keep their
rules, and this file changes none of them. It holds the OFFER: what the palette
search and the Copilot shortlist show, and what the Copilot prompt asks for.

**Mutations (each was run and turned this file red):**

* M1. Drop ``"pm_task"`` from ``catalog.UNOFFERED_NODE_TYPES``: the search
  and shortlist cases turn red.
* M2. Drop the ``human_step`` line from ``COPILOT_SYSTEM_PROMPT``: the prompt
  cases turn red.

WFC-4a-2a adds section 5: the pair that the Studio write form writes. The
TypeScript rules (``studioWrite.ts``) are read as text, as ``_form_keys`` does
for the human step. The pair must pass ``validate_graph``.

WFC-4a-2b-1 adds the update. The form keys now EQUAL the engine keys, with
``record_id``. A create still holds no ``record_id`` (``CREATE_KEYS``), because
publish ties no rule to the verb: a create that holds a record id publishes,
and then fails at run time after the owner approved it.

* M3. Drop ``"record_id"`` from ``STUDIO_WRITE_KEYS`` of ``studioWrite.ts``: the
  key case turns red. Add ``"record_id"`` to ``CREATE_KEYS``: the create case
  turns red.
* M4. Drop ``"studio_write"`` from ``catalog.UNOFFERED_NODE_TYPES``: the offer
  cases turn red.
* M5. Drop the ``record_id`` check of ``graph._validate_studio_write_config``:
  the null and empty record id cases turn red.

BRAIN-5c (``ai_studio_rows/BRAIN-5.md``) adds section 7: what the catalog and the
search say to the editor of an org on ``WORKFLOW_STUDIO_WRITE_ORGS``.

* M6. Drop the ``studio_write_on`` test of ``catalog.record_write_for`` or of
  ``catalog.search_steps_for``: the case with the flag off turns red.
* M7. Give ``search_steps_for`` to each search, with no ``record_write``: the
  case of the chat tool turns red.
"""
from __future__ import annotations

import ast
import asyncio
import json
import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from gateway.routes.workflows import catalog as catalog_mod
from gateway.routes.workflows import copilot as copilot_mod
from gateway.routes.workflows import search as search_mod
from gateway.routes.workflows import service
from gateway.routes.workflows import tools as tools_mod
from gateway.routes.workflows.engine.graph import (
    HUMAN_STEP_KEYS,
    NODE_TYPES,
    STUDIO_WRITE_KEYS,
    validate_graph,
)

_ROOT = Path(__file__).resolve().parents[2]
_FORM_RULES = (
    _ROOT / "workbench" / "control_plane" / "src" / "app" / "workflows" / "lib" / "humanStep.ts"
)

_STUDIO_WRITE_RULES = (
    _ROOT / "workbench" / "control_plane" / "src" / "app" / "workflows" / "lib" / "studioWrite.ts"
)

_PERSON = "ravi@acme.test"


def _meta(node_type: str) -> dict[str, str]:
    found = [m for m in catalog_mod.NODE_TYPE_META if m["type"] == node_type]
    assert len(found) == 1, node_type
    return found[0]


# -- 1. The catalog data ---------------------------------------------------------


def test_the_meta_holds_the_human_step_in_plain_words() -> None:
    meta = _meta("human_step")
    assert meta["category"] == "logic"
    assert meta["label"] == "Human step"
    assert "task" in meta["description"] and "{{" not in meta["description"]


def test_each_task_type_says_that_it_cannot_run() -> None:
    for node_type in ("pm_task", "pm_lifecycle"):
        words = _meta(node_type)["description"]
        assert "cannot run yet" in words, node_type
        assert "no approval node required" not in words, node_type


def test_the_offer_drops_the_types_that_cannot_run_and_keeps_the_data() -> None:
    """The set names each member-blind write type and studio_write, and the
    engine still knows each of them, so a stored graph still draws."""
    assert service._MEMBER_BLIND_WRITE_TYPES <= catalog_mod.UNOFFERED_NODE_TYPES
    assert "studio_write" in catalog_mod.UNOFFERED_NODE_TYPES
    assert "human_step" not in catalog_mod.UNOFFERED_NODE_TYPES
    assert catalog_mod.UNOFFERED_NODE_TYPES <= NODE_TYPES
    for node_type in ("pm_task", "pm_lifecycle"):
        assert _meta(node_type), "the data stays in NODE_TYPE_META"


# -- 2. The palette search and the Copilot shortlist ------------------------------


@pytest.fixture
def bare_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    """The node entries only: no agent, integration, tool or module."""

    async def _no_modules() -> list[Any]:
        return []

    monkeypatch.setattr(catalog_mod, "_agent_entries", lambda: [])
    monkeypatch.setattr(catalog_mod, "_integration_entries", lambda: [])
    monkeypatch.setattr(catalog_mod, "known_agent_names", lambda: set())
    monkeypatch.setattr(tools_mod, "list_tools", lambda: [])
    monkeypatch.setattr(search_mod, "_module_entries", _no_modules)


def test_the_search_entries_offer_the_human_step_and_no_unoffered_type(bare_catalog) -> None:
    keys = {e.key for e in search_mod.collect_catalog_entries() if e.kind == "node"}
    assert "human_step" in keys
    assert not keys & catalog_mod.UNOFFERED_NODE_TYPES, keys
    for node_type in ("pm_task", "pm_lifecycle", "studio_write"):
        assert node_type not in keys, node_type


def test_a_task_search_finds_the_human_step_and_no_task_write(bare_catalog) -> None:
    """The word task is in the label of pm_task, so without the filter it ranks first."""
    out = asyncio.run(search_mod.search_catalog("task"))
    keys = [r["key"] for r in out["results"]]
    assert "human_step" in keys
    assert "pm_task" not in keys and "pm_lifecycle" not in keys


class _NoModulesResult:
    def fetchall(self) -> list[Any]:
        return []


class _NoModulesDb:
    async def execute(self, clause: Any, params: dict | None = None) -> _NoModulesResult:
        assert "workflow_modules" in str(clause)
        return _NoModulesResult()


def test_the_copilot_shortlist_reads_the_same_offer(bare_catalog) -> None:
    context = asyncio.run(copilot_mod._capability_context("update the task", _NoModulesDb()))
    keys = {r["key"] for r in context["shortlist"]}
    assert "human_step" in keys
    for node_type in ("pm_task", "pm_lifecycle", "studio_write"):
        assert node_type not in keys, keys


# -- 3. The Copilot prompt ---------------------------------------------------------


def _bullet(starts: str) -> str:
    """The bullet of the prompt that starts with *starts*, with its lines."""
    text = copilot_mod.COPILOT_SYSTEM_PROMPT
    start = text.index(starts)
    end = text.find("\n- ", start + 1)
    return text[start : end if end != -1 else len(text)]


def test_the_prompt_lists_the_human_step_type() -> None:
    types = _bullet("- Node:")
    assert re.search(r"\bhuman_step\b", types), types


def test_the_prompt_names_the_three_literal_keys_and_no_ref() -> None:
    line = _bullet("- human_step:")
    for key in sorted(HUMAN_STEP_KEYS):
        assert f'"{key}"' in line, key
    assert "never put a {{ref}}" in line
    assert "never invent" in line


def test_the_prompt_forbids_each_member_blind_write_type() -> None:
    line = _bullet("- Never use the node types")
    for node_type in sorted(service._MEMBER_BLIND_WRITE_TYPES):
        assert re.search(rf"\b{node_type}\b", line), node_type


# -- 4. The graph that the form writes ---------------------------------------------


def _node(nid: str, ntype: str, config: dict[str, Any]) -> dict[str, Any]:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": nid, "config": config}}


def _graph(step: dict[str, Any]) -> dict[str, Any]:
    return {
        "nodes": [
            _node("start", "trigger", {"kind": "manual"}),
            _node("step", "human_step", step),
            _node("done", "output", {"value": "end"}),
        ],
        "edges": [
            {"id": "e1", "source": "start", "target": "step"},
            {"id": "e2", "source": "step", "target": "done"},
        ],
    }


def _form_keys() -> set[str]:
    """``HUMAN_STEP_KEYS`` of the form rules, read from the TypeScript."""
    text = _FORM_RULES.read_text(encoding="utf-8")
    found = re.search(r"export const HUMAN_STEP_KEYS = \[([^\]]*)\] as const;", text)
    assert found, "humanStep.ts lost HUMAN_STEP_KEYS"
    return set(re.findall(r'"([a-z_]+)"', found.group(1)))


def test_the_form_keys_equal_the_engine_keys() -> None:
    """The form writes no key that publish refuses, and misses none."""
    assert _form_keys() == set(HUMAN_STEP_KEYS)


@pytest.mark.parametrize(
    "step",
    [
        {"assignee": _PERSON, "title": "Check the invoice", "description": ""},
        {"assignee": _PERSON, "title": "Check the invoice",
         "description": "Open the invoice, check the sum, and mark the task done."},
    ],
)
def test_a_graph_as_the_form_writes_it_has_no_issue(step: dict[str, Any]) -> None:
    assert set(step) <= _form_keys()
    assert validate_graph(_graph(step)) == []


@pytest.mark.parametrize("key", sorted(HUMAN_STEP_KEYS))
def test_a_ref_in_any_field_fails(key: str) -> None:
    step = {"assignee": _PERSON, "title": "Check the invoice", "description": "Read it"}
    step[key] = "{{trigger.who}}" if key == "assignee" else "Check {{trigger.id}}"
    issues = validate_graph(_graph(step))
    assert any(i.node_id == "step" for i in issues), issues


def test_the_copilot_round_accepts_a_human_step_graph(monkeypatch, bare_catalog) -> None:
    @asynccontextmanager
    async def _tenant_session():
        yield _NoModulesDb()

    monkeypatch.setattr(copilot_mod, "_tenant_session", _tenant_session)
    step = {"assignee": _PERSON, "title": "Check the invoice", "description": ""}
    result = {"reply": "Added a human step.", "graph": _graph(step), "new_modules": [],
              "_model": "stub"}
    out, created = asyncio.run(
        copilot_mod._apply_round(result, "wf-1", "ask Ravi to check it", "maker@acme.test"),
    )
    assert out["_problems"] == [] and out["_issues"] == []
    assert created == {}


# -- 5. The pair that the Studio write form writes (WFC-4a-2a) --------------------

_PACKAGE = "11111111-1111-4111-8111-111111111111"


def _ts_keys(name: str) -> set[str]:
    """One key list of the form rules, read from the TypeScript."""
    text = _STUDIO_WRITE_RULES.read_text(encoding="utf-8")
    found = re.search(rf"export const {name} = \[([^\]]*)\] as const;", text)
    assert found, f"studioWrite.ts lost {name}"
    return set(re.findall(r'"([a-z_]+)"', found.group(1)))


def _studio_form_keys() -> set[str]:
    """``STUDIO_WRITE_KEYS`` of the form rules: every key that the form writes."""
    return _ts_keys("STUDIO_WRITE_KEYS")


def _create_keys() -> set[str]:
    """``CREATE_KEYS`` of the form rules: the keys of a create step."""
    return _ts_keys("CREATE_KEYS")


def _pair_graph(write: dict[str, Any], *, second_write: bool = False,
                gate: bool = True) -> dict[str, Any]:
    """The graph that the palette drops (approval, then write), joined by ONE edge."""
    nodes = [
        _node("start", "trigger", {"kind": "schedule"}),
        _node("gate", "approval", {"message": "Add this record to the app?"}),
        _node("write", "studio_write", write),
        _node("done", "output", {"value": "end"}),
    ]
    edges = [
        {"id": "e1", "source": "start", "target": "gate" if gate else "write"},
        {"id": "e2", "source": "gate", "target": "write"},
        {"id": "e3", "source": "write", "target": "done"},
    ]
    if second_write:
        nodes.append(_node("write2", "studio_write", write))
        edges.append({"id": "e4", "source": "gate", "target": "write2"})
    if not gate:
        edges = [e for e in edges if e["id"] != "e2"]
    return {"nodes": nodes, "edges": edges}


_WRITE = {"package_id": _PACKAGE, "action": "add_ticket", "data": {"title": "Fix the door"}}
_RECORD = "22222222-2222-4222-8222-222222222222"
_UPDATE = {"package_id": _PACKAGE, "action": "edit_ticket", "record_id": _RECORD,
           "data": {"title": "Fixed"}}


def test_the_studio_form_keys_are_the_engine_keys() -> None:
    """The form writes no key that publish refuses, and misses none (WFC-4a-2b-1)."""
    assert _studio_form_keys() == {"package_id", "action", "record_id", "data"}
    assert _studio_form_keys() == set(STUDIO_WRITE_KEYS)


def test_a_create_step_holds_no_record_id() -> None:
    """Publish ties no rule to the verb, so the form keeps the record id off a create."""
    assert _create_keys() == {"package_id", "action", "data"}
    assert _create_keys() == set(STUDIO_WRITE_KEYS) - {"record_id"}
    assert set(_WRITE) == _create_keys()


def test_a_studio_write_stays_unoffered_in_search_and_has_no_node_type_meta() -> None:
    assert "studio_write" in catalog_mod.UNOFFERED_NODE_TYPES
    assert "studio_write" not in {m["type"] for m in catalog_mod.NODE_TYPE_META}


def test_the_pair_as_the_form_writes_it_has_no_issue() -> None:
    assert set(_WRITE) <= _studio_form_keys()
    assert validate_graph(_pair_graph(_WRITE)) == []


def test_the_dropped_blank_pair_fails_only_on_its_blank_config() -> None:
    """Before the owner fills the form, publish names the package and the action."""
    blank = {"package_id": "", "action": "", "data": {}}
    issues = validate_graph(_pair_graph(blank))
    assert {i.code for i in issues} == {"missing_config"}, issues
    assert {i.node_id for i in issues} == {"write"}


def test_a_ref_in_the_data_fails() -> None:
    write = {**_WRITE, "data": {"title": "Fix {{trigger.door}}"}}
    issues = validate_graph(_pair_graph(write))
    assert any(i.code == "templated_config" and i.node_id == "write" for i in issues), issues


def test_a_write_with_no_approval_above_it_fails() -> None:
    issues = validate_graph(_pair_graph(_WRITE, gate=False))
    assert any(i.code == "studio_write_without_approval" for i in issues), issues


def test_a_second_write_under_one_approval_fails() -> None:
    issues = validate_graph(_pair_graph(_WRITE, second_write=True))
    assert any(i.code == "approval_clears_one_write" for i in issues), issues


# -- 6. The update that the Studio write form writes (WFC-4a-2b-1) ------------------


def test_the_update_pair_as_the_form_writes_it_has_no_issue() -> None:
    """An update step holds exactly the four keys, and the pair passes publish."""
    assert set(_UPDATE) == _studio_form_keys()
    assert validate_graph(_pair_graph(_UPDATE)) == []


def test_an_update_with_an_empty_data_object_still_passes_publish() -> None:
    """The form writes no empty update, and the engine does not refuse one either."""
    assert validate_graph(_pair_graph({**_UPDATE, "data": {}})) == []


@pytest.mark.parametrize("record_id", [None, "", "not-a-uuid", "{{trigger.id}}"])
def test_a_record_id_that_is_not_a_uuid_fails_publish(record_id: Any) -> None:
    """The form never writes null or an empty record id, because publish refuses both."""
    issues = validate_graph(_pair_graph({**_UPDATE, "record_id": record_id}))
    assert any(i.code == "missing_config" and i.node_id == "write" for i in issues), issues


def test_a_ref_in_the_data_of_an_update_fails() -> None:
    write = {**_UPDATE, "data": {"title": "Fix {{trigger.door}}"}}
    issues = validate_graph(_pair_graph(write))
    assert any(i.code == "templated_config" and i.node_id == "write" for i in issues), issues


def test_an_update_with_no_approval_above_it_fails() -> None:
    issues = validate_graph(_pair_graph(_UPDATE, gate=False))
    assert any(i.code == "studio_write_without_approval" for i in issues), issues


# -- 7. What the editor hears about a record change (BRAIN-5c) ----------------------

_ORG = "0d4b8f5e-0000-4000-8000-0000000000b2"
_OTHER_ORG = "0d4b8f5e-0000-4000-8000-0000000000b3"
_ANSWER_KEYS = ["node_types", "condition_ops", "step_timeouts", "sample_data_types", "event_topics", "agents",
                "integrations", "tools", "modules"]
_RECORD_STEPS = ["studio_write.create", "studio_write.update"]


@pytest.fixture
def switches(monkeypatch: pytest.MonkeyPatch, bare_catalog):
    """Set the flag and the four other switches of the write for one org."""
    from acb_common import get_settings

    @asynccontextmanager
    async def _tenant_session():
        yield _NoModulesDb()

    monkeypatch.setattr(catalog_mod, "_tenant_session", _tenant_session)

    def _set(flag: str = _ORG, **off: str) -> None:
        on = {"workflow_studio_write_orgs": flag, "workflow_unattended_orgs": _ORG,
              "auto_park_orgs": _ORG, "decisions_orgs": _ORG, "studio_orgs": _ORG, **off}
        for name, value in on.items():
            monkeypatch.setattr(get_settings(), name, value, raising=False)

    return _set


def _user(org: str | None = _ORG) -> Any:
    from types import SimpleNamespace

    return SimpleNamespace(email=_PERSON, organization_id=org)


def _catalog(org: str | None = _ORG) -> dict[str, Any]:
    return asyncio.run(catalog_mod.get_catalog(user=_user(org)))


def _search(org: str | None = _ORG, **params: Any) -> dict[str, Any]:
    return asyncio.run(search_mod.catalog_search(q="record", user=_user(org), **params))


@pytest.mark.parametrize("flag", ["", _OTHER_ORG])
def test_with_the_flag_off_the_two_answers_are_the_old_ones(switches, flag: str) -> None:
    """The catalog holds the nine keys of before, in their order. The search
    ignores ``record_write``, so its bytes are the same with it and without it."""
    switches(flag)
    assert list(_catalog()) == _ANSWER_KEYS
    assert _search(record_write=True) == _search() == {"query": "record", "results": []}
    assert list(_catalog(None)) == _ANSWER_KEYS


def test_with_the_flag_on_the_catalog_adds_one_key_and_changes_no_other(switches) -> None:
    from gateway.routes.workflows import record_write

    switches("")
    before = _catalog()
    switches()
    after = _catalog()
    assert after.pop("record_write") == {
        "open_cards_max": record_write.OPEN_CARDS_MAX, "blocked": None,
        "secret_names": _hidden_fields()["names"], "values": _record_values()["values"],
        "condition": _record_condition()["rules"]}
    assert after == before
    # `*` is each org, and a session with no org gets nothing.
    switches("*")
    assert "record_write" in _catalog()
    assert "record_write" not in _catalog(None)


def _hidden_fields() -> dict[str, Any]:
    """The cases that ``studioWrite.test.ts`` runs over ``cardHides``."""
    return json.loads((_FORM_RULES.parent / "hiddenFields.json").read_text(encoding="utf-8"))


def _record_values() -> dict[str, Any]:
    """The rules and the cases that ``recordValues.test.ts`` runs over the picker (BRAIN-5d-2)."""
    return json.loads((_FORM_RULES.parent / "recordValues.json").read_text(encoding="utf-8"))


def test_the_picker_reads_a_value_as_the_gateway_reads_it() -> None:
    """One file of cases for the form of a value and of its source.

    Mutation: let ``record_refs._REF`` take a space, or drop the set test of ``source_of``."""
    from gateway.routes.workflows.engine import record_refs

    for case in _record_values()["forms"]:
        config = {"data": {"to": case["value"]}}
        assert record_refs.references(config).get("to") == case["key"], case
        assert (record_refs.problem({**config, "source": _record_values()["sources"][0]["source"]})
                is None) is (case["key"] is not None or not record_refs.holds_mark(config)), case
    for case in _record_values()["sources"]:
        assert (record_refs.source_of({"source": case["source"]}) is not None) is case["ok"], case


def test_the_picker_knows_each_kind_of_rule_that_computes_a_field() -> None:
    """``StudioObject.computed`` decides, so a new kind of rule that computes turns this red.

    Mutation: drop ``LOOKUP`` from ``record_values.COMPUTING``."""
    from types import SimpleNamespace

    from acb_common import studio_rules
    from gateway.routes.workflows.record_values import COMPUTING
    from gateway.studio.objects_store import StudioObject, computed_targets

    kinds = {v for k, v in vars(studio_rules).items() if k.isupper() and isinstance(v, str)}
    rules = [SimpleNamespace(kind=k, target=k) for k in kinds]
    computed = StudioObject.computed.fget(SimpleNamespace(constraints=rules))
    want = _record_values()["values"]["computing"]
    assert sorted(set(computed)) == sorted(computed_targets(rules)) == sorted(COMPUTING) == want


async def _takes(monkeypatch, kind: str, mark: dict[str, Any], value: Any) -> bool:
    """Ask the two gates of the gateway for one target field: the copy, then the card."""
    from types import SimpleNamespace

    from acb_common.studio_fields import FieldSpec
    from gateway.routes.workflows import park, record_values, record_write
    from gateway.studio import objects_store

    key, parts = mark.get("key", "into"), {"many": False, **mark.get("field", {})}
    options = {"options": ("a", "b")} if kind in ("select", "multiSelect") else {}
    source = FieldSpec(key="same", type=kind, **options)
    into = FieldSpec(key=key, type=kind, **options, **parts)
    rules = (SimpleNamespace(kind=mark["rule"], target=key),) if "rule" in mark else ()
    now = datetime(2026, 1, 1, tzinfo=UTC)

    def listing(name: str, field: FieldSpec, kinds: tuple[Any, ...]) -> Any:
        return objects_store.StudioObject("o", "p", name, None, "a@b.test", now, now, (field,), kinds)

    target = listing("job", into, rules)

    async def named(*_a: Any, **_k: Any) -> Any:
        return target

    monkeypatch.setattr(objects_store, "get_object_by_name", named)
    config = {"package_id": "p", "data": {key: "{{trigger.record.same}}"}}
    reader = record_values.RecordValues(config, org="o", run_id="r", member="a@b.test")
    try:
        found = await reader._fit(
            None, "job", SimpleNamespace(name="Purchases"), listing("request", source, ()), {"same": value})
        card = record_write._Card(None, "a@b.test", "p", [], found)
        return len(await record_write._value_lines(card, target, found.data, change=False)) == 1
    except park.ParkRefused:
        return False


async def test_the_picker_offers_a_list_exactly_when_the_gateway_takes_the_value(monkeypatch) -> None:
    """The same cases as ``recordValues.test.ts``, over the real gates. Each type is a target.

    Mutation: drop the ``obj.computed`` test of ``_value_lines``, or the ``fill`` test of ``_said``."""
    from acb_common.studio_fields import FIELD_TYPES
    from gateway.routes.workflows.record_values import COPIES

    cases = _record_values()["targets"]
    assert sorted(cases["samples"]) == sorted(t for t, copies in COPIES.items() if copies)
    for kind in FIELD_TYPES:
        for mark in cases["marks"]:
            if mark.get("only", kind) != kind or kind in mark.get("not", []):
                continue
            wants = mark["takes"] and COPIES.get(kind, False)
            value = cases["samples"].get(kind, "x")
            assert await _takes(monkeypatch, kind, mark, value) is wants, (kind, mark["why"])


async def _copies_link(monkeypatch, case: dict[str, Any]) -> bool:
    """Ask the gates of the gateway for one link (BRAIN-5g): the closed source field, the
    copy, then the card that names the open record. An open CRM is no part of the rule."""
    from types import SimpleNamespace

    from acb_common.studio_fields import FieldSpec
    from gateway.routes.workflows import park, record_links, record_values, record_write
    from gateway.studio import objects_store

    now, rid = datetime(2026, 1, 1, tzinfo=UTC), "0d4b8f5e-0000-4000-8000-0000000000c1"

    def listing(name: str, side: dict[str, Any], default: str) -> tuple[str, Any]:
        spec = {"key": default, "type": "relation", "many": False,
                **{k: v for k, v in side.items() if k != "rule"}}
        rules = ((SimpleNamespace(kind=side["rule"], target=spec["key"]),)
                 if "rule" in side else ())
        return spec["key"], objects_store.StudioObject(
            "o", "p", name, None, "a@b.test", now, now, (FieldSpec(**spec),), rules)

    source_key, source = listing("request", case["from"], "same")
    key, target = listing("job", case["into"], "into")

    async def named(*_a: Any, **_k: Any) -> Any:
        return target

    async def hidden(*_a: Any, **_k: Any) -> frozenset[str]:
        return frozenset()

    monkeypatch.setattr(objects_store, "get_object_by_name", named)
    monkeypatch.setattr(objects_store, "query_hidden_keys", hidden)
    value: Any = {"text": "Pump", "person": "a@b.test"}.get(source.fields[0].type, {"id": rid})
    reader = record_values.RecordValues(
        {"package_id": "p", "data": {key: f"{{{{trigger.record.{source_key}}}}}"}},
        org="o", run_id="r", member="a@b.test")
    reader._opened = {f"{kind}:{rid}": record_links.Linked("Acme", "")
                      for kind in ("lead", "contact", "company", "deal")}
    reader._asked = frozenset(reader._opened)
    try:
        await record_values.Source(
            SimpleNamespace(id="p"), False, source, None).refuse(None, [source_key])
        found = await reader._fit(None, "job", SimpleNamespace(name="Claims"), source, {
            source_key: [value] if source.fields[0].many else value})
    except park.ParkRefused:
        return False  # before the CRM is asked. A refusal of the card itself fails the test.
    card = record_write._Card(None, "a@b.test", "p", [], found)
    [line] = await record_write._value_lines(card, target, found.data, change=False)
    return found.refused_link() is None and "`Acme`" in line and rid not in line


async def test_the_picker_offers_a_link_exactly_when_the_gateway_copies_it(monkeypatch) -> None:
    """BRAIN-5g-2. The ``links`` cases of ``recordValues.json``, which the editor runs too.

    Mutation: drop the ``many`` test, the ``lines`` test or the alias from ``record_links``,
    or drop ``_refuse_closed_target``."""
    for case in _record_values()["links"]:
        assert await _copies_link(monkeypatch, case) is case["takes"], case["why"]


def test_the_offer_holds_each_crm_name_and_its_kind() -> None:
    """BRAIN-5g-2. A new kind or a new old name reaches the editor with no change there.

    Mutation: drop ``CORE_TARGET_ALIASES`` from ``record_links.offer``."""
    from acb_common.studio_fields import CORE_CRM_TARGETS, CORE_TARGET_ALIASES, FieldSpec
    from gateway.routes.workflows import record_links

    links = record_links.offer()
    assert links == _record_values()["values"]["links"]
    assert set(links["kinds"]) >= {*CORE_CRM_TARGETS, *CORE_TARGET_ALIASES}
    for name, kind in links["kinds"].items():
        field = FieldSpec(key="x", type="relation", many=False, to=name)
        assert record_links.link_kind(field) == kind


def _record_condition() -> dict[str, Any]:
    """The rules and the cases that ``recordCondition.test.ts`` runs over the trigger form (BRAIN-5f-2)."""
    return json.loads((_FORM_RULES.parent / "recordCondition.json").read_text(encoding="utf-8"))


def test_the_note_about_the_waiting_cards_reads_the_other_triggers_as_the_gateway_does() -> None:
    """The same cases as ``endsWaitingCards`` of ``recordCondition.ts``. A trigger that hears the
    change with no condition lets each card write (``record_condition.refusal_at_write``)."""
    from gateway.routes.workflows.triggers import event_trigger_matches

    change = {"package_id": "p", "object": "claim", "op": "update"}
    for case in _record_condition()["others"]:
        assert event_trigger_matches(
            case["config"], "studio", "studio.record.updated", change) is case["hears"], case["why"]


async def test_the_trigger_form_offers_a_field_exactly_when_the_gateway_takes_it(monkeypatch) -> None:
    """The same cases as ``recordCondition.test.ts``, over the two tests of
    ``record_condition.save_problem``: the reader of the owner, then the type and the value.

    Mutation: add ``longText`` to ``record_condition.TYPES``, or drop a test of ``Source.refused``."""
    from types import SimpleNamespace

    from acb_common.studio_fields import FIELD_TYPES, FieldSpec
    from gateway.routes.workflows import record_condition, record_values
    from gateway.studio import objects_store

    cases, now = _record_condition(), datetime(2026, 1, 1, tzinfo=UTC)
    hidden: frozenset[str] = frozenset()

    async def keys(*_a: Any, **_k: Any) -> frozenset[str]:
        return hidden

    monkeypatch.setattr(objects_store, "query_hidden_keys", keys)
    for kind in FIELD_TYPES:
        for mark in cases["marks"]:
            if kind in mark.get("not", []):
                continue
            key = mark.get("key", "into")
            options = {"options": ("a", "b")} if kind in ("select", "multiSelect") else {}
            field = FieldSpec(key=key, type=kind, **options, **{"many": False, **mark.get("field", {})})
            rules = (SimpleNamespace(kind=mark["rule"], target=key),) if "rule" in mark else ()
            hidden = frozenset({key}) if mark.get("unread") else frozenset()
            obj = objects_store.StudioObject(
                "o", "p", "claim", None, "a@b.test", now, now, (field,), rules)
            source = record_values.Source(SimpleNamespace(id="p"), False, obj, None)
            when = {"field": key, "value": cases["samples"].get(kind, "x")}
            takes = (not await source.refused(None, [key])
                     and record_condition._unfit(when, obj.fields) is None)
            wants = mark["takes"] and kind in cases["rules"]["types"]
            assert takes is wants, (kind, mark["why"])


def test_the_trigger_form_reads_a_condition_as_the_gateway_reads_it() -> None:
    """Mutation: let ``record_condition.problem`` take a third key, or another ``op``."""
    from acb_common.studio_fields import FieldSpec
    from gateway.routes.workflows import record_condition

    cases = _record_condition()
    for case in cases["values"]:
        field = FieldSpec(key="k", type=case["type"], options=("a", "b") if case["type"] == "select" else None)
        fits = record_condition._unfit({"field": "k", "value": case["value"]}, (field,)) is None
        assert fits is case["fits"], case

    def config(event: str, flt: dict[str, Any], when: Any) -> dict[str, Any]:
        return {"source": "studio", "event_type": event, "filter": {**flt, "when": when}}

    good = cases["shapes"][0]["when"]
    for case in cases["triggers"]:
        said = record_condition.problem(config(case["type"], case["filter"], good))
        assert (said is None) is case["takes"], case
    for case in cases["shapes"]:
        said = record_condition.problem(
            config("studio.record.updated", {"package_id": "p", "object": "claim"}, case["when"]))
        assert (said is None) is case["ok"], case
    # A field that waits for its value never saves as a trigger with no condition.
    empty = config("studio.record.updated", {"package_id": "p", "object": "claim"}, {**good, "value": ""})
    assert record_condition.problem(empty) == "A condition needs a value"


def test_the_editor_warns_at_the_fields_that_a_card_hides() -> None:
    """One file of cases for the rule of the card and the rule of the editor."""
    from types import SimpleNamespace

    from gateway.routes.workflows import record_write

    for case in _hidden_fields()["cases"]:
        field = SimpleNamespace(level=case.get("sensitivity", "normal"))
        assert record_write._must_hide(field, case["key"]) is case["hidden"], case


@pytest.mark.parametrize("name", ["auto_park_orgs", "decisions_orgs", "workflow_unattended_orgs",
                                  "studio_orgs"])
def test_the_catalog_says_why_the_step_cannot_run_yet(switches, name: str) -> None:
    """A plain sentence for each switch that is off, with no name of a flag."""
    switches(**{name: ""})
    words = _catalog()["record_write"]["blocked"]
    assert words.endswith(".") and "for this organization" in words
    assert "_" not in words and "ORGS" not in words


def test_the_editor_of_the_owner_finds_the_two_record_steps(switches) -> None:
    switches()
    found = _search(record_write=True)["results"]
    assert sorted(r["key"] for r in found) == _RECORD_STEPS
    assert {r["label"] for r in found} == {"Add a record", "Change a record"}


def test_the_chat_tool_and_the_copilot_get_no_record_step(switches) -> None:
    """The offer of the workflow helper is ``record_offer.py`` (BRAIN-5e), and never
    the search. The chat tool of Mira reads the two routes with no ``record_write``,
    and the Copilot calls ``search_catalog``."""
    switches()
    assert _search()["results"] == []
    assert not {n["type"] for n in _catalog()["node_types"]} & {"studio_write", *_RECORD_STEPS}
    context = asyncio.run(copilot_mod._capability_context("add a record", _NoModulesDb()))
    assert not {r["key"] for r in context["shortlist"]} & {"studio_write", *_RECORD_STEPS}


def test_the_editor_knows_the_keys_of_the_record_steps() -> None:
    palette = _FORM_RULES.parents[1] / "components" / "NodePalette.tsx"
    text = palette.read_text(encoding="utf-8")
    assert [s["type"] for s in catalog_mod.RECORD_WRITE_STEPS] == _RECORD_STEPS
    for key in _RECORD_STEPS:
        assert f'"{key}"' in text, key


# ── BRAIN-5d: each check of a workflow asks the flag for the values ──────────


def test_each_route_that_checks_a_workflow_asks_the_flag_for_the_values() -> None:
    """A route that forgets the flag refuses a good step, or checks it in another way than the
    publish. The helper of Mira asks through its offer (BRAIN-5e): ``record_offer.load``
    gives None with the org of the row off the flag (``test_workflows_record_offer.py``).

    Mutation: drop ``record_values=`` from one of the five calls -> red."""
    asks: dict[str, list[str | None]] = {}
    for path in sorted(Path(catalog_mod.__file__).parent.glob("*.py")):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id in ("compile_graph", "validate_graph")):
                given = next((ast.unparse(k.value) for k in call.keywords
                              if k.arg == "record_values"), None)
                asks.setdefault(path.name, []).append(given)
    flag = "studio_write_on(getattr(row, 'organization_id', None))"
    assert asks == {"copilot.py": ["offer is not None"], "crud.py": [flag], "publish.py": [flag, flag],
                    "runs.py": [flag]}
