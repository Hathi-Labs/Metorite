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
                        slots=[], slot_ok=True, open_sessions=0, reader_held=0, opened=[],
                        live=resolve.LiveVersion(version=1, published_at=PUBLISHED,
                                                 manifest=_MANIFEST))
    monkeypatch.setattr(get_settings(), "studio_orgs", ORG)
    files._STREAMS_IN_FLIGHT.clear()

    @contextlib.asynccontextmanager
    async def _session() -> AsyncIterator[object]:
        w.trace.append("session")
        w.open_sessions += 1
        try:
            yield object()
        finally:
            w.open_sessions -= 1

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
        w.reader_held += 1
        try:
            yield wanted and w.slot_ok
        finally:
            w.reader_held -= 1

    async def _no_stream(key: str, **kw: Any) -> Any:
        # STU-FILE slice 4: a render row never opens the object store.
        w.opened.append((key, kw))
        raise AssertionError("a render row opened the object store")

    async def _live(db: Any, *, app_id: str) -> Any:
        w.trace.append("live")
        assert app_id == PID
        return w.live

    async def _runs(db: Any, owned: Any) -> Any:
        # STU-RUN-2: the published version of this package equals its draft.
        return owned

    monkeypatch.setattr(files, "_tenant_session", _session)
    monkeypatch.setattr(files, "live_package", _runs)
    monkeypatch.setattr(files, "reach_package", _reach)
    monkeypatch.setattr(files.objects_store, "get_object_by_name", _get_object)
    monkeypatch.setattr(files.objects_store, "get_record", _get_record)
    monkeypatch.setattr(files.files_store, "read_file", _read)
    monkeypatch.setattr(files, "_reader_slot", _slot)
    monkeypatch.setattr(files._resolve, "live_version", _live)
    monkeypatch.setattr(files.object_store, "iter_chunks", _no_stream)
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
                     preview: bool = False, *, org: Any, install: Any) -> bool:
        calls.append((member, action, org, install))
        return True

    assert files._needs_connection.__module__ == "gateway.routes.studio.invoke"
    monkeypatch.setattr(files, "_needs_connection", _needs)
    world.reach = _viewer()
    assert _call() == (404, "Not found")
    # SHARE-1f: with the roles off, no install goes with the call, as before.
    assert calls == [(ANA, "show", ORG, None)]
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
    # A NULL source is a render from before 673. A rule on the source that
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


_TABLE_REF = re.compile(r"\b(?:FROM|UPDATE)\s+(?:studio_record_files|studio_backup_files|app_audit)\b")


def test_each_upload_statement_names_the_bound_org() -> None:
    """R5. Each statement that reads, changes or deletes rows of the table, or
    reads ``app_audit`` (the rate), filters on the bound org, once for each
    place that names a table (a subselect too). No INSERT names the org: the
    column DEFAULT reads the bound tenant. Mutation: drop the org filter of the
    subselect of the stale sweep, or of ``UPLOAD_RATE_SQL``, and this goes red."""
    bound = f"organization_id = {files_store._BOUND_ORG}"
    seen = 0
    assert "FROM app_audit" in files_store.UPLOAD_RATE_SQL
    for name, sql in _sql_constants().items():
        if "studio_record_files" not in sql and "app_audit" not in sql:
            continue
        seen += 1
        if sql.startswith("INSERT INTO studio_record_files"):
            columns = sql[sql.index("(") + 1:sql.index(")")]
            assert "organization_id" not in columns, name
            # STU-MCP S3b-2 and S3c: the rows that go back come from a backup of the bound org.
            reads = "studio_backup_files" in sql
            assert sql.count(bound) == reads, name
            continue
        refs = len(_TABLE_REF.findall(sql))
        assert refs >= 1 and sql.count(bound) >= refs, name
    assert seen >= 14


