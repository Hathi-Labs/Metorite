"""The render of one record into one PDF, the hermetic half (WS-STU D13c).

Spec: ``project-docs/specs/ai_studio_rows/D13c.md``. Code:
``gateway/studio/record_document.py`` (the mapping, the logo and the caps),
``gateway/routes/studio/invoke.py`` (``refusal_for``, ``_run_render`` and its
steps) and ``objects_store.option_refusal``. The R8 half, on a real Postgres,
is ``test_studio_document_render_r8.py``. The log fence is
``test_studio_document_render_logs.py``.

A fake store and a fake session run the real door. The session logs each
open, close and SAVEPOINT, so a test reads the order of the steps. The fake
``render_pdf`` records the sessions that are open and the writer slots that
are held when it runs.

**This file proves:**

a. The text of each field type, the order of the pairs, the title, the cut of a
   long value and of a long title, and the caps (413 before any child).
b. The flag off gives 403 ``source_not_open`` and reads no body. ``ask=1``
   and a call that is not direct get 403 ``approval_required``. A viewer gets
   ``read_only`` (``refusal_for``). A preview is simulated (also in
   ``test_studio_preview_sends_nothing.py``).
c. A body with a third key, an id that is not a UUID and a wrong field are 422,
   with no render.
d. A GIF or a WebP logo is 422 ``logo_type``, a failed read gives no logo.
e. A record that changed is 409 with no file. An append-only and a writer
   object are 422 ``access_denied`` with no render. A failed render is the
   status of the renderer with ``render_failed``. A refused write after the
   file rolls the SAVEPOINT back.
f. No session is open and no writer slot is held while ``render_pdf`` runs.
g. D13c-3 (``ai_studio_rows/D13c-3.md``). The sweep of the older rows of the
   field runs in the SAVEPOINT, after the write, and names only the field of
   the render. A refusal after the render runs no sweep. No live version, and
   a live version without the object, are 409 ``not_published`` with no
   render. Slice 4771b: the file row holds the live version of the render.
h. D13c-2 (``ai_studio_rows/D13c-2.md``). The lines table: the column rule
   (the order, the back relation, a ``file`` field, a lines field, a hidden
   key and the cut at 12), each cell from ``value_text``, 500 lines render,
   501 lines are 413 with no child, a line object with ``access`` is 422
   ``lines_restricted``, a hidden lines key and a manifest with no read of
   the line object give no table, and session B reads the lines again with a
   budget of 1 s before the SAVEPOINT (409 on a new stamp, 503 on a timeout).

**The mutations (R7, run by the builder on 2026-12-01, each restored after).**

* M1. ``refusal_for``: pass ``True`` for the ``documents`` switch of the
  render branch. Red: ``test_the_flag_off_is_source_not_open_and_reads_no_body``,
  ``test_refusal_for_a_render`` and the render case of
  ``test_studio_preview_sends_nothing.py``.
* M2. ``refusal_for``: pass ``direct or delegated`` for a render. Red:
  ``test_refusal_for_a_render``.
* M4. ``_render_store``: drop ``raise _Undo``. Red:
  ``test_a_refused_write_after_the_file_rolls_the_savepoint_back`` (and the
  ``append_only`` case of the R8 twin).
* M5. ``_render_read``: drop the ``option_refusal`` check. Red: both cases of
  ``test_an_append_only_or_a_writer_object_is_access_denied_with_no_render``.
* M8. ``_render_steps``: call ``render_pdf`` inside session A. Red:
  ``test_no_session_is_open_and_no_writer_slot_is_held_during_render_pdf``
  (and 31 more).
* Round 2 (P0), run 2026-12-01. Mm5: build the PDF from the stored fields
  and data, not the live projection. Red:
  ``test_a_field_that_the_live_version_does_not_declare_leaves_the_pdf``.
  Mm6: drop the version compare of ``_render_store``. Red:
  ``test_a_publish_between_the_sessions_is_409_and_puts_no_file``. Mm7: drop
  the hidden check of the title. Red: both title tests. Mm8: keep the hidden
  pairs. Red: three tests, ``test_a_key_that_some_reader_may_not_see_leaves_the_pdf``
  first.
* D13c-3, run 2026-12-01. Drop the call of ``drop_replaced``: red
  ``test_the_drop_runs_in_the_savepoint_after_the_write`` and
  ``test_the_other_file_field_keeps_its_value``. Run the sweep before the
  write: red ``test_the_drop_runs_in_the_savepoint_after_the_write`` and
  ``test_a_refused_write_after_the_file_rolls_the_savepoint_back``. Give
  ``object_missing`` again for no live version, or for a live version
  without the object: red the one ``not_published`` test of each. Drop the
  ``except HTTPException`` of ``_run_render``: red
  ``test_a_package_that_went_before_session_b_logs_404``.
* D13c-2, run 2026-12-02. Ml1: ``_lines_unchanged`` returns True at once.
  Red: four tests, ``test_a_line_that_changed_between_the_sessions_is_409_and_puts_no_file``
  first. Ml2: drop the ``access`` check of ``_line_target``. Red: both cases
  of ``test_a_line_object_with_access_is_lines_restricted``. Ml3: read with a
  limit of 500. Red: ``test_the_lines_read_is_the_narrowest_reader_with_the_limit_of_501``.
  Ml4: drop ``f.key not in hidden`` from ``line_columns``. Red:
  ``test_a_parent_with_three_lines_prints_one_table_of_three_rows``.
* The compare of ``updated_at`` (M3) and the lock order (M6) live in
  ``objects_store.lock_record``, which this file fakes. The R8 twin fences
  them.
"""

from __future__ import annotations

import base64
import json
import uuid
from contextlib import asynccontextmanager
from dataclasses import replace as dataclasses_replace
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, direct_proof, get_current_user
from acb_common import get_settings
from acb_common.studio_fields import FIELD_TYPES, FieldError, FieldSpec
from acb_common.studio_manifest import parse_uses
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway import app_requests, pdf_render
from gateway.package_host import resolve
from gateway.routes.studio import actions, invoke
from gateway.studio import files_store, objects_store, packages_store, record_document

ORG = str(uuid.uuid4())
ANA = "ana@d13c.test"
DIRECT_KEY = "r" * 40
NOW = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
PDF = b"%PDF-1.7\nrendered\n%%EOF"
PNG = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 24)
GIF = b"GIF89a" + b"\x00" * 24
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 16

MANIFEST: dict[str, Any] = {
    "studio": 1, "id": "invoices", "name": "Invoices", "purpose": "Bill the work.",
    "objects": [{"name": "invoice", "fields": [
        {"key": "title", "type": "text", "label": "Title"}, {"key": "pdf", "type": "file"},
        {"key": "other", "type": "file"}, {"key": "photos", "type": "file", "many": True},
        {"key": "amount", "type": "money", "label": "Amount"},
        {"key": "customer", "type": "relation", "to": "customer"},
        {"key": "note", "type": "text"}]},
                {"name": "customer", "fields": [{"key": "name", "type": "text"}]}],
    "actions": [{"id": "slip", "uses": "object:invoice.render"},
                {"id": "peek", "uses": "object:invoice.get"},
                {"id": "who", "uses": "object:customer.get"}],
}

