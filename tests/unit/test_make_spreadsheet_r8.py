"""R8 — ``make_document`` format ``spreadsheet`` end to end against a real Postgres (DOC-6).

Spec: ``project-docs/specs/chat_parity.md`` §DOC row DOC-6. The tool calls the
real ``/crm`` and ``/projects`` routers, as the member that the run bound, on a
database with the whole ladder, two organizations and the NON-privileged role
of the phase-4 rehearsal. Only the HTTP wire is replaced, by an ASGI transport.

What it proves:

- a member who cannot see a record never gets it in the file: a member with no
  CRM access gets no file at all, a record of another organization is never in
  it, and a task of a project that the member cannot see is not in it;
- a custom (mirrored) module and Contacts export, grouped, with a total row;
- 2,000 records give one whole file, and more than 10,000 give none.

DATA-2e (task 5412, ``datasets.md`` §7) adds the ``dataset`` source and the
``csv`` format. The read goes through the one store, as the run's Binding of
``orchestrator/data_tools.py`` with its folded check, on the same database:

- a set of 1,000 rows gives a file of 1,000 data rows, and the tool answer
  holds none of them. A CSV of 1,000 rows holds every row, and a header
  ``=cmd`` is guarded;
- another member's handle and a handle of org B give "not found";
- a revoked grant and a new consent id after a reconnect give "not found";
- a room run where one member lacks the grant gives "not found", and the same
  member's solo run reads the set (the positive control);
- an expired set gives "not found".

A hermetic fake agrees with any SQL it is handed, so these need the database.
"""

from __future__ import annotations

import io
import json
import uuid
from typing import Any

import pytest

from tests.unit._data_folder import below

pytest.importorskip("sqlalchemy")

import httpx
from fastapi import Request
from openpyxl import load_workbook
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_modules_routes_r8 import (
    _field_def,
    _module,
    _record,
    _seed_org,
)
from tests.unit.test_data_query_r8 import (  # DATA-2e: the dataset fixtures, one copy
    ALICE,
    COLUMNS,
    INVOICES,
    _bound,
    _Caller,
    _connect,
    _in,
    _invoices_set,
    _run_check,
    db,  # noqa: F401 — a fixture
    room,  # noqa: F401 — a fixture
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    from tests.unit import _r8_lists as r8_lists

    assert "tests/unit/test_make_spreadsheet_r8.py" in r8_lists.must_run()

_TABLES = (
    "crm_contacts", "crm_companies", "crm_module_records", "crm_field_defs",
    "crm_source_profiles", "crm_settings", "integration_connections",
)


@pytest.fixture
def ns(promoted, monkeypatch, tmp_path):  # noqa: F811 — a fixture
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    promoted.users = []
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            for table in _TABLES:
                c.execute(text(
                    f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                    {"o": org})
        for email in promoted.users:
            c.execute(text("DELETE FROM app_user WHERE lower(email) = :e"),
                      {"e": email.lower()})


def _person(email: str, org: str, *perms: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(perms)), organization_id=org)


class _Chat:
    """One chat of one member: the tool, its real routes and its files."""

    def __init__(self, ns: Any, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        self.ns, self.root, self.patch = ns, tmp_path, monkeypatch
        self.members: dict[str, Any] = {}

    def member(self, org: str, *perms: str, tag: str = "m") -> Any:
        email = f"{tag}.{uuid.uuid4().hex[:8]}@doc6-r8.test"
        with self.ns.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid))"),
                {"e": email, "o": org})
        self.ns.users.append(email)
        self.members[email] = _person(email, org, *perms)
        return self.members[email]

    def _app(self) -> Any:
        from acb_auth import get_current_user
        from acb_common.db import bind_tenant
        from fastapi import FastAPI
        from gateway.routes import crm, projects

        members = self.members

        async def _caller(request: Request) -> Any:
            # What `_with_resolved_access` does: the tool's header names the
            # member, and the tenant comes from the member.
            user = members[request.headers["X-User-Email"]]
            bind_tenant(user.organization_id)
            return user

        app = FastAPI()
        app.include_router(crm.router)
        app.include_router(projects.router)
        app.dependency_overrides[get_current_user] = _caller
        return app

    async def export(self, user: Any, spec: dict[str, Any]) -> tuple[dict, Any]:
        """The tool's answer, and the workbook that it wrote, or None."""
        import importlib

        from acb_common.db import clear_tenant, release_tenant
        from acb_skills import documents, spreadsheets
        from acb_skills.memory_tools import _bind_memory_user_id, _unbind_memory_user_id

        wa = importlib.import_module("acb_skills.write_artifact")
        app = self._app()
        real = httpx.AsyncClient

        def _wire(*args: Any, **kwargs: Any) -> Any:
            return real(transport=httpx.ASGITransport(app=app), base_url="http://gw.test")

        self.patch.setattr(spreadsheets.httpx, "AsyncClient", _wire)

        async def _quiet(*_a: Any, **_k: Any) -> None:
            return None

        self.patch.setattr(wa, "_notify", _quiet)
        self.patch.setattr(wa, "mirror_to_blob_store", _quiet)
        folder = self.root / uuid.uuid4().hex
        folder.mkdir()
        identity = _bind_memory_user_id(user.email)
        scope = clear_tenant()
        try:
            async with tenant_engine_scope(
                    self.ns.app_url.render_as_string(hide_password=False)):
                with wa.artifact_context_scope():
                    wa.bind_artifact_context(
                        workspace_root=str(folder), session_id="s", agent_name="orchestrator",
                        run_tools=frozenset({"crm_list_records", "list_tasks"}))
                    out = await documents.make_document({"format": "spreadsheet", **spec})
        finally:
            release_tenant(scope)
            _unbind_memory_user_id(identity)
        files = list(folder.rglob("*.xlsx"))
        assert len(files) == (1 if out["ok"] else 0), out
        return out, load_workbook(io.BytesIO(files[0].read_bytes())) if files else None


