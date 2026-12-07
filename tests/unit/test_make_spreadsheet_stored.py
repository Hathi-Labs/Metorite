"""CAPS-4 (task 5431): a ``stored`` source of ``make_document`` format
``spreadsheet``.

Spec: ``chat_parity.md`` §DOC row DOC-6, the CAPS-4 paragraph. The model passes
the ref of a stored tool result (``tr_…``), and the skill reads the rows
server-side from the spill store, with the spill's own owner key (org, member
and thread of the run binding, R5). The rows reach the file, and the tool result
holds counts and a file, never the rows. Each test names the mutation that
turns it red.
"""

from __future__ import annotations

import io
import json
from typing import Any

import pytest
from acb_skills import documents, spreadsheets
from acb_skills import tool_result_spill as trs
from acb_skills.memory_tools import _bind_memory_user_id, _unbind_memory_user_id
from gateway import xlsx_export as xe
from openpyxl import load_workbook

wa = __import__("acb_skills.write_artifact", fromlist=["x"])

ORG, MEMBER, THREAD = "org-a", "ann@a.test", "t-1"


def _invoices(n: int) -> str:
    """An ``api_read`` answer as the spill stores it (``api_tools.api_read``)."""
    return json.dumps({
        "connection": "zoho_books", "op": "list_invoices", "status": 200,
        "data": {"code": 0, "invoices": [
            {"invoice_number": f"INV-{i:05d}", "customer_name": f"Customer {i}",
             "total": 100 + i, "status": "overdue"} for i in range(n)],
            "page_context": {"page": 1, "has_more_page": False}},
    })


