"""WS-STU REL-R4a, REL-R4c-1 and REL-R4c-2: the closed list of core targets, and the core names of the door, with no database.

Spec: ``project-docs/specs/ai_studio_rows/REL-R4a.md``, ``REL-R4c.md`` (rows R4c-1
and R4c-2) and ``ai_studio.md`` §3.1.
Code: ``studio_fields.CORE_RELATION_TARGETS``, ``CORE_TARGET_ALIASES`` and
``core_kind_of`` (the rule and A2), ``routes/studio/flags.core_names_allowed``
(the flag), and ``invoke._relation_names`` and ``invoke._core_names`` (the door).
The real database half is ``test_studio_core_names_r8.py`` (the CRM) and
``test_studio_core_names_r4c_r8.py`` (a task, a person and a project).

**The mutations (R7).** Each was run on 2026-12-01, and each turned a test red.

* M1. ``_check_to``: take each ``<app>.<object>`` again. ``test_a2_refuses_a_dotted_target_outside_the_list`` goes red.
* M2. ``core_kind_of``: drop the alias. ``test_crm_account_reads_as_a_company`` and the alias case of the A2 test go red.
* M3. ``core_kind_of``: drop the check of a declared object. ``test_a_bare_core_name_that_is_a_declared_object_means_that_object`` goes red.
* M4. ``_relation_names``: count the CRM ids outside the cap. ``test_the_core_ids_and_the_same_app_ids_share_one_cap`` goes red.
* M5. ``_core_names``: skip the check of ``user.sandbox``. ``test_a_sandbox_caller_runs_no_read`` goes red.
* M6. ``_core_names``: catch ``Exception``. ``test_a_cancel_and_a_programming_error_are_not_swallowed`` goes red.

Repair round 1 (each run on 2026-12-01, each red):

* M7. ``CORE_NAMES_CHUNK = 1000``. The chunk tests go red (7 tests).
* M8. ``_core_names``: stop at the first failed chunk. ``test_a_chunk_that_fails_gives_null_for_its_ids_only`` goes red.
* M9. ``_relation_ids``: read ``core_kind_of`` with the flag off too. The flag-off tests go red (10 tests).
* M10. ``objects_store._plan_sync``: pass no held target. The R8 test of a stored target goes red.
* M11. ``packages_store._check_held``: return at once. The R8 test of a stored target goes red.
* M12. ``packages_store._check_held``: skip the live version. The R8 test of a stored target goes red.

Repair round 2 (each run on 2026-12-01, each red, with no database):

* M13. ``packages_store._check_held``: return at once. Two save tests go red.
* M14. ``packages_store._check_held``: skip the live version. ``test_a_save_takes_a_target_that_only_the_live_version_holds`` goes red.
* M15. ``objects_store._plan_sync``: pass no held target. ``test_the_sync_reads_the_held_target_of_the_stored_object`` goes red.
* M16. ``packages_store._check_held``: add the targets of the manifest to the stored ones. Two save tests go red.
* M17. ``_object_fields``: give no parsed fields for a held object. Five F1 and F2 tests go red.
* M18. ``_check_rules``: give the roll-up no sources. ``test_a_rollup_over_a_held_object_is_valid`` goes red.
* M19. ``studio_tools._checked``: pass no held target. Four chat tests go red.
* M20. ``studio_tools._stored_held``: answer the targets of the manifest. Four chat tests go red.
* M21. ``studio_tools._package_held``: skip the live version. Two tests go red.
* M22. ``studio_tools.studio_outline``: pass no held target. One chat test goes red.

REL-R4c-1 (each run on 2026-12-02, each red, with the R8 half too):

* M23. ``_core_by_source``: send a task ref to the CRM source. 13 tests here go red.
* M24. ``_core_names``: ask the sources of a chunk with ``asyncio.gather``.
  ``test_the_sources_run_one_after_the_other`` goes red.
* M25. ``_core_read``: catch only ``TimeoutError``. The failure tests go red (9 tests).
* M26. ``_core_read``: stop all reads at the first failure. Five failure tests go red.
* M27. ``_core_names``: read with every right and no agent scope. Nine tests go red.
* M28. ``Source.reaches``, ``_tasks_opened`` and ``_people_opened``: drop the feature
  gate. Two gate tests go red.
* M29. ``_relation_ids``: call ``core_kind_of`` with no declared objects. Three tests go red.
* M30. ``_relation_names``: take the ref kind from ``partition(".")``. The R8 half goes red.

REL-R4c-2 (each run on 2026-12-02, each red, with the R8 half too):

* M31. Put ``PROJECTS_OPEN`` into ``REGISTRY``. ``test_no_registry_source_opens_a_project`` goes red.
* M32. ``_projects_opened``: drop the feature gate. ``test_the_project_reader_checks_the_feature_before_any_read``
  goes red. With the feature of ``PROJECTS_OPEN`` dropped too, four tests go red (one R8).
* M33. ``Source.reaches``: drop the agent scope for the project source only. Two tests go red (one R8).
* M34. ``_core_names``: read the projects with every right and no agent scope. 12 tests go red (eight R8).
* M35. ``open_projects``: read with the org filter only, in place of ``project_clause``. 15 tests go red (13 R8).
* M36. ``CORE_NAME_SOURCES``: send a project ref to the ``tasks`` source. 28 tests go red (12 R8).
* M37. ``_core_names``: ask the sources of a chunk with ``asyncio.gather``. Three tests go red (one R8).
* M38. ``_run_executor``: call ``_core_names`` inside the session block. Two tests go red (one R8).
* M39. ``_sources_of_kinds``: drop the check of a shared ref kind.
  ``test_two_core_targets_never_share_a_ref_kind`` goes red.

REL-R4c-3 (run on 2026-12-02, red with no database):

* M40. ``core_kind_of``: drop the check of a declared object. Three cases of
  ``test_core_kind_of_gives_the_answer_of_the_shared_table`` go red.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import inspect
import json
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access
from acb_auth.roles import AgentScope, SandboxScope
from acb_common import get_settings, studio_manifest
from acb_common import studio_fields as sf
from acb_common.studio_access import Viewer
from fastapi import HTTPException
from gateway.package_host import field_values as fv
from gateway.package_host import viewer as package_viewer
from gateway.retrieval import sources
from gateway.routes.studio import flags, invoke
from gateway.studio import objects_store as store
from sqlalchemy.exc import DBAPIError, ProgrammingError

OID = "00000000-0000-0000-0000-00000000000a"
PID = "00000000-0000-0000-0000-00000000000b"
ORG = "00000000-0000-0000-0000-0000000000f1"
C1 = "00000000-0000-0000-0000-0000000000c1"
C2 = "00000000-0000-0000-0000-0000000000c2"
T1 = "00000000-0000-0000-0000-0000000000d1"
SEVEN = ("crm.lead", "crm.contact", "crm.company", "crm.deal", "task", "project", "person")
#: The shared table of the target rule. ``draftProblems.test.ts`` reads it too.
_TARGETS = json.loads((Path(__file__).resolve().parents[2] / "tests/fixtures"
                       / "studio_relation_target_cases.json").read_text(encoding="utf-8"))


def _fields(raw: list[dict[str, Any]]) -> list[sf.FieldSpec]:
    return [sf.parse_field_spec(f) for f in raw]


# ── The closed list and the spelling rule (ai_studio.md §3.1) ───────────────


def test_the_list_holds_exactly_the_seven_targets_and_one_alias() -> None:
    assert sf.CORE_RELATION_TARGETS == SEVEN
    assert dict(sf.CORE_TARGET_ALIASES) == {"crm.account": "crm.company"}


def test_the_crm_targets_equal_the_crm_host_kinds() -> None:
    """The four CRM entries are not a second free-standing list: they equal
    the CRM kinds of the host record kinds, in both copies."""
    for kinds in (studio_manifest.HOST_RECORD_KINDS, fv.HOST_RECORD_KINDS):
        assert set(sf.CORE_CRM_TARGETS) == {k for k in kinds if k.startswith("crm.")}


def test_each_crm_target_is_a_ref_kind_of_the_crm_source() -> None:
    assert {t.partition(".")[2] for t in sf.CORE_CRM_TARGETS} == set(sources.CRM_REF_KINDS)


def test_the_lists_equal_the_shared_table() -> None:
    """The browser twin (``coreTargets.ts``, which ``draftProblems.ts``
    re-exports) holds its own copy of the three lists. Both sides hold their
    copy equal to the shared table."""
    targets = _TARGETS["targets"]
    assert list(sf.CORE_RELATION_TARGETS) == targets["core"]
    assert dict(sf.CORE_TARGET_ALIASES) == targets["aliases"]
    assert list(sf.SYSTEM_OBJECT_TARGETS) == targets["system"]
    assert list(sf.CORE_BARE_TARGETS) == targets["bare"]
    assert len(_TARGETS["cases"]) >= 20  # non-vacuity: the table is there


@pytest.mark.parametrize("case", _TARGETS["core_kind_cases"],
                         ids=[c["name"] for c in _TARGETS["core_kind_cases"]])
def test_core_kind_of_gives_the_answer_of_the_shared_table(case: dict[str, Any]) -> None:
    """REL-R4c-3. The real ``core_kind_of`` over the ``core_kind_cases`` of the
    shared table. ``draftProblems.test.ts`` runs the browser twin ``coreKindOf``
    over the same cases, so the form picks a core target where the door names one."""
    objects = None if case["objects"] is None else frozenset(case["objects"])
    assert sf.core_kind_of(case["to"], objects) == case["kind"]


def test_the_core_kind_table_is_there() -> None:
    cases = _TARGETS["core_kind_cases"]
    assert len(cases) >= 20  # non-vacuity
    kinds = {c["kind"] for c in cases}
    # Each core target and the null answer appear, so no half of the rule goes untested.
    assert kinds >= {*sf.CORE_RELATION_TARGETS, None}


def _case_docs(case: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The draft of a case of the shared table, and the stored draft or None."""
    def doc(link: dict[str, Any] | None) -> dict[str, Any]:
        objects = [{"name": n, "fields": [{"key": "title", "type": "text"}]}
                   for n in case["objects"]]
        if link is not None:
            objects[0]["fields"].append(link)
        return {"studio": 1, "id": "visits", "name": "Visits", "purpose": "Visits.",
                "objects": objects, "actions": [{"id": "find", "uses": "object:visit.list"}]}

    held = case.get("held")
    stored = None if held is None else doc(
        {"key": case.get("held_key", "link"), "type": "relation", "to": held})
    return doc({"key": "link", "type": "relation", "to": case["to"]}), stored