@pytest.fixture
def chat(ns, tmp_path, monkeypatch) -> _Chat:
    return _Chat(ns, tmp_path, monkeypatch)


def _contacts(p: Any, org: str, city: str, names: list[str]) -> None:
    with p.admin_engine.begin() as c:
        company = c.execute(text(
            "INSERT INTO crm_companies (organization_id, name, address) VALUES "
            "(CAST(:o AS uuid), :n, CAST(:a AS jsonb)) RETURNING id"),
            {"o": org, "n": f"{city} Works", "a": f'{{"city": "{city}"}}'}).scalar()
        for name in names:
            c.execute(text(
                "INSERT INTO crm_contacts (organization_id, first_name, company_id) "
                "VALUES (CAST(:o AS uuid), :n, :c)"), {"o": org, "n": name, "c": company})


def _many_contacts(p: Any, org: str, count: int) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_contacts (organization_id, first_name) "
            "SELECT CAST(:o AS uuid), 'bulk ' || g FROM generate_series(1, :n) g"),
            {"o": org, "n": count})


def _crm(module: str, **shape: Any) -> dict[str, Any]:
    return {"title": "Customers",
            "sheets": [{"name": "Customers", "source": {"type": "crm", "module": module},
                        **shape}]}


def _column(book: Any, at: int = 0) -> list[Any]:
    return [row[at].value for row in list(book.worksheets[0].iter_rows())[1:]]


def _open_crm(p: Any, org: str, access: str = "everyone") -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_settings (organization_id, mode, access) VALUES "
            "(CAST(:o AS uuid), 'native', :a) ON CONFLICT (organization_id) DO UPDATE "
            "SET access = EXCLUDED.access"), {"o": org, "a": access})


