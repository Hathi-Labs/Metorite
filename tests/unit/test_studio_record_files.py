"""WS-STU D13b — the file serve route of a Studio record, the hermetic half.

Spec: ``project-docs/specs/ai_studio.md`` §14 D13b. Code:
``gateway/routes/studio/files.py`` (the route), ``gateway/studio/files_store.py``
(the one module that names the table), ``gateway/studio/reach.py`` (the shared
resolver) and the migration that adds ``studio_record_files`` (442 at build, 523 at merge),
found by its CONTENT, never by number (R1). The R8 half is
``tests/unit/test_studio_record_files_r8.py``.

**Acceptance (hermetic).**

a. The switch is the first line of the handler. Off gives 404 and no session.
b. A bad id or a bad object name gives 404 before a session.
c. The order of the checks: package, install, object, record, file.
d. The headers: ``inline`` for a PDF only, ``nosniff``, ``private, no-store``.
e. A viewer takes a reader slot. An owner takes none.
f. The migration is expand-only and tenant-scoped. One module runs SQL on the
   table. The route runs none.
g. D13c-3. The sweep of a render names the bound org, the package, the
   object, the record and the field, and keeps the new row.
h. D13c-3, slice 4771b. A viewer reads a file only when its row holds the
   live version. A row of another version, or with no version, is 404 for a
   viewer, also when it is newer than the publish. The migration that adds
   ``app_version`` is expand only, and found by its CONTENT.
i. STU-FILE slice 1 (task 5769). The upload migration is expand only, and the
   rate index builds CONCURRENTLY with no transaction. Each statement of the
   store binds the org. No statement changes the name, the type, the size, the
   key or the digest of a row, also through an upsert. The stale sweep holds
   its predicate outside the subselect too.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from fastapi import HTTPException
from gateway.package_host import resolve
from gateway.package_host.viewer import InstalledApp
from gateway.routes.studio import files
from gateway.studio import files_store, reach
from gateway.studio.objects_store import Record

_ROOT = Path(__file__).resolve().parents[2]
_ROUTE = _ROOT / "apps/services/gateway/gateway/routes/studio/files.py"
_MIGRATION = next(
    p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
    if "CREATE TABLE IF NOT EXISTS studio_record_files" in p.read_text(encoding="utf-8"))
#: D13c-3, slice 4771b: the file that adds ``app_version``, found by content (R1).
_VERSION_MIGRATION = next(
    p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
    if "ALTER TABLE studio_record_files ADD COLUMN IF NOT EXISTS app_version"
    in p.read_text(encoding="utf-8"))

ORG = "00000000-0000-0000-0000-0000000000aa"
PID = "00000000-0000-0000-0000-0000000000bb"
RID = "00000000-0000-0000-0000-0000000000cc"
FID = "00000000-0000-0000-0000-0000000000dd"
OID = "00000000-0000-0000-0000-0000000000ee"
OTHER = "00000000-0000-0000-0000-0000000000ff"
ANA = "ana@example.test"

_MANIFEST = {
    "studio": 1, "id": "docs", "name": "Docs", "purpose": "Hold documents.",
    "objects": [{"name": "invoice", "fields": [
        {"key": "title", "type": "text"}, {"key": "pdf", "type": "file"}]}],
    "actions": [{"id": "show", "uses": "object:invoice.get"}],
}
_NO_GET = {**_MANIFEST, "actions": [{"id": "find", "uses": "object:invoice.list"}]}


def _user() -> UserContext:
    return UserContext(email=ANA, role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(["feature:studio"]))


def _obj() -> SimpleNamespace:
    return SimpleNamespace(id=OID, name="invoice", fields=(
        SimpleNamespace(key="title", type="text"), SimpleNamespace(key="pdf", type="file")))


def _record(data: dict[str, Any] | None = None) -> Record:
    data = {"title": "A", "pdf": {"id": FID}} if data is None else data
    return Record(id=RID, object_id=OID, data=data, created_by="x@y.z", updated_by="x@y.z",
                  created_at=None, updated_at=None)  # type: ignore[arg-type]


#: D13c round 2. The publish of the live version, and a file made after it.
PUBLISHED = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _file(mime: str = "application/pdf", name: str = "Invoice 1.pdf",
          made: datetime = PUBLISHED + timedelta(minutes=5),
          version: int | None = 1) -> files_store.RecordFile:
    return files_store.RecordFile(id=FID, name=name, mime=mime, size_bytes=3,
                                  content=b"abc", created_at=made, app_version=version)


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Studio on. Each store call is a stand-in that records its name."""
    w = SimpleNamespace(trace=[], reach=None, record=_record(), obj=_obj(), file=_file(),
                        slots=[], slot_ok=True,
                        live=resolve.LiveVersion(version=1, published_at=PUBLISHED,
                                                 manifest=_MANIFEST))
    monkeypatch.setattr(get_settings(), "studio_orgs", ORG)

    @contextlib.asynccontextmanager
    async def _session() -> AsyncIterator[object]:
        w.trace.append("session")
        yield object()

    async def _reach(db: Any, member: str, org: Any, pid: str) -> Any:
        w.trace.append("reach")
        assert (member, org, pid) == (ANA, ORG, PID)
        return w.reach

    async def _get_object(db: Any, name: str, *, package_id: str) -> Any:
        w.trace.append("object")
        return w.obj

    async def _get_record(db: Any, oid: str, rid: str, *, package_id: str, viewer: Any) -> Any:
        w.trace.append("record")
        assert viewer.member == ANA if hasattr(viewer, "member") else True
        return w.record

    async def _read(db: Any, **kw: Any) -> Any:
        w.trace.append("file")
        w.read_kw = kw
        return w.file

    @contextlib.contextmanager
    def _slot(org: str, wanted: bool) -> Any:
        w.slots.append((org, wanted))
        yield wanted and w.slot_ok

    async def _live(db: Any, *, app_id: str) -> Any:
        w.trace.append("live")
        assert app_id == PID
        return w.live

    monkeypatch.setattr(files, "_tenant_session", _session)
    monkeypatch.setattr(files, "reach_package", _reach)
    monkeypatch.setattr(files.objects_store, "get_object_by_name", _get_object)
    monkeypatch.setattr(files.objects_store, "get_record", _get_record)
    monkeypatch.setattr(files.files_store, "read_file", _read)
    monkeypatch.setattr(files, "_reader_slot", _slot)
    monkeypatch.setattr(files._resolve, "live_version", _live)
    return w