#: The columns that no statement may change once a row exists (STU-FILE Q3).
_FROZEN = ("name", "mime", "size_bytes", "object_key", "sha256")
#: The SET clause of an UPDATE, with or without an alias (``UPDATE t AS f
#: SET``, ``UPDATE t f SET``, ``UPDATE ONLY t SET``), and of an upsert
#: (``DO UPDATE SET``), up to the next clause.
_SET_CLAUSE = re.compile(
    r"\b(?:UPDATE\s+(?:ONLY\s+)?[\w.]+(?:\s+(?:AS\s+)?(?!SET\b)\w+)?|DO\s+UPDATE)"
    r"\s+SET\s+(.*?)(?=\bWHERE\b|\bRETURNING\b|\bFROM\b|$)",
    re.IGNORECASE | re.DOTALL)
#: The column list of the row form ``SET (a, b) = (...)``.
_SET_ROW = re.compile(r"\(([^()]*)\)\s*=", re.DOTALL)


def _frozen_writes(sql: str) -> list[str]:
    """The frozen columns that a SET of *sql* assigns: a plain UPDATE (an
    alias too), an upsert with ``ON CONFLICT ... DO UPDATE SET``, a column
    with an alias prefix, and the row form ``SET (a, b) = (...)``."""
    hits: list[str] = []
    for clause in _SET_CLAUSE.findall(sql):
        rows = [c.strip().rsplit(".", 1)[-1].lower() for group in _SET_ROW.findall(clause)
                for c in group.split(",")]
        for column in _FROZEN:
            if column in rows or re.search(rf"(?:^|[\s,(.]){column}\s*=", clause,
                                           re.IGNORECASE):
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
                "RETURNING id",
                # An alias, with AS and without, and a column with the alias prefix.
                "UPDATE studio_record_files AS f SET record_id = :r, name = :n WHERE f.id = :i",
                "UPDATE studio_record_files f SET mime = :m WHERE f.id = :i",
                "UPDATE ONLY studio_record_files SET size_bytes = 1",
                "UPDATE studio_record_files AS f SET f.name = :n",
                # The row form.
                "UPDATE studio_record_files SET (record_id, name) = (:r, :n) WHERE id = :i",
                "UPDATE studio_record_files AS f SET (record_id,\n sha256) = "
                "(SELECT :r, :h) WHERE f.id = :i"):
        assert _frozen_writes(bad), bad
    for good in ("UPDATE studio_record_files SET record_id = :r WHERE name = :n "
                 "AND mime = :m RETURNING name, size_bytes",
                 "UPDATE studio_record_files SET released_at = now() WHERE sha256 = :s",
                 "INSERT INTO studio_record_files (name, mime) VALUES (:n, :m) "
                 "ON CONFLICT DO NOTHING",
                 "UPDATE studio_record_files AS f SET (record_id, released_at) = "
                 "(:r, now()) WHERE f.name = :n"):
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
                               "_RELEASE_SQL", "_RENEW_RENDERS_SQL"]
    # STU-MCP S3c: a restore gives a render the number of the new version, and nothing else.
    assert files_store._RENEW_RENDERS_SQL.startswith(
        "UPDATE studio_record_files f SET app_version = CAST(:version AS integer) FROM ")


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
    if name == "_DROP_RELEASED_SQL":
        # Slice 5: the delete answers the keys, so the sweep can audit them.
        assert inner.endswith(")) RETURNING object_key")
        inner = inner.removesuffix(" RETURNING object_key")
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


def test_the_key_of_the_seam_fits_the_check_of_the_table() -> None:
    """STU-FILE Q1. A key that the seam makes for :data:`files_store.UPLOAD_SLUG`
    passes the key rule of the store, and that rule is the text of the CHECK
    of 673. So the put of slice 2 and the row never disagree on a key."""
    from acb_common import object_store

    key = object_store.new_key(files_store.UPLOAD_SLUG, organization_id=ORG)
    assert key.startswith(f"{ORG}/studio-files/")
    assert files_store._OBJECT_KEY.fullmatch(key)
    assert f"object_key ~ '^{files_store._OBJECT_KEY.pattern}$'" in _sql_body(_UPLOAD_MIGRATION)
    assert object_store.check_key(key, organization_id=ORG) == key