FIELDS = (
    FieldSpec(key="title", type="text", label="Title"),
    FieldSpec(key="pdf", type="file"),
    FieldSpec(key="other", type="file"),
    FieldSpec(key="photos", type="file", many=True),
    FieldSpec(key="amount", type="money", label="Amount"),
    FieldSpec(key="customer", type="relation", to="customer"),
    FieldSpec(key="note", type="text"),
)


def _obj(name: str = "invoice", fields: tuple[FieldSpec, ...] = FIELDS, **kw: Any) -> Any:
    return objects_store.StudioObject(
        id=str(uuid.uuid5(uuid.NAMESPACE_URL, name)), package_id="", name=name,
        label=kw.pop("label", "Invoice"), created_by=ANA, created_at=NOW, updated_at=NOW,
        fields=fields, **kw)


# ── a. The mapping ─────────────────────────────────────────────────────────


def _f(kind: str, **kw: Any) -> FieldSpec:
    return FieldSpec(key="k", type=kind, **kw)


def test_each_field_type_has_one_text_rule() -> None:
    """A new field type fails here until ``TYPE_TEXT`` gives it a rule."""
    assert tuple(record_document.TYPE_TEXT) == FIELD_TYPES


@pytest.mark.parametrize("field,value,text", [
    (_f("money"), {"minor": 1234550, "currency": "INR"}, "INR 12345.50"),
    (_f("money"), {"minor": -5, "currency": "USD"}, "USD -0.05"),
    (_f("money"), {"minor": 1234, "currency": "JPY"}, "JPY 1234"),
    (_f("money"), {"minor": 1234567, "currency": "KWD"}, "KWD 1234.567"),
    (_f("date"), "2026-11-30", "2026-11-30"),
    (_f("datetime"), "2026-11-30T23:59:00Z", "2026-11-30 23:59 UTC"),
    (_f("datetime"), "2026-11-30T05:07:08.123456Z", "2026-11-30 05:07 UTC"),
    (_f("checkbox"), True, "Yes"),
    (_f("checkbox"), False, "No"),
    (_f("multiSelect", options=("b", "a")), ["b", "a"], "b, a"),
    (_f("person"), "ana@d13c.test", "ana@d13c.test"),
    (_f("percent"), 1250, "12.5%"),
    (_f("percent"), 100, "1%"),
    (_f("percent"), 1000, "10%"),
    (_f("percent"), -1, "-0.01%"),
    (_f("duration"), 3725, "1:02:05"),
    (_f("duration"), 0, "0:00:00"),
    (_f("geo"), {"lng": 77.5, "lat": 12.9}, "12.9 77.5"),
    (_f("quantity", units=("kg",)), {"unit": "kg", "value": "2.5"}, "2.5 kg"),
    (_f("coded", system="icd10"), {"code": "A01", "system": "icd10"}, "icd10 A01"),
    (_f("number"), 12, "12"),
    (_f("number"), 1.5, "1.5"),
    (_f("rating"), 4, "4"),
    (_f("text"), "Plain words", "Plain words"),
    (_f("richText"), "**not bold**", "**not bold**"),
    (_f("autonumber"), "INV-0007", "INV-0007"),
    (_f("text", many=True), ["one", "two"], "one, two"),
    (_f("money", many=True), [{"minor": 100, "currency": "INR"},
                              {"minor": 250, "currency": "INR"}], "INR 1.00, INR 2.50"),
])
def test_the_text_of_each_type(field: FieldSpec, value: Any, text: str) -> None:
    assert record_document.value_text(field, value, {}) == text


def test_a_relation_prints_its_title_or_its_id() -> None:
    rel = FieldSpec(key="c", type="relation", to="customer")
    many = FieldSpec(key="c", type="relation", to="customer", many=True)
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    names = {a: "Acme Ltd", b: None}
    assert record_document.value_text(rel, {"id": a}, names) == "Acme Ltd"
    assert record_document.value_text(rel, {"id": b}, names) == b
    assert record_document.value_text(many, [{"id": a}, {"id": b}], names) == f"Acme Ltd, {b}"


def test_a_value_of_another_shape_prints_its_json_and_never_fails() -> None:
    assert record_document.value_text(_f("money"), {"minor": "x"}, {}) == '{"minor": "x"}'
    assert record_document.value_text(_f("datetime"), "not a time", {}) == '"not a time"'


def _layout(data: dict[str, Any], fields: tuple[FieldSpec, ...] = FIELDS, **kw: Any) -> Any:
    args = {"object_label": "Invoice", "object_name": "invoice", "fields": fields,
            "record_id": "rec-1", "data": data, "names": {}, **kw}
    return record_document.record_layout(**args)


def test_the_pairs_keep_the_declared_order_and_skip_files_lines_and_blanks() -> None:
    lines = FieldSpec(key="items", type="relation", to="line", lines="invoice")
    fields = (*FIELDS, lines, FieldSpec(key="empty", type="text"),
              FieldSpec(key="tags", type="multiSelect", options=("a",)))
    data = {"note": "Second", "title": "INV 7", "pdf": {"id": str(uuid.uuid4())},
            "photos": [], "amount": {"minor": 100, "currency": "INR"}, "empty": "  ",
            "tags": []}
    got = _layout(data, fields)
    assert got["fields"] == [{"label": "Title", "value": "INV 7"},
                             {"label": "Amount", "value": "INR 1.00"},
                             {"label": "note", "value": "Second"}]
    assert got["title"] == "Invoice — INV 7"


def test_the_title_falls_back_to_the_object_name_and_to_the_record_id() -> None:
    got = _layout({"note": "x"}, object_label=None)
    assert got["title"] == "invoice — rec-1"


def test_a_long_value_and_a_long_title_are_cut_with_a_mark() -> None:
    long = "x" * 5000
    got = _layout({"title": "t" * 150, "note": long}, object_label="L" * 120)
    value = next(p["value"] for p in got["fields"] if p["label"] == "note")
    assert len(value) == pdf_render.MAX_RECORD_CELL_CHARS and value.endswith("…")
    assert value[:-1] == "x" * 1999
    assert len(got["title"]) == pdf_render.MAX_RECORD_LABEL_CHARS
    assert got["title"].endswith("…")
    # A value of exactly 2,000 characters stays whole.
    exact = _layout({"note": "y" * 2000})["fields"][0]["value"]
    assert exact == "y" * 2000


def test_the_caps_refuse_before_any_child() -> None:
    many = tuple(FieldSpec(key=f"f{i}", type="text") for i in range(61))
    with pytest.raises(record_document.RenderTooLarge) as err:
        _layout({f"f{i}": "v" for i in range(61)}, many)
    assert err.value.status == 413 and err.value.code == "render_too_large"
    # 60 pairs pass.
    assert len(_layout({f"f{i}": "v" for i in range(60)}, many[:60])["fields"]) == 60
    with pytest.raises(record_document.RenderTooLarge):
        _layout({"note": "z" * (70_000)})
    # A legal record passes the record cap, and its relation titles can still
    # make the source too large: 60 values of 2,000 characters of 4 bytes, and
    # 60 labels of 200 (point 9: 528,000 bytes).
    pair = {"label": "😀" * 200, "value": "😀" * 2000}
    with pytest.raises(record_document.RenderTooLarge):
        record_document.render_source({"title": "t", "fields": [pair] * 60}, None)
    narrow = {"title": "t", "fields": [pair] * 50}
    assert record_document.render_source(narrow, None)
    # The logo counts as base64.
    with pytest.raises(record_document.RenderTooLarge):
        record_document.render_source(narrow, PNG * 4000)