def _owner(paused: bool = False) -> reach.Reach:
    return reach.Reach(owned=SimpleNamespace(
        paused_at="now" if paused else None, manifest=_MANIFEST))  # type: ignore[arg-type]


def _viewer(manifest: dict[str, Any] = _MANIFEST) -> reach.Reach:
    return reach.Reach(app=InstalledApp(id=PID, version=1, manifest=manifest))


def _call(pid: str = PID, name: str = "invoice", rid: str = RID, fid: str = FID) -> Any:
    try:
        return 200, asyncio.run(files.get_record_file(pid, name, rid, fid, user=_user()))
    except HTTPException as exc:
        return exc.status_code, exc.detail


# ── a and b. The switch and the ids ────────────────────────────────────────


def test_the_switch_is_the_first_line_of_the_handler() -> None:
    tree = ast.parse(_ROUTE.read_text(encoding="utf-8"))
    [fn] = [n for n in tree.body
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "get_record_file"]
    body = [n for n in fn.body if not isinstance(n, ast.Expr)]
    first = body[1]  # body[0] is `org = user.organization_id`
    assert isinstance(first, ast.If)
    assert ast.unparse(first.test) == "not flags.studio_allowed(org)"


def test_the_switch_off_is_404_with_no_session(world, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    world.reach = _owner()
    assert _call() == (404, "Not found")
    assert world.trace == []


@pytest.mark.parametrize("kw", [{"pid": "x"}, {"rid": "x"}, {"fid": "x"}, {"name": "Bad-Name"},
                                {"name": ""}])
def test_a_bad_id_or_name_is_404_before_a_session(world, kw) -> None:
    world.reach = _owner()
    assert _call(**kw) == (404, "Not found")
    assert world.trace == []


# ── c. The order ───────────────────────────────────────────────────────────


def test_the_owner_reads_in_the_door_order(world) -> None:
    world.reach = _owner()
    status, got = _call()
    assert status == 200 and got.body == b"abc"
    assert world.trace == ["session", "reach", "object", "record", "file"]
    assert world.read_kw == {"package_id": PID, "object_id": OID, "record_id": RID,
                             "field_key": "pdf", "file_id": FID}
    assert world.slots == [(ORG, False)]


def test_no_package_stops_at_the_package(world) -> None:
    world.reach = None
    assert _call() == (404, "Not found")
    assert world.trace == ["session", "reach"]


def test_a_paused_package_of_the_owner_is_423_before_the_object(world) -> None:
    world.reach = _owner(paused=True)
    status, detail = _call()
    assert status == 423 and detail["code"] == "package_paused"
    assert world.trace == ["session", "reach"]


def test_a_viewer_without_a_declared_get_stops_before_the_record(world) -> None:
    world.reach = _viewer(_NO_GET)
    assert _call() == (404, "Not found")
    assert world.trace == ["session", "reach"]


def test_a_viewer_of_an_object_the_version_lacks_stops_before_the_record(world) -> None:
    world.reach = _viewer()
    assert _call(name="other") == (404, "Not found")
    assert "record" not in world.trace


def test_no_record_stops_before_the_file(world) -> None:
    world.reach, world.record = _owner(), None
    assert _call() == (404, "Not found")
    assert world.trace == ["session", "reach", "object", "record"]


def test_no_object_stops_before_the_record(world) -> None:
    world.reach, world.obj = _owner(), None
    assert _call() == (404, "Not found")
    assert world.trace == ["session", "reach", "object"]


def test_a_file_id_that_the_record_does_not_hold_is_404_before_the_store(world) -> None:
    world.reach = _owner()
    world.record = _record({"title": "A", "pdf": {"id": OTHER}})
    assert _call() == (404, "Not found")
    assert "file" not in world.trace


def test_a_file_id_in_a_text_field_is_not_a_file(world) -> None:
    world.reach = _owner()
    world.record = _record({"title": FID})
    assert _call() == (404, "Not found")
    assert "file" not in world.trace


def test_a_key_the_version_does_not_declare_is_dropped_for_a_viewer(world) -> None:
    """A newer field is not in the manifest of the install, so the projected
    record has no value of it."""
    older = {**_MANIFEST, "objects": [{"name": "invoice", "fields": [
        {"key": "title", "type": "text"}]}]}
    world.reach = _viewer(older)
    assert _call() == (404, "Not found")
    assert "file" not in world.trace


def test_a_viewer_reads_when_the_install_declares_get_and_the_key(world) -> None:
    world.reach = _viewer()
    status, _ = _call()
    assert status == 200
    assert world.trace == ["session", "reach", "object", "live", "record", "file"]


def test_a_viewer_reads_only_at_the_live_version_and_only_a_newer_file(world) -> None:
    """D13c round 2 (P0) and D13c-3. A viewer of an older version gets 404
    before the record. A file whose row holds another version, or no version,
    gets 404, also when the file is newer than the publish of the live version
    (the race of a late commit). A file of the live version that is older
    than the publish still serves: the rule compares numbers, never times.
    The owner reads each, with no read of the live version. Mutations: drop
    the install check, put the time compare back, or let NULL through, and
    this goes red."""
    world.reach = _viewer()
    world.live = resolve.LiveVersion(version=2, published_at=PUBLISHED, manifest=_MANIFEST)
    assert _call() == (404, "Not found")
    assert "record" not in world.trace
    world.live = resolve.LiveVersion(version=1, published_at=PUBLISHED, manifest=_MANIFEST)
    # A file of version 0 that committed after the publish of version 1.
    world.file = _file(made=PUBLISHED + timedelta(minutes=5), version=0)
    assert _call() == (404, "Not found")
    # A row with no version is closed to a viewer, at any time.
    world.file = _file(made=PUBLISHED + timedelta(minutes=5), version=None)
    assert _call() == (404, "Not found")
    # The live version on the row serves, also for a row older than the publish.
    world.file = _file(made=PUBLISHED - timedelta(seconds=1), version=1)
    assert _call()[0] == 200
    world.live = None
    assert _call() == (404, "Not found")
    world.trace.clear()
    world.reach = _owner()
    world.file = _file(version=None)
    assert _call()[0] == 200
    assert "live" not in world.trace


def test_a_many_field_holds_a_list_of_ids(world) -> None:
    world.reach = _owner()
    world.record = _record({"pdf": [{"id": OTHER}, {"id": FID}]})
    assert _call()[0] == 200


def test_a_file_the_store_does_not_find_is_404(world) -> None:
    world.reach, world.file = _owner(), None
    assert _call() == (404, "Not found")


# ── e. The slot ────────────────────────────────────────────────────────────


def test_a_viewer_takes_a_reader_slot(world) -> None:
    world.reach = _viewer()
    _call()
    assert world.slots == [(ORG, True)]


def test_a_viewer_past_the_cap_gets_503_and_reads_nothing(world) -> None:
    world.reach, world.slot_ok = _viewer(), False
    status, detail = _call()
    assert status == 503 and detail["code"] == "store_busy"
    assert world.trace == ["session", "reach"]


# ── d. The headers ─────────────────────────────────────────────────────────


def test_a_pdf_is_inline_with_the_three_headers(world) -> None:
    world.reach = _owner()
    _, got = _call()
    assert got.headers["content-type"] == "application/pdf"
    assert got.headers["content-disposition"].startswith('inline; filename="Invoice_1.pdf"')
    assert got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["cache-control"] == "private, no-store"


@pytest.mark.parametrize("mime", ["image/png", "image/jpeg", "text/html"])
def test_each_other_type_is_an_attachment(world, mime) -> None:
    world.reach, world.file = _owner(), _file(mime=mime, name='a"\r\nb.html')
    _, got = _call()
    disp = got.headers["content-disposition"]
    assert disp.startswith("attachment;")
    assert "\r" not in disp and "\n" not in disp and disp.count('"') == 2
    assert got.headers["x-content-type-options"] == "nosniff"


# ── The resolver ───────────────────────────────────────────────────────────


def test_the_resolver_reads_the_owner_first_and_the_install_second(monkeypatch) -> None:
    calls: list[str] = []

    async def _get(db, member, pid):
        calls.append("owner")
        return None

    async def _app(db, *, viewer, app_id):
        calls.append("install")
        return "APP"

    monkeypatch.setattr(reach.packages_store, "get_package", _get)
    monkeypatch.setattr(reach._viewer, "installed_app", _app)
    monkeypatch.setattr(get_settings(), "package_host_orgs", ORG)
    got = asyncio.run(reach.reach_package(object(), ANA, ORG, PID))
    assert got is not None and got.app == "APP" and calls == ["owner", "install"]
    monkeypatch.setattr(get_settings(), "package_host_orgs", "")
    calls.clear()
    assert asyncio.run(reach.reach_package(object(), ANA, ORG, PID)) is None
    assert calls == ["owner"]


def test_views_uses_the_shared_resolver() -> None:
    src = (_ROOT / "apps/services/gateway/gateway/routes/studio/views.py").read_text(
        encoding="utf-8")
    assert "reach_package(" in src and "installed_app(" not in src
    assert "get_package(" not in src


# ── f. The migration and the one SQL module ────────────────────────────────


def test_the_migration_is_tenant_scoped_and_expand_only() -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")
    body = "\n".join(re.sub(r"--.*$", "", line) for line in sql.splitlines())
    assert re.search(r"REFERENCES organization \(id\) ON DELETE CASCADE\s+"
                     r"DEFAULT current_setting\('app.tenant_id', true\)::uuid", body)
    assert "ARRAY['studio_record_files']" in body
    assert "'ALTER TABLE %I FORCE  ROW LEVEL SECURITY'" in body
    assert "AND relforcerowsecurity" in body
    assert "'WITH CHECK (organization_id = current_setting(''app.tenant_id'', true)::uuid)'" in body
    assert ("FOREIGN KEY (organization_id, package_id)\n"
            "        REFERENCES apps (organization_id, id) ON DELETE CASCADE") in body
    assert ("FOREIGN KEY (organization_id, object_id, record_id)\n"
            "        REFERENCES studio_records (organization_id, object_id, id) "
            "ON DELETE CASCADE") in body
    assert "size_bytes BETWEEN 0 AND 10000000 AND size_bytes = octet_length(content)" in body
    assert "mime IN ('application/pdf', 'image/png', 'image/jpeg')" in body
    assert "ON studio_record_files (organization_id, record_id)" in body
    for word in ("DROP TABLE", "DROP COLUMN", "RENAME", "ALTER COLUMN", "DROP INDEX",
                 "attachments"):
        assert word not in body.upper() if word.isupper() else word not in body, word


def test_the_cap_of_the_store_is_the_cap_of_the_table_and_the_renderer() -> None:
    from gateway.pdf_render import MAX_DOCUMENT_PDF_BYTES
    assert files_store.MAX_FILE_BYTES == MAX_DOCUMENT_PDF_BYTES == 10_000_000


_TABLE_SQL = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+studio_record_files\b",
                        re.IGNORECASE)