@pytest.mark.parametrize("case", _TARGETS["cases"], ids=[c["name"] for c in _TARGETS["cases"]])
def test_a2_gives_the_answer_of_the_shared_table(case: dict[str, Any]) -> None:
    draft, stored = _case_docs(case)
    held = studio_manifest.held_targets(stored)
    paths = [e.path for e in studio_manifest.validate_manifest(draft, catalog={}, held=held)]
    assert paths == ([] if case["ok"] else ["$.objects[0].fields[1].to"])


def test_crm_account_reads_as_a_company() -> None:
    assert sf.core_kind_of("crm.account") == "crm.company"
    assert sf.core_kind_of("crm.company") == "crm.company"


@pytest.mark.parametrize("to", ["crm.widget", "projects.foo", "crm.accounts", "Task", "x.order",
                                "crm.account\n", "", None, 3, ["task"]])
def test_core_kind_of_gives_none_outside_the_list(to: Any) -> None:
    assert sf.core_kind_of(to) is None


def test_a_bare_core_name_that_is_a_declared_object_means_that_object() -> None:
    for name in ("task", "project", "person"):
        assert sf.core_kind_of(name) == name
        assert sf.core_kind_of(name, {"visit"}) == name
        assert sf.core_kind_of(name, {name, "visit"}) is None


@pytest.mark.parametrize("to", ["crm.widget", "projects.foo", "hr.employee", "crm.accounts"])
def test_a2_refuses_a_dotted_target_outside_the_list(to: str) -> None:
    problems = sf.validate_field_spec({"key": "link", "type": "relation", "to": to},
                                      objects={"visit"})
    assert [p.path for p in problems] == ["to"]
    assert "core target" in problems[0].message and problems[0].got == to
    with pytest.raises(sf.FieldError):
        sf.parse_field_spec({"key": "link", "type": "relation", "to": to})


@pytest.mark.parametrize("to", [*SEVEN, "crm.account"])
def test_a2_takes_the_seven_targets_and_the_alias(to: str) -> None:
    assert sf.validate_field_spec({"key": "link", "type": "relation", "to": to},
                                  objects={"visit"}) == []


def test_a2_takes_an_object_of_a_system_package_and_names_no_crm_record() -> None:
    """OPM-1: the `operations` listing names `crm.product`, a Studio object of
    the system package `crm`. A2 takes it. It is no core target, so the door
    collects no CRM id for it, also with the flag on."""
    assert sf.validate_field_spec({"key": "product", "type": "relation", "to": "crm.product"},
                                  objects={"visit"}) == []
    assert sf.core_kind_of("crm.product") is None
    fields = _fields([{"key": "product", "type": "relation", "to": "crm.product"}])
    records = [SimpleNamespace(data={"product": {"id": C1}})]
    assert invoke._relation_ids(fields, records, core=True, objects={"visit"}) is None


def test_the_system_objects_equal_the_system_manifests() -> None:
    from acb_common.app_manifests import crm_objects
    from gateway.studio import packages_store

    declared = {f"{pkg}.{o['name']}" for pkg, m in packages_store.SYSTEM_MANIFESTS.items()
                for o in m["objects"]}
    # CRX 10f-1: each target is a declared object, and the price and the price lists are left out.
    assert set(sf.SYSTEM_OBJECT_TARGETS) <= declared
    assert declared - set(sf.SYSTEM_OBJECT_TARGETS) == {
        f"crm.{n}" for n in crm_objects.WAIT_FOR_ROOM}


def test_a_bare_name_that_is_no_core_name_still_needs_a_declared_object() -> None:
    assert sf.validate_field_spec({"key": "link", "type": "relation", "to": "visit"},
                                  objects={"visit"}) == []
    problems = sf.validate_field_spec({"key": "link", "type": "relation", "to": "site"},
                                      objects={"visit"})
    assert [p.path for p in problems] == ["to"]


def test_a_stored_field_with_an_old_dotted_target_still_reads() -> None:
    """``stored_field`` runs no authoring check, so an object stored before
    REL-R4a reads and writes as before."""
    f = sf.stored_field("link", "relation", {"to": "hr.employee"}, False)
    assert f.to == "hr.employee"
    assert sf.check_value(f, {"id": C1}) == {"id": C1}


# ── A held target: a stored app keeps its old dotted target (finding 2) ─────

_OLD = "crm.organization"


def _old_app(*extra: dict[str, Any], to: str = _OLD) -> dict[str, Any]:
    doc = _draft(to)
    doc["objects"][0]["fields"] += list(extra)
    return doc


def test_held_targets_names_each_stored_target_outside_the_list() -> None:
    doc = _old_app({"key": "firm", "type": "relation", "to": "crm.company"},
                   {"key": "item", "type": "relation", "to": "crm.product"},
                   {"key": "who", "type": "relation", "to": "task"},
                   {"key": "odd", "type": "text"})
    assert studio_manifest.held_targets(doc) == {("visit", "customer", _OLD)}
    for bad in (None, [], {"objects": "x"}, {"objects": [{"name": 3, "fields": []}]}):
        assert studio_manifest.held_targets(bad) == frozenset()


@pytest.mark.parametrize("to", [_OLD, "projects.task", "people.person", "hr.employee"])
def test_a_held_target_passes_at_its_own_field_only(to: str) -> None:
    held = studio_manifest.held_targets(_old_app(to=to))
    assert studio_manifest.validate_manifest(_old_app(to=to), catalog={}, held=held) == []
    # The same `to` on a NEW field is refused.
    errors = studio_manifest.validate_manifest(
        _old_app({"key": "other", "type": "relation", "to": to}, to=to), catalog={}, held=held)
    assert [e.path for e in errors] == ["$.objects[0].fields[2].to"]
    # A changed `to` to another value outside the list is refused.
    errors = studio_manifest.validate_manifest(_old_app(to="crm.widget"), catalog={}, held=held)
    assert [e.path for e in errors] == ["$.objects[0].fields[1].to"]
    # With no held target, A2 refuses it, as for a new app.
    errors = studio_manifest.validate_manifest(_old_app(to=to), catalog={})
    assert [e.path for e in errors] == ["$.objects[0].fields[1].to"]


def test_a_held_target_is_no_bare_name_and_no_shape_that_a2_never_took() -> None:
    for to in ("site", "CRM.org", "crm.org.x"):
        assert not sf.off_list_target(to)
        assert [p.path for p in sf.validate_field_spec(
            {"key": "k", "type": "relation", "to": to}, objects={"visit"}, held=to)] == ["to"]
    for to in (*SEVEN, "crm.account", "crm.product"):
        assert not sf.off_list_target(to)


def test_the_refusal_names_each_target_that_a2_takes() -> None:
    (problem,) = sf.validate_field_spec({"key": "k", "type": "relation", "to": "crm.widget"},
                                        objects={"visit"})
    for target in (*SEVEN, "crm.account", "crm.product"):
        assert target in problem.message


def test_the_sync_takes_a_held_target_of_a_stored_field_only() -> None:
    """``objects_store._plan_sync`` parses each field again. It takes the old
    target at the key where the stored object holds it, and no other."""
    stored = _obj("visit", [{"key": "title", "type": "text"}])
    stored = dataclasses.replace(stored, fields=(
        *stored.fields, sf.stored_field("customer", "relation", {"to": _OLD}, False)))
    held = store._held_of(stored)
    assert held == {"customer": _OLD}
    raw = _old_app()["objects"][0]["fields"]
    assert [f.to for f in store._check_fields(raw, held)][1] == _OLD
    with pytest.raises(sf.FieldError):
        store._check_fields(raw)  # a new object: no held target
    with pytest.raises(sf.FieldError):
        store._check_fields([*raw, {"key": "other", "type": "relation", "to": _OLD}], held)
    assert store._held_of(None) == {}


def test_the_chat_check_reads_the_stored_draft() -> None:
    from acb_skills import studio_tools

    stored = _old_app()
    assert asyncio.run(studio_tools._structure_problem(_old_app(), stored=stored)) is None
    assert asyncio.run(studio_tools._structure_problem(_old_app(), {}, stored=stored)) is None
    assert asyncio.run(studio_tools._structure_problem(_old_app())) is not None
    grown = _old_app({"key": "other", "type": "relation", "to": _OLD})
    assert asyncio.run(studio_tools._structure_problem(grown, stored=stored)) is not None


def test_the_door_collects_no_id_of_a_held_target() -> None:
    fields = [sf.stored_field("customer", "relation", {"to": _OLD}, False)]
    records = [SimpleNamespace(data={"customer": {"id": C1}})]
    for core in (True, False):
        assert invoke._relation_ids(fields, records, core=core, objects={"visit"}) is None


def _draft(to: str) -> dict[str, Any]:
    return {"studio": 1, "id": "visits", "name": "Visits", "purpose": "Visits.",
            "objects": [{"name": "visit", "fields": [
                {"key": "title", "type": "text"},
                {"key": "customer", "type": "relation", "to": to}]}],
            "actions": [{"id": "find", "uses": "object:visit.list"}]}