def test_the_file_name_keeps_each_dot_of_the_title() -> None:
    assert record_document.file_name("Invoice — v1.2") == "Invoice — v1.2.pdf"
    assert record_document.file_name('a/b"c') == "a_b_c.pdf"


# ── d. The logo ────────────────────────────────────────────────────────────


def _branding(data: bytes | None, uri: str | None = None) -> Any:
    if uri is None and data is None:
        return None
    return {"logo": {"dataUri": uri or "data:image/png;base64,"
                     + base64.b64encode(data or b"").decode()}}


@pytest.mark.parametrize("data,refused", [(GIF, True), (WEBP, True), (PNG, False)])
async def test_a_gif_or_a_webp_logo_is_refused_and_a_png_passes(monkeypatch, data, refused):
    monkeypatch.setattr(record_document, "load_org_setting", lambda key: _branding(data))
    if refused:
        with pytest.raises(record_document.LogoType) as err:
            await record_document.org_logo()
        assert str(err.value) == record_document.LOGO_TYPE_TEXT
    else:
        assert await record_document.org_logo() == PNG


@pytest.mark.parametrize("branding", [
    None, {}, {"logo": None}, {"logo": {"dataUri": "data:image/png;base64,***"}},
    {"logo": {"dataUri": "https://example.test/logo.png"}},
    {"logo": {"dataUri": "data:image/png;base64," + base64.b64encode(b"text").decode()}}])
async def test_a_failed_or_odd_read_gives_no_logo(monkeypatch, branding):
    monkeypatch.setattr(record_document, "load_org_setting", lambda key: branding)
    assert await record_document.org_logo() is None


# ── The door: the fake world ───────────────────────────────────────────────


class _Db:
    def __init__(self, w: Any) -> None:
        self.w = w

    def begin_nested(self) -> Any:
        log = self.w.log

        @asynccontextmanager
        async def _savepoint() -> Any:
            log.append("savepoint")
            try:
                yield None
            except BaseException:
                log.append("rollback_savepoint")
                raise
            log.append("release_savepoint")

        return _savepoint()


class _World(SimpleNamespace):
    """A render world: one package of Ana with one invoice, its record and a
    customer. Each fake store call and each session step logs into ``log``."""

    def __init__(self) -> None:
        pid, rid, cid = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        inv, cust = _obj(), _obj("customer", (FieldSpec(key="name", type="text"),), label=None)
        super().__init__(
            pid=pid, rid=rid, cid=cid, manifest=json.loads(json.dumps(MANIFEST)),
            objects={"invoice": inv, "customer": cust}, open=0, log=[], audits=[],
            audits_in=[], puts=[], writes=[], renders=[], events=[], change_manifest=None,
            record=objects_store.Record(rid, inv.id, {
                "title": "INV 7", "amount": {"minor": 1234550, "currency": "INR"},
                "customer": {"id": cid}, "note": "Bring the kit"}, ANA, ANA, NOW, NOW),
            lock=None, write_raises=None, render_raises=None, logo=None, checks=0,
            hidden=frozenset(), versions=[1, 1], live_manifest=json.loads(json.dumps(MANIFEST)),
            title_viewers=[], drops=[], dropped=1)

    @asynccontextmanager
    async def session(self, *_a: Any) -> Any:
        self.open += 1
        self.log.append("open")
        try:
            yield _Db(self)
        finally:
            self.open -= 1
            self.log.append("close")

    async def get_package(self, db: Any, member: str, package_id: str, **_k: Any) -> Any:
        self.checks += 1
        if self.change_manifest is not None and self.checks == 3:
            # STU-RUN-2: the door runs the published version, so the change is a publish.
            self.manifest = self.live_manifest = self.change_manifest
        if member != ANA or package_id != self.pid:
            return None
        return packages_store.Package(self.pid, "invoices-x", "Invoices", "", ANA, "private",
                                      "draft", self.manifest, None, NOW, NOW)

    async def by_name(self, db: Any, name: str, *, package_id: str) -> Any:
        self.log.append(f"object:{name}")
        return self.objects.get(name) if package_id == self.pid else None

    async def get_record(self, db: Any, object_id: str, record_id: str, *, package_id: str,
                         viewer: Any) -> Any:
        self.log.append("get_record")
        return self.record if record_id == self.rid else None

    async def titles(self, db: Any, object_id: str, ids: Any, **kw: Any) -> Any:
        self.title_viewers.append(kw.get("viewer"))
        return {i: ("Acme Ltd" if i == self.cid else None) for i in ids}

    async def live_version(self, db: Any, *, app_id: str) -> Any:
        """Round 2. The live version: the first read is session A, the next
        is session B. ``versions`` moves it between them."""
        self.log.append("live")
        number = self.versions.pop(0) if len(self.versions) > 1 else self.versions[0]
        return resolve.LiveVersion(version=number, published_at=NOW, manifest=self.live_manifest)

    async def reader_hidden_keys(self, db: Any, *, package_id: str, object_id: str) -> Any:
        self.log.append("hidden")
        return self.hidden

    async def lock_record(self, db: Any, object_id: str, record_id: str, *, package_id: str,
                          viewer: Any, updated_at: Any) -> Any:
        self.log.append("lock_record")
        return self.record if self.lock is None else self.lock(updated_at)

    async def put_file(self, db: Any, member: str, **kw: Any) -> str:
        self.log.append("put_file")
        self.puts.append(kw)
        return str(uuid.uuid4())

    async def drop_replaced(self, db: Any, **kw: Any) -> int:
        """D13c-3. The sweep of the older rows of the field."""
        self.log.append("drop")
        self.drops.append(kw)
        return self.dropped

    async def apply_writes(self, db: Any, actor: str, *, package_id: str, writes: Any,
                           viewer: Any) -> Any:
        self.log.append("write")
        self.writes.append(list(writes))
        if self.write_raises is not None:
            raise self.write_raises
        step = writes[0]
        return [objects_store.Record(str(step.record_id), step.object_id,
                                     {**self.record.data, **dict(step.data or {})}, actor,
                                     actor, NOW, NOW)]

    async def render_pdf(self, kind: str, source: str, *, member: str, org: Any) -> bytes:
        self.log.append("render_pdf")
        self.renders.append({"kind": kind, "source": json.loads(source), "open": self.open,
                             "slots": dict(invoke._IN_FLIGHT), "member": member, "org": org})
        if self.render_raises is not None:
            raise self.render_raises
        return PDF

    async def audit_bound(self, **kw: Any) -> None:
        self.log.append("audit_bound")
        self.audits.append(kw)

    async def audit_in(self, db: Any, **kw: Any) -> None:
        self.log.append("audit_in")
        self.audits_in.append(kw)

    async def emit(self, event_type: str, payload: Any, **_link: Any) -> None:
        self.events.append((event_type, payload))

    async def read_body(self, request: Any) -> bytes:
        self.log.append("body")
        return await request.body()