def test_one_module_runs_sql_on_the_table() -> None:
    hits = sorted(
        p.relative_to(_ROOT).as_posix()
        for top in ("apps", "packages") for p in (_ROOT / top).rglob("*.py")
        if "node_modules" not in p.parts and ".venv" not in p.parts
        and _TABLE_SQL.search(p.read_text(encoding="utf-8", errors="replace")))
    assert hits == ["apps/services/gateway/gateway/studio/files_store.py"], hits


def test_the_route_module_runs_no_sql() -> None:
    src = _ROUTE.read_text(encoding="utf-8")
    for word in (r"\btext\(", r"\.execute\(", r"\bsqlalchemy\b", r"\bstudio_record_files\b"):
        assert re.search(word, src) is None, word


def test_each_read_statement_names_the_bound_org() -> None:
    assert f"organization_id = {files_store._BOUND_ORG}" in files_store._READ_SQL
    assert "organization_id" not in files_store._INSERT_SQL


def test_put_file_refuses_a_bad_file_before_a_statement() -> None:
    class _Db:
        async def execute(self, *a: Any, **k: Any) -> Any:  # pragma: no cover
            raise AssertionError("no statement")

    base = dict(package_id=PID, object_id=OID, record_id=RID, field_key="pdf",
                name="a.pdf", mime="application/pdf", content=b"x", app_version=1)
    for change in ({"mime": "text/html"}, {"content": b"x" * 10_000_001}, {"name": ""},
                   {"field_key": "Bad"}, {"record_id": "x"}, {"app_version": 0},
                   {"app_version": True}, {"app_version": "1"}):
        with pytest.raises(files_store.FileStoreError):
            asyncio.run(files_store.put_file(_Db(), ANA, **{**base, **change}))