def test_the_rate_binds_the_member_lower_cased_and_compares_plain_text() -> None:
    """STU-FILE Q5. The upload route writes ``user_email`` lower-cased and
    trimmed, and the rate binds the member the same way. The statement
    compares the column as plain text: ``lower(user_email)`` is not leakproof,
    so the app role would get no index condition on the member. Mutation:
    bind the member as given, or compare ``lower(user_email)``, and this goes
    red."""
    sql = files_store.UPLOAD_RATE_SQL
    assert "user_email = :me" in sql and "lower(" not in sql
    seen: dict[str, Any] = {}

    class _Db:
        async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
            seen.update(params)
            return SimpleNamespace(one=lambda: (1, 2))

    got = asyncio.run(files_store.upload_rate(_Db(), "  Ana@Example.TEST ", package_id=PID))
    assert got == (1, 2) and seen == {"pid": PID, "me": "ana@example.test"}
    with pytest.raises(files_store.FileStoreError):
        asyncio.run(files_store.upload_rate(_NoDb(), " ", package_id=PID))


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


# ── j. STU-FILE slice 4: the serve route for both kinds of row ─────────────
#
# Row: ``project-docs/specs/ai_studio_rows/STU-FILE.md``, slice 4 (task 5772).
# CI runs no S3 server, so each case runs on a fake of the seam
# (``object_store.iter_chunks``). The R8 twin is ``test_studio_file_upload_r8.py``.

UPLOAD_BYTES = (b"%PDF-", b"\x00\xff", b"end")


def _upload(mime: str = "application/pdf", version: int | None = None,
            source: str | None = "upload") -> files_store.RecordFile:
    return files_store.RecordFile(
        id=FID, name="Receipt 1.pdf", mime=mime, size_bytes=sum(map(len, UPLOAD_BYTES)),
        content=None, created_at=PUBLISHED, app_version=version, object_key=KEY,
        source=source, sha256=SHA)


@pytest.fixture
def store(world, monkeypatch) -> SimpleNamespace:
    """A fake of the seam. Each chunk checks that no session is open and that
    the stream slot is taken. ``closed`` is True once the chunks closed."""
    st = SimpleNamespace(calls=[], during=[], closed=False, raise_on_open=None)
    world.file = _upload()

    async def _chunks() -> AsyncIterator[bytes]:
        try:
            for part in UPLOAD_BYTES:
                st.during.append((world.open_sessions, dict(files._STREAMS_IN_FLIGHT),
                                  world.reader_held))
                yield part
        finally:
            st.closed = True

    async def _iter_chunks(key: str, *, organization_id: str | None = None) -> Any:
        st.calls.append((key, organization_id, world.open_sessions,
                         dict(files._STREAMS_IN_FLIGHT)))
        if st.raise_on_open is not None:
            raise st.raise_on_open
        return _chunks()

    monkeypatch.setattr(files.object_store, "iter_chunks", _iter_chunks)
    yield st
    files._STREAMS_IN_FLIGHT.clear()


def _drain(resp: Any, *, stop_after: int | None = None) -> tuple[bytes, Exception | None]:
    """Send *resp* as the ASGI server does. With *stop_after*, the client
    stops reading after that many body messages."""
    body: list[bytes] = []

    async def receive() -> Any:  # pragma: no cover - spec 2.4 never reads
        return {"type": "http.request"}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.body":
            if stop_after is not None and len(body) >= stop_after:
                raise OSError("the client stopped reading")
            body.append(message.get("body", b""))

    scope = {"type": "http", "asgi": {"spec_version": "2.4"}, "method": "GET"}
    try:
        asyncio.run(resp(scope, receive, send))
    except Exception as exc:
        return b"".join(body), exc
    return b"".join(body), None


def test_an_upload_row_streams_with_the_upload_headers(world, store) -> None:
    """STU-FILE Q5 and Q7. ``attachment`` for each type, a PDF too, with
    ``Content-Security-Policy: sandbox``, ``nosniff``, ``private, no-store`` and
    the length of the row. The object opens with the key of the row and the
    session org. Mutation: serve an upload with the headers of a render, and
    this goes red."""
    world.reach = _owner()
    status, resp = _call()
    assert status == 200 and isinstance(resp, files._UploadResponse)
    assert world.trace == ["session", "reach", "object", "record", "file"]
    assert resp.headers["content-disposition"].startswith('attachment; filename="Receipt_1.pdf"')
    assert resp.headers["content-security-policy"] == "sandbox"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["cache-control"] == "private, no-store"
    assert resp.headers["content-length"] == str(sum(map(len, UPLOAD_BYTES)))
    assert resp.media_type == "application/pdf"
    assert [c[:2] for c in store.calls] == [(KEY, ORG)]
    body, err = _drain(resp)
    assert err is None and body == b"".join(UPLOAD_BYTES)