@pytest.fixture
def rw(monkeypatch):
    """The render world, with each seam of the door on its fakes."""
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_documents_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    w = _World()
    for module, name, fake in (
            (invoke, "_tenant_session", w.session), (packages_store, "get_package", w.get_package),
            (objects_store, "get_object_by_name", w.by_name),
            (objects_store, "get_record", w.get_record), (objects_store, "record_titles", w.titles),
            (objects_store, "lock_record", w.lock_record),
            (resolve, "live_version", w.live_version),
            (objects_store, "reader_hidden_keys", w.reader_hidden_keys),
            (objects_store, "apply_writes", w.apply_writes), (files_store, "put_file", w.put_file),
            (files_store, "drop_replaced", w.drop_replaced),
            (pdf_render, "render_pdf", w.render_pdf),
            (record_document, "load_org_setting", lambda key: w.logo),
            (invoke, "record_app_audit_bound", w.audit_bound),
            (invoke, "record_app_audit_in", w.audit_in),
            (invoke, "emit_record_event", w.emit), (invoke, "_read_body", w.read_body)):
        monkeypatch.setattr(module, name, fake)
    invoke._IN_FLIGHT.clear()
    yield w
    invoke._IN_FLIGHT.clear()


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=ANA, role=UserRole.EMPLOYEE, access=build_access(["feature:studio"]),
        organization_id=ORG)
    return TestClient(app)


def _render(w: Any, body: Any = None, *, signed: bool = True, query: str = "",
            action: str = "slip") -> Any:
    path = f"/studio/apps/{w.pid}/actions/{action}"
    headers = ({direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, ANA, "POST", path)}
               if signed else {})
    payload = {"id": w.rid, "field": "pdf"} if body is None else body
    return _client().post(path + query, json=payload, headers=headers)


def _code(r: Any) -> str:
    return r.json()["detail"]["code"]


# ── The door: a render that writes ─────────────────────────────────────────


def test_a_direct_render_puts_the_file_and_sets_the_field_in_one_savepoint(rw) -> None:
    r = _render(rw)
    assert r.status_code == 200, r.text
    got = r.json()
    (put,) = rw.puts
    assert got["record"] == {"id": rw.rid}
    assert got["file"]["name"] == "Invoice — INV 7.pdf" == put["name"]
    assert got["file"]["size_bytes"] == len(PDF)
    assert (put["field_key"], put["mime"], put["content"]) == ("pdf", "application/pdf", PDF)
    (writes,) = rw.writes
    assert writes[0].op == "update" and writes[0].record_id == rw.rid
    assert dict(writes[0].data) == {"pdf": {"id": got["file"]["id"]}}
    # The order of point 5: session A, the render with no session, session B.
    order = [x for x in rw.log if x in ("open", "close", "render_pdf", "lock_record", "savepoint",
                                        "put_file", "write", "release_savepoint", "audit_in")]
    # Session A holds one SAVEPOINT of its own: the read of the relation titles.
    assert order == ["open", "close", "open", "savepoint", "release_savepoint", "close",
                     "render_pdf", "open", "lock_record", "savepoint", "put_file", "write",
                     "release_savepoint", "audit_in", "close"]
    # The source: the title, the pairs, the money and the relation title.
    (render,) = rw.renders
    assert render["kind"] == "document" and render["member"] == ANA and render["org"] == ORG
    src = render["source"]
    assert src["format"] == "record" and src["title"] == "Invoice — INV 7"
    assert {"label": "Amount", "value": "INR 12345.50"} in src["fields"]
    assert {"label": "customer", "value": "Acme Ltd"} in src["fields"]
    assert "logo" not in src
    # The audit row holds ids and the size, and no value.
    (row,) = rw.audits_in
    detail = row["detail"]
    assert detail["outcome"] == "ran" and detail["record_id"] == rw.rid
    assert detail["file_id"] == got["file"]["id"] and detail["size_bytes"] == len(PDF)
    assert "INV 7" not in json.dumps(detail) and rw.audits == []
    # The C3 event of the update, once, after the commit.
    assert [e[0] for e in rw.events] == ["studio.record.updated"]
    assert rw.events[0][1]["changed"] == ["pdf"]


def test_no_session_is_open_and_no_writer_slot_is_held_during_render_pdf(rw) -> None:
    assert _render(rw).status_code == 200
    (render,) = rw.renders
    assert render["open"] == 0 and render["slots"] == {}


def test_a_png_logo_travels_to_the_renderer(rw) -> None:
    rw.logo = _branding(PNG)
    assert _render(rw).status_code == 200
    assert base64.b64decode(rw.renders[0]["source"]["logo"]) == PNG


# ── b. The switch, the approval, the viewer and the preview ────────────────


def test_the_flag_off_is_source_not_open_and_reads_no_body(rw, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_documents_orgs", "")
    r = _render(rw)
    assert (r.status_code, _code(r)) == (403, "source_not_open")
    assert "body" not in rw.log and rw.renders == [] and rw.puts == []


def test_ask_1_and_a_call_that_is_not_direct_get_approval_required(rw, monkeypatch) -> None:
    monkeypatch.setattr(app_requests, "requests_allowed", lambda org: True)
    for query in ("?ask=1", ""):
        r = _render(rw, signed=False, query=query)
        assert (r.status_code, _code(r)) == (403, "approval_required"), query
        # The door builds no card: the text is the plain one, with no ask=1 step.
        assert r.json()["detail"]["message"] == invoke.REFUSALS["approval_required"]
    assert "body" not in rw.log and rw.renders == [] and rw.puts == []


def test_refusal_for_a_render() -> None:
    ref = parse_uses("object:invoice.render")
    on = {"documents": True}
    assert invoke.refusal_for(ref, "B", direct=True, **on) is None
    assert invoke.refusal_for(ref, "B", preview=True, **on) is None
    assert invoke.refusal_for(ref, "B", delegated=True, **on) == "approval_required"
    assert invoke.refusal_for(ref, "B", **on) == "approval_required"
    assert invoke.refusal_for(ref, "B", direct=True, viewer=True, **on) == "read_only"
    assert invoke.refusal_for(ref, "B", preview=True, viewer=True, **on) == "read_only"
    assert invoke.refusal_for(ref, "B", direct=True) == "source_not_open"
    assert invoke.refusal_for(ref, "X", direct=True, **on) == "class_x"
    # The other object verbs do not read the switch.
    get = parse_uses("object:invoice.get")
    assert invoke.refusal_for(get, "A") is None


def test_the_render_is_in_no_executor_set() -> None:
    key = ("object", "render")
    assert key not in invoke.OPEN_EXECUTORS and key not in invoke.DIRECT_EXECUTORS
    assert key not in invoke.DELEGATED_EXECUTORS and key not in invoke.RUN_AS_EXECUTORS


def test_a_preview_is_simulated(rw) -> None:
    r = _render(rw, query="?preview=1", signed=False)
    assert r.status_code == 200 and r.json()["simulated"]["uses"] == "object:invoice.render"
    assert "body" not in rw.log and rw.renders == [] and rw.puts == []


def test_a_viewer_reaches_no_render(rw) -> None:
    """A viewer of an install reads an ``InstalledApp``, never a package of its
    own. ``_held_render`` refuses it with ``read_only`` at each later check."""
    out = invoke._Outcome(action="slip", uses="object:invoice.render")
    viewer_app = SimpleNamespace(id=rw.pid, manifest=MANIFEST)
    got = invoke._held_render(viewer_app, parse_uses("object:invoice.render"), out,
                              "object:invoice.render")
    assert got is None and out.refusal == "read_only"


def test_a_manifest_that_changes_between_the_checks_runs_nothing(rw) -> None:
    """Session B finds another ``uses``: 403 ``source_not_open``, and no file."""
    changed = json.loads(json.dumps(MANIFEST))
    changed["actions"][0]["uses"] = "object:invoice.get"
    rw.change_manifest = changed
    r = _render(rw)
    assert (r.status_code, _code(r)) == (403, "source_not_open")
    assert len(rw.renders) == 1 and rw.puts == [] and rw.writes == []


# ── c. The body ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("body", [
    {"id": "<rid>", "field": "pdf", "extra": 1}, {"id": "<rid>"}, {"field": "pdf"},
    {"id": "not-a-uuid", "field": "pdf"}, {"id": 7, "field": "pdf"}, {"id": "<rid>", "field": 3},
    [], "x"])