def test_the_version_migration_is_expand_only() -> None:
    """D13c-3, slice 4771b (R6). One nullable column with no default, a CHECK
    that goes in only while ``pg_constraint`` lacks its name, and
    ``lock_timeout`` before the ALTER. No drop, no rename, no change of a
    column, and no NOT NULL. The file does not hold the text by which the
    tests find 523, so ``_MIGRATION`` still names 523."""
    raw = _VERSION_MIGRATION.read_text(encoding="utf-8")
    assert _VERSION_MIGRATION != _MIGRATION
    assert "CREATE TABLE IF NOT EXISTS studio_record_files" not in raw
    body = "\n".join(re.sub(r"--.*$", "", line) for line in raw.splitlines())
    assert "ALTER TABLE studio_record_files ADD COLUMN IF NOT EXISTS app_version INTEGER;" in body
    lock = body.index("SET LOCAL lock_timeout")
    assert lock < body.index("ALTER TABLE studio_record_files")
    assert "conname = 'studio_record_files_app_version'" in body
    assert "app_version IS NULL OR app_version >= 1" in body
    upper = body.upper()
    for word in ("DROP ", "RENAME", "ALTER COLUMN", "SET NOT NULL", "NOT NULL", "DEFAULT",
                 "UPDATE ", "DELETE ", "CREATE TABLE"):
        assert word not in upper, word


def test_the_store_writes_and_reads_the_version() -> None:
    """D13c-3, slice 4771b. ``put_file`` names the column and binds the
    version. ``read_file`` selects it and returns it, and NULL reads as None.
    Mutation: drop ``app_version`` from the INSERT or the SELECT, and this
    goes red."""
    assert "created_by, app_version, source) " in files_store._INSERT_SQL
    assert ":version, 'render')" in files_store._INSERT_SQL
    assert "created_at, app_version, object_key" in files_store._READ_SQL
    seen: dict[str, Any] = {}

    class _Db:
        def __init__(self, row: Any) -> None:
            self.row = row

        async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
            seen.update(params)
            return SimpleNamespace(first=lambda: self.row)

    for version in (3, None):
        fid = asyncio.run(files_store.put_file(
            _Db((FID,)), ANA, package_id=PID, object_id=OID, record_id=RID, field_key="pdf",
            name="a.pdf", mime="application/pdf", content=b"x", app_version=version))
        assert fid == FID and seen["version"] == version
        got = asyncio.run(files_store.read_file(
            _Db((FID, "a.pdf", "application/pdf", 1, b"x", PUBLISHED, version,
                 None, "render", None, None)),
            package_id=PID, object_id=OID, record_id=RID, field_key="pdf", file_id=FID))
        assert got is not None and got.app_version == version


