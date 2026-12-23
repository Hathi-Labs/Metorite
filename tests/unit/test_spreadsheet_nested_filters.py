"""Task 6390 (AROH-GEMINI 3): a nested "filters" object in a spreadsheet source.

Gemini writes the filters of a CRM or Projects export as
``{"type": "crm", "module": "deals", "filters": {"owner": "me"}}``. The export
refuses the key "filters" (``xlsx_export.source_args``), so an Aroh member got
no Excel file. ``SPREADSHEET_NESTED_FILTERS_ORGS`` lifts the object into the
source for the orgs that it names. Aroh names every org in
``deploy/gcp/env/app.env.template``.

The fence of "Metorite does not change": with the flag off, the spec that
reaches the gateway is byte for byte the spec of the code before this task,
and a spec with no "filters" key never reads the flag at all.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import acb_common
import gateway.main  # noqa: F401 (before any patch, tests/_kept_fakes.py)
import httpx
import pytest
from acb_skills import documents, spreadsheets

ROOT = Path(__file__).resolve().parents[2]
ORG = "0f000000-0000-4000-8000-000000006390"
ON = "SPREADSHEET_NESTED_FILTERS_ORGS"


@pytest.fixture
def chat(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """One web chat of the member, as ``test_make_spreadsheet.py`` builds it."""
    import importlib

    from acb_skills.memory_tools import _bind_memory_user_id, _unbind_memory_user_id

    wa = importlib.import_module("acb_skills.write_artifact")

    async def _quiet(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(wa, "_notify", _quiet)
    monkeypatch.setattr(wa, "mirror_to_blob_store", _quiet)
    monkeypatch.setattr(spreadsheets, "_run_org", lambda: ORG)
    identity = _bind_memory_user_id("a@fracktal.in")
    with wa.artifact_context_scope():
        wa.bind_artifact_context(workspace_root=str(tmp_path), session_id="s",
                                 agent_name="orchestrator",
                                 run_tools=frozenset({"crm_list_records", "list_tasks"}))
        yield
    _unbind_memory_user_id(identity)


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> list[int]:
    """Set the flag through the one settings read. Returns a read counter."""
    reads: list[int] = []

    def settings() -> SimpleNamespace:
        reads.append(1)
        return SimpleNamespace(spreadsheet_nested_filters_orgs=value)

    monkeypatch.setattr(acb_common, "get_settings", settings)
    return reads


def _gateway(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    from openpyxl import Workbook

    book = io.BytesIO()
    Workbook().save(book)
    seen: list[httpx.Request] = []
    real = httpx.AsyncClient

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=book.getvalue(), headers={
            "X-Export-Rows": "2", "X-Export-Summary": json.dumps(
                [{"sheet": "Deals", "rows": 2, "columns": ["Name"], "groups": 0}])})

    monkeypatch.setattr(spreadsheets.httpx, "AsyncClient",
                        lambda **_k: real(transport=httpx.MockTransport(handle)))
    return seen


def _gemini(kind: str = "crm", **filters: Any) -> dict[str, Any]:
    """The spec as Gemini sent it in the eval of task 6390."""
    source: dict[str, Any] = {"type": kind, "filters": filters or {"owner": "me"}}
    if kind == "crm":
        source["module"] = "deals"
    return {"format": "spreadsheet", "title": "My Open Deals",
            "sheets": [{"name": "Open Deals", "source": source}]}


# ── The one reader ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(("value", "org", "on"), [
    ("*", ORG, True),
    (f" {ORG.upper()} , other", ORG, True),
    ("other", ORG, False),
    ("", ORG, False),
    ("*", "", False),
    ("*", None, False),
])
def test_the_reader_opens_only_a_named_org(
    monkeypatch: pytest.MonkeyPatch, value: str, org: Any, on: bool,
) -> None:
    _flag(monkeypatch, value)
    assert spreadsheets.nested_filters_on(org) is on


def test_the_reader_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> Any:
        raise RuntimeError("settings")

    monkeypatch.setattr(acb_common, "get_settings", broken)
    assert spreadsheets.nested_filters_on(ORG) is False


def test_the_flag_is_off_by_default() -> None:
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["spreadsheet_nested_filters_orgs"].default == ""


# ── The lift ────────────────────────────────────────────────────────────────


def test_the_lift_keeps_a_key_the_source_names() -> None:
    source = {"type": "crm", "module": "deals", "q": "orbit",
              "filters": {"owner": "me", "q": "kestrel"}}
    assert spreadsheets._lift_filters(source) == {
        "type": "crm", "module": "deals", "q": "orbit", "owner": "me"}


@pytest.mark.parametrize("blank", [None, ""])
def test_a_blank_top_level_key_takes_the_nested_value(blank: Any) -> None:
    """The export drops a blank filter, so a blank must not hide "owner": "me"."""
    source = {"type": "crm", "module": "deals", "owner": blank,
              "filters": {"owner": "me"}}
    assert spreadsheets._lift_filters(source)["owner"] == "me"


@pytest.mark.parametrize("source", [
    {"type": "rows", "rows": [{"a": 1}], "filters": {"owner": "me"}},
    {"type": "dataset", "dataset": "dset_1", "filters": {"q": "x"}},
    {"type": "crm", "module": "deals", "filters": "owner=me"},
])
def test_the_lift_changes_no_other_source(source: dict[str, Any]) -> None:
    assert spreadsheets._lift_filters(source) is source


# ── The tool, end to end to the gateway ─────────────────────────────────────


async def test_flag_on_the_gemini_spec_reaches_the_export_flat(
    chat, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _flag(monkeypatch, "*")
    seen = _gateway(monkeypatch)
    out = await documents.make_document(_gemini())
    assert out["ok"] is True, out
    (request,) = seen
    assert request.url.path == "/crm/export/workbook.xlsx"
    assert json.loads(request.url.params["spec"]) == {"sheets": [{"name": "Open Deals", "source": {
        "type": "crm", "module": "deals", "owner": "me"}}]}
    assert out["filters"] == ["Open Deals: deals, owner=me"]


async def test_flag_on_a_tasks_source_is_lifted_too(
    chat, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _flag(monkeypatch, "*")
    seen = _gateway(monkeypatch)
    out = await documents.make_document(_gemini("tasks", scope="mine", overdue=True))
    assert out["ok"] is True, out
    assert seen[0].url.path == "/projects/export/workbook.xlsx"
    assert json.loads(seen[0].url.params["spec"])["sheets"][0]["source"] == {
        "type": "tasks", "scope": "mine", "overdue": True}


async def test_flag_off_the_spec_is_byte_for_byte_as_before(
    chat, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Metorite: the flag is empty, so the gateway gets the old spec, and the
    export refuses "filters" by name as it did before task 6390."""
    _flag(monkeypatch, "")
    seen = _gateway(monkeypatch)
    await documents.make_document(_gemini())
    before = {"sheets": [{"name": "Open Deals", "source": {
        "type": "crm", "filters": {"owner": "me"}, "module": "deals"}}]}
    assert seen[0].url.params["spec"] == json.dumps(
        before, ensure_ascii=False, separators=(",", ":"))