def test_a_body_of_another_shape_is_bad_input_with_no_render(rw, body) -> None:
    if isinstance(body, dict):
        body = {k: (rw.rid if v == "<rid>" else v) for k, v in body.items()}
    r = _render(rw, body)
    assert (r.status_code, _code(r)) == (422, "bad_input")
    assert rw.renders == [] and rw.puts == []
    assert rw.audits[-1]["detail"]["reason"] == "bad_input"


@pytest.mark.parametrize("field,named", [
    ("nope", "nope"), ("title", "title"), ("photos", "photos"), ("Bad Key!", "?")])
def test_a_field_that_is_not_one_file_is_field_invalid(rw, field, named) -> None:
    r = _render(rw, {"id": rw.rid, "field": field})
    assert (r.status_code, _code(r)) == (422, "field_invalid")
    assert r.json()["detail"]["fieldErrors"][0]["field"] == named
    assert rw.renders == [] and rw.puts == []


def test_a_record_that_is_not_there_is_404_with_no_render(rw) -> None:
    r = _render(rw, {"id": str(uuid.uuid4()), "field": "pdf"})
    assert r.status_code == 404 and rw.renders == []


def test_the_other_file_field_keeps_its_value(rw) -> None:
    """With several file fields, the render writes only the named one."""
    assert _render(rw, {"id": rw.rid, "field": "other"}).status_code == 200
    assert dict(rw.writes[0][0].data).keys() == {"other"}
    # D13c-3: the sweep names the field of the render, and no other field.
    assert [d["field_key"] for d in rw.drops] == ["other"]


def test_the_drop_runs_in_the_savepoint_after_the_write(rw) -> None:
    """D13c-3. The sweep runs after the field names the new file, in the
    SAVEPOINT of the file and the field, and keeps the new file. Mutation:
    drop the call of ``drop_replaced``, or move it before the write, and this
    goes red."""
    r = _render(rw)
    assert r.status_code == 200, r.text
    fid = r.json()["file"]["id"]
    order = [x for x in rw.log if x in ("savepoint", "put_file", "write", "drop",
                                        "release_savepoint", "rollback_savepoint")]
    assert order[-5:] == ["savepoint", "put_file", "write", "drop", "release_savepoint"]
    (drop,) = rw.drops
    assert drop == {"package_id": rw.pid, "object_id": rw.objects["invoice"].id,
                    "record_id": rw.rid, "field_key": "pdf", "keep_id": fid}
    assert rw.audits_in[-1]["detail"]["replaced"] == 1


# ── D13c-3. A render needs a live version that holds the object ───────────


def test_no_live_version_is_409_not_published(rw, monkeypatch) -> None:
    async def _none(db: Any, *, app_id: str) -> Any:
        rw.log.append("live")
        return None

    monkeypatch.setattr(resolve, "live_version", _none)
    r = _render(rw)
    assert (r.status_code, _code(r)) == (409, "not_published")
    # STU-RUN-2: the check of the door refuses first, before the render reads a byte.
    assert r.json()["detail"]["message"] == invoke.NOT_PUBLISHED_TEXT
    assert rw.renders == [] and rw.puts == [] and rw.drops == []
    detail = rw.audits[-1]["detail"]
    assert (detail["outcome"], detail["reason"]) == ("refused", "not_published")
    assert invoke.NOT_PUBLISHED == "not_published"


def test_a_live_version_without_the_object_is_409_not_published(rw) -> None:
    """The draft holds ``invoice``, and the live version holds only
    ``customer``."""
    rw.live_manifest["objects"] = [o for o in rw.live_manifest["objects"]
                                   if o["name"] != "invoice"]
    r = _render(rw)
    assert (r.status_code, _code(r)) == (409, "not_published")
    assert r.json()["detail"]["message"] == invoke.NO_LIVE_OBJECT_TEXT
    assert rw.renders == [] and rw.puts == [] and rw.drops == []
    detail = rw.audits[-1]["detail"]
    assert (detail["outcome"], detail["reason"]) == ("refused", "not_published")


# ── d. The logo at the door ────────────────────────────────────────────────


@pytest.mark.parametrize("data", [GIF, WEBP])
def test_a_gif_or_a_webp_logo_is_logo_type_with_no_child(rw, data) -> None:
    rw.logo = _branding(data)
    r = _render(rw)
    assert (r.status_code, _code(r)) == (422, "logo_type")
    assert r.json()["detail"]["message"] == record_document.LOGO_TYPE_TEXT
    assert rw.renders == [] and rw.puts == []


def test_a_failed_logo_read_gives_the_pdf_with_no_logo(rw) -> None:
    rw.logo = None
    assert _render(rw).status_code == 200
    assert "logo" not in rw.renders[0]["source"]


# ── e. The refusals after the render ───────────────────────────────────────


def test_a_record_that_changed_is_409_and_puts_no_file(rw) -> None:
    def _changed(updated_at: Any) -> Any:
        assert updated_at == rw.record.updated_at  # the value of session A
        raise objects_store.RecordChanged("changed")

    rw.lock = _changed
    r = _render(rw)
    assert (r.status_code, _code(r)) == (409, "record_changed")
    assert rw.puts == [] and rw.writes == []
    assert rw.audits_in[-1]["detail"]["reason"] == "record_changed"
    assert "file_id" not in rw.audits_in[-1]["detail"] and rw.events == []
    assert "drop" not in rw.log and "replaced" not in rw.audits_in[-1]["detail"]


def test_a_record_that_went_or_that_the_viewer_lost_is_404_with_no_file(rw) -> None:
    rw.lock = lambda _at: None
    r = _render(rw)
    assert r.status_code == 404 and rw.puts == []


def test_a_busy_lock_is_503_with_no_file(rw) -> None:
    def _busy(_at: Any) -> Any:
        raise objects_store.StoreBusy("busy")

    rw.lock = _busy
    r = _render(rw)
    assert (r.status_code, _code(r)) == (503, "store_busy") and rw.puts == []