def test_no_session_is_open_while_the_bytes_stream(world, store) -> None:
    """STU-FILE Q7. The route reads the row, closes the session, and only then
    opens the object and streams it. Mutation: open the object inside the
    session, and this goes red."""
    world.reach = _owner()
    _, resp = _call()
    _drain(resp)
    assert [c[2] for c in store.calls] == [0]
    assert store.during and all(open_ == 0 for open_, _, _ in store.during)


def test_the_stream_slot_stays_taken_until_the_last_chunk(world, store) -> None:
    """STU-FILE Q7. The slot is taken before the object opens, stays taken for
    each chunk, and goes back after the last one. Mutation: give the slot back
    when the handler returns, and this goes red."""
    world.reach = _owner()
    _, resp = _call()
    assert files._STREAMS_IN_FLIGHT == {ORG: 1}
    assert store.calls[0][3] == {ORG: 1}
    _drain(resp)
    assert [slots for _, slots, _ in store.during] == [{ORG: 1}] * len(UPLOAD_BYTES)
    assert files._STREAMS_IN_FLIGHT == {} and store.closed


def test_the_stream_slot_goes_back_when_the_client_stops_reading(world, store) -> None:
    world.reach = _owner()
    _, resp = _call()
    body, err = _drain(resp, stop_after=1)
    assert err is not None and body == UPLOAD_BYTES[0]
    assert files._STREAMS_IN_FLIGHT == {} and store.closed


def test_the_stream_slot_goes_back_on_a_disconnect_of_asgi_2_3(world, store) -> None:
    """uvicorn 0.54 with h11 sends ASGI spec 2.3, so Starlette sends the body
    in a task group and cancels it on ``http.disconnect``. The client takes one
    chunk and leaves while the second send waits. The chunks close and the
    slot goes back. Mutation: drop the ``finally`` of ``_UploadResponse``, and
    this goes red."""
    world.reach = _owner()
    _, resp = _call()
    sent: list[bytes] = []

    async def go() -> None:
        first = asyncio.Event()

        async def receive() -> dict[str, Any]:
            await first.wait()
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            if message["type"] != "http.response.body":
                return
            if sent:
                await asyncio.Event().wait()  # the client reads no more
            sent.append(message.get("body", b""))
            first.set()

        scope = {"type": "http", "asgi": {"spec_version": "2.3"}, "method": "GET"}
        await asyncio.wait_for(resp(scope, receive, send), timeout=10)

    asyncio.run(go())
    assert sent == [UPLOAD_BYTES[0]]
    assert files._STREAMS_IN_FLIGHT == {} and store.closed


def test_an_answer_dropped_before_the_first_chunk_closes_the_body_of_the_store(
        world, store, monkeypatch) -> None:
    """STU-FILE slice 4 review. The client leaves before the first chunk: the
    send of the status fails. The route closes the chunks of the seam, and
    ``object_store.Chunks`` closes the body of the store, which an async
    generator that never started could not do. The slot goes back too.
    Mutation: let ``_HeldStream.aclose`` skip the close of the chunks, and this
    goes red. ``test_object_store.py`` holds the seam half."""
    from acb_common import object_store

    bodies: list[Any] = []

    class _Body:
        closes = 0

        def read(self, n: int) -> bytes:  # pragma: no cover - never read
            raise AssertionError("no read")

        def close(self) -> None:
            self.closes += 1

    async def _iter_chunks(key: str, *, organization_id: str | None = None) -> Any:
        bodies.append(_Body())
        return object_store.Chunks(bodies[-1], 4)

    monkeypatch.setattr(files.object_store, "iter_chunks", _iter_chunks)
    world.reach = _owner()
    _, resp = _call()

    async def receive() -> Any:  # pragma: no cover - spec 2.4 never reads
        return {"type": "http.request"}

    async def send(message: dict[str, Any]) -> None:
        raise OSError("the client left before the first chunk")

    scope = {"type": "http", "asgi": {"spec_version": "2.4"}, "method": "GET"}
    from starlette.requests import ClientDisconnect

    with pytest.raises(ClientDisconnect):
        asyncio.run(resp(scope, receive, send))
    assert [b.closes for b in bodies] == [1]
    assert files._STREAMS_IN_FLIGHT == {}