def test_the_drop_sql_names_the_bound_org_and_the_field() -> None:
    """D13c-3. The sweep of a render deletes the older rows of ONE field of
    ONE record in the bound org, and keeps the new row. Mutations: drop the
    field filter, or drop ``id <>``, and this goes red (the R8 twin too)."""
    sql = files_store._DROP_SQL
    assert sql.startswith("DELETE FROM studio_record_files ")
    assert f"organization_id = {files_store._BOUND_ORG}" in sql
    for bind in ("package_id = CAST(:pid AS uuid)", "object_id = CAST(:oid AS uuid)",
                 "record_id = CAST(:rid AS uuid)", "field_key = :key",
                 "id <> CAST(:keep AS uuid)"):
        assert bind in sql, bind
    seen: dict[str, Any] = {}

    class _Db:
        async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
            seen.update(params, sql=str(stmt))
            return SimpleNamespace(rowcount=2)

    got = asyncio.run(files_store.drop_replaced(
        _Db(), package_id=PID, object_id=OID, record_id=RID, field_key="pdf", keep_id=FID))
    assert got == 2 and seen["sql"] == sql
    assert (seen["pid"], seen["oid"], seen["rid"], seen["key"], seen["keep"]) == (
        PID, OID, RID, "pdf", FID)

    class _NoDb:
        async def execute(self, *a: Any, **k: Any) -> Any:  # pragma: no cover
            raise AssertionError("no statement")

    base = dict(package_id=PID, object_id=OID, record_id=RID, field_key="pdf", keep_id=FID)
    for change in ({"keep_id": "x"}, {"field_key": "Bad"}, {"record_id": ""}):
        with pytest.raises(files_store.FileStoreError):
            asyncio.run(files_store.drop_replaced(_NoDb(), **{**base, **change}))


# ── The binds of the read, the I1a gate, a busy store and the viewer type ──


def test_the_read_sql_binds_the_record_and_the_field_key_and_the_call_passes_them() -> None:
    sql = files_store._READ_SQL
    assert "record_id = CAST(:rid AS uuid)" in sql and "field_key = :key" in sql
    seen: dict[str, Any] = {}

    class _Db:
        async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
            seen.update(params)
            return SimpleNamespace(first=lambda: None)

    got = asyncio.run(files_store.read_file(
        _Db(), package_id=PID, object_id=OID, record_id=RID, field_key="pdf", file_id=FID))
    assert got is None
    assert seen["rid"] == RID and seen["key"] == "pdf" and seen["fid"] == FID


def test_the_i1a_gate_refusal_is_404_and_the_route_calls_the_door_helper(
        world, monkeypatch) -> None:
    calls: list[Any] = []

    async def _needs(db: Any, member: str, manifest: dict[str, Any], action: str,
                     preview: bool = False, *, org: Any) -> bool:
        calls.append((member, action, org))
        return True

    assert files._needs_connection.__module__ == "gateway.routes.studio.invoke"
    monkeypatch.setattr(files, "_needs_connection", _needs)
    world.reach = _viewer()
    assert _call() == (404, "Not found")
    assert calls == [(ANA, "show", ORG)]
    assert "record" not in world.trace and "file" not in world.trace


def test_the_i1a_gate_off_serves_a_viewer_whose_manifest_names_a_connection(world) -> None:
    """With the gate off, the connections of the manifest change nothing."""
    world.reach = _viewer({**_MANIFEST, "connections": ["mcp:none"]})
    assert _call()[0] == 200


def test_a_busy_store_is_503_with_retry_after_and_not_404(world, monkeypatch) -> None:
    async def _busy(*a: Any, **k: Any) -> Any:
        raise files.objects_store.StoreBusy("busy")

    monkeypatch.setattr(files.objects_store, "get_record", _busy)
    world.reach = _owner()
    try:
        asyncio.run(files.get_record_file(PID, "invoice", RID, FID, user=_user()))
    except HTTPException as exc:
        assert exc.status_code == 503 and exc.detail["code"] == "store_busy"
        assert "Retry-After" in exc.headers
    else:  # pragma: no cover
        raise AssertionError("no 503")


def test_a_viewer_takes_the_field_type_of_the_installed_version(world) -> None:
    """The draft row calls ``pdf`` a file. The installed version calls it text."""
    retyped = {**_MANIFEST, "objects": [{"name": "invoice", "fields": [
        {"key": "title", "type": "text"}, {"key": "pdf", "type": "text"}]}]}
    world.reach = _viewer(retyped)
    assert _call() == (404, "Not found")
    assert "file" not in world.trace
    world.reach = _owner()
    assert _call()[0] == 200


# ── i. STU-FILE slice 1: the upload columns, the migrations and the store ───
#
# Row: ``project-docs/specs/ai_studio_rows/STU-FILE.md``, slice 1 (task 5769).
# The R8 twin is ``tests/unit/test_studio_file_upload_r8.py``.

#: STU-FILE slice 1: the file that adds the upload columns, found by content (R1).
_UPLOAD_MIGRATION = next(
    p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
    if "ALTER TABLE studio_record_files ADD COLUMN IF NOT EXISTS object_key"
    in p.read_text(encoding="utf-8"))
#: STU-FILE slice 1: the file of the rate index, found by content (R1).
_RATE_MIGRATION = next(
    p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
    if "CREATE INDEX CONCURRENTLY IF NOT EXISTS studio_upload_rate_idx"
    in p.read_text(encoding="utf-8"))
_STORE = _ROOT / "apps/services/gateway/gateway/studio/files_store.py"
KEY = f"{ORG}/studio-files/{'a' * 32}"
SHA = "b" * 64


def _sql_body(path: Path) -> str:
    """The SQL of a migration with each ``--`` comment removed."""
    return "\n".join(re.sub(r"--.*$", "", line)
                     for line in path.read_text(encoding="utf-8").splitlines())


