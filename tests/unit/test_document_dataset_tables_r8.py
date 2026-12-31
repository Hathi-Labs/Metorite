"""R8: a report table that binds a dataset query (WS-DATA DATA-2g, task 5414).

Spec: ``project-docs/specs/datasets.md`` §7a. ``make_document`` format
``report`` runs the query of a bound table through the one store, as the run's
Binding of ``orchestrator/data_tools.py`` with its folded check. The PDF comes
from the real ``render_pdf`` child.

What it proves against a REAL Postgres (R8), as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), with two organizations:

- a set of 200 rows of org A draws all 200 rows, and the tool answer holds
  none of them;
- a handle of org B, from a run of org A, gives "not found";
- a handle of another member of org A gives "not found";
- a connection grant that the admin revoked gives "not found";
- in a room run, a member without the grant gives "not found", and the same
  member's solo run draws the table (the positive control);
- an expired set gives "not found";
- with ``DATASETS_ORGS`` off, the tool gives the off text and opens no session;
- one bound table spends one ``data_query`` count.

Without the database the suite SKIPS, and the run reads green. A skip is not a
pass.

Mutation, red here (run on 2026-12-07): no ``_spend`` in ``run_query`` (the
count case). The flag-off case has three guards: ``data_tools._caller``,
``run_query`` and ``store.query_set``. A mutation of one guard alone stays
green, by design.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

from tests.unit._data_folder import below

pytest.importorskip("sqlalchemy")
pymupdf = pytest.importorskip("pymupdf")

from sqlalchemy import text  # noqa: E402

from tests.unit import _r8_lists as r8_lists  # noqa: E402
from tests.unit._tenant_ladder import tenant_engine_scope  # noqa: E402
from tests.unit.test_data_query_r8 import (  # noqa: E402 — the dataset fixtures, one copy
    ALICE,
    COLUMNS,
    INVOICES,
    _Caller,
    _rows_set,
    _run_check,
    db,  # noqa: F401 — a fixture
    room,  # noqa: F401 — a fixture
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: E402, F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

_ROWS = INVOICES[:200]
_NOT_FOUND = "sections[0].visual: Dataset not found. Nothing was made."


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_document_dataset_tables_r8.py" in r8_lists.must_run()


def _yes(_perm: str) -> bool:
    return True


async def _table(ns: Any, tmp_path: Any, monkeypatch: pytest.MonkeyPatch, *, org: str,
                 member: str, has: Any, handle: str,
                 after_attach: Any = None) -> tuple[dict, list[Any]]:
    """``make_document`` format ``report`` with one bound table, in a run of
    *member* whose dataset tools attached with *has*, the folded check of the
    run. *after_attach* runs between the attach and the tool. Returns the
    answer and the files."""
    import importlib

    from acb_common import bind_run_context
    from acb_common._log import run_context_scope
    from acb_skills import documents
    from orchestrator import api_tools, data_tools

    from tests.unit._maf_mcp_fakes import native_agent

    wa = importlib.import_module("acb_skills.write_artifact")

    async def _quiet(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(wa, "_notify", _quiet)
    monkeypatch.setattr(wa, "mirror_to_blob_store", _quiet)
    monkeypatch.setattr(api_tools, "_bound_org", lambda: org)
    monkeypatch.setattr(api_tools, "_bound_member", lambda: member)
    folder = tmp_path / uuid.uuid4().hex
    folder.mkdir()
    run = f"run-{uuid.uuid4().hex[:12]}"
    spec = {"format": "report", "title": "Invoices", "sections": [{
        "heading": "Open invoices",
        "visual": {"kind": "table", "dataset": handle, "title": "Invoices",
                   "columns": ["invoice_number", "customer_name", "balance"]}}]}
    async with tenant_engine_scope(ns.app_url.render_as_string(hide_password=False)):
        with run_context_scope(), wa.artifact_context_scope():
            bind_run_context(run_id=run)
            token = data_tools._RUN_BINDINGS.set(data_tools._RUN_BINDINGS.get())
            try:
                attached = await data_tools.attach(native_agent(), org=org, member=member,
                                                   has=has)
                assert attached == ["data_query"]
                if after_attach is not None:
                    after_attach()
                wa.bind_artifact_context(workspace_root=str(folder), session_id="s",
                                         agent_name="orchestrator", run_id=run)
                out = await documents.make_document(spec)
            finally:
                data_tools._RUN_BINDINGS.reset(token)
    return out, [p for p in below(folder) if "." in p.name]


async def _set(ns: Any, caller: _Caller) -> str:
    return await _rows_set(ns, caller, _ROWS, COLUMNS)


def _no_rows_in(out: dict[str, Any]) -> None:
    said = json.dumps(out)
    assert "INV-" not in said, "a row reached the tool answer"
    assert not any(c in said for c in ("Acme", "Bharat Tools", "Cosmo")), said


async def test_a_set_of_200_rows_draws_all_200_rows_and_no_row_reaches_the_model(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _set(db, alice)
    out, files = await _table(db, tmp_path, monkeypatch, org=db.org_a,
                              member="alice@dq.test", has=_yes, handle=handle)
    assert out["ok"] is True, out
    assert out["tables"] == [{"section": 0, "rows": 200, "matched": 200, "partial": False}]
    _no_rows_in(out)
    (path,) = files
    doc = pymupdf.open(stream=path.read_bytes(), filetype="pdf")
    said = "\n".join(page.get_text() for page in doc)
    for row in _ROWS:
        assert row["invoice_number"] in said, row["invoice_number"]
    assert doc.page_count > 1, "200 rows run onto more than one page"


async def test_a_handle_of_org_b_and_of_another_member_give_not_found(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _set(db, alice)
    for org, member in ((db.org_b, "alice@dq.test"), (db.org_a, "bob@dq.test")):
        out, files = await _table(db, tmp_path, monkeypatch, org=org, member=member,
                                  has=_yes, handle=handle)
        assert out == {"ok": False, "error": _NOT_FOUND}, (org, member, out)
        assert files == []
    # The other way: a handle of org B, from a run of org A.
    theirs = await _set(db, _Caller(db.org_b, "alice@dq.test"))
    out, files = await _table(db, tmp_path, monkeypatch, org=db.org_a,
                              member="alice@dq.test", has=_yes, handle=theirs)
    assert out == {"ok": False, "error": _NOT_FOUND} and files == [], out


async def test_a_revoked_grant_gives_not_found(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _set(db, alice)
    ok, _ = await _table(db, tmp_path, monkeypatch, org=db.org_a, member="alice@dq.test",
                         has=_yes, handle=handle)
    assert ok["ok"] is True, "the positive control"
    out, files = await _table(db, tmp_path, monkeypatch, org=db.org_a,
                              member="alice@dq.test", has=lambda _p: False, handle=handle)
    assert out == {"ok": False, "error": _NOT_FOUND} and files == [], out
    # The admin revokes the grant: a reconnect gives a new consent id.
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE integration_connections SET consent_id = gen_random_uuid() "
                       "WHERE organization_id = CAST(:o AS uuid)"), {"o": db.org_a})
    out, files = await _table(db, tmp_path, monkeypatch, org=db.org_a,
                              member="alice@dq.test", has=_yes, handle=handle)
    assert out == {"ok": False, "error": _NOT_FOUND} and files == [], out


async def test_a_room_member_without_the_grant_makes_the_table_not_found(
    db, room, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    handle = await _set(db, _Caller(db.org_a, ALICE))
    solo, _ = await _table(db, tmp_path, monkeypatch, org=db.org_a, member=ALICE,
                           has=await _run_check(db, None), handle=handle)
    assert solo["ok"] is True and solo["tables"][0]["rows"] == 200, "the positive control"
    out, files = await _table(db, tmp_path, monkeypatch, org=db.org_a, member=ALICE,
                              has=await _run_check(db, room), handle=handle)
    assert out == {"ok": False, "error": _NOT_FOUND} and files == [], out


async def test_an_expired_set_gives_not_found(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _set(db, alice)
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE data_sets SET created_at = now() - interval '3 days', "
                       "expires_at = now() - interval '1 second' WHERE id = :h"), {"h": handle})
    out, files = await _table(db, tmp_path, monkeypatch, org=db.org_a,
                              member="alice@dq.test", has=_yes, handle=handle)
    assert out == {"ok": False, "error": _NOT_FOUND} and files == [], out


async def test_with_the_flag_off_the_table_gives_the_off_text_and_opens_no_session(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    from acb_common import get_settings
    from gateway.datasets import store

    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _set(db, alice)
    opened: list[str] = []
    real = store.tenant_session

    def _watch(org: str, *a: Any, **k: Any) -> Any:
        opened.append(org)
        return real(org, *a, **k)

    monkeypatch.setattr(store, "tenant_session", _watch)

    def _off() -> None:
        # The flag turns off for org A after the run attached its tools.
        monkeypatch.setattr(get_settings(), "datasets_orgs", db.org_b, raising=False)

    out, files = await _table(db, tmp_path, monkeypatch, org=db.org_a,
                              member="alice@dq.test", has=_yes, handle=handle,
                              after_attach=_off)
    assert out == {"ok": False, "error": f"sections[0].visual: {store.OFF_TEXT} Nothing was made."}
    assert files == [] and opened == [], opened


async def test_one_bound_table_spends_one_data_query_count(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    from gateway.connections import mcp_tools
    from gateway.datasets import bounds

    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _set(db, alice)
    spent: list[tuple[str, str, str]] = []
    real = mcp_tools._spend

    async def _counted(org: str, member: str, **kw: Any) -> Any:
        spent.append((org, member, kw.get("namespace")))
        return await real(org, member, **kw)

    monkeypatch.setattr(mcp_tools, "_spend", _counted)
    out, _ = await _table(db, tmp_path, monkeypatch, org=db.org_a, member="alice@dq.test",
                          has=_yes, handle=handle)
    assert out["ok"] is True, out
    assert spent == [(db.org_a, "alice@dq.test", bounds.QUERY_NAMESPACE)]