async def test_flag_off_for_another_org_changes_nothing(
    chat, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _flag(monkeypatch, "another-org")
    seen = _gateway(monkeypatch)
    await documents.make_document(_gemini())
    assert json.loads(seen[0].url.params["spec"])["sheets"][0]["source"]["filters"] == {
        "owner": "me"}


@pytest.mark.parametrize("value", ["", "*"])
async def test_a_spec_with_no_filters_key_never_reads_the_flag(
    chat, monkeypatch: pytest.MonkeyPatch, value: str,
) -> None:
    """The spec of Claude (flat filters): the same bytes reach the gateway, flag
    on or off, and the flag is not read."""
    reads = _flag(monkeypatch, value)
    seen = _gateway(monkeypatch)
    await documents.make_document({"format": "spreadsheet", "title": "Deals", "sheets": [
        {"source": {"type": "crm", "module": "deals", "owner": "me"}}]})
    assert reads == []
    assert seen[0].url.params["spec"] == (
        '{"sheets":[{"source":{"type":"crm","module":"deals","owner":"me"}}]}')


async def test_the_gateway_refuses_the_nested_key_by_name() -> None:
    """Why the lift exists: the export's own check refuses "filters"."""
    from gateway import xlsx_export as xe

    plan = SimpleNamespace(name="Open Deals", source={
        "type": "crm", "module": "deals", "filters": {"owner": "me"}})
    with pytest.raises(xe.SpreadsheetError, match="no filter filters"):
        xe.source_args(plan, frozenset({"module", "owner", "q"}))


# ── Where the flag is on ────────────────────────────────────────────────────


def test_aroh_turns_it_on_and_metorite_does_not() -> None:
    aroh = (ROOT / "deploy/gcp/env/app.env.template").read_text(encoding="utf-8")
    assert f"\n{ON}=*\n" in aroh
    for path in ("scripts/dev_up/prod_flags.env", ".env.example"):
        file = ROOT / path
        if file.exists():
            assert f"{ON}=" not in file.read_text(encoding="utf-8").replace(f"{ON}=\n", ""), path