def test_the_upload_migration_is_expand_only() -> None:
    """STU-FILE Q4 (R6). Four nullable columns with no default, exactly the two
    ``DROP NOT NULL`` lines of the row, eight CHECKs that each go in only
    while ``pg_constraint`` lacks the name, three indexes, and lock_timeout
    before the first ALTER. No SET NOT NULL, no RENAME, no DROP COLUMN, no
    TYPE change, no backfill and no new table. The file does not hold the
    texts by which the tests find 523 and 595. Mutation: add ``SET NOT
    NULL`` or a third ``DROP NOT NULL``, and this goes red."""
    raw = _UPLOAD_MIGRATION.read_text(encoding="utf-8")
    assert _UPLOAD_MIGRATION not in (_MIGRATION, _VERSION_MIGRATION)
    assert "CREATE TABLE IF NOT EXISTS studio_record_files" not in raw
    assert "ADD COLUMN IF NOT EXISTS app_version" not in raw
    body = _sql_body(_UPLOAD_MIGRATION)
    upper = body.upper()
    assert upper.index("SET LOCAL LOCK_TIMEOUT") < upper.index("ALTER TABLE")
    for column, kind in (("source", "TEXT"), ("object_key", "TEXT"), ("sha256", "TEXT"),
                         ("released_at", "TIMESTAMPTZ")):
        assert (f"ALTER TABLE studio_record_files ADD COLUMN IF NOT EXISTS {column} {kind};"
                in body), column
    drops = re.findall(r"ALTER COLUMN (\w+) DROP NOT NULL", body)
    assert drops == ["content", "record_id"]
    assert upper.count("NOT NULL") == upper.count("DROP NOT NULL") + upper.count(
        "IS NOT NULL")
    for word in (r"SET\s+NOT\s+NULL", r"\bRENAME\b", r"DROP\s+COLUMN", r"\bTYPE\b",
                 r"\bDEFAULT\b", r"DROP\s+TABLE", r"DROP\s+INDEX", r"DROP\s+CONSTRAINT",
                 r"\bUPDATE\b", r"\bDELETE\b", r"CREATE\s+TABLE", r"\bINSERT\b"):
        assert re.search(word, upper) is None, word
    for check in ("source IS NULL OR source IN ('render', 'upload')",
                  "(content IS NULL) <> (object_key IS NULL)",
                  "object_key IS NULL OR object_key ~ "
                  "'^[0-9a-f-]{36}/studio-files/[0-9a-f]{32}$'",
                  "object_key IS NULL OR split_part(object_key, '/', 1) = "
                  "organization_id::text",
                  "record_id IS NOT NULL OR source IS NOT DISTINCT FROM 'upload'",
                  "released_at IS NULL OR source IS NOT DISTINCT FROM 'upload'",
                  "(source IS NOT DISTINCT FROM 'upload') = (object_key IS NOT NULL)",
                  "sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$'"):
        assert check in body, check
    # A NULL source is a render from before 660. A rule on the source that
    # compares with `=` gives NULL for it, and a CHECK passes on NULL.
    assert re.search(r"OR source = 'upload'", body) is None
    assert "FROM pg_constraint" in body and "conname = c.name" in body
    names = re.findall(r"CREATE (?:UNIQUE )?INDEX IF NOT EXISTS (\w+)", body)
    assert names == ["studio_upload_key_idx", "studio_upload_staged_idx",
                     "studio_upload_released_idx"]
    assert not any(n.startswith("studio_record_files") for n in names)
    assert "ON studio_record_files (object_key) WHERE object_key IS NOT NULL" in body
    assert ("ON studio_record_files (organization_id, created_by, created_at)\n"
            "    WHERE record_id IS NULL") in body
    assert ("ON studio_record_files (organization_id, released_at)\n"
            "    WHERE released_at IS NOT NULL") in body


def test_the_rate_migration_builds_concurrently_with_no_transaction() -> None:
    """STU-FILE Q4. ``app_audit`` takes a row for each action of the door, so
    the rate index builds CONCURRENTLY, in a file with no BEGIN, as 635. A DO
    block drops an INVALID leftover first, and lock_timeout rises for the
    build. The predicate of the index is the text of ``UPLOAD_RATE_SQL``."""
    body = _sql_body(_RATE_MIGRATION)
    assert _RATE_MIGRATION != _UPLOAD_MIGRATION
    assert re.search(r"^\s*(BEGIN|COMMIT)\s*;", body, re.MULTILINE | re.IGNORECASE) is None
    create = body.index("CREATE INDEX CONCURRENTLY IF NOT EXISTS studio_upload_rate_idx")
    assert body.index("NOT i.indisvalid") < body.index("SET lock_timeout = '10min';") < create
    assert body.index("RESET lock_timeout;") > create
    assert ("ON app_audit (app_id, user_email, at)\n    WHERE detail->>'op' = 'upload';"
            in body)
    assert "detail->>'op' = 'upload'" in files_store.UPLOAD_RATE_SQL
    upper = body.upper()
    for word in ("DROP TABLE", "DROP COLUMN", "ALTER TABLE", "RENAME", "UPDATE ", "DELETE "):
        assert word not in upper, word


def _sql_constants() -> dict[str, str]:
    """Each module-level SQL text of the store, by name."""
    return {k: v for k, v in vars(files_store).items()
            if isinstance(v, str) and k.endswith("_SQL")}