async def test_contacts_by_city_with_totals_hold_this_org_only(ns, chat) -> None:
    _open_crm(ns, ns.org_a)
    _open_crm(ns, ns.org_b)
    _contacts(ns, ns.org_a, "Pune", ["Asha", "Ravi"])
    _contacts(ns, ns.org_a, "Delhi", ["Meena"])
    _contacts(ns, ns.org_b, "Pune", ["Other Org Person"])
    user = chat.member(ns.org_a, "feature:crm")

    out, book = await chat.export(user, _crm(
        "contacts", columns=["name", "company_name", "company_address.city"],
        group_by="company_address.city", totals=True, sort=["name"]))

    assert out["ok"] is True, out
    assert out["rows"] == 3 and out["sheets"][0]["groups"] == 2
    assert out["path"].endswith("Customers.xlsx")
    names = _column(book)
    assert names == ["Meena", "Delhi: 1 contact", "Asha", "Ravi", "Pune: 2 contacts",
                     "Total: 3 contacts"]
    assert "Other Org Person" not in names


async def test_a_member_without_crm_access_gets_no_file(ns, chat) -> None:
    _open_crm(ns, ns.org_a, "admins")
    _contacts(ns, ns.org_a, "Pune", ["Asha"])
    user = chat.member(ns.org_a, "feature:crm")
    out, book = await chat.export(user, _crm("contacts"))
    assert out["ok"] is False and "not open to you" in out["error"], out
    assert book is None


async def test_a_member_without_the_crm_feature_gets_no_file(ns, chat) -> None:
    _open_crm(ns, ns.org_a)
    _contacts(ns, ns.org_a, "Pune", ["Asha"])
    out, book = await chat.export(chat.member(ns.org_a), _crm("contacts"))
    assert out["ok"] is False and book is None, out


async def test_two_thousand_records_give_one_whole_file(ns, chat) -> None:
    _open_crm(ns, ns.org_a)
    _many_contacts(ns, ns.org_a, 2000)
    user = chat.member(ns.org_a, "feature:crm")
    out, book = await chat.export(user, _crm("contacts", columns=["name"]))
    assert out["rows"] == 2000, out
    assert len(set(_column(book))) == 2000


async def test_more_than_the_cap_gives_no_file(ns, chat) -> None:
    _open_crm(ns, ns.org_a)
    _many_contacts(ns, ns.org_a, 10_001)
    user = chat.member(ns.org_a, "feature:crm")
    out, book = await chat.export(user, _crm("contacts"))
    assert out["ok"] is False and "10001" in out["error"] and "10000" in out["error"], out
    assert book is None


async def test_a_mirrored_module_exports_every_page_grouped(ns, chat) -> None:
    _seed_org(ns, ns.org_a, mode="mirror",
              modules=[_module("Install_Base", custom=True, label="Installations")])
    _seed_org(ns, ns.org_b, mode="mirror",
              modules=[_module("Install_Base", custom=True)])
    _field_def(ns, ns.org_a, "Install_Base", "City", position=1)
    for i in range(205):
        _record(ns, ns.org_a, "Install_Base", f"a{i}", f"Pump {i:03d}",
                {"City": "Pune" if i % 2 else "Delhi"})
    _record(ns, ns.org_b, "Install_Base", "b1", "Other Org Pump", {"City": "Pune"})
    user = chat.member(ns.org_a, "feature:crm")

    out, book = await chat.export(user, _crm(
        "Install_Base", columns=["name", "City"], group_by="City", totals=True))

    assert out["ok"] is True, out
    assert out["rows"] == 205
    names = _column(book)
    assert "Other Org Pump" not in names
    assert "Total: 205 Installations" in names and len(names) == 205 + 2 + 1