def test_the_stream_slot_goes_back_when_the_answer_is_never_read(world, store) -> None:
    """An async generator that never starts never runs its ``finally``. The
    stream gives its slots back when it is dropped unread."""
    import gc

    world.reach = _viewer()
    got = _call()
    assert got[0] == 200 and files._STREAMS_IN_FLIGHT == {ORG: 1}
    del got
    gc.collect()
    assert files._STREAMS_IN_FLIGHT == {} and world.reader_held == 0


def test_a_viewer_gives_the_reader_slot_back_before_the_stream_starts(world, store) -> None:
    """The review of PR 4219. The reader slot bounds the database sessions of
    the viewers, and a stream holds none. Three slow downloads must not refuse
    each read of the org. Mutation: hold the reader slot until the stream
    ends, and this goes red."""
    world.reach = _viewer()
    _, resp = _call()
    assert world.reader_held == 0 and files._STREAMS_IN_FLIGHT == {ORG: 1}
    _drain(resp)
    assert [held for _, _, held in store.during] == [0] * len(UPLOAD_BYTES)
    assert world.slots == [(ORG, True)] and files._STREAMS_IN_FLIGHT == {}


def test_a_client_that_leaves_a_slow_read_keeps_the_stream_slot_until_the_read_ends(
        world, monkeypatch) -> None:
    """The review of PR 4219. The client leaves while a thread reads from a
    slow store. The event loop goes on, and the slot goes back only when the
    read ends, so clients that leave never pass the cap. Mutation: release the
    slot in ``_HeldStream.aclose`` at once, and this goes red."""
    import threading

    from acb_common import object_store

    reading, go_on, lock = threading.Event(), threading.Event(), threading.Lock()

    class _SlowBody:
        closes = 0

        def read(self, n: int) -> bytes:
            with lock:
                reading.set()
                go_on.wait(10)
            return b""

        def close(self) -> None:
            with lock:  # as the buffer of http.client does
                self.closes += 1

    body = _SlowBody()

    async def _iter_chunks(key: str, *, organization_id: str | None = None) -> Any:
        return object_store.Chunks(body, 4)

    monkeypatch.setattr(files.object_store, "iter_chunks", _iter_chunks)
    world.reach, world.file = _owner(), _upload()
    _, resp = _call()

    async def go() -> None:
        async def receive() -> Any:
            while not reading.is_set():
                await asyncio.sleep(0.01)
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            return None

        scope = {"type": "http", "asgi": {"spec_version": "2.3"}, "method": "GET"}
        # The answer ends while the read is stuck: the loop never waits on it.
        await asyncio.wait_for(resp(scope, receive, send), timeout=5)
        assert body.closes == 0 and files._STREAMS_IN_FLIGHT == {ORG: 1}
        go_on.set()
        for _ in range(200):
            if not files._STREAMS_IN_FLIGHT:
                break
            await asyncio.sleep(0.01)
        assert body.closes == 1 and files._STREAMS_IN_FLIGHT == {}

    try:
        asyncio.run(go())
    finally:
        go_on.set()


def test_a_stream_past_the_cap_is_503_and_opens_nothing(world, store, monkeypatch) -> None:
    monkeypatch.setattr(files, "STREAMS_PER_ORG", 1)
    files._STREAMS_IN_FLIGHT[ORG] = 1
    world.reach = _owner()
    status, detail = _call()
    assert status == 503 and detail["code"] == "store_busy"
    assert store.calls == [] and files._STREAMS_IN_FLIGHT == {ORG: 1}


