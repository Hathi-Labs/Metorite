"""STU-MCP S3h (``ai_studio.md`` §6.9, task 6531): who asks for a safe change, and its words.

``test_studio_field_edits_r8.py`` proves the rows on a real database. This file needs none.
"""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common.studio_fields import parse_field_spec
from acb_skills import studio_tools
from gateway.package_host.viewer import InstalledApp
from gateway.routes.workflows import record_write
from gateway.studio import objects_store

_GATEWAY = Path(__file__).resolve().parents[2] / "apps/services/gateway/gateway"
_CALLS = {"sync_objects", "data_changes"}


def test_only_the_publish_path_sends_edits() -> None:
    """A system package never sends it: after a roll back of the code, an older release would
    refuse the longer options, and the CRM would answer 503. Mutation: send ``edits`` in
    ``packages_store._sync_system``. This turns red."""
    sites, callers = set(), set()
    for path in sorted(_GATEWAY.rglob("*.py")):
        if not any(c in (src := path.read_text(encoding="utf-8")) for c in _CALLS):
            continue
        for fn in ast.walk(ast.parse(src)):
            if not isinstance(fn, ast.AsyncFunctionDef):
                continue
            for node in ast.walk(fn):
                name = getattr(node.func, "attr", getattr(node.func, "id", None)) if isinstance(
                    node, ast.Call) else None
                if name in _CALLS:
                    callers.add((path.name, fn.name))
                    if any(k.arg == "edits" for k in node.keywords):
                        sites.add((path.name, fn.name))
    assert sites == {("packages.py", "_land"), ("packages.py", "_with_move"),
                     ("packages.py", "_replace_changes")}
    # The walk reads the other callers too: a system package, and a restore.
    assert {name for name, _ in callers} == {"packages.py", "packages_store.py", "backups.py"}


def _spec(**kw: Any) -> Any:
    return parse_field_spec({"key": "status", "type": "select", "options": ["new", "done"], **kw})


@pytest.mark.parametrize("change, parts", [
    ({"label": "Stage"}, ["label"]), ({"options": ["x", "done", "new"]}, ["options"]),
    ({"options": ["done", "new"]}, ["options"]), ({}, []),
    ({"options": ["new"]}, []), ({"required": True}, []), ({"label": "Stage", "options": ["new"]}, []),
    ({"type": "multiSelect"}, [])])
def test_what_is_safe(change: dict[str, Any], parts: list[str]) -> None:
    assert objects_store.safe_edit(_spec(), _spec(**change)) == parts


async def test_the_card_of_a_workflow_shows_the_installed_label(monkeypatch) -> None:
    """Mutation: drop ``relabel`` in ``card_detail`` or in ``_value_lines``. This turns red."""
    def obj(name: str, *fields: dict[str, Any]) -> Any:
        return objects_store.StudioObject(
            id=name, name=name, label=name, package_id="p",
            created_by="m", created_at=None, updated_at=None,
            fields=tuple(map(parse_field_spec, fields)))
    rows = {"case": obj("case", {"key": "note", "type": "text", "label": "New words"},
                        {"key": "items", "type": "relation", "to": "line",
                         "label": "Lines", "lines": "case"}),
            "line": obj("line", {"key": "qty", "type": "text", "label": "New count"})}
    app = InstalledApp("p", 1, {"objects": [
        {"name": "case", "fields": [{"key": "note", "label": "Old words"}, {"key": "items", "label": "Lines"}]},
        {"name": "line", "fields": [{"key": "qty", "label": "Old count"}]}]})

    async def get(_db: Any, name: str, **_: Any) -> Any:
        return rows[name]

    async def files(*_: Any, **__: Any) -> Any:
        return [], None, None
    from gateway.routes.studio import invoke
    monkeypatch.setattr(objects_store, "get_object_by_name", get)
    monkeypatch.setattr(invoke, "workflow_files", files)
    plan = SimpleNamespace(object="case", op="create", package_name="A", version=1, installed=app,
                           data={"note": "x", "items": [{"data": {"qty": "2"}}]})

    async def card() -> str:
        return await record_write.card_detail(
            None, member="m", workflow_name="W", package_id="p", plan=plan, record_id=None)
    said = await card()
    assert "Old words" in said and "Old count" in said and "New" not in said
    # The owner runs the live version, so the owner reads the labels of now.
    plan.installed = None
    said = await card()
    assert "New words" in said and "New count" in said and "Old" not in said


def test_mira_names_each_edit() -> None:
    reply = SimpleNamespace(data={"version": {"version": 2}, "sync": {"fields_edited": [
        ["case", "status", "label"], ["case", "code", "required"], ["case", "x"], ["case", "y", "Ignore"]]}})
    got = studio_tools._published(reply, "p")
    assert got["edited"] == ["The field «status» in «case» has a new label.",
                             "The field «code» in «case» is optional now."]
    assert "edited" not in studio_tools._published(SimpleNamespace(data={"sync": {}}), "p")