async def test_a_module_filter_on_no_field_is_refused_and_not_dropped(ns, chat) -> None:
    _seed_org(ns, ns.org_a, mode="mirror",
              modules=[_module("Install_Base", custom=True)])
    _field_def(ns, ns.org_a, "Install_Base", "City")
    _record(ns, ns.org_a, "Install_Base", "a1", "Pump", {"City": "Pune"})
    user = chat.member(ns.org_a, "feature:crm")
    spec = _crm("Install_Base")
    spec["sheets"][0]["source"]["custom"] = {"Cty": "Pune"}
    out, book = await chat.export(user, spec)
    assert out["ok"] is False and "no field for the filter" in out["error"], out
    assert book is None


def _board(p: Any, org: str, owner: str, titles: list[str]) -> str:
    """A project that only *owner* holds a grant on, with its tasks."""
    project, status = str(uuid.uuid4()), str(uuid.uuid4())
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses) "
            "VALUES (:id, :o, 'private', :e, true)"), {"id": project, "o": org, "e": owner})
        c.execute(text(
            "INSERT INTO pm_project_grants (organization_id, project_id, subject, "
            "created_by) VALUES (:o, :p, :e, :e)"), {"o": org, "p": project, "e": owner})
        c.execute(text(
            "INSERT INTO pm_task_statuses (id, organization_id, project_id, name, category, "
            "position) VALUES (:id, :o, :p, 'To do', 'todo', 10)"),
            {"id": status, "o": org, "p": project})
        for number, title in enumerate(titles, start=1):
            c.execute(text(
                "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id, "
                "task_number, status_id, title, created_by) VALUES "
                "(gen_random_uuid(), :o, :p, :p, :n, :s, :t, :e)"),
                {"o": org, "p": project, "n": number, "s": status, "t": title, "e": owner})
    return project


async def test_a_task_of_a_project_the_member_cannot_see_is_not_in_the_file(ns, chat) -> None:
    mine = chat.member(ns.org_a, "feature:projects", tag="mine")
    other = chat.member(ns.org_a, "feature:projects", tag="other")
    _board(ns, ns.org_a, mine.email, ["=Mine to see"])
    hidden = _board(ns, ns.org_a, other.email, ["Secret of another"])
    spec = {"sheets": [{"source": {"type": "tasks"}, "columns": ["Title", "Status"],
                        "totals": True}]}

    out, book = await chat.export(mine, spec)
    assert out["ok"] is True, out
    assert _column(book) == ["=Mine to see", "Total: 1 task"]
    cell = book.worksheets[0]["A2"]
    assert cell.data_type == "s" and cell.quotePrefix

    spec["sheets"][0]["source"]["project_id"] = hidden
    out, book = await chat.export(mine, spec)
    assert out["ok"] is False and book is None, out


async def test_a_custom_field_named_like_a_column_keeps_both(ns, chat) -> None:
    mine = chat.member(ns.org_a, "feature:projects", tag="mine")
    project = _board(ns, ns.org_a, mine.email, ["One"])
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_custom_fields (organization_id, project_id, name, field_key, "
            "field_type, created_by) VALUES (:o, :p, 'Status', 'my_status', 'text', :e)"),
            {"o": ns.org_a, "p": project, "e": mine.email})
        c.execute(text(
            "UPDATE pm_tasks SET custom_fields = '{\"my_status\": \"blue\"}'::jsonb "
            "WHERE project_id = CAST(:p AS uuid)"), {"p": project})
    out, book = await chat.export(mine, {"sheets": [{
        "source": {"type": "tasks", "project_id": project},
        "columns": ["status", "custom.my_status"]}]})
    assert out["ok"] is True, out
    assert [c.value for c in list(book.worksheets[0].iter_rows())[1]] == ["To do", "blue"]