@pytest.mark.parametrize("fault, want", [
    ("missing", (404, "Not found")), ("refused", (404, "Not found")),
    ("off", (503, "files_off")), ("down", (503, "store_unavailable"))])
def test_a_fault_of_the_store_answers_after_the_door_and_frees_the_slot(
        world, store, fault, want) -> None:
    """STU-FILE Q7. ``ObjectNotFound`` is the one 404 body. ``ObjectStoreDisabled``
    is 503 ``files_off``. Each comes only after the door passed, and each gives
    the slots back."""
    from acb_common import object_store

    store.raise_on_open = {
        "missing": object_store.ObjectNotFound("x"), "refused": object_store.ObjectKeyRefused("x"),
        "off": object_store.ObjectStoreDisabled("x"), "down": object_store.ObjectStoreError("x"),
    }[fault]
    world.reach = _viewer()
    status, detail = _call()
    assert (status, detail if status == 404 else detail["code"]) == want
    assert files._STREAMS_IN_FLIGHT == {} and world.reader_held == 0


def test_the_store_off_tells_nothing_before_the_door_passes(world, store) -> None:
    """A file that the record does not hold is 404 with the store off: the
    route never opens the object."""
    from acb_common import object_store

    store.raise_on_open = object_store.ObjectStoreDisabled("x")
    world.reach = _owner()
    world.record = _record({"title": "A", "pdf": {"id": OTHER}})
    assert _call() == (404, "Not found")
    assert store.calls == []


def test_an_upload_row_has_no_version_compare_and_a_render_keeps_it(world, store) -> None:
    """STU-FILE Q4. The version rule of D13c-3 binds each row whose ``source``
    is not ``'upload'``: a render, and a render from before 673 (NULL). An
    upload with no version serves a viewer. Mutation: compare the version of
    each row again, and the upload case goes red. Key the rule on
    ``object_key`` in place of ``source``, and the render-with-a-key case goes
    red."""
    world.reach = _viewer()
    world.file = _upload(version=None)
    assert _call()[0] == 200
    for source in ("render", None):
        world.file = _upload(version=None, source=source)
        assert _call() == (404, "Not found"), source
        world.file = _upload(version=1, source=source)
        assert _call()[0] == 200, source
    world.reach = _owner()
    world.file = _upload(version=None, source=None)
    assert _call()[0] == 200


def test_a_render_row_answers_as_today_and_takes_no_stream_slot(world) -> None:
    world.reach = _viewer()
    status, got = _call()
    assert status == 200 and type(got) is files.Response and got.body == b"abc"
    assert got.headers["content-disposition"].startswith("inline;")
    assert "content-security-policy" not in got.headers
    assert world.opened == [] and files._STREAMS_IN_FLIGHT == {}


# ── STU-FILE slice 9 (task 5777): the card names the file ────────────────────


def test_the_files_line_holds_server_words_only() -> None:
    """The title of a card says what a write attaches in words of the server: the count, each type and
    the total size of the staged rows. It holds no name. Mutation (2026-12-09): put the name in the line
    -> red."""
    from gateway.routes.studio import invoke

    one = [files_store.FileInfo(field_key="receipt", id="x", name="evil </b> name.png", mime="image/png",
                                size_bytes=2_100_000)]
    assert invoke._files_line(one) == "Attach 1 file (PNG, 2.1 MB)."
    two = [*one, files_store.FileInfo(field_key="proof", id="y", name="p.pdf", mime="application/pdf",
                                      size_bytes=48_213)]
    assert invoke._files_line(two) == "Attach 2 files (PNG, PDF, 2.1 MB)."
    assert invoke._files_line([]) == ""
    assert invoke._files_line(one, removed=2) == "Attach 1 file (PNG, 2.1 MB). Remove 2 files."
    assert invoke._files_line([], removed=1) == "Remove 1 file."
    assert "evil" not in invoke._files_line(two)
    assert [invoke.size_words(n) for n in (512, 48_213, 2_100_000, 10_000_000)] == ["512 B", "48 KB", "2.1 MB", "10.0 MB"]


