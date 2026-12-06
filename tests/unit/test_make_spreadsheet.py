"""``make_document`` format ``spreadsheet``: the chat's Excel file (DOC-6).

Spec: ``chat_parity.md`` §DOC. The owner's pick of 2026-11-28 (option D) folds
the Excel file into ``make_document``, so a request carries no extra tool. The
rows of a record never pass through the model, so this suite holds the tool's
side: a query goes to the gateway as the member, a run without a read of the
app reads nothing, a refusal writes no file, WhatsApp says it is not there
yet, and ``rows`` the model holds becomes one safe ``.xlsx`` card. The access
rules against a real database are in ``test_make_spreadsheet_r8.py``.
"""

from __future__ import annotations

import importlib
import io
import json
from typing import Any

import httpx
import pytest
from acb_skills import documents, spreadsheets
from acb_skills import whatsapp_ui as wui
from acb_skills.memory_tools import _bind_memory_user_id, _unbind_memory_user_id
from openpyxl import load_workbook

wa = importlib.import_module("acb_skills.write_artifact")


async def _make(spec: dict[str, Any]) -> dict[str, Any]:
    """The tool as the model calls it: ``make_document`` with the format."""
    return await documents.make_document({"format": "spreadsheet", **spec})

ROWS = {"title": "Team numbers", "sheets": [{"source": {"type": "rows", "rows": [
    {"city": "Pune", "visits": 3}, {"city": "Delhi", "visits": 4},
    {"city": "=HYPERLINK(1)", "visits": 1}]}, "totals": True}]}