def test_an_old_draft_that_holds_crm_account_saves_and_publishes() -> None:
    """A save runs ``packages_store.check_manifest``, and a publish runs it and
    ``validate_manifest`` with a catalog (A4). Both take the alias, and both
    refuse a target outside the list. ``test_studio_core_names_r8.py`` saves and
    publishes such a draft on a real database."""
    from gateway.studio import packages_store

    assert json.loads(packages_store.check_manifest(_draft("crm.account")))["id"] == "visits"
    assert studio_manifest.validate_manifest(_draft("crm.account"), catalog={}) == []
    for bad in ("crm.widget", "projects.foo"):
        errors = studio_manifest.validate_manifest(_draft(bad), catalog={})
        assert [e.path for e in errors] == ["$.objects[0].fields[1].to"], bad
        with pytest.raises(packages_store.PackageStoreError):
            packages_store.check_manifest(_draft(bad))


# ── Repair round 2: every check of A2 and every chat check reads the held targets ──
#
# A held object is an object with a field that holds a target outside the
# closed list, kept from the stored app. Each check of A2 runs on it as on any
# other object. The ledger: `account` sums its `entry` records, and `entry`
# holds `org -> crm.organization` from before REL-R4a.

_ROLL = {"name": "how_many", "kind": "rollup", "target": "entries", "source": "entry",
         "via": "account", "agg": "count"}


def _ledger(to: str = _OLD) -> dict[str, Any]:
    return {"studio": 1, "id": "ledger", "name": "Ledger", "purpose": "Ledger.",
            "roles": ["clerk"],
            "objects": [
                {"name": "account", "fields": [{"key": "entries", "type": "number"}],
                 "rules": [dict(_ROLL)]},
                {"name": "entry", "fields": [
                    {"key": "account", "type": "relation", "to": "account", "hot": True},
                    {"key": "org", "type": "relation", "to": to}]},
                {"name": "stop", "fields": [{"key": "title", "type": "text"}]}],
            "actions": [{"id": "find", "uses": "object:account.list"}]}


def _held_check(doc: dict[str, Any]) -> list[tuple[str, str]]:
    held = studio_manifest.held_targets(_ledger())
    return [(e.path, e.message) for e in studio_manifest.validate_manifest(doc, held=held)]


def _plain_check(doc: dict[str, Any]) -> list[tuple[str, str]]:
    return [(e.path, e.message) for e in studio_manifest.validate_manifest(doc)]


def test_a_rollup_over_a_held_object_is_valid() -> None:
    """F1. Main took this shape, and the rollup reads `entry` as its source."""
    assert _held_check(_ledger()) == []
    assert _held_check(_ledger("crm.widget")) != []  # a changed `to` is refused


def _broken(to: str, how: str) -> dict[str, Any]:
    doc = _ledger(to)
    account, entry = doc["objects"][0], doc["objects"][1]
    if how == "rollup_target":
        account["rules"][0]["target"] = "nosuch"
    elif how == "rule_on_held":
        entry["rules"] = [{**_ROLL, "name": "back", "target": "nosuch", "source": "account"}]
    elif how == "hide":
        entry["access"] = [{"role": "clerk", "read": "all", "hide": ["nosuch"]}]
    elif how == "lines_of_held":
        entry["fields"].append({"key": "stops", "type": "relation", "to": "stop", "lines": "trip"})
    elif how == "lines_to_held":
        account["fields"].append({"key": "items", "type": "relation", "to": "entry",
                                  "lines": "org"})
    return doc


_HOW = ["rollup_target", "rule_on_held", "hide", "lines_of_held", "lines_to_held"]


@pytest.mark.parametrize("how", _HOW)
def test_each_check_runs_on_a_held_object_as_on_any_object(how: str) -> None:
    """F2. The lines check, the access fit, the rules fit and the rollup source
    run on a held object. Each gives the refusal that it gives when the field
    holds a target of the list (`crm.company`), and only that refusal."""
    got = _held_check(_broken(_OLD, how))
    want = _plain_check(_broken("crm.company", how))
    assert want != [], how  # non-vacuity: the shape is broken
    assert got == want, how


def test_the_one_parse_skips_an_object_only_with_its_refusal_in_the_list() -> None:
    """F2. A later check skips an object only when a field of it has a refusal
    in the list. With no held target, `entry` gets the target refusal, and the
    rollup of `account` cannot read it."""
    paths = [p for p, _ in _plain_check(_ledger())]
    assert "$.objects[1].fields[1].to" in paths
    src = inspect.getsource(studio_manifest)
    # Each A2 parse of an object field is in `_object_fields`, the one place.
    assert src.count("parse_field_spec(") == 2
    body = inspect.getsource(studio_manifest._object_fields)
    assert body.count("parse_field_spec(") == 2 and "held=kept" in body


# The chat tools: the held targets of the stored app, from server reads only.

_PKG = "00000000-0000-0000-0000-0000000000e1"


def _chat_world(monkeypatch: pytest.MonkeyPatch, draft: Any, live: Any = None,
                listed: bool = True, fail: bool = False) -> list[str]:
    from acb_skills import studio_tools as st

    reads: list[str] = []

    async def pkg_get(path: str) -> Any:
        reads.append(path)
        if fail:
            raise st._Refused("down")
        if path == st.PACKAGES_PATH:
            rows = [{"id": _PKG, "manifest_id": "visits"}] if listed else []
            return st._Reply(200, {"packages": rows})
        if path == f"{st.PACKAGES_PATH}/{_PKG}":
            return st._Reply(200, {"package": {"id": _PKG, "manifest": draft,
                                               "live_version": 1 if live else None}})
        if path == f"/studio/packages/{_PKG}/versions/1":
            return st._Reply(200, {"version": {"version": 1, "manifest": live}})
        return st._Reply(404, {})

    async def catalog(**_kw: Any) -> list[dict[str, Any]]:
        return []

    monkeypatch.setattr(st, "_pkg_get", pkg_get)
    monkeypatch.setattr(st, "_read_catalog", catalog)
    return reads


def _chat(tool: str, *args: Any) -> dict[str, Any]:
    from acb_skills import studio_tools as st

    return asyncio.run(getattr(st, tool)(*args))


@pytest.mark.parametrize("tool", ["studio_validate", "studio_patch", "studio_outline"])
def test_the_chat_calls_an_app_with_a_stored_target_valid(
        monkeypatch: pytest.MonkeyPatch, tool: str) -> None:
    """F3. Mira reads the stored app, so she calls it valid and does not loop."""
    reads = _chat_world(monkeypatch, _old_app())
    out = _chat(tool, _old_app())
    assert out["ok"] is True, out["errors"]
    assert reads == ["/studio/packages", f"/studio/packages/{_PKG}"]  # the draft holds it


@pytest.mark.parametrize("tool", ["studio_validate", "studio_outline"])
def test_the_chat_takes_no_held_target_from_the_manifest(
        monkeypatch: pytest.MonkeyPatch, tool: str) -> None:
    """F3. The manifest under check names the targets to look for, and never
    decides that one is held. A new field, a changed `to`, no stored package
    and a failed read each give the refusal."""
    grown = _old_app({"key": "other", "type": "relation", "to": _OLD})
    for draft, doc, kw in (
            (_old_app(), grown, {}),
            (_old_app(), _old_app(to="crm.widget"), {}),
            (_draft("crm.company"), _old_app(), {}),
            (_old_app(), _old_app(), {"listed": False}),
            (_old_app(), _old_app(), {"fail": True})):
        _chat_world(monkeypatch, draft, **kw)
        out = _chat(tool, doc)
        assert out["ok"] is False and any(e["path"].endswith(".to") for e in out["errors"]), kw


def test_the_chat_reads_no_package_for_a_manifest_with_no_old_target(
        monkeypatch: pytest.MonkeyPatch) -> None:
    reads = _chat_world(monkeypatch, _old_app())
    assert _chat("studio_validate", _draft("crm.company"))["ok"] is True
    assert reads == []