def test_the_card_reads_metadata_only() -> None:
    """``describe`` reads the name, the type and the size of a staged row, and no byte: no ``content`` and
    no ``object_key``. No statement of ``files_store.py`` updates a name, a type or a size, so the card and
    the claim see the same row."""
    sql = files_store._DESCRIBE_SQL.lower()
    assert "content" not in sql and "object_key" not in sql
    assert "created_by = lower(:me)" in sql and "record_id is null" in sql


def test_a_card_keeps_only_the_field_the_change_and_the_name_of_a_file() -> None:
    """``open_request`` stores ``{"field", "change"}`` for each file, with the name of an ``add`` only, and
    never an id. It refuses any other shape, as a fault of the server."""
    from gateway import app_requests

    assert app_requests._clean_files([
        {"field": "receipt", "change": "add", "name": "r.png", "id": "x"},
        {"field": "receipt", "change": "keep", "name": "ignored", "id": "y"},
        {"field": "photos", "change": "remove"}, {"field": "photos", "change": "unknown", "name": "x"},
        {"field": "photos", "change": "remove", "name": "old.pdf"},
    ]) == [{"field": "receipt", "change": "add", "name": "r.png"}, {"field": "receipt", "change": "keep"},
           {"field": "photos", "change": "remove"}, {"field": "photos", "change": "unknown"},
           {"field": "photos", "change": "remove", "name": "old.pdf"}]
    assert app_requests._clean_files(None) == []
    for bad in ({"field": "../x", "change": "add", "name": "r"}, {"field": "receipt", "change": "add", "name": ""},
                {"field": "receipt", "change": "add", "name": "a" * 256}, {"field": "receipt", "change": "swap"},
                {"field": "receipt", "change": "add"}):
        with pytest.raises(ValueError):
            app_requests._clean_files([bad])


def test_the_ask_reads_each_file_id_in_its_canonical_form() -> None:
    """Verifier P1 of slice 9. ``_canon_file_ids`` reads an id as ``studio_fields._file`` stores it, so an
    upper-case id, braces, ``urn:uuid:`` and bare hex name one file, as the claim binds it."""
    from gateway.routes.studio import invoke

    fid = "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b"
    forms = [fid, fid.upper(), "{" + fid + "}", "urn:uuid:" + fid, fid.replace("-", "")]
    assert invoke._canon_file_ids([{"id": f} for f in forms]) == [fid]
    assert invoke._canon_file_ids({"id": fid.upper()}) == [fid]
    assert invoke._canon_file_ids([{"id": "nope"}, {"id": fid, "x": 1}, "text", None]) == []


def test_a_card_file_of_a_line_names_its_list_and_its_place() -> None:
    """Review P2-2 of PR 4227. A file of a line of the save holds the key of the lines field and the place of
    the line from 1. Any other shape is a fault of the server."""
    from gateway import app_requests

    line = {"field": "receipt", "change": "add", "name": "r.png", "list": "items", "line": 2}
    assert app_requests._clean_files([{**line, "id": "x"}]) == [line]
    for bad in ({"list": "items"}, {"line": 1}, {"list": "../x", "line": 1}, {"list": "items", "line": 0},
                {"list": "items", "line": True}, {"list": "items", "line": "1"}):
        with pytest.raises(ValueError):
            app_requests._clean_files([{"field": "receipt", "change": "keep", **bad}])


def test_the_stamps_of_a_write_hold_the_record_and_each_line() -> None:
    """Review P2-2 of PR 4227. The stored call holds one text. A write with no line keeps the plain stamp, so a
    request from before reads the same."""
    from gateway.routes.studio import invoke

    at, later = "2026-12-10T08:00:00.123456+00:00", "2026-12-10T09:00:00+05:30"
    lid = "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b"
    assert invoke._stamp_text(at, {}) == at
    assert invoke._stamp_text(None, {}) is None
    assert invoke._stamps(at) == {invoke.RECORD_STAMP: at}
    assert invoke._stamps(None) == {}
    assert invoke._stamps(invoke._stamp_text(at, {lid: later})) == {invoke.RECORD_STAMP: at, lid: later}
    assert invoke._stamps(invoke._stamp_text(None, {lid: later})) == {lid: later}