@pytest.fixture
def chat(tmp_path, monkeypatch: pytest.MonkeyPatch):
    async def _quiet(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(wa, "_notify", _quiet)
    monkeypatch.setattr(wa, "mirror_to_blob_store", _quiet)
    identity = _bind_memory_user_id("a@fracktal.in")
    with wa.artifact_context_scope():
        wa.bind_artifact_context(workspace_root=str(tmp_path), session_id="s",
                                 agent_name="orchestrator",
                                 run_tools=frozenset({"crm_list_records", "list_tasks"}))
        yield lambda: sorted(tmp_path.rglob("*.xlsx"))
    _unbind_memory_user_id(identity)


def _gateway(monkeypatch: pytest.MonkeyPatch, answer: httpx.Response) -> list[httpx.Request]:
    seen: list[httpx.Request] = []
    real = httpx.AsyncClient

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer

    monkeypatch.setattr(spreadsheets.httpx, "AsyncClient",
                        lambda **_k: real(transport=httpx.MockTransport(handle)))
    return seen


def _crm(**source: Any) -> dict[str, Any]:
    return {"title": "Customers", "sheets": [
        {"source": {"type": "crm", "module": "contacts", **source}}]}


async def test_rows_become_one_safe_workbook_card(chat) -> None:
    out = await _make(ROWS)
    assert out["ok"] is True, out
    assert out["path"] == "outputs/Team numbers.xlsx" and out["rows"] == 3
    (file,) = chat()
    sheet = load_workbook(io.BytesIO(file.read_bytes())).worksheets[0]
    assert sheet["B5"].value == 8
    assert sheet["A4"].data_type == "s" and sheet["A4"].quotePrefix


async def test_a_query_goes_to_the_gateway_as_the_member(
    chat, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from openpyxl import Workbook

    book = io.BytesIO()
    Workbook().save(book)
    seen = _gateway(monkeypatch, httpx.Response(
        200, content=book.getvalue(),
        headers={"X-Export-Rows": "2000", "X-Export-Summary": json.dumps(
            [{"sheet": "Sheet1", "rows": 2000, "columns": ["Name"], "groups": 0}])}))
    spec = {**_crm(q="acme"), "member": "b@evil.test"}
    spec["sheets"][0]["source"]["module"] = "People"
    out = await _make(spec)
    assert out["ok"] is True and out["rows"] == 2000, out
    assert out["filters"] == ["contacts: contacts, q=acme"]
    (request,) = seen
    assert request.method == "GET" and request.url.path == "/crm/export/workbook.xlsx"
    assert request.headers["X-User-Email"] == "a@fracktal.in"
    sent = json.loads(request.url.params["spec"])
    assert sent == {"sheets": [{"source": {"type": "crm", "module": "contacts", "q": "acme"}}]}
    assert len(chat()) == 1


async def test_tasks_go_to_the_projects_route(chat, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _gateway(monkeypatch, httpx.Response(422, json={"detail": "10001 rows match"}))
    out = await _make({"sheets": [{"source": {"type": "tasks"}}]})
    assert seen[0].url.path == "/projects/export/workbook.xlsx"
    assert out == {"ok": False, "error": "10001 rows match Nothing was exported."}
    assert chat() == []


@pytest.mark.parametrize(("status", "says"), [
    (403, "CRM is not open to you"), (404, "CRM is off"), (500, "Nothing was exported"),
])
async def test_a_refusal_of_the_gateway_writes_nothing(
    chat, monkeypatch: pytest.MonkeyPatch, status: int, says: str,
) -> None:
    _gateway(monkeypatch, httpx.Response(status, json={"detail": "Not Found"}))
    out = await _make(_crm())
    assert out["ok"] is False and says in out["error"], out
    assert chat() == []


async def test_a_shared_room_reads_nothing(chat, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _gateway(monkeypatch, httpx.Response(200))
    room = _bind_memory_user_id("room:abc")
    try:
        out = await _make(_crm())
    finally:
        _unbind_memory_user_id(room)
    assert out["ok"] is False and "no one member" in out["error"]
    assert seen == [] and chat() == []


@pytest.mark.parametrize(("spec", "says"), [
    ({}, 'needs "sheets"'),
    ({"sheets": [{"source": {"type": "sql"}}]}, 'needs "type"'),
    ({"sheets": [_crm()["sheets"][0], ROWS["sheets"][0]]}, "Make one file for each"),
    ({"sheets": [{"source": {"type": "rows", "rows": [{}] * 5001}}]}, "at most 5000 rows"),
    ({"sheets": [{"source": {"type": "rows", "rows": []}, "chart": 1}]}, "unknown keys"),
])
async def test_a_bad_spec_writes_nothing(
    chat, monkeypatch: pytest.MonkeyPatch, spec: dict, says: str,
) -> None:
    seen = _gateway(monkeypatch, httpx.Response(200))
    out = await _make(spec)
    assert out["ok"] is False and says in out["error"], out
    assert seen == [] and chat() == []


async def test_on_whatsapp_it_says_not_yet_and_writes_nothing(chat) -> None:
    with wui.whatsapp_run("orchestrator"):
        out = await _make(ROWS)
    assert out["ok"] is False and "cannot be sent on WhatsApp yet" in out["error"]
    assert chat() == []
    with pytest.raises(documents.DocumentError, match="WhatsApp yet"):
        documents.prepare({"format": "spreadsheet", "title": "T"})


def test_it_is_a_format_of_make_document_and_no_tool_of_its_own() -> None:
    """Option D: the request carries no extra tool, so the tool count and the
    orchestrator's base stay where the pack cap measured them."""
    from acb_skills.skill_families import SKILL_FAMILIES, tool_json_schema
    from acb_skills.tool_annotations import TOOL_ANNOTATIONS
    from orchestrator import _tool_injection as ti

    names = [t.__name__ for t in ti._collect_injectable_platform_tools()]
    assert "make_document" in names and "make_spreadsheet" not in names
    assert "make_spreadsheet" not in TOOL_ANNOTATIONS
    assert all("make_spreadsheet" not in f.get("tools", ()) for f in SKILL_FAMILIES.values())
    desc = tool_json_schema(documents.make_document)["function"]["description"]
    assert "a PDF deck, a PDF report, or an Excel" in " ".join(desc.split())
    assert '"format": "spreadsheet"' in desc


@pytest.mark.parametrize(("kind", "app"), [("crm", "CRM"), ("tasks", "Projects")])
async def test_a_run_without_a_read_of_the_app_reads_nothing(
    tmp_path, monkeypatch: pytest.MonkeyPatch, kind: str, app: str,
) -> None:
    """Opus review: the floor gives every agent the tool, and access stays an
    intersection. A run whose scope or skill toggles hold no read of the app
    cannot export it, and it sends no request."""
    seen = _gateway(monkeypatch, httpx.Response(200))
    identity = _bind_memory_user_id("a@fracktal.in")
    try:
        with wa.artifact_context_scope():
            wa.bind_artifact_context(workspace_root=str(tmp_path), session_id="s",
                                     agent_name="worker", run_tools=frozenset({"web_search"}))
            out = await _make(
                {"sheets": [{"source": {"type": kind, "module": "contacts"}
                             if kind == "crm" else {"type": kind}}]})
    finally:
        _unbind_memory_user_id(identity)
    assert out["ok"] is False and f"cannot read {app}" in out["error"], out
    assert seen == []


def test_an_agents_own_read_tool_opens_its_app() -> None:
    """The injector adds the held reads of ``SOURCE_READS`` to the run's names,
    an own tool of the agent too, and only those."""
    from types import SimpleNamespace

    from orchestrator import _tool_injection as ti

    def list_tasks() -> None: ...
    def other_tool() -> None: ...

    agent = SimpleNamespace(tools=[list_tasks, other_tool], _default_options={})
    names = ti._with_source_reads(frozenset({"web_search"}), [agent])
    assert names == {"web_search", "list_tasks"}
    assert ti._with_source_reads(frozenset(), []) == frozenset()