async def test_a_search_that_finds_only_near_spellings_exports_nothing(
    ns, chat, monkeypatch,
) -> None:
    """Opus review P1: on CRM_MODULE_FIND_ORGS a word that no record holds
    answers near spellings. They are not matches, so no file is written."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "crm_module_find_orgs", "*", raising=False)
    _seed_org(ns, ns.org_a, mode="mirror", modules=[_module("Install_Base", custom=True)])
    _field_def(ns, ns.org_a, "Install_Base", "City")
    _record(ns, ns.org_a, "Install_Base", "a1", "Sharat Pumps", {"City": "Pune"})
    user = chat.member(ns.org_a, "feature:crm")
    spec = _crm("Install_Base")
    spec["sheets"][0]["source"]["q"] = "Sharath"
    out, book = await chat.export(user, spec)
    assert out["ok"] is False and "Near spellings" in out["error"], out
    assert book is None


# ── DATA-2e: the dataset source and the csv format ──────────────────────────


async def _data_file(ns: Any, tmp_path: Any, monkeypatch: pytest.MonkeyPatch, *,
                     org: str, member: str, has: Any, handle: str,
                     fmt: str = "spreadsheet", **shape: Any) -> tuple[dict, list[Any]]:
    """``make_document`` in a run of *member* whose dataset tools attached
    with *has*, the folded check of the run. Returns the answer and the files."""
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
    spec = {"format": fmt, "title": "Invoices", "sheets": [
        {"name": "Invoices", "source": {"type": "dataset", "dataset": handle}, **shape}]}
    async with tenant_engine_scope(ns.app_url.render_as_string(hide_password=False)):
        with run_context_scope(), wa.artifact_context_scope():
            bind_run_context(run_id=run)
            token = data_tools._RUN_BINDINGS.set(data_tools._RUN_BINDINGS.get())
            try:
                attached = await data_tools.attach(native_agent(), org=org, member=member,
                                                   has=has)
                assert attached == ["data_query"]
                wa.bind_artifact_context(workspace_root=str(folder), session_id="s",
                                         agent_name="orchestrator", run_id=run)
                out = await documents.make_document(spec)
            finally:
                data_tools._RUN_BINDINGS.reset(token)
    return out, [p for p in below(folder) if "." in p.name]


def _yes(_perm: str) -> bool:
    return True


def _no_rows_in(out: dict[str, Any]) -> None:
    said = json.dumps(out)
    assert "INV-" not in said, "a row reached the tool answer"
    assert not any(c in said for c in ("Acme", "Bharat Tools", "Cosmo")), said


async def test_data2e_a_set_of_1000_rows_gives_a_file_of_1000_rows_and_no_row_to_the_model(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice)
    out, files = await _data_file(db, tmp_path, monkeypatch, org=db.org_a,
                                  member="alice@dq.test", has=_yes, handle=handle)
    assert out["ok"] is True and out["rows"] == 1000, out
    (path,) = files
    sheet = load_workbook(io.BytesIO(path.read_bytes())).worksheets[0]
    lines = [[c.value for c in row] for row in sheet.iter_rows()]
    assert lines[0] == [c["name"] for c in COLUMNS]
    assert sorted(line[0] for line in lines[1:]) == sorted(r["invoice_number"] for r in INVOICES)
    assert len(lines) == 1 + 1000
    _no_rows_in(out)

    # The top 10 of one branch first: the demo of task 5402 (a file, not a limit).
    out, files = await _data_file(db, tmp_path, monkeypatch, org=db.org_a,
                                  member="alice@dq.test", has=_yes, handle=handle,
                                  where=[{"field": "branch_name", "equals": "Pune"}],
                                  sort=["-balance"])
    pune = [r for r in INVOICES if r["branch_name"] == "Pune"]
    assert out["ok"] is True and out["rows"] == len(pune), out
    _no_rows_in(out)


async def test_data2e_a_csv_of_1000_rows_holds_every_row_and_guards_a_header(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    from gateway.datasets import store

    alice = _Caller(db.org_a, "alice@dq.test")
    conn = await _connect(db, db.org_a)
    run = store.RunRef(agent_name="orchestrator", thread_id=f"t-{uuid.uuid4().hex[:12]}")
    with _bound(run):
        made = await _in(db, store.create_data_set, alice, run, source_kind="api",
                         connection_id=conn.id, op="list_invoices", args={},
                         columns=[*COLUMNS, {"name": "=cmd", "type": "text"}])
    rows = [{**r, "=cmd": "=HYPERLINK(1)"} for r in INVOICES]
    await _in(db, store.append_rows, alice, made.handle, rows)
    await _in(db, store.finish_set, alice, made.handle, "ready", stopped_by=None)

    out, files = await _data_file(db, tmp_path, monkeypatch, org=db.org_a,
                                  member="alice@dq.test", has=_yes, handle=made.handle,
                                  fmt="csv")
    assert out["ok"] is True and out["rows"] == 1000, out
    (path,) = files
    assert path.suffix == ".csv"
    lines = [line for line in path.read_bytes().decode("utf-8-sig").split("\r\n") if line]
    assert lines[0].split(",")[-1] == "'=cmd", lines[0]
    assert len(lines) == 1 + 1000
    assert {line.split(",")[0] for line in lines[1:]} == {r["invoice_number"] for r in INVOICES}
    assert all(line.endswith(",'=HYPERLINK(1)") for line in lines[1:])
    _no_rows_in(out)


async def test_data2e_another_member_and_another_org_get_not_found(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice)
    for org, member in ((db.org_a, "bob@dq.test"), (db.org_b, "alice@dq.test")):
        for fmt in ("spreadsheet", "csv"):
            out, files = await _data_file(db, tmp_path, monkeypatch, org=org, member=member,
                                          has=_yes, handle=handle, fmt=fmt)
            assert out == {"ok": False, "error": "Dataset not found. Nothing was exported."}
            assert files == []


async def test_data2e_a_revoked_grant_and_a_reconnect_give_not_found(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice)
    out, _ = await _data_file(db, tmp_path, monkeypatch, org=db.org_a,
                              member="alice@dq.test", has=lambda _p: False, handle=handle)
    assert out["error"] == "Dataset not found. Nothing was exported.", out

    ok, _ = await _data_file(db, tmp_path, monkeypatch, org=db.org_a,
                             member="alice@dq.test", has=_yes, handle=handle)
    assert ok["ok"] is True, "the positive control"
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE integration_connections SET consent_id = gen_random_uuid() "
                       "WHERE organization_id = CAST(:o AS uuid)"), {"o": db.org_a})
    for fmt in ("spreadsheet", "csv"):
        out, files = await _data_file(db, tmp_path, monkeypatch, org=db.org_a,
                                      member="alice@dq.test", has=_yes, handle=handle, fmt=fmt)
        assert out["error"] == "Dataset not found. Nothing was exported." and files == [], out


async def test_data2e_a_room_member_without_the_grant_makes_the_file_not_found(
    db, room, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    pytest.importorskip("orchestrator")
    handle = await _invoices_set(db, _Caller(db.org_a, ALICE))
    solo, _ = await _data_file(db, tmp_path, monkeypatch, org=db.org_a, member=ALICE,
                               has=await _run_check(db, None), handle=handle)
    assert solo["ok"] is True and solo["rows"] == 1000, "the positive control"
    folded = await _run_check(db, room)
    for fmt in ("spreadsheet", "csv"):
        out, files = await _data_file(db, tmp_path, monkeypatch, org=db.org_a, member=ALICE,
                                      has=folded, handle=handle, fmt=fmt)
        assert out["error"] == "Dataset not found. Nothing was exported." and files == [], out


async def test_data2e_an_expired_set_gives_not_found(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice)
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE data_sets SET created_at = now() - interval '3 days', "
                       "expires_at = now() - interval '1 second' WHERE id = :h"), {"h": handle})
    out, files = await _data_file(db, tmp_path, monkeypatch, org=db.org_a,
                                  member="alice@dq.test", has=_yes, handle=handle)
    assert out["error"] == "Dataset not found. Nothing was exported." and files == [], out


async def test_data2e_a_partial_set_says_partial_in_the_file(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice, state="partial")
    out, files = await _data_file(db, tmp_path, monkeypatch, org=db.org_a,
                                  member="alice@dq.test", has=_yes, handle=handle)
    assert out["ok"] is True and out["partial"] == [{"sheet": "Invoices", "stopped_by": "time"}]
    sheet = load_workbook(io.BytesIO(files[0].read_bytes())).worksheets[0]
    last = [c.value for c in list(sheet.iter_rows())[-1]]
    assert str(last[0]).startswith('Partial: the fetch of this dataset stopped at its bound "time"')


async def test_data2e_a_total_over_two_currencies_and_the_bytes_of_a_real_set(
    db, tmp_path, monkeypatch,  # noqa: F811 — a fixture
) -> None:
    """A real set of Zoho rows names its currency ``currency_code``. Its total
    and a group subtotal over USD and INR write no sum, and a group within one
    currency keeps its sum (review P2). Then the bytes that the store wrote
    reach the size check before any read (review P3)."""
    from gateway import xlsx_export as xe
    from gateway.datasets import store

    alice = _Caller(db.org_a, "alice@dq.test")
    conn = await _connect(db, db.org_a)
    run = store.RunRef(agent_name="orchestrator", thread_id=f"t-{uuid.uuid4().hex[:12]}")
    columns = [{"name": "invoice_number", "type": "text"},
               {"name": "branch_name", "type": "select"},
               {"name": "balance", "type": "money"},
               {"name": "currency_code", "type": "text"}]
    rows = [{"invoice_number": "INV-1", "branch_name": "Pune", "balance": 100,
             "currency_code": "USD"},
            {"invoice_number": "INV-2", "branch_name": "Pune", "balance": 8300,
             "currency_code": "INR"},
            {"invoice_number": "INV-3", "branch_name": "Delhi", "balance": "50.00",
             "currency_code": "INR"},
            {"invoice_number": "INV-4", "branch_name": "Delhi", "balance": 25,
             "currency_code": "INR"}]
    with _bound(run):
        made = await _in(db, store.create_data_set, alice, run, source_kind="api",
                         connection_id=conn.id, op="list_invoices", args={},
                         columns=columns)
    await _in(db, store.append_rows, alice, made.handle, rows)
    await _in(db, store.finish_set, alice, made.handle, "ready", stopped_by=None)

    out, files = await _data_file(db, tmp_path, monkeypatch, org=db.org_a,
                                  member="alice@dq.test", has=_yes, handle=made.handle,
                                  group_by="branch_name", totals=True)
    assert out["ok"] is True and out["rows"] == 4, out
    sheet = load_workbook(io.BytesIO(files[0].read_bytes())).worksheets[0]
    lines = [[c.value for c in row] for row in sheet.iter_rows()]
    totals = [line for line in lines if isinstance(line[0], str) and ":" in line[0]]
    assert [line[2] for line in totals] == [75, xe.MIXED_CURRENCIES, xe.MIXED_CURRENCIES], lines
    assert 8400 not in [v for line in lines for v in line]
    _no_rows_in(out)

    # The bytes of the set, as the store counted them, refuse a file before a read.
    found = await _in(db, store.read_set, alice, made.handle)
    assert found.bytes > 0
    monkeypatch.setattr(xe, "MAX_DATASET_BYTES", found.bytes - 1)
    read: list[int] = []
    real = store.read_rows

    async def counted(*a: Any, **k: Any) -> Any:
        read.append(1)
        return await real(*a, **k)

    monkeypatch.setattr(store, "read_rows", counted)
    out, files = await _data_file(db, tmp_path, monkeypatch, org=db.org_a,
                                  member="alice@dq.test", has=_yes, handle=made.handle)
    assert out["ok"] is False and f"{found.bytes:,} bytes" in out["error"], out
    assert read == [] and files == []