def test_a_refused_write_after_the_file_rolls_the_savepoint_back(rw) -> None:
    rw.write_raises = objects_store.BatchError(0, FieldError("pdf", "Field `pdf` is refused."))
    r = _render(rw)
    assert (r.status_code, _code(r)) == (422, "field_invalid")
    steps = [x for x in rw.log if not x.startswith("object:")]
    at = steps.index("put_file")
    assert steps[at - 1:at + 3] == ["savepoint", "put_file", "write", "rollback_savepoint"]
    assert "file_id" not in rw.audits_in[-1]["detail"] and rw.events == []
    assert "drop" not in rw.log and "replaced" not in rw.audits_in[-1]["detail"]


@pytest.mark.parametrize("option,text", [
    ({"append_only": True}, "append-only"), ({"writer": "mrp"}, "logic module `mrp`")])
def test_an_append_only_or_a_writer_object_is_access_denied_with_no_render(
        rw, option, text) -> None:
    rw.objects["invoice"] = _obj(**option)
    r = _render(rw)
    assert (r.status_code, _code(r)) == (422, "access_denied")
    assert text in r.json()["detail"]["message"]
    assert rw.renders == [] and rw.puts == []


@pytest.mark.parametrize("status,message", [
    (429, "A PDF is already being made for you. Wait for it, then try again."),
    (503, "The PDF renderer is busy. Try again in a moment."),
    (422, "The logo image is damaged."), (413, "The logo is larger than 128 KiB.")])
def test_a_failed_render_is_its_status_with_render_failed(rw, status, message) -> None:
    rw.render_raises = pdf_render.PdfRenderError(message, status=status)
    r = _render(rw)
    assert r.status_code == status
    assert r.json()["detail"] == {"code": "render_failed", "message": message}
    assert rw.puts == [] and rw.audits[-1]["detail"]["outcome"] == "failed"
    assert rw.audits[-1]["detail"]["reason"] == "render_failed"


def test_a_cap_is_413_before_any_child(rw) -> None:
    rw.record = objects_store.Record(rw.rid, rw.record.object_id,
                                     {"note": "n" * 70_000}, ANA, ANA, NOW, NOW)
    r = _render(rw)
    assert (r.status_code, _code(r)) == (413, "render_too_large") and rw.renders == []


def test_a_package_that_went_before_session_b_logs_404(rw, monkeypatch) -> None:
    """D13c-3. ``_check`` of session B raises 404, and the one log line of the
    render names 404, not the 422 that the outcome alone gives."""
    import structlog

    real = rw.get_package

    async def _gone(db: Any, member: str, package_id: str, **k: Any) -> Any:
        got = await real(db, member, package_id, **k)
        return None if rw.checks == 3 else got

    monkeypatch.setattr(packages_store, "get_package", _gone)
    with structlog.testing.capture_logs() as events:
        r = _render(rw)
    assert r.status_code == 404 and rw.puts == []
    (line,) = [e for e in events if e.get("event") == "studio.invoke.render"]
    assert line["status"] == 404


def test_a_full_writer_cap_is_503_and_opens_no_session_b(rw, monkeypatch) -> None:
    monkeypatch.setattr(invoke, "WRITERS_PER_ORG", 0)
    r = _render(rw)
    assert (r.status_code, _code(r)) == (503, "store_busy")
    assert rw.log.count("open") == 2 and len(rw.renders) == 1 and rw.puts == []


# ── The store helpers ──────────────────────────────────────────────────────


def test_option_refusal_uses_the_texts_of_the_batch() -> None:
    assert objects_store.option_refusal(_obj()) is None
    w = objects_store.option_refusal(_obj(writer="mrp", append_only=True))
    assert isinstance(w, objects_store.WriterOnly)
    assert str(w) == objects_store._writer_text("mrp", "invoice")
    a = objects_store.option_refusal(_obj(append_only=True))
    assert isinstance(a, objects_store.AppendOnly)
    assert str(a) == objects_store._append_only_text("invoice")
    assert objects_store.RecordChanged.code == "record_changed"


def test_lock_record_takes_the_apps_row_first_then_the_org_lock() -> None:
    import inspect

    whole = inspect.getsource(objects_store.lock_record)
    src = whole[whole.index("who = _check_viewer("):]  # the code, after the docstring
    first = src.index("_lock_org(db, share_package=")
    assert first < src.index("await _lock_org(db)\n") < src.index("_SHARE_OBJECT_SQL") < src.index(
        "_LOCK_RECORD_SQL")
    assert objects_store._SHARE_PACKAGE_SQL.endswith(" FOR KEY SHARE")
    assert "FROM apps" in objects_store._SHARE_PACKAGE_SQL


# ── Round 2 (P0): the PDF is at most as wide as the narrowest reader ──────


def test_a_key_that_some_reader_may_not_see_leaves_the_pdf(rw) -> None:
    """``reader_hidden_keys`` names ``amount``: no pair holds it. Mutation:
    drop ``f.key in hidden`` from ``record_layout``, and this goes red."""
    rw.hidden = frozenset({"amount"})
    assert _render(rw).status_code == 200
    src = json.dumps(rw.renders[0]["source"], ensure_ascii=False)
    assert "12345.50" not in src and "Amount" not in src
    assert rw.renders[0]["source"]["title"] == "Invoice — INV 7"


def test_a_hidden_title_field_gives_the_record_id_as_title_and_file_name(rw) -> None:
    rw.hidden = frozenset({"title"})
    r = _render(rw)
    assert r.status_code == 200
    src = rw.renders[0]["source"]
    assert src["title"] == f"Invoice — {rw.rid}"
    assert "INV 7" not in json.dumps(src, ensure_ascii=False)
    assert r.json()["file"]["name"] == f"Invoice — {rw.rid}.pdf"


def test_a_field_that_the_live_version_does_not_declare_leaves_the_pdf(rw) -> None:
    """The stored object holds ``note`` (a draft or a newer field), and the
    live version does not declare it. A viewer of the live version never
    reads it, so the PDF does not print it."""
    fields = rw.live_manifest["objects"][0]["fields"]
    rw.live_manifest["objects"][0]["fields"] = [f for f in fields if f["key"] != "note"]
    assert _render(rw).status_code == 200
    assert "Bring the kit" not in json.dumps(rw.renders[0]["source"], ensure_ascii=False)


def test_the_relation_titles_are_read_as_the_narrowest_reader(rw) -> None:
    assert _render(rw).status_code == 200
    assert rw.title_viewers and all(v == objects_store.ANY_READER for v in rw.title_viewers)
    assert objects_store.ANY_READER.roles == frozenset()
    assert objects_store.ANY_READER.email.endswith(".invalid")


def test_a_publish_between_the_sessions_is_409_and_puts_no_file(rw) -> None:
    """Session A read version 1, and session B finds version 2 under the
    ``apps`` row lock. Mutation: drop the version compare of ``_render_store``,
    and this goes red."""
    # STU-RUN-2: each of the three checks of the door reads the live version too.
    rw.versions = [1, 1, 1, 1, 2]
    r = _render(rw)
    assert (r.status_code, _code(r)) == (409, "app_changed")
    assert rw.puts == [] and rw.writes == [] and "drop" not in rw.log
    order = [x for x in rw.log if x in ("lock_record", "live")]
    assert order == ["live", "live", "live", "live", "lock_record", "live"]