def test_each_sql_text_is_a_module_constant() -> None:
    """Each ``text(...)`` of the store takes a module constant, so the scans
    below see every statement. Mutation: inline a statement into a call, and
    this goes red."""
    tree = ast.parse(_STORE.read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "text"]
    assert calls
    names = set(_sql_constants())
    for call in calls:
        assert len(call.args) == 1 and isinstance(call.args[0], ast.Name), ast.unparse(call)
        assert call.args[0].id in names, call.args[0].id


_TABLE_REF = re.compile(r"\b(?:FROM|UPDATE)\s+studio_record_files\b")


def test_each_upload_statement_names_the_bound_org() -> None:
    """R5. Each statement that reads, changes or deletes rows of the table
    filters on the bound org, once for each place that names the table (a
    subselect too). No INSERT names the org: the column DEFAULT reads the bound
    tenant. Mutation: drop the org filter of the subselect of the stale sweep,
    and this goes red."""
    bound = f"organization_id = {files_store._BOUND_ORG}"
    seen = 0
    for name, sql in _sql_constants().items():
        if "studio_record_files" not in sql:
            continue
        seen += 1
        if sql.startswith("INSERT INTO studio_record_files"):
            columns = sql[sql.index("(") + 1:sql.index(")")]
            assert "organization_id" not in columns, name
            assert bound not in sql, name
            continue
        refs = len(_TABLE_REF.findall(sql))
        assert refs >= 1 and sql.count(bound) >= refs, name
    assert seen >= 13


#: The columns that no statement may change once a row exists (STU-FILE Q3).
_FROZEN = ("name", "mime", "size_bytes", "object_key", "sha256")
_SET_CLAUSE = re.compile(
    r"\b(?:UPDATE\s+\w+|DO\s+UPDATE)\s+SET\s+(.*?)(?=\bWHERE\b|\bRETURNING\b|\bFROM\b|$)",
    re.IGNORECASE | re.DOTALL)


def _frozen_writes(sql: str) -> list[str]:
    """The frozen columns that a SET of *sql* assigns: a plain UPDATE, and an
    upsert with ``ON CONFLICT ... DO UPDATE SET``."""
    hits: list[str] = []
    for clause in _SET_CLAUSE.findall(sql):
        for column in _FROZEN:
            if re.search(rf"(?:^|[\s,(]){column}\s*=", clause, re.IGNORECASE):
                hits.append(column)
    return hits


def test_the_frozen_scan_sees_each_form() -> None:
    """The scan of the next test, on texts that must be red and texts that
    must stay green. A column in a WHERE is no write."""
    for bad in ("UPDATE studio_record_files SET name = :n WHERE id = :i",
                "UPDATE studio_record_files SET record_id = :r, mime = :m WHERE id = :i",
                "update studio_record_files set size_bytes=1",
                "INSERT INTO studio_record_files (id, name) VALUES (:i, :n) "
                "ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name",
                "INSERT INTO studio_record_files (id) VALUES (:i) ON CONFLICT (object_key) "
                "DO UPDATE SET object_key = EXCLUDED.object_key, sha256 = EXCLUDED.sha256 "
                "RETURNING id"):
        assert _frozen_writes(bad), bad
    for good in ("UPDATE studio_record_files SET record_id = :r WHERE name = :n "
                 "AND mime = :m RETURNING name, size_bytes",
                 "UPDATE studio_record_files SET released_at = now() WHERE sha256 = :s",
                 "INSERT INTO studio_record_files (name, mime) VALUES (:n, :m) "
                 "ON CONFLICT DO NOTHING"):
        assert _frozen_writes(good) == [], good


def test_no_statement_updates_the_name_type_or_size() -> None:
    """STU-FILE Q3. No statement of the store changes the name, the type, the
    size, the key or the digest of a row, also through an upsert. So the names
    of ``card.files`` match the rows that the write claims. Mutation: give
    ``_STAGE_SQL`` an ``ON CONFLICT (object_key) DO UPDATE SET name =
    EXCLUDED.name``, and this goes red."""
    hits = {name: _frozen_writes(sql) for name, sql in _sql_constants().items()}
    assert {k: v for k, v in hits.items() if v} == {}
    updates = [n for n, sql in _sql_constants().items() if re.search(r"\bUPDATE\b", sql)]
    assert sorted(updates) == ["_CLAIM_SQL", "_DROP_RELEASED_SQL", "_DROP_STALE_SQL",
                               "_RELEASE_SQL"]


@pytest.mark.parametrize("name", ["_DROP_STALE_SQL", "_DROP_RELEASED_SQL"])
def test_the_stale_sql_holds_its_predicate_outside_the_subselect(name) -> None:
    """STU-FILE Q9. The predicate goes in the OUTER WHERE and in the subselect,
    and the subselect skips a locked row. So after a wait on a claim, the outer
    predicate reads the row again, and the sweep never deletes a row that a
    claim committed. Mutation: drop the outer ``record_id IS NULL``, and this
    goes red."""
    sql = getattr(files_store, name)
    outer, inner = sql.split("AND id = ANY(ARRAY(", 1)
    pred = ("record_id IS NULL AND created_at < :cutoff" if name == "_DROP_STALE_SQL"
            else "released_at IS NOT NULL AND released_at < :cutoff")
    bound = f"organization_id = {files_store._BOUND_ORG}"
    assert outer.startswith("DELETE FROM studio_record_files ")
    assert pred in outer and bound in outer
    assert pred in inner and bound in inner
    assert inner.rstrip(")").endswith("LIMIT :n FOR UPDATE SKIP LOCKED")