def test_the_chat_reads_the_live_version_when_the_draft_dropped_the_field(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """F3. As the store at a save: a draft can drop the field, and the live
    version still holds it, so the chat takes it back."""
    dropped = _draft("crm.company")
    dropped["objects"][0]["fields"].pop()
    reads = _chat_world(monkeypatch, dropped, live=_old_app())
    assert _chat("studio_validate", _old_app())["ok"] is True
    assert reads[-1] == f"/studio/packages/{_PKG}/versions/1"
    _chat_world(monkeypatch, dropped, live=_draft("crm.company"))
    assert _chat("studio_validate", _old_app())["ok"] is False


def test_the_chat_plans_an_app_with_a_stored_target(monkeypatch: pytest.MonkeyPatch) -> None:
    """F3. The plan card shows, and an approval writes the plan record that
    ``studio_publish`` reads. The record keys on the hash of the manifest."""
    from acb_skills import ask_tools
    from acb_skills import studio_tools as st

    _chat_world(monkeypatch, _old_app())
    kept: list[Any] = []

    async def confirm(*_a: Any, **_kw: Any) -> bool:
        return True

    async def record(doc: Any, **_g16b: Any) -> bool:  # G16b: pid, files, custom
        kept.append(doc)
        return True

    async def clear() -> bool:
        return False

    monkeypatch.setattr(ask_tools, "request_confirmation", confirm)
    monkeypatch.setattr(st, "_record_plan", record)
    monkeypatch.setattr(st, "_chat_must_ask", clear)
    out = _chat("studio_plan", _old_app())
    assert out["ok"] is True and out["decision"] == "approved", out
    assert len(kept) == 1 and studio_manifest.held_targets(kept[0]) == {
        ("visit", "customer", _OLD)}
    _chat_world(monkeypatch, _draft("crm.company"))
    assert _chat("studio_plan", _old_app())["ok"] is False and len(kept) == 1


def test_the_held_save_preflight_reads_the_live_version_too(
        monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_skills import studio_tools as st

    dropped = _draft("crm.company")
    dropped["objects"][0]["fields"].pop()
    _chat_world(monkeypatch, dropped, live=_old_app())
    package = {"id": _PKG, "manifest": dropped, "live_version": 1}
    asked = studio_manifest.held_targets(_old_app())
    held = asyncio.run(st._package_held(_PKG, package, asked))
    assert held == asked
    assert asyncio.run(st._structure_problem(_old_app(), held=held)) is None
    assert asyncio.run(st._structure_problem(_old_app(), held=frozenset())) is not None


# The store: the held rule of a save and of the sync, with fakes (F4).


class _SaveDb:
    """Answers the UPDATE of ``update_manifest`` with the row that it wrote."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> Any:
        self.calls.append(str(stmt).split()[0])
        p = dict(params or {})
        row = (p.get("id", PID), "visits-00000000", p.get("name", "x"), p.get("desc", ""),
               "ana@x.test", "private", "draft", p.get("manifest", "{}"), None, None, None,
               None, None)
        return SimpleNamespace(first=lambda: row)


def _stored(monkeypatch: pytest.MonkeyPatch, draft: dict[str, Any],
            live: dict[str, Any] | None = None) -> list[int]:
    from datetime import UTC, datetime

    from gateway.studio import packages_store

    versions: list[int] = []
    now = datetime.now(UTC)

    async def get_package(db: Any, m: str, pid: str, *, for_update: bool = False) -> Any:
        return packages_store.Package(
            id=pid, slug="visits-00000000", name="Visits", description="", owner_email=m,
            visibility="private", status="draft", manifest=draft,
            live_version=1 if live is not None else None, created_at=now, updated_at=now)

    async def get_version(db: Any, m: str, pid: str, version: int) -> Any:
        versions.append(version)
        return packages_store.PackageVersion(
            package_id=pid, version=version, manifest=live, bundle_sha256="", release_notes="",
            published_by=m, published_at=now, review_status="none")

    monkeypatch.setattr(packages_store, "get_package", get_package)
    monkeypatch.setattr(packages_store, "get_version", get_version)
    return versions


def _save(doc: dict[str, Any]) -> Any:
    from gateway.studio import packages_store

    db = _SaveDb()
    got = asyncio.run(packages_store.update_manifest(db, "ana@x.test", PID, doc,
                                                       author=packages_store.NO_HISTORY))
    return got, db.calls


def test_a_save_keeps_a_target_that_the_stored_draft_holds(
        monkeypatch: pytest.MonkeyPatch) -> None:
    versions = _stored(monkeypatch, _old_app(), live=_old_app())
    got, calls = _save(_old_app())
    assert got is not None and calls == ["UPDATE"]
    assert versions == []  # the draft holds each target, so no version read


def test_a_save_refuses_a_new_or_changed_old_target(monkeypatch: pytest.MonkeyPatch) -> None:
    """F4. The held side comes from the stored rows only. The manifest under
    save never decides that a target is held."""
    from gateway.studio import packages_store

    for stored, doc, path in (
            (_old_app(), _old_app({"key": "other", "type": "relation", "to": _OLD}),
             "$.objects[0].fields[2].to"),
            (_old_app(), _old_app(to="crm.widget"), "$.objects[0].fields[1].to"),
            (_draft("crm.company"), _old_app(), "$.objects[0].fields[1].to")):
        _stored(monkeypatch, stored, live=_draft("crm.company"))
        with pytest.raises(packages_store.PackageStoreError) as exc:
            _save(doc)
        assert exc.value.paths == [path]


def test_a_save_takes_a_target_that_only_the_live_version_holds(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """F4. The draft dropped the field, and the live version still holds it."""
    dropped = _draft("crm.company")
    dropped["objects"][0]["fields"].pop()
    versions = _stored(monkeypatch, dropped, live=_old_app())
    got, _calls = _save(_old_app())
    assert got is not None and versions == [1]


def test_the_sync_reads_the_held_target_of_the_stored_object() -> None:
    """F4. ``_plan_sync`` gives the stored `to` of each field to the parse of
    the entry. A field that keeps it plans no problem. A new field with the
    same `to` and a changed `to` are refused."""
    stored = dataclasses.replace(_obj("visit", [{"key": "title", "type": "text"}]), fields=(
        sf.stored_field("title", "text", {}, False),
        sf.stored_field("customer", "relation", {"to": _OLD}, False)))
    entry = _old_app()["objects"][0]
    _items, problems = asyncio.run(store._plan_sync(None, [stored], [entry]))
    assert problems == []
    for bad in (_old_app({"key": "other", "type": "relation", "to": _OLD}),
                _old_app(to="crm.widget")):
        _items, problems = asyncio.run(store._plan_sync(None, [stored], [bad["objects"][0]]))
        assert [p.kind for p in problems] == [store.FIELD_REFUSED]
    # A new object holds no held target.
    _items, problems = asyncio.run(store._plan_sync(None, [], [entry]))
    assert [p.kind for p in problems] == [store.FIELD_REFUSED]


def test_the_field_visits_template_names_a_company() -> None:
    from acb_common import studio_templates

    doc = studio_templates.get_template("field-visits")
    assert doc is not None
    (customer,) = [f for f in doc["objects"][0]["fields"] if f["key"] == "customer"]
    assert customer["to"] == "crm.company"


# ── The flag ────────────────────────────────────────────────────────────────


def test_the_flag_needs_studio_too(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_orgs", "", raising=False)
    monkeypatch.setattr(settings, "studio_core_names_orgs", "*", raising=False)
    assert not flags.core_names_allowed(ORG)
    monkeypatch.setattr(settings, "studio_orgs", ORG, raising=False)
    assert flags.core_names_allowed(ORG)
    assert not flags.core_names_allowed(None)
    monkeypatch.setattr(settings, "studio_core_names_orgs", "", raising=False)
    assert not flags.core_names_allowed(ORG)


def test_the_flag_is_empty_by_default() -> None:
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["studio_core_names_orgs"].default == ""


# ── The door helper ``invoke._relation_names``, with the store stubbed ──────

_TASK_FIELDS = [{"key": "title", "type": "text"},
                {"key": "team", "type": "relation", "to": "team"},
                {"key": "company", "type": "relation", "to": "crm.company"},
                {"key": "buyer", "type": "relation", "to": "crm.account"},
                {"key": "deal", "type": "relation", "to": "crm.deal"},
                {"key": "owner", "type": "relation", "to": "person"}]
_READS_TEAM = {"actions": [{"id": "see", "uses": "object:team.get"}]}


class _Db:
    @contextlib.asynccontextmanager
    async def begin_nested(self) -> Any:
        yield self


def _obj(name: str, raw: list[dict[str, Any]]) -> Any:
    return store.StudioObject(id=OID, package_id=PID, name=name, label=None, created_by="",
                              created_at=None, updated_at=None,  # type: ignore[arg-type]
                              fields=tuple(_fields(raw)))


def _rec(data: dict[str, Any]) -> Any:
    return store.Record(id=OID, object_id=OID, data=data, created_by="", updated_by="",
                        created_at=None, updated_at=None)  # type: ignore[arg-type]


def _stub_store(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, list[str]]]:
    calls: list[tuple[str, list[str]]] = []

    async def by_name(db: Any, name: str, *, package_id: str) -> Any:
        return dataclasses.replace(_obj(name, [{"key": "name", "type": "text"}]), id=name)

    async def read(db: Any, object_id: str, ids: Any, **kw: Any) -> dict[str, str | None]:
        calls.append((object_id, list(ids)))
        return dict.fromkeys(ids, f"{object_id} title")

    monkeypatch.setattr(store, "get_object_by_name", by_name)
    monkeypatch.setattr(store, "record_titles", read)
    return calls


def _names(package: Any, records: list[Any], core: Any = None,
           fields: list[dict[str, Any]] | None = None) -> Any:
    return asyncio.run(invoke._relation_names(_Db(), package, _obj("task", fields or _TASK_FIELDS),
                                              records, Viewer("a@x.test"), core=core))


def test_flag_off_the_names_are_the_names_of_rel_r1(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_store(monkeypatch)
    rec = _rec({"team": {"id": T1}, "company": {"id": C1}, "deal": {"id": C2}})
    got = _names(SimpleNamespace(id=PID, manifest=_READS_TEAM), [rec])
    assert got == {T1: "team title"}
    assert calls == [("team", [T1])]


def test_flag_on_the_crm_ids_wait_with_none_and_run_no_read_here(
        monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_store(monkeypatch)
    core = invoke._CorePending()
    rec = _rec({"team": {"id": T1}, "company": {"id": C1}, "buyer": {"id": C2},
                "deal": {"id": "not-a-uuid"}, "owner": {"id": "someone"}})
    before = time.monotonic()
    got = _names(SimpleNamespace(id=PID, manifest=_READS_TEAM), [rec], core=core)
    assert got == {T1: "team title", C1: None, C2: None, "not-a-uuid": None, "someone": None}
    # crm.account reads as a company. REL-R4c-1: the bare `person` (no declared
    # object) waits too, with the ref kind `person` of the People source.
    assert core.cells == [("company", C1), ("company", C2), ("deal", "not-a-uuid"),
                          ("person", "someone")]
    assert calls == [("team", [T1])]
    assert before + invoke.RELATION_NAMES_BUDGET_S - 1 < core.deadline


def test_flag_on_with_only_core_fields_names_is_present(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_store(monkeypatch)
    fields = [{"key": "title", "type": "text"}, {"key": "company", "type": "relation",
                                                  "to": "crm.company"}]
    core = invoke._CorePending()
    got = _names(SimpleNamespace(id=PID, manifest={}), [_rec({"company": {"id": C1}})],
                 core=core, fields=fields)
    assert got == {C1: None} and core.cells == [("company", C1)]
    # Flag off: no relation of the same app, so no names key at all, as before.
    assert _names(SimpleNamespace(id=PID, manifest={}), [_rec({"company": {"id": C1}})],
                  fields=fields) is None


def test_a_bare_core_name_that_is_a_declared_object_keeps_its_rel_r1_read(
        monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_store(monkeypatch)
    fields = [{"key": "title", "type": "text"}, {"key": "owner", "type": "relation",
                                                  "to": "person"}]
    rec = _rec({"owner": {"id": T1}})
    declared = {"objects": [{"name": "person", "fields": []}],
                "actions": [{"id": "see", "uses": "object:person.get"}]}
    got = _names(SimpleNamespace(id=PID, manifest=declared), [rec], fields=fields,
                 core=invoke._CorePending())
    assert got == {T1: "person title"} and calls == [("person", [T1])]
    # Flag on: the same field in an app with no object `person` is the core
    # target of REL-R4c-1. It waits for the People reader, and no read of the
    # same app runs, also when an action names `object:person.get`.
    calls.clear()
    plain = {"actions": [{"id": "see", "uses": "object:person.get"}]}
    core = invoke._CorePending()
    assert _names(SimpleNamespace(id=PID, manifest=plain), [rec], fields=fields,
                  core=core) == {T1: None}
    assert core.cells == [("person", T1)] and calls == []


def _main_relation_ids(fields: Any, records: Any) -> list[tuple[str, str]] | None:
    """``invoke._relation_ids`` as main held it before REL-R4a (REL-R1), copied
    on purpose: the flag-off answer must equal it."""
    targets = [f for f in fields if f.type == "relation" and f.lines is None
               and isinstance(f.to, str) and "." not in f.to]
    if not targets:
        return None
    found: dict[tuple[str, str], None] = {}
    for rec in records:
        for f in targets:
            raw = rec.data.get(f.key)
            for one in (raw if isinstance(raw, list) else [raw]):
                rid = one.get("id") if isinstance(one, dict) else None
                if isinstance(rid, str):
                    found.setdefault((str(f.to), rid), None)
    return list(found)


@pytest.mark.parametrize("to", ["person", "task", "project", "visit", "team", "crm.company",
                                "crm.account", "crm.product", "hr.employee"])
@pytest.mark.parametrize("declared", [set(), {"person", "task", "project", "visit"}])
def test_flag_off_the_cells_equal_main(to: str, declared: set[str]) -> None:
    """With the flag off, each relation gives the pairs of main, also a bare
    core name that is no declared object (main gave it a null entry)."""
    # The store reader: a stored `hr.employee` is from before the closed list.
    fields = [sf.stored_field("title", "text", {}, False),
              sf.stored_field("link", "relation", {"to": to}, False),
              sf.stored_field("many", "relation", {"to": to, "many": True}, False)]
    records = [_rec({"link": {"id": T1}, "many": [{"id": C1}, {"id": T1}]}),
               _rec({"link": {"id": C2}})]
    assert invoke._relation_ids(fields, records, objects=declared) == \
        _main_relation_ids(fields, records)


def test_flag_off_a_bare_core_name_with_no_object_answers_null_as_main(
        monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_store(monkeypatch)
    fields = [{"key": "title", "type": "text"}, {"key": "owner", "type": "relation",
                                                  "to": "person"}]
    got = _names(SimpleNamespace(id=PID, manifest={}), [_rec({"owner": {"id": T1}})],
                 fields=fields)
    assert got == {T1: None} and calls == []


def test_the_core_ids_and_the_same_app_ids_share_one_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_store(monkeypatch)
    teams = [f"00000000-0000-0000-0000-{i:012d}" for i in range(150)]
    firms = [f"00000000-0000-0000-0001-{i:012d}" for i in range(150)]
    records = [_rec({"team": {"id": t}, "company": {"id": c}})
               for t, c in zip(teams, firms, strict=True)]
    core = invoke._CorePending()
    got = _names(SimpleNamespace(id=PID, manifest=_READS_TEAM), records, core=core)
    assert len(got) == 300
    assert calls == [("team", teams[:100])]
    assert core.cells == [("company", c) for c in firms[:100]]
    assert all(got[i] is None for i in [*teams[100:], *firms])


def test_a_viewer_reads_to_from_the_installed_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_store(monkeypatch)
    task = {"name": "task", "fields": [f for f in _TASK_FIELDS if f["key"] != "deal"]}
    app = package_viewer.InstalledApp(id=PID, version=1, manifest={"objects": [task]})
    core = invoke._CorePending()
    rec = app.project_record("task", _rec({"company": {"id": C1}, "deal": {"id": C2}}))
    got = _names(app, [rec], core=core)
    # The installed version declares no `deal`, so its id is neither read nor named.
    assert got == {C1: None} and core.cells == [("company", C1)]


def test_a_run_with_no_viewer_collects_no_core_id(monkeypatch: pytest.MonkeyPatch) -> None:
    async def by_name(db: Any, name: str, *, package_id: str) -> Any:
        return _obj(name, _TASK_FIELDS)

    async def get_record(db: Any, oid: str, rid: str, **kw: Any) -> Any:
        return _rec({"company": {"id": C1}})

    monkeypatch.setattr(store, "get_object_by_name", by_name)
    monkeypatch.setattr(store, "get_record", get_record)
    out = invoke._Outcome(action="peek", core_names=True)
    ref = invoke.parse_uses("object:task.get")
    raw = json.dumps({"id": C1}).encode("utf-8")
    asyncio.run(invoke._run_object_get(_Db(), SimpleNamespace(id=PID, manifest={}), ref, raw, out,
                                       Viewer("a@x.test"), names=False))
    assert out.names is None and out.core_pending is None


# ── The core read ``invoke._core_names``, with the CRM reader stubbed ───────


def _user(*perms: str, **kw: Any) -> UserContext:
    return UserContext(email="m@x.test", role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(list(perms)), **kw)


def _out(cells: list[tuple[str, str]], left: float = 5.0) -> Any:
    names = dict.fromkeys(rid for _, rid in cells)
    return invoke._Outcome(action="find", names=names, core_pending=invoke._CorePending(
        cells=list(cells), deadline=time.monotonic() + left))


def _hit(kind: str, rid: str, title: str) -> Any:
    return sources.Hit(app="crm", kind=kind, id=rid, title=title, hint="", href="")


def _stub_crm(monkeypatch: pytest.MonkeyPatch, answer: Any) -> list[tuple[Any, list[str]]]:
    calls: list[tuple[Any, list[str]]] = []

    async def open_refs(self: Any, user: Any, refs: list[str]) -> Any:
        calls.append((user, list(refs)))
        return await answer(refs) if inspect.iscoroutinefunction(answer) else answer(refs)

    monkeypatch.setattr(sources.Source, "open_refs", open_refs)
    return calls


def test_the_crm_titles_fill_names_in_one_read(monkeypatch: pytest.MonkeyPatch) -> None:
    upper, bare = C1.upper(), C2.replace("-", "")
    calls = _stub_crm(monkeypatch, lambda refs: [_hit("company", C1, "Bitnib"),
                                                 _hit("deal", C2, "Neuropeak order")])
    out = _out([("company", upper), ("deal", bare), ("lead", "no-uuid"), ("company", C1)])
    user = _user("feature:crm")
    asyncio.run(invoke._core_names(user, out))
    assert out.names == {upper: "Bitnib", bare: "Neuropeak order", "no-uuid": None,
                         C1: "Bitnib"}
    # One call, as the caller, with the canonical refs and no id that is no UUID.
    assert calls == [(user, [f"company:{C1}", f"deal:{C2}"])]
    assert out.core_pending is None


def test_an_id_with_no_hit_keeps_none(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_crm(monkeypatch, lambda refs: [])
    out = _out([("company", C1)])
    asyncio.run(invoke._core_names(_user("feature:crm"), out))
    assert out.names == {C1: None}


def test_only_ids_that_are_no_uuid_run_no_read(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_crm(monkeypatch, lambda refs: [])
    out = _out([("company", "x"), ("deal", "")])
    asyncio.run(invoke._core_names(_user("feature:crm"), out))
    assert out.names == {"x": None, "": None} and calls == []


def test_a_sandbox_caller_runs_no_read(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_crm(monkeypatch, lambda refs: [_hit("company", C1, "Bitnib")])
    sandbox = SandboxScope(run_id="r", thread_id="t", phase="run")
    out = _out([("company", C1)])
    asyncio.run(invoke._core_names(_user("feature:crm", sandbox=sandbox), out))
    assert out.names == {C1: None} and calls == []


def test_a_spent_budget_runs_no_read(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_crm(monkeypatch, lambda refs: [_hit("company", C1, "Bitnib")])
    out = _out([("company", C1)], left=-1.0)
    asyncio.run(invoke._core_names(_user("feature:crm"), out))
    assert out.names == {C1: None} and calls == []


def test_a_slow_crm_read_stops_at_the_budget_and_gives_none(monkeypatch: pytest.MonkeyPatch) -> None:
    async def slow(refs: list[str]) -> Any:
        await asyncio.sleep(5)
        return [_hit("company", C1, "late")]

    _stub_crm(monkeypatch, slow)
    out = _out([("company", C1)], left=0.05)
    started = time.monotonic()
    asyncio.run(invoke._core_names(_user("feature:crm"), out))
    assert out.names == {C1: None} and time.monotonic() - started < 2


@pytest.mark.parametrize("failure", [
    HTTPException(status_code=403, detail="no"),
    DBAPIError("SELECT", {}, Exception("connection lost")),
    TimeoutError(),
], ids=["http", "dbapi", "timeout"])
def test_a_failed_crm_read_gives_none(monkeypatch: pytest.MonkeyPatch, failure: Exception) -> None:
    def fail(refs: list[str]) -> Any:
        raise failure

    _stub_crm(monkeypatch, fail)
    out = _out([("company", C1)])
    asyncio.run(invoke._core_names(_user("feature:crm"), out))
    assert out.names == {C1: None}


@pytest.mark.parametrize("failure", [
    ProgrammingError("SELECT", {}, Exception("syntax error")),
    TypeError("a fault of the code"),
    asyncio.CancelledError(),
], ids=["programming", "type", "cancel"])
def test_a_cancel_and_a_programming_error_are_not_swallowed(
        monkeypatch: pytest.MonkeyPatch, failure: BaseException) -> None:
    def fail(refs: list[str]) -> Any:
        raise failure

    _stub_crm(monkeypatch, fail)
    with pytest.raises(type(failure)):
        asyncio.run(invoke._core_names(_user("feature:crm"), _out([("company", C1)])))


# ── The chunks of the CRM read (repair round 1, finding 1) ─────────────────


def _ids(n: int, block: int = 2) -> list[str]:
    return [f"00000000-0000-0000-{block:04d}-{i:012d}" for i in range(n)]


def _capped_reader(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, list[str]]]:
    """``records.open_records`` that gives at most ``MAX_PAGE_SIZE`` rows of
    each kind, as the real one does (one page of the list contract)."""
    from gateway.routes.crm import core, records

    ran: list[dict[str, list[str]]] = []

    async def open_records(user: Any, ids: Any) -> Any:
        ran.append({k: list(v) for k, v in ids.items()})
        return [(kind, {"id": rid, "name": f"Firm {rid[-6:]}"})
                for kind, mine in ids.items() for rid in mine[:core.MAX_PAGE_SIZE]]

    monkeypatch.setattr(records, "open_records", open_records)
    return ran


def test_the_chunk_is_the_page_cap_of_the_crm() -> None:
    from gateway.routes.crm import core

    assert invoke.CORE_NAMES_CHUNK == core.MAX_PAGE_SIZE


@pytest.mark.parametrize("count", [101, 200, 250])
def test_each_id_of_one_kind_past_the_page_cap_gets_its_name(
        monkeypatch: pytest.MonkeyPatch, count: int) -> None:
    """The CRM reader gives at most 100 rows of each kind in one call. The
    door asks in chunks, so each id gets its name. 250 is past the cap of the
    door (200), so this calls ``_core_names`` with the cells straight."""
    ran = _capped_reader(monkeypatch)
    _crm_on(monkeypatch)
    ids = _ids(count)
    out = _out([("company", rid) for rid in ids])
    asyncio.run(invoke._core_names(_user(*CRM_RIGHTS), out))
    assert out.names == {rid: f"Firm {rid[-6:]}" for rid in ids}
    assert [len(r["company"]) for r in ran] == [100] * (count // 100) + (
        [count % 100] if count % 100 else [])


def test_the_chunks_keep_at_most_the_cap_of_each_kind_and_mix_the_kinds() -> None:
    firms = [f"company:{rid}" for rid in _ids(150)]
    deals = [f"deal:{rid}" for rid in _ids(60, block=3)]
    chunks = invoke._core_chunks([*firms, *deals])
    assert chunks == [[*firms[:100], *deals], firms[100:]]
    assert invoke._core_chunks([]) == []
    assert invoke._core_chunks(deals) == [deals]


def test_a_chunk_that_fails_gives_null_for_its_ids_only(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = _ids(150)
    asked: list[int] = []

    def answer(refs: list[str]) -> Any:
        asked.append(len(refs))
        if len(asked) == 1:
            raise DBAPIError("SELECT", {}, Exception("connection lost"))
        return [_hit("company", r.partition(":")[2], "Firm") for r in refs]

    _stub_crm(monkeypatch, answer)
    out = _out([("company", rid) for rid in ids])
    asyncio.run(invoke._core_names(_user("feature:crm"), out))
    assert asked == [100, 50]
    assert out.names == {**dict.fromkeys(ids[:100]), **dict.fromkeys(ids[100:], "Firm")}


def test_a_timeout_in_a_later_chunk_keeps_the_names_of_the_first(
        monkeypatch: pytest.MonkeyPatch) -> None:
    ids = _ids(150)
    asked: list[int] = []

    async def answer(refs: list[str]) -> Any:
        asked.append(len(refs))
        if len(asked) == 2:
            await asyncio.sleep(5)
        return [_hit("company", r.partition(":")[2], "Firm") for r in refs]

    _stub_crm(monkeypatch, answer)
    out = _out([("company", rid) for rid in ids], left=0.5)
    started = time.monotonic()
    asyncio.run(invoke._core_names(_user("feature:crm"), out))
    assert time.monotonic() - started < 3 and asked == [100, 50]
    assert out.names == {**dict.fromkeys(ids[:100], "Firm"), **dict.fromkeys(ids[100:])}


#: The CRM rights of a member that the access rule always lets in.
CRM_RIGHTS = ("feature:crm", "admin:access:manage")


# ── The real open reader of the CRM: each gate refuses before any record read ──


def _no_record_read(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """The CRM reads that ran. Each gate below must stop before them."""
    from gateway.routes.crm import records

    ran: list[Any] = []

    async def open_records(user: Any, ids: Any) -> Any:
        ran.append(ids)
        return [("company", {"id": C1, "name": "Bitnib"})]

    monkeypatch.setattr(records, "open_records", open_records)
    return ran


def _crm_on(monkeypatch: pytest.MonkeyPatch, on: bool = True) -> None:
    from gateway.routes.crm import flags as crm_flags

    monkeypatch.setattr(crm_flags, "crm_org_allowed", lambda org: on)


def test_the_real_reader_names_a_record_for_a_member_with_the_crm(
        monkeypatch: pytest.MonkeyPatch) -> None:
    ran = _no_record_read(monkeypatch)
    _crm_on(monkeypatch)
    out = _out([("company", C1)])
    asyncio.run(invoke._core_names(_user("feature:crm", "admin:access:manage"), out))
    assert out.names == {C1: "Bitnib"} and len(ran) == 1


@pytest.mark.parametrize("case", ["no_feature", "kill_switch", "groups", "agent"])
def test_each_crm_gate_gives_none_and_runs_no_record_read(
        monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    from gateway.routes.crm import access

    ran = _no_record_read(monkeypatch)
    _crm_on(monkeypatch, on=case != "kill_switch")
    user = _user("feature:crm", "admin:access:manage")
    if case == "no_feature":
        user = _user("feature:studio")
    elif case == "groups":
        user = _user("feature:crm")

        async def refuse(u: Any) -> None:
            raise HTTPException(status_code=403, detail="Forbidden")

        monkeypatch.setattr(access, "require_crm_access", refuse)
    elif case == "agent":
        # An outside MCP agent whose scopes do not open the CRM.
        user = dataclasses.replace(user, agent=AgentScope(connection_id="c1",
                                                          scopes=("projects:read",)))
    out = _out([("company", C1)])
    asyncio.run(invoke._core_names(user, out))
    assert out.names == {C1: None} and ran == []


# ── The place of the read in the door (source fences) ───────────────────────


def test_the_door_reads_the_core_names_after_its_session_closes() -> None:
    """``_core_names`` has one call, in ``_after_session``, and
    ``_run_executor`` calls that after the block of the session. So the door
    never holds two pool connections."""
    src = inspect.getsource(invoke)
    assert src.count("await _core_names(") == 1
    assert "await _core_names(user, out)" in inspect.getsource(invoke._after_session)
    lines = inspect.getsource(invoke._run_executor).splitlines()
    (session,) = [i for i, ln in enumerate(lines) if "async with _tenant_session() as db:" in ln]
    (after,) = [i for i, ln in enumerate(lines) if "await _after_session(" in ln]

    def indent(i: int) -> int:
        return len(lines[i]) - len(lines[i].lstrip())

    # The call sits at the indent of the `async with`, after it: outside its block.
    assert session < after and indent(after) == indent(session)
    assert "_collects_core_names(mode, org)" in "\n".join(lines)
    assert "core_names_allowed(org)" in inspect.getsource(invoke._collects_core_names)


def test_no_write_path_reads_the_crm() -> None:
    """A write of a core id that the writer cannot read behaves as a write of
    a missing id: no write path asks the CRM whether the id exists."""
    for fn in (invoke._run_object_write, invoke._do_object_write, invoke._run_spend,
               invoke._run_ask, invoke._run_preview_write):
        assert "open_refs" not in inspect.getsource(fn) and "_core_names" not in inspect.getsource(fn)
    assert "retrieval" not in inspect.getsource(store)


def test_a_field_key_that_is_no_string_gets_a_field_error_not_a_type_error():
    """The held lookup of the store guard must not meet an unhashable key.
    A list or a dict as a key gives the FieldError of the parse, as before."""
    for key in (["a"], {"a": 1}):
        with pytest.raises(sf.FieldError):
            store._check_fields([{"key": key, "type": "text"}], {"a": "crm.organization"})


# ── REL-R4c-1: the names of a task and a person ────────────────────────────

P1 = "00000000-0000-0000-0000-0000000000e1"
J1 = "00000000-0000-0000-0000-0000000000e2"
_CORE_FIELDS = [{"key": "title", "type": "text"},
                {"key": "company", "type": "relation", "to": "crm.company"},
                {"key": "job", "type": "relation", "to": "task"},
                {"key": "who", "type": "relation", "to": "person"},
                {"key": "home", "type": "relation", "to": "project"}]


def test_each_core_name_source_opens_its_ref_kind() -> None:
    """The twin of ``test_each_crm_target_is_a_ref_kind_of_the_crm_source`` for
    each core target that the door names. A ref kind that its source does not
    open gives no hit, and the id would stay null with no error."""
    for target, (key, kind) in invoke.CORE_NAME_SOURCES.items():
        assert kind in invoke._core_source(key).kinds, target
    assert invoke.CORE_NAME_SOURCES["task"] == ("tasks", "task")
    assert sources.REGISTRY["tasks"].kinds == ("task",)
    assert invoke.CORE_NAME_SOURCES["person"] == ("people", "person")
    assert sources.REGISTRY["people"].kinds == ("person",)
    # REL-R4c-2: each core target is named, a project by its own reader.
    assert invoke.CORE_NAME_SOURCES["project"] == ("projects", "project")
    assert invoke._core_source("projects") is sources.PROJECTS_OPEN
    assert set(invoke.CORE_NAME_SOURCES) == set(sf.CORE_RELATION_TARGETS)
    for key in ("crm", "tasks", "people"):
        assert invoke._core_source(key) is sources.REGISTRY[key]


def test_no_registry_source_opens_a_project() -> None:
    """REL-R4c-2. The project reader is held out of ``REGISTRY``. The
    knowledge graph and company retrieval walk each source of ``REGISTRY``,
    and ``kb_links`` holds ``project`` ends. A ``project`` kind there would
    show those links (WS-61), so the graph and the search stay as they are."""
    from acb_auth import agent_oauth

    assert all("project" not in s.kinds for s in sources.REGISTRY.values())
    assert all(s is not sources.PROJECTS_OPEN for s in sources.REGISTRY.values())
    assert "projects" not in sources.REGISTRY
    # The key is the search app that `projects:read` opens, so an outside
    # agent reads a project name only with that scope. The feature is Projects.
    opener = sources.PROJECTS_OPEN
    assert opener.key == agent_oauth.SEARCH_TASKS_APP == "tasks"
    assert opener.feature == "projects" and opener.kinds == ("project",)
    assert opener.searched is False and opener.gate is None


def test_two_core_targets_never_share_a_ref_kind() -> None:
    """A second target with the same ref kind would overwrite the first in
    ``_CORE_SOURCE_OF_KIND``, and its ids would go to the wrong source."""
    kinds = [kind for _, kind in invoke.CORE_NAME_SOURCES.values()]
    assert len(kinds) == len(set(kinds)) == len(invoke._CORE_SOURCE_OF_KIND)
    with pytest.raises(ValueError, match="project"):
        invoke._sources_of_kinds({"task": ("tasks", "task"), "project": ("projects", "task")})
    assert dict(invoke._sources_of_kinds({"project": ("projects", "project")})) == {
        "project": "projects"}


def test_the_chunk_is_below_the_cap_of_the_task_reader() -> None:
    from gateway.routes.projects import search

    assert invoke.CORE_NAMES_CHUNK <= search.MAX_OPEN


def test_flag_on_each_core_kind_waits_with_the_ref_kind_of_its_source(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """The ref kind comes from the core target, never from the text of ``to``:
    ``"task".partition(".")[2]`` is ``""``, and a ref ``:<id>`` names nothing."""
    calls = _stub_store(monkeypatch)
    core = invoke._CorePending()
    rec = _rec({"company": {"id": C1}, "job": {"id": J1}, "who": {"id": P1},
                "home": {"id": T1}})
    got = _names(SimpleNamespace(id=PID, manifest={}), [rec], core=core, fields=_CORE_FIELDS)
    # REL-R4c-2: a bare `project` that is no declared object waits too.
    assert core.cells == [("company", C1), ("task", J1), ("person", P1), ("project", T1)]
    assert all(kind for kind, _ in core.cells)
    # No read of the same app runs.
    assert got == {C1: None, J1: None, P1: None, T1: None} and calls == []


def test_a_declared_project_keeps_the_rel_r1_read(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_store(monkeypatch)
    fields = [{"key": "title", "type": "text"},
              {"key": "home", "type": "relation", "to": "project"}]
    declared = {"objects": [{"name": "project", "fields": []}],
                "actions": [{"id": "see", "uses": "object:project.get"}]}
    core = invoke._CorePending()
    got = _names(SimpleNamespace(id=PID, manifest=declared), [_rec({"home": {"id": T1}})],
                 core=core, fields=fields)
    assert got == {T1: "project title"} and calls == [("project", [T1])] and core.cells == []


def test_a_declared_task_keeps_the_rel_r1_read(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_store(monkeypatch)
    fields = [{"key": "title", "type": "text"}, {"key": "job", "type": "relation", "to": "task"}]
    declared = {"objects": [{"name": "task", "fields": []}],
                "actions": [{"id": "see", "uses": "object:task.get"}]}
    core = invoke._CorePending()
    got = _names(SimpleNamespace(id=PID, manifest=declared), [_rec({"job": {"id": J1}})],
                 core=core, fields=fields)
    assert got == {J1: "task title"} and calls == [("task", [J1])] and core.cells == []


def test_a_viewer_decides_a_bare_name_by_the_installed_objects(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """The installed version declares `person`, so `who` is the object of the
    app, and the core reader gets no id of it."""
    calls = _stub_store(monkeypatch)
    visit = {"name": "visit", "fields": [{"key": "who", "type": "relation", "to": "person"}]}
    app = package_viewer.InstalledApp(id=PID, version=1, manifest={
        "objects": [visit, {"name": "person", "fields": []}],
        "actions": [{"id": "see", "uses": "object:person.get"}]})
    core = invoke._CorePending()
    rec = app.project_record("visit", _rec({"who": {"id": P1}}))
    got = asyncio.run(invoke._relation_names(_Db(), app, _obj("visit", visit["fields"]), [rec],
                                             Viewer("a@x.test"), core=core))
    assert core.cells == [] and calls == [("person", [P1])]
    assert got == {P1: "person title"}


def _stub_sources(monkeypatch: pytest.MonkeyPatch, answer: Any = None
                  ) -> list[tuple[str, Any, list[str]]]:
    """``Source.open_refs`` of each source, as ``(source key, user, refs)``.
    The default answer gives a hit for each ref, titled by the source."""
    calls: list[tuple[str, Any, list[str]]] = []

    async def open_refs(self: Any, user: Any, refs: list[str]) -> Any:
        # REL-R4c-2: the project reader has the `Source.key` `tasks`, so the
        # stub names it by its door key.
        key = "projects" if self is sources.PROJECTS_OPEN else self.key
        calls.append((key, user, list(refs)))
        if answer is not None:
            got = answer(key, refs)
            return await got if inspect.isawaitable(got) else got
        return [_hit(r.partition(":")[0], r.partition(":")[2], f"{key} {r[-2:]}")
                for r in refs]

    monkeypatch.setattr(sources.Source, "open_refs", open_refs)
    return calls


def test_each_ref_kind_goes_to_its_own_source(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_sources(monkeypatch)
    out = _out([("company", C1), ("task", J1), ("person", P1), ("deal", C2), ("project", T1)])
    user = _user("feature:crm", "feature:projects", "feature:people")
    asyncio.run(invoke._core_names(user, out))
    assert calls == [("crm", user, [f"company:{C1}", f"deal:{C2}"]),
                     ("tasks", user, [f"task:{J1}"]),
                     ("people", user, [f"person:{P1}"]),
                     ("projects", user, [f"project:{T1}"])]
    assert out.names == {C1: "crm c1", J1: "tasks e2", P1: "people e1", C2: "crm c2",
                         T1: "projects d1"}


def test_a_project_ref_never_goes_to_the_task_source(monkeypatch: pytest.MonkeyPatch) -> None:
    """The task and the project readers share the ``Source.key`` ``tasks``. A
    task hit with the id of a project names nothing, and the reverse too."""
    calls = _stub_sources(monkeypatch, lambda key, refs: (
        [_hit("task", T1, "Wrong")] if key == "tasks" else [_hit("project", J1, "Wrong")]))
    out = _out([("task", J1), ("project", T1)])
    asyncio.run(invoke._core_names(_user(), out))
    assert out.names == {J1: None, T1: None}
    assert [(c[0], c[2]) for c in calls] == [("tasks", [f"task:{J1}"]),
                                              ("projects", [f"project:{T1}"])]


def test_a_hit_of_a_ref_that_the_source_was_not_asked_is_dropped(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """A source answers only for its own refs. A person hit from the task
    source names nothing."""
    _stub_sources(monkeypatch, lambda key, refs: (
        [_hit("person", P1, "Wrong")] if key == "tasks" else []))
    out = _out([("task", J1), ("person", P1)])
    asyncio.run(invoke._core_names(_user(), out))
    assert out.names == {J1: None, P1: None}


@pytest.mark.parametrize("failing", ["crm", "tasks", "people", "projects"])
@pytest.mark.parametrize("failure", [
    HTTPException(status_code=403, detail="no"),
    DBAPIError("SELECT", {}, Exception("connection lost")),
], ids=["http", "dbapi"])
def test_a_failed_source_keeps_the_names_of_the_other_sources(
        monkeypatch: pytest.MonkeyPatch, failing: str, failure: Exception) -> None:
    def answer(key: str, refs: list[str]) -> Any:
        if key == failing:
            raise failure
        return [_hit(r.partition(":")[0], r.partition(":")[2], key) for r in refs]

    calls = _stub_sources(monkeypatch, answer)
    out = _out([("company", C1), ("task", J1), ("person", P1), ("project", T1)])
    asyncio.run(invoke._core_names(_user(), out))
    want = {C1: "crm", J1: "tasks", P1: "people", T1: "projects"}
    want[{"crm": C1, "tasks": J1, "people": P1, "projects": T1}[failing]] = None  # type: ignore[assignment]
    assert out.names == want
    assert [c[0] for c in calls] == ["crm", "tasks", "people", "projects"]


def test_a_cancel_and_a_programming_error_in_a_later_source_are_not_swallowed(
        monkeypatch: pytest.MonkeyPatch) -> None:
    def answer(key: str, refs: list[str]) -> Any:
        if key == "people":
            raise ProgrammingError("SELECT", {}, Exception("syntax error"))
        return []

    _stub_sources(monkeypatch, answer)
    with pytest.raises(ProgrammingError):
        asyncio.run(invoke._core_names(_user(), _out([("task", J1), ("person", P1)])))


def test_the_sources_run_one_after_the_other(monkeypatch: pytest.MonkeyPatch) -> None:
    """The door never asks two sources at once, so it holds at most one pool
    connection. A ``gather`` of the sources turns this red."""
    busy: list[int] = [0]
    peak: list[int] = [0]

    async def answer(key: str, refs: list[str]) -> Any:
        busy[0] += 1
        peak[0] = max(peak[0], busy[0])
        await asyncio.sleep(0.01)
        busy[0] -= 1
        return []

    calls = _stub_sources(monkeypatch, answer)
    out = _out([("company", C1), ("task", J1), ("person", P1), ("project", T1)])
    asyncio.run(invoke._core_names(_user(), out))
    assert len(calls) == 4 and peak[0] == 1


def test_a_timeout_in_one_source_stops_the_sources_that_are_left(
        monkeypatch: pytest.MonkeyPatch) -> None:
    async def answer(key: str, refs: list[str]) -> Any:
        if key == "tasks":
            await asyncio.sleep(5)
        return [_hit(r.partition(":")[0], r.partition(":")[2], key) for r in refs]

    calls = _stub_sources(monkeypatch, answer)
    out = _out([("company", C1), ("task", J1), ("person", P1)], left=0.3)
    started = time.monotonic()
    asyncio.run(invoke._core_names(_user(), out))
    assert time.monotonic() - started < 3
    assert out.names == {C1: "crm", J1: None, P1: None}
    assert [c[0] for c in calls] == ["crm", "tasks"]


def test_each_source_is_chunked_past_the_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_sources(monkeypatch)
    tasks, people, firms = _ids(150, block=4), _ids(120, block=5), _ids(30, block=6)
    homes = _ids(130, block=7)
    cells = ([("task", t) for t in tasks] + [("person", p) for p in people]
             + [("company", c) for c in firms] + [("project", h) for h in homes])
    out = _out(cells)
    asyncio.run(invoke._core_names(_user(), out))
    assert [(c[0], len(c[2])) for c in calls] == [
        ("tasks", 100), ("people", 100), ("crm", 30), ("projects", 100),
        ("tasks", 50), ("people", 20), ("projects", 30)]
    assert all(out.names[rid] is not None for rid in [*tasks, *people, *firms, *homes])


# ── REL-R4c-1: the real open readers of a task and a person, with no database ──


def _readers(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    """The record reads of Projects and People that ran. Each gate below must
    stop before them."""
    from gateway.routes.people import directory
    from gateway.routes.projects import search

    ran: dict[str, list[Any]] = {"tasks": [], "people": [], "projects": []}

    async def open_tasks(user: Any, ids: Any) -> Any:
        ran["tasks"].append((user, list(ids)))
        return [{"id": J1, "title": "Calibrate the bench", "project_name": "Ops"}]

    async def open_people(user: Any, ids: Any) -> Any:
        ran["people"].append((user, list(ids)))
        return [{"id": P1, "name": "Meera Iyer", "preferred_name": "Meera",
                 "email": "meera@x.test", "title": "Engineer"}]

    async def open_projects(user: Any, ids: Any) -> Any:
        ran["projects"].append((user, list(ids)))
        return [{"id": T1, "name": "Ops bench"}]

    monkeypatch.setattr(search, "open_tasks", open_tasks)
    monkeypatch.setattr(directory, "open_people", open_people)
    monkeypatch.setattr(search, "open_projects", open_projects)
    return ran


def test_the_real_readers_name_a_task_and_a_person_for_a_member_with_the_features(
        monkeypatch: pytest.MonkeyPatch) -> None:
    ran = _readers(monkeypatch)
    out = _out([("task", J1), ("person", P1), ("project", T1)])
    user = _user("feature:projects", "feature:people")
    asyncio.run(invoke._core_names(user, out))
    # The person name is `preferred_name or name`, and no email reaches names.
    # REL-R4c-2: the project name is the name of the project.
    assert out.names == {J1: "Calibrate the bench", P1: "Meera", T1: "Ops bench"}
    assert ran == {"tasks": [(user, [J1])], "people": [(user, [P1])],
                   "projects": [(user, [T1])]}
    assert "meera@x.test" not in json.dumps(out.names)


@pytest.mark.parametrize("case", ["no_projects", "no_people", "agent_no_projects",
                                  "agent_projects"])
def test_each_task_and_person_gate_gives_none_and_runs_no_record_read(
        monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    ran = _readers(monkeypatch)
    user = _user("feature:projects", "feature:people")
    if case == "no_projects":
        user = _user("feature:people")
    elif case == "no_people":
        user = _user("feature:projects")
    elif case.startswith("agent"):
        # An outside MCP agent. No scope opens People, and only
        # `projects:read` opens Tasks and the project names.
        scopes = ("projects:read",) if case == "agent_projects" else ("crm:read",)
        user = dataclasses.replace(user, agent=AgentScope(connection_id="c1", scopes=scopes))
    out = _out([("task", J1), ("person", P1), ("project", T1)])
    asyncio.run(invoke._core_names(user, out))
    task_open = case in ("no_people", "agent_projects")
    assert out.names == {J1: "Calibrate the bench" if task_open else None,
                         P1: "Meera" if case == "no_projects" else None,
                         T1: "Ops bench" if task_open else None}
    assert bool(ran["tasks"]) is task_open
    assert bool(ran["projects"]) is task_open
    assert bool(ran["people"]) is (case == "no_projects")


# ── REL-R4c-2: the real project reader ``search.open_projects``, with no database ──


class _FakeSession:
    """The one session of ``open_projects``: it records each statement."""

    def __init__(self, ran: list[tuple[str, dict[str, Any]]]) -> None:
        self.ran = ran

    async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
        self.ran.append((str(stmt), dict(params)))
        return SimpleNamespace(fetchall=lambda: [SimpleNamespace(id=T1, name="Ops bench")])


def _fake_projects_db(monkeypatch: pytest.MonkeyPatch, vis: Any) -> dict[str, Any]:
    from gateway.routes.projects import search

    seen: dict[str, Any] = {"opened": 0, "ran": [], "users": []}

    @contextlib.asynccontextmanager
    async def session() -> Any:
        seen["opened"] += 1
        yield _FakeSession(seen["ran"])

    async def resolve(db: Any, user: Any) -> Any:
        seen["users"].append(user)
        return vis

    monkeypatch.setattr(search, "_tenant_session", session)
    monkeypatch.setattr(search, "resolve_visibility", resolve)
    return seen


def test_open_projects_reads_by_project_clause_as_the_caller(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """The read binds ``Visibility.project_clause`` and its params, as the
    caller, in one session at the seam. A bad id runs no statement. The ids
    are capped at ``MAX_OPEN``. No archived filter: the rule of
    ``load_visible_project``."""
    from gateway.routes.projects import search
    from gateway.routes.projects.core import Visibility

    vis = Visibility(unrestricted=False, email="m@x.test", groups=("group:ops",),
                     organization_id=ORG)
    seen = _fake_projects_db(monkeypatch, vis)
    user = _user("feature:projects")
    many = _ids(160, block=8)
    got = asyncio.run(search.open_projects(user, [T1.upper(), "not-a-uuid", None, *many, T1]))
    assert got == [{"id": T1, "name": "Ops bench"}]
    assert seen["opened"] == 1 and seen["users"] == [user]
    ((sql, params),) = seen["ran"]
    assert vis.project_clause() in sql and "archived" not in sql
    assert {k: params[k] for k in vis.params} == vis.params
    assert params["ids"] == [T1, *many][:search.MAX_OPEN]
    assert len(params["ids"]) == search.MAX_OPEN == 150
    # No UUID at all: no session and no statement.
    assert asyncio.run(search.open_projects(user, ["x", "", None])) == []
    assert seen["opened"] == 1


def test_open_projects_keeps_the_agent_narrowing_and_the_admin_rule(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """The clause of an outside agent carries the seal and the personal
    switch. The admin clause keeps the seal and the personal space of each
    other member (``_TENANT_PROJECTS_SQL``)."""
    from gateway.routes.projects import core, search
    from gateway.routes.projects.core import Visibility

    agent = AgentScope(connection_id="c1", scopes=("projects:read",), include_personal=False)
    for vis in (Visibility(unrestricted=True, email="m@x.test", groups=(), organization_id=ORG),
                Visibility(unrestricted=False, email="m@x.test", groups=(),
                           organization_id=ORG, agent=agent)):
        seen = _fake_projects_db(monkeypatch, vis)
        asyncio.run(search.open_projects(_user("feature:projects"), [T1]))
        ((sql, _params),) = seen["ran"]
        assert "sealed_at IS NULL" in sql and "personal_owner" in sql
        assert (core._AGENT_NOT_PERSONAL_SQL in sql) is (vis.agent is not None)
        assert ":vis_org" in sql


def test_the_project_reader_checks_the_feature_before_any_read(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """``_projects_opened`` checks ``feature:projects`` itself, so a caller
    that skips ``Source.reaches`` still gets nothing."""
    ran = _readers(monkeypatch)
    refs = [f"project:{T1}"]
    assert asyncio.run(sources._projects_opened(_user("feature:people"), refs)) == []
    assert ran["projects"] == []
    hits = asyncio.run(sources._projects_opened(_user("feature:projects"), refs))
    assert [(h.kind, h.id, h.title) for h in hits] == [("project", T1, "Ops bench")]
    # A ref of another kind or with no UUID reads nothing.
    assert asyncio.run(sources._projects_opened(
        _user("feature:projects"), [f"task:{J1}", "project:nope"])) == []
    assert len(ran["projects"]) == 1