def test_the_file_row_holds_the_live_version_of_the_render(rw) -> None:
    """D13c-3, slice 4771b. The file row holds the version that session A
    read and session B found live under the ``apps`` row lock. The serve
    route compares it with the live version. Mutation: pass no version, or
    None, to ``put_file``, and this goes red."""
    rw.versions = [7, 7]
    assert _render(rw).status_code == 200
    (put,) = rw.puts
    assert put["app_version"] == 7


def test_record_layout_leaves_out_each_hidden_key_and_hides_the_title() -> None:
    got = _layout({"title": "INV 7", "note": "kit", "amount": {"minor": 1, "currency": "INR"}},
                  hidden=frozenset({"note", "title"}))
    assert [p["label"] for p in got["fields"]] == ["Amount"]
    assert got["title"] == "Invoice — rec-1"


# ── D13c-2. The lines table ────────────────────────────────────────────────
#
# The invoice gets the lines field ``items`` (to ``line``, back relation
# ``invoice``). The line object holds the back relation, a text, a file, a
# number, a lines relation of its own, a text that some reader may not see,
# and a money field. The live version declares each of them, and a ``list``
# of ``line``. ``read_lines`` is a fake: session A gets the first list of
# ``line_reads`` and session B the next one.

LINES_FIELD = FieldSpec(key="items", type="relation", to="line", lines="invoice")
LINE_FIELDS = (
    FieldSpec(key="invoice", type="relation", to="invoice"),
    FieldSpec(key="item", type="text", label="Item"),
    FieldSpec(key="scan", type="file"),
    FieldSpec(key="qty", type="number", label="Qty"),
    FieldSpec(key="parts", type="relation", to="part", lines="line"),
    FieldSpec(key="secret", type="text"),
    FieldSpec(key="price", type="money", label="Price"),
)
LINE_HEADS = ["Item", "Qty", "Price"]


def _line_entry(fields: tuple[FieldSpec, ...] = LINE_FIELDS, **kw: Any) -> dict[str, Any]:
    entry = {"name": "line", "fields": [
        {"key": f.key, "type": f.type, **({"label": f.label} if f.label else {})} for f in fields]}
    return {**entry, **kw}


def _with_lines(w: Any, fields: tuple[FieldSpec, ...] = LINE_FIELDS) -> None:
    """Give the world of *w* the lines field and the line object *fields*."""
    w.objects["invoice"] = _obj(fields=(*FIELDS, LINES_FIELD))
    w.objects["line"] = _obj("line", fields, label="Line")
    for manifest in (w.manifest, w.live_manifest):
        manifest["objects"][0]["fields"].append(
            {"key": "items", "type": "relation", "to": "line", "lines": "invoice"})
        manifest["objects"].append(_line_entry(fields))
        manifest["actions"].append({"id": "rows", "uses": "object:line.list"})


def _line(w: Any, i: int, **data: Any) -> Any:
    base = {"invoice": {"id": w.rid}, "item": f"Bolt {i}", "scan": {"id": str(uuid.uuid4())},
            "qty": i + 1, "secret": "S3CRET-LINE", "price": {"minor": 100 * (i + 1),
                                                             "currency": "INR"}}
    return objects_store.Record(str(uuid.uuid4()), w.objects["line"].id, {**base, **data},
                                ANA, ANA, NOW, NOW)


@pytest.fixture
def lw(rw, monkeypatch):
    """The render world with three lines."""
    _with_lines(rw)
    rw.line_hidden = frozenset({"secret"})
    rw.line_calls = []
    rw.lines_raise = None
    rw.line_reads = [[_line(rw, i) for i in range(3)]]

    async def read_lines(db: Any, **kw: Any) -> Any:
        rw.log.append("read_lines")
        rw.line_calls.append(kw)
        if rw.lines_raise is not None and len(rw.line_calls) == rw.lines_raise[0]:
            raise rw.lines_raise[1]
        reads = rw.line_reads
        return reads.pop(0) if len(reads) > 1 else reads[0]

    async def hidden(db: Any, *, package_id: str, object_id: str) -> Any:
        rw.log.append("hidden")
        line = rw.objects.get("line")
        return rw.line_hidden if line is not None and object_id == line.id else rw.hidden

    monkeypatch.setattr(objects_store, "read_lines", read_lines)
    monkeypatch.setattr(objects_store, "reader_hidden_keys", hidden)
    return rw


def test_a_parent_with_three_lines_prints_one_table_of_three_rows(lw) -> None:
    """The columns keep the declared order, with no back relation, no file
    field, no lines field and no hidden key. The audit row holds the counts."""
    r = _render(lw)
    assert r.status_code == 200, r.text
    src = lw.renders[0]["source"]
    assert src["columns"] == LINE_HEADS
    assert src["rows"] == [["Bolt 0", "1", "INR 1.00"], ["Bolt 1", "2", "INR 2.00"],
                           ["Bolt 2", "3", "INR 3.00"]]
    assert "S3CRET-LINE" not in json.dumps(src)
    detail = lw.audits_in[-1]["detail"]
    assert (detail["line_rows"], detail["line_columns"]) == (3, 3)
    assert "lines" not in detail and "Bolt" not in json.dumps(detail)
    # Session A reads, then session B reads again before the one SAVEPOINT.
    order = [x for x in lw.log if x in ("render_pdf", "lock_record", "read_lines", "put_file")]
    assert order == ["read_lines", "render_pdf", "lock_record", "read_lines", "put_file"]
    second = len(lw.log) - 1 - lw.log[::-1].index("read_lines")
    assert lw.log[second + 1:].index("savepoint") < lw.log[second + 1:].index("put_file")


def test_the_lines_read_is_the_narrowest_reader_with_the_limit_of_501(lw) -> None:
    assert _render(lw).status_code == 200
    first, second = lw.line_calls
    want = {"package_id": lw.pid, "object_id": lw.objects["line"].id, "via": "invoice",
            "parent_id": lw.rid, "viewer": objects_store.ANY_READER, "limit": 501}
    assert {k: first[k] for k in want} == want and first.get("budget_s") is None
    assert {k: second[k] for k in want} == want
    assert record_document.MAX_LINE_ROWS == pdf_render.MAX_RECORD_ROWS == 500


def test_a_field_after_the_twelfth_column_gives_no_column(rw, monkeypatch) -> None:
    many = (FieldSpec(key="invoice", type="relation", to="invoice"),
            *(FieldSpec(key=f"c{i}", type="text") for i in range(14)))
    _with_lines(rw, many)
    line = objects_store.Record(str(uuid.uuid4()), rw.objects["line"].id,
                                {"invoice": {"id": rw.rid}, **{f"c{i}": f"v{i}" for i in range(14)}},
                                ANA, ANA, NOW, NOW)

    async def read_lines(db: Any, **kw: Any) -> Any:
        return [line]

    monkeypatch.setattr(objects_store, "read_lines", read_lines)
    r = _render(rw)
    assert r.status_code == 200, r.text
    src = rw.renders[0]["source"]
    assert src["columns"] == [f"c{i}" for i in range(12)]
    assert src["rows"] == [[f"v{i}" for i in range(12)]]