def test_the_claim_binds_each_column_and_the_member() -> None:
    """STU-FILE Q3. The claim binds the org, the package, the object, the field
    of each id and the member, and takes a staged, unreleased upload only.
    The R8 twin runs each bind on a real database."""
    sql = files_store._CLAIM_SQL
    assert sql.startswith("UPDATE studio_record_files SET record_id = CAST(:rid AS uuid) ")
    for part in (f"organization_id = {files_store._BOUND_ORG}",
                 "package_id = CAST(:pid AS uuid)", "object_id = CAST(:oid AS uuid)",
                 "record_id IS NULL", "source = 'upload'", "released_at IS NULL",
                 "created_by = lower(:me)", "id = ANY(CAST(:fids AS uuid[]))",
                 files_store._PAIRS):
        assert part in sql, part
    release = files_store._RELEASE_SQL
    for part in ("record_id = CAST(:rid AS uuid)", "source = 'upload'",
                 "released_at IS NULL", files_store._PAIRS):
        assert part in release, part
    assert "released_at IS NULL" in files_store._HELD_SQL
    assert "released_at IS NULL" in files_store._READ_SQL


def test_the_read_takes_the_bytes_of_a_render_row_only() -> None:
    """STU-FILE Q7. The read selects ``content`` only for a row with no key,
    so the bytes of an upload never pass through Postgres."""
    sql = files_store._READ_SQL
    assert "CASE WHEN object_key IS NULL THEN content END" in sql
    assert re.search(r"(?<!THEN )\bcontent\b(?! END)", sql) is None


def test_the_store_writes_each_source() -> None:
    assert "'render')" in files_store._INSERT_SQL and "object_key" not in files_store._INSERT_SQL
    assert "NULL, 'upload', :object_key, :sha256)" in files_store._STAGE_SQL
    assert "VALUES (CAST(:pid AS uuid), CAST(:oid AS uuid), NULL," in files_store._STAGE_SQL
    assert files_store.UPLOAD_SLUG == "studio-files"


class _NoDb:
    async def execute(self, *a: Any, **k: Any) -> Any:  # pragma: no cover
        raise AssertionError("no statement")


def _stage(**change: Any) -> Any:
    base = dict(package_id=PID, object_id=OID, field_key="pdf", name="a.pdf",
                mime="application/pdf", size_bytes=3, object_key=KEY, sha256=SHA)
    return files_store.stage_file(_NoDb(), ANA, **{**base, **change})


@pytest.mark.parametrize("change", [
    {"mime": "image/svg+xml"}, {"size_bytes": 10_000_001}, {"size_bytes": -1},
    {"size_bytes": True}, {"name": ""}, {"name": "x" * 256}, {"field_key": "Bad"},
    {"package_id": "x"}, {"object_key": f"{ORG}/tasks/{'a' * 32}"},
    {"object_key": f"{ORG}/studio-files/{'a' * 32}.pdf"}, {"object_key": None},
    {"sha256": "B" * 64}, {"sha256": "b" * 63}])
def test_stage_file_refuses_a_bad_upload_before_a_statement(change) -> None:
    with pytest.raises(files_store.FileStoreError):
        asyncio.run(_stage(**change))


def test_stage_file_refuses_no_member() -> None:
    with pytest.raises(files_store.FileStoreError):
        asyncio.run(files_store.stage_file(
            _NoDb(), " ", package_id=PID, object_id=OID, field_key="pdf", name="a.pdf",
            mime="application/pdf", size_bytes=3, object_key=KEY, sha256=SHA))


def test_stage_file_binds_the_member_in_lower_case_and_the_key() -> None:
    seen: dict[str, Any] = {}

    class _Db:
        async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
            seen.update(params, sql=str(stmt))
            return SimpleNamespace(first=lambda: (FID,))

    got = asyncio.run(files_store.stage_file(
        _Db(), "Ana@Example.Test", package_id=PID, object_id=OID, field_key="pdf",
        name="a.pdf", mime="image/png", size_bytes=3, object_key=KEY, sha256=SHA))
    assert got == FID and seen["sql"] == files_store._STAGE_SQL
    assert (seen["me"], seen["object_key"], seen["sha256"], seen["size"]) == (
        "ana@example.test", KEY, SHA, 3)


def test_each_pair_function_runs_no_statement_with_no_pair_and_refuses_a_bad_id() -> None:
    base = {"package_id": PID, "object_id": OID}
    assert asyncio.run(files_store.claim_staged(_NoDb(), ANA, **base, record_id=RID,
                                                wanted=[])) == set()
    assert asyncio.run(files_store.release_files(_NoDb(), **base, record_id=RID,
                                                 released=[])) == 0
    assert asyncio.run(files_store.describe(_NoDb(), ANA, **base, wanted=[])) == []
    assert asyncio.run(files_store.held_keys(_NoDb(), [])) == set()
    for call in (
            files_store.claim_staged(_NoDb(), ANA, **base, record_id=RID, wanted=[("pdf", "x")]),
            files_store.claim_staged(_NoDb(), ANA, **base, record_id="x", wanted=[("pdf", FID)]),
            files_store.claim_staged(_NoDb(), "", **base, record_id=RID, wanted=[("pdf", FID)]),
            files_store.release_files(_NoDb(), **base, record_id=RID, released=[("Bad", FID)]),
            files_store.describe(_NoDb(), ANA, **base, wanted=[("pdf", "x")]),
            files_store.held_keys(_NoDb(), [KEY] * 1001),
            files_store.drop_stale_staged(_NoDb(), cutoff=PUBLISHED, limit=501),
            files_store.drop_released(_NoDb(), cutoff=PUBLISHED, limit=0)):
        with pytest.raises(files_store.FileStoreError):
            asyncio.run(call)