@pytest.fixture
def run(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """A chat run: a tenant, a verified member, a thread and a workspace."""
    from acb_common import bind_run_context
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills import egress

    async def _quiet(*_a: Any, **_k: Any) -> None:
        return None

    marked: list[bool] = []

    async def _mark(*_a: Any, **_k: Any) -> bool:
        marked.append(True)
        return True

    monkeypatch.setattr(wa, "_notify", _quiet)
    monkeypatch.setattr(wa, "mirror_to_blob_store", _quiet)
    monkeypatch.setattr(egress, "mark_untrusted_answer", _mark)
    trs.clear_store()
    held: list[Any] = []
    identity = _bind_memory_user_id(MEMBER)

    def bind(org: str = ORG, member: str = MEMBER, thread: str = THREAD) -> None:
        if held:
            release_tenant(held.pop())
        held.append(bind_tenant(org))
        bind_run_context(user=member, thread_id=thread, member_verified=True)
        wa.bind_artifact_context(workspace_root=str(tmp_path), session_id=thread,
                                 member=member, agent_name="orchestrator",
                                 run_tools=frozenset())

    def keep(text: str, *, untrusted: bool = False) -> str:
        owner = trs._owner_key()
        assert owner is not None
        ref = trs._keep(owner, text, untrusted, "api_read")
        assert ref is not None
        return ref

    with wa.artifact_context_scope():
        bind()
        yield type("Run", (), {
            "bind": staticmethod(bind), "keep": staticmethod(keep), "marked": marked,
            "files": staticmethod(lambda: sorted(tmp_path.rglob("*.xlsx")))})
    if held:
        release_tenant(held.pop())
    _unbind_memory_user_id(identity)
    trs.clear_store()


async def _make(ref: str, **source: Any) -> dict[str, Any]:
    return await documents.make_document({"format": "spreadsheet", "title": "Overdue", "sheets": [
        {"name": "Invoices", "source": {"type": "stored", "ref": ref, **source}}]})


def _grid(path) -> list[list[Any]]:
    sheet = load_workbook(io.BytesIO(path.read_bytes())).worksheets[0]
    return [list(r) for r in sheet.iter_rows(values_only=True)]


async def test_the_handle_alone_puts_every_row_in_the_file_and_none_in_the_answer(run) -> None:
    """Rows are never retyped. Mutation: return the rows in the tool result,
    and the copy check turns red."""
    ref = run.keep(_invoices(300))
    out = await _make(ref)
    assert out["ok"] is True, out
    assert out["rows"] == 300 and "cut" not in out
    (file,) = run.files()
    grid = _grid(file)
    assert grid[0] == ["invoice_number", "customer_name", "total", "status"]
    assert len(grid) == 301 and grid[300][0] == "INV-00299"
    # The answer holds a count and a file, and no row of the result.
    text = json.dumps(out)
    assert "INV-00" not in text and "Customer 1" not in text
    assert set(out) == {"ok", "path", "download_url", "rows", "sheets", "filters",
                        "row_cap", "note"}


@pytest.mark.parametrize("other", [
    {"member": "bob@a.test"}, {"org": "org-b"}, {"thread": "t-2"},
])
async def test_another_member_org_or_thread_gets_not_found(run, other: dict[str, str]) -> None:
    """R5. Mutation: read the store with a key that drops the member, the org
    or the thread (or take one from the spec), and this test turns red."""
    ref = run.keep(_invoices(5))
    run.bind(**other)
    out = await _make(ref)
    assert out == {"ok": False,
                   "error": f"{spreadsheets.STORED_NOT_FOUND} Nothing was exported."}
    assert run.files() == []


@pytest.mark.parametrize("ref", ["tr_00000000", "tr_XYZ", "", "../tr_1"])
async def test_a_gone_or_malformed_ref_gets_the_same_not_found(run, ref: str) -> None:
    """No hint that a ref exists for someone else: one text for each case."""
    run.keep(_invoices(5))
    out = await _make(ref)
    assert out["error"] == f"{spreadsheets.STORED_NOT_FOUND} Nothing was exported."


async def test_a_spec_cannot_name_the_owner(run) -> None:
    """Mutation: let the source take an org or a member, and this turns red."""
    ref = run.keep(_invoices(5))
    out = await _make(ref, member="bob@a.test")
    assert out["ok"] is False and 'takes "ref" and "path" only' in out["error"], out


@pytest.mark.parametrize(("text", "says"), [
    ("Invoice INV-1 is overdue.", "This result is not JSON."),
    (json.dumps({"total": 4, "currency": "INR"}), "This result holds no such list."),
    (json.dumps([1, 2, 3]), "This result holds no such list."),
    (json.dumps({"a": [{"x": 1}], "b": [{"y": 2}]}), 'Add "path"'),
])
async def test_a_result_that_is_no_table_fails_plainly(run, text: str, says: str) -> None:
    """Mutation: write a non-tabular result as one text cell, and this turns red."""
    out = await _make(run.keep(text))
    assert out["ok"] is False and says in out["error"], out
    if "JSON" in says or "no such list" in says:
        assert "a list of objects, one for each row" in out["error"]
    assert run.files() == []


async def test_path_picks_one_list_and_a_bare_list_works(run) -> None:
    two = run.keep(json.dumps({"a": [{"x": 1}], "b": [{"y": 2}, {"y": 3}]}))
    out = await _make(two, path="b")
    assert out["ok"] is True and out["rows"] == 2, out
    out = await _make(two, path="c")
    assert out["ok"] is False and 'The result has no "c"' in out["error"]
    bare = run.keep(json.dumps([{"x": 1}, {"x": 2, "y": {"z": 1}}]))
    out = await _make(bare)
    assert out["ok"] is True and out["rows"] == 2, out


async def test_a_framed_result_is_read_inside_its_frame(run) -> None:
    from acb_skills.untrusted import UntrustedFrame

    frame = UntrustedFrame.new()
    ref = run.keep(f"{frame.note('From a server.')}\n{frame.wrap('TOOL DATA', _invoices(3))}",
                   untrusted=True)
    out = await _make(ref)
    assert out["ok"] is True and out["rows"] == 3, out


async def test_an_untrusted_result_marks_the_chat(run) -> None:
    """Its keys come back as headers. Mutation: skip the mark, and this turns red."""
    await _make(run.keep(_invoices(2)))
    assert run.marked == []
    await _make(run.keep(_invoices(2), untrusted=True))
    assert run.marked == [True]


async def test_a_partly_stored_result_fails_plainly(run, monkeypatch) -> None:
    """Mutation: drop the check of the total, and a cut JSON text becomes a
    "not JSON" error or a short file."""
    monkeypatch.setattr(trs, "MAX_STORED_CHARS", 200)
    out = await _make(run.keep(_invoices(20)))
    assert out["ok"] is False and "too big for one file" in out["error"], out
    assert "keeps at most 200 characters" in out["error"]


async def test_the_row_bound_cuts_and_says_so(run, monkeypatch) -> None:
    """A bound that is hit is said plainly. Mutation: cut with no "cut" entry
    or no words in the note, and this turns red."""
    monkeypatch.setattr(xe, "MAX_STORED_ROWS", 50)
    out = await _make(run.keep(_invoices(80)))
    assert out["ok"] is True and out["rows"] == 50, out
    assert out["cut"] == [{"sheet": "Invoices", "rows": 50, "of": 80}]
    assert 'Sheet "Invoices" holds the first 50 of 80 stored rows' in out["note"]
    assert "cut at the bound" in out["note"]
    assert len(_grid(run.files()[0])) == 51


async def test_the_cell_bound_cuts_too(run, monkeypatch) -> None:
    monkeypatch.setattr(xe, "MAX_EXPORT_CELLS", 40)  # 4 keys a row: 10 rows
    out = await _make(run.keep(_invoices(30)))
    assert out["rows"] == 10 and out["cut"] == [{"sheet": "Invoices", "rows": 10, "of": 30}]


async def test_rows_and_stored_share_one_file_but_not_crm(run) -> None:
    ref = run.keep(_invoices(3))
    spec = {"format": "spreadsheet", "sheets": [
        {"source": {"type": "stored", "ref": ref}},
        {"source": {"type": "rows", "rows": [{"a": 1}]}}]}
    out = await documents.make_document(spec)
    assert out["ok"] is True and out["rows"] == 4, out
    spec["sheets"][1] = {"source": {"type": "crm", "module": "contacts"}}
    out = await documents.make_document(spec)
    assert out["ok"] is False and "Make one file for each" in out["error"]


def test_the_new_values_are_pinned() -> None:
    """R7. Mutation: change a value with no new review of its bound."""
    assert spreadsheets.MAX_INLINE_ROWS == 5_000
    assert spreadsheets.MAX_STORED_KEYS == 500
    # DATA-2e (task 5412) adds the dataset source to the local path.
    assert sorted(spreadsheets.LOCAL_KINDS) == ["dataset", "rows", "stored"]


def test_the_schema_tells_the_model_about_the_stored_source() -> None:
    from acb_skills.skill_families import tool_json_schema

    desc = " ".join(tool_json_schema(documents.make_document)["function"]["description"].split())
    assert '{"type": "stored", "ref": "tr_...", "path"}' in desc
    assert "5,000 rows you hold" in desc
    assert 'If "cut" or "partial" comes back, say it.' in desc  # DATA-2e adds "partial"


async def test_json_nested_too_deep_fails_plainly(run) -> None:
    """Mutation: catch ValueError only, and the RecursionError escapes."""
    out = await _make(run.keep("[" * 100_000))
    assert out["ok"] is False and "This result is not JSON." in out["error"], out


async def test_inline_rows_after_a_cut_stored_sheet_still_build(run, monkeypatch) -> None:
    """The inline rows are held back first. Mutation: count them after the
    stored cut, and the whole file is refused with too_many."""
    monkeypatch.setattr(xe, "MAX_STORED_ROWS", 50)
    spec = {"format": "spreadsheet", "sheets": [
        {"name": "Invoices", "source": {"type": "stored", "ref": run.keep(_invoices(80))}},
        {"name": "Notes", "source": {"type": "rows", "rows": [{"a": i} for i in range(5)]}}]}
    out = await documents.make_document(spec)
    assert out["ok"] is True and out["rows"] == 50, out
    assert out["cut"] == [{"sheet": "Invoices", "rows": 45, "of": 80}]


async def test_a_large_export_is_busy_and_a_small_one_still_works(run, monkeypatch) -> None:
    """With both slots held, a 50-row file still builds, and a large one gets
    the busy text. Mutation: take a slot for every file, and the small one
    turns red."""
    held = [xe._BUSY.acquire(blocking=False) for _ in range(xe.MAX_BUSY_EXPORTS)]
    try:
        out = await _make(run.keep(_invoices(50)))
        assert out["ok"] is True and out["rows"] == 50, out
        monkeypatch.setattr(xe, "LARGE_EXPORT_ROWS", 40)
        out = await _make(run.keep(_invoices(50)))
        assert out == {"ok": False, "error": f"{xe.BUSY_TEXT} Nothing was exported."}
    finally:
        for _ in held:
            xe._BUSY.release()
    assert len(run.files()) == 1


async def test_typed_rows_keep_the_file_cap_of_main(run) -> None:
    """Ten inline sheets of 5,000 rows would pass main's 10,000. Mutation: drop
    the total check, and the file is built."""
    spec = {"format": "spreadsheet", "sheets": [
        {"source": {"type": "rows", "rows": [{"a": i} for i in range(5_000)]}},
        {"source": {"type": "rows", "rows": [{"a": i} for i in range(5_000)]}},
        {"source": {"type": "rows", "rows": [{"a": 1}]}}]}
    out = await documents.make_document(spec)
    assert out["ok"] is False and "hold 10001 rows in all" in out["error"], out
    assert "at most 10000 typed rows" in out["error"]
    assert run.files() == []


async def test_the_row_cap_is_the_cap_of_the_source(run) -> None:
    """Finding 6: the cap that the answer gives is the cap of its source."""
    from gateway.routes.crm import export as crm_export
    from gateway.routes.projects import export as pm_export

    out = await _make(run.keep(_invoices(2)))
    assert out["row_cap"] == xe.MAX_STORED_ROWS
    assert spreadsheets._row_cap(["rows"]) == xe.MAX_EXPORT_ROWS
    assert spreadsheets._row_cap(["crm"]) == crm_export.MAX_EXPORT_ROWS
    assert spreadsheets._row_cap(["tasks"]) == pm_export.MAX_EXPORT_ROWS