def test_record_layout_with_no_table_has_no_columns_and_no_rows() -> None:
    got = _layout({"title": "INV 7"})
    assert "columns" not in got and "rows" not in got
    assert _layout({"title": "INV 7"}, table=(["A"], [["1"]]))["rows"] == [["1"]]


def test_a_parent_with_no_lines_field_gives_the_pdf_of_d13c(rw) -> None:
    assert _render(rw).status_code == 200
    src = rw.renders[0]["source"]
    assert "columns" not in src and "rows" not in src
    assert "line_rows" not in rw.audits_in[-1]["detail"]


def test_each_cell_comes_from_value_text(lw, monkeypatch) -> None:
    """A spy on ``record_document.value_text`` counts one call for each cell
    with a value. A blank cell is empty, and it makes no call."""
    lw.line_reads = [[_line(lw, 0), _line(lw, 1, item="  "), _line(lw, 2, price=None)]]
    real = record_document.value_text
    calls: list[str] = []

    def spy(field: FieldSpec, value: Any, names: Any) -> str:
        calls.append(field.key)
        return real(field, value, names)

    monkeypatch.setattr(record_document, "value_text", spy)
    assert _render(lw).status_code == 200
    line_calls = [k for k in calls if k in ("item", "qty", "price")]
    assert len(line_calls) == 7
    rows = lw.renders[0]["source"]["rows"]
    assert rows[1][0] == "" and rows[2][2] == ""


def test_five_hundred_lines_render(lw) -> None:
    lw.line_reads = [[_line(lw, i) for i in range(500)]]
    r = _render(lw)
    assert r.status_code == 200, r.text
    assert len(lw.renders[0]["source"]["rows"]) == 500
    assert lw.audits_in[-1]["detail"]["line_rows"] == 500


def test_501_lines_are_413_and_no_child_process_starts(lw) -> None:
    lw.line_reads = [[_line(lw, i) for i in range(501)]]
    r = _render(lw)
    assert (r.status_code, _code(r)) == (413, "render_too_large")
    assert r.json()["detail"]["message"] == record_document.TOO_MANY_LINES_TEXT
    assert lw.renders == [] and lw.puts == [] and lw.log.count("read_lines") == 1


def test_lines_past_the_source_cap_are_413_before_any_child(lw) -> None:
    """A legal set of lines whose cells pass ``MAX_RENDER_SOURCE_BYTES``: the
    running count stops it in session A."""
    lw.line_reads = [[_line(lw, i, item="😀" * 2000) for i in range(80)]]
    r = _render(lw)
    assert (r.status_code, _code(r)) == (413, "render_too_large")
    assert "its lines" in r.json()["detail"]["message"]
    assert lw.renders == [] and lw.puts == []


@pytest.mark.parametrize("where", ["stored", "live"])
def test_a_line_object_with_access_is_lines_restricted(lw, where) -> None:
    """Owner choice Q1, default A: 422 ``lines_restricted``, no render, and no
    file row. The stored object with ``access`` refuses, and so does a live
    version that declares ``access`` on the line object."""
    if where == "stored":
        lw.objects["line"] = _obj("line", LINE_FIELDS, label="Line", access=())
    else:
        lw.live_manifest["objects"][-1]["access"] = [{"role": "hr", "read": "all"}]
    r = _render(lw)
    assert (r.status_code, _code(r)) == (422, "lines_restricted")
    assert r.json()["detail"]["message"] == record_document.LINES_RESTRICTED_TEXT.format(
        name="line")
    assert lw.renders == [] and lw.puts == [] and lw.line_calls == []
    assert lw.audits[-1]["detail"]["reason"] == "lines_restricted"


def test_a_hidden_lines_key_or_no_read_of_the_line_object_gives_no_table(lw) -> None:
    lw.hidden = frozenset({"items"})
    assert _render(lw).status_code == 200
    assert "columns" not in lw.renders[-1]["source"] and lw.line_calls == []
    lw.hidden = frozenset()
    lw.live_manifest["actions"] = [a for a in lw.live_manifest["actions"]
                                   if a["uses"] != "object:line.list"]
    assert _render(lw).status_code == 200
    assert "columns" not in lw.renders[-1]["source"] and lw.line_calls == []


def test_a_line_object_that_the_live_version_does_not_declare_gives_no_table(lw) -> None:
    lw.live_manifest["objects"] = [o for o in lw.live_manifest["objects"] if o["name"] != "line"]
    assert _render(lw).status_code == 200
    assert "columns" not in lw.renders[-1]["source"] and lw.line_calls == []


def test_a_declared_line_object_that_the_store_does_not_hold_is_404(lw) -> None:
    del lw.objects["line"]
    r = _render(lw)
    assert r.status_code == 404 and lw.renders == [] and lw.puts == []


def test_a_line_that_changed_between_the_sessions_is_409_and_puts_no_file(lw) -> None:
    first = lw.line_reads[0]
    moved = [first[0], dataclasses_replace(first[1], updated_at=datetime(2026, 12, 2, tzinfo=UTC)),
             first[2]]
    for second in (moved, first[:2], [*first, _line(lw, 3)]):
        lw.line_reads, lw.puts, lw.writes = [first, second], [], []
        r = _render(lw)
        assert (r.status_code, _code(r)) == (409, "record_changed")
        assert lw.puts == [] and lw.writes == []
        assert lw.audits_in[-1]["detail"]["reason"] == "record_changed"


def test_session_b_reads_with_a_budget_of_one_second_and_a_timeout_is_503(lw) -> None:
    from acb_common import studio_query

    assert invoke.LINES_RECHECK_BUDGET_S == 1.0
    lw.lines_raise = (2, studio_query.QueryError(studio_query.TIMEOUT, "The read took too long."))
    r = _render(lw)
    assert (r.status_code, _code(r)) == (503, "query_timeout")
    assert r.headers["Retry-After"] == invoke.RETRY_AFTER
    assert lw.line_calls[1]["budget_s"] == 1.0
    assert lw.puts == [] and lw.writes == [] and len(lw.renders) == 1
    assert lw.audits_in[-1]["detail"]["outcome"] == "failed"


def test_a_cold_back_relation_is_422_not_indexed_before_any_child(lw) -> None:
    from acb_common import studio_query

    lw.lines_raise = (1, studio_query.QueryError(studio_query.NOT_INDEXED, "Turn it hot.", "invoice"))
    r = _render(lw)
    assert (r.status_code, _code(r)) == (422, studio_query.NOT_INDEXED)
    assert lw.renders == [] and lw.puts == []


def test_the_recheck_runs_before_the_one_savepoint_of_the_render_store() -> None:
    """Hazard c7: the read of session B comes after ``lock_record`` and the
    version check, and before the one ``begin_nested`` of ``_render_store``."""
    import inspect

    src = inspect.getsource(invoke._render_store)
    assert src.index("await objects_store.lock_record(") < src.index(
        "await _resolve.live_version(") < src.index("await _lines_unchanged(") < src.index(
        "async with db.begin_nested():")
    assert src.count("begin_nested") == 1
    recheck = inspect.getsource(invoke._lines_unchanged)
    assert "budget_s=LINES_RECHECK_BUDGET_S" in recheck
