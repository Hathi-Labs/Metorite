"""No log record and no audit row of a render holds a field value (WS-STU D13c).

Spec: ``project-docs/specs/ai_studio_rows/D13c.md`` point 11: a line of the
log holds ids, sizes, the status and the duration only, and the audit row
holds the same and no value. This is the rule "a restricted value stays out of
each log" until C9 exists.

A record holds one marker value in each field type. One render runs through
the real door, the real mapping (``record_document``) and the real audit
detail, over the fake store of ``test_studio_document_render.py``. The test
captures every log record three ways: the structlog events, the standard
``logging`` records, and the text that reaches stdout and stderr. It reads
each audit row too. No marker, and no text that the mapping made of a marker,
may be in any of them. Each run also proves that it saw the one render line,
so an empty capture cannot pass.

The paths: a render that writes, a refused write after the file, a failed
render, a record that changed (409) and a logo that the door cannot read.

**The mutation (R7, run by the builder on 2026-12-01, restored after).** In
``invoke._render_steps``, log ``read.record.data`` after session A. Red: all
five cases of ``test_no_log_and_no_audit_row_holds_a_value``.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import uuid
from typing import Any

import pytest
import structlog
from acb_common.studio_fields import FIELD_TYPES, FieldSpec
from gateway import pdf_render
from gateway.studio import objects_store

from tests.unit.test_studio_document_render import (  # noqa: F401
    ANA,
    NOW,
    _obj,
    _render,
    _with_lines,
    rw,
)

#: One field of each type, each with a marker that no id, code or sentence holds.
_SPECS: list[tuple[FieldSpec, Any, tuple[str, ...]]] = [
    (FieldSpec(key="title", type="text"), "MARKTEXT-alpha", ("MARKTEXT",)),
    (FieldSpec(key="long", type="longText"), "MARKLONG-beta " * 3, ("MARKLONG",)),
    (FieldSpec(key="n", type="number"), 7319.25, ("7319.25",)),
    (FieldSpec(key="m", type="money"), {"minor": 98765431, "currency": "INR"},
     ("98765431", "987654.31")),
    (FieldSpec(key="d", type="date"), "2031-07-17", ("2031-07-17",)),
    (FieldSpec(key="dt", type="datetime"), "2032-08-18T13:14:15Z", ("2032-08-18",)),
    (FieldSpec(key="cb", type="checkbox"), True, ()),
    (FieldSpec(key="sel", type="select", options=("MARKSEL",)), "MARKSEL", ("MARKSEL",)),
    (FieldSpec(key="ms", type="multiSelect", options=("MARKMS1", "MARKMS2")),
     ["MARKMS1", "MARKMS2"], ("MARKMS1", "MARKMS2")),
    (FieldSpec(key="p", type="person"), "markperson@d13c.test", ("markperson",)),
    (FieldSpec(key="rel", type="relation", to="customer"), {"id": "<cid>"}, ("MARKRELTITLE",)),
    (FieldSpec(key="pdf", type="file"), {"id": "<fid>"}, ()),
    (FieldSpec(key="u", type="url"), "https://markurl.example/x", ("markurl",)),
    (FieldSpec(key="e", type="email"), "markmail@d13c.test", ("markmail",)),
    (FieldSpec(key="ph", type="phone"), "+919876501234", ("9876501234",)),
    (FieldSpec(key="g", type="geo"), {"lat": 12.3456, "lng": 76.5432}, ("12.3456", "76.5432")),
    (FieldSpec(key="rt", type="richText"), "MARKRICH words", ("MARKRICH",)),
    (FieldSpec(key="r", type="rating", min=1, max=10), 9, ()),
    (FieldSpec(key="du", type="duration"), 98765, ("27:26:05",)),
    (FieldSpec(key="q", type="quantity", units=("kg",)), {"value": "4321.5", "unit": "kg"},
     ("4321.5",)),
    (FieldSpec(key="pc", type="percent"), 4321, ("43.21%",)),
    (FieldSpec(key="bc", type="barcode"), "MARKBARCODE", ("MARKBARCODE",)),
    (FieldSpec(key="an", type="autonumber"), "MARKAUTO-0042", ("MARKAUTO",)),
    (FieldSpec(key="cd", type="coded", system="icd10"), {"system": "icd10", "code": "MARKCODE"},
     ("MARKCODE",)),
]


def test_the_markers_cover_each_field_type() -> None:
    assert {spec.type for spec, _v, _m in _SPECS} == set(FIELD_TYPES)


def _seed(rw: Any) -> list[str]:  # noqa: F811
    fid = str(uuid.uuid4())
    data = {}
    for spec, value, _m in _SPECS:
        if spec.type == "relation":
            value = {"id": rw.cid}
        if spec.type == "file":
            value = {"id": fid}
        data[spec.key] = value
    fields = tuple(spec for spec, _v, _m in _SPECS)
    rw.objects["invoice"] = _obj(fields=fields, label="Invoice")
    # Round 2: the live version declares each field, so the PDF prints each.
    rw.live_manifest["objects"][0]["fields"] = [{"key": f.key, "type": f.type} for f in fields]
    rw.record = objects_store.Record(rw.rid, rw.objects["invoice"].id, data, ANA, ANA, NOW, NOW)

    async def _titles(db: Any, object_id: str, ids: Any, **_k: Any) -> Any:
        return {i: ("MARKRELTITLE Ltd" if i == rw.cid else None) for i in ids}

    rw.titles = _titles
    return [m for _s, _v, marks in _SPECS for m in marks]


@pytest.mark.parametrize("path", ["writes", "write_refused", "render_failed", "changed",
                                  "odd_logo"])
def test_no_log_and_no_audit_row_holds_a_value(rw, monkeypatch, caplog, capfd,  # noqa: F811
                                               path) -> None:
    markers = _seed(rw)
    monkeypatch.setattr(objects_store, "record_titles", rw.titles)
    if path == "write_refused":
        rw.write_raises = objects_store.BatchError(0, objects_store.AccessDenied("refused"))
    elif path == "render_failed":
        rw.render_raises = pdf_render.PdfRenderError("The document could not be laid out.",
                                                     status=422)
    elif path == "changed":
        def _changed(_at: Any) -> Any:
            raise objects_store.RecordChanged("changed")
        rw.lock = _changed
    elif path == "odd_logo":
        rw.logo = {"logo": {"dataUri": "data:image/png;base64,***"}}
    caplog.set_level(logging.DEBUG)
    with structlog.testing.capture_logs() as events:
        r = _render(rw)
    out, err = capfd.readouterr()
    assert r.status_code in (200, 409, 422), r.text
    # The mapping read the markers: the PDF source holds them (non-vacuity).
    source = json.dumps(rw.renders[0]["source"], ensure_ascii=False)
    for marker in ("MARKTEXT", "INR 987654.31", "MARKRELTITLE", "43.21%", "27:26:05"):
        assert marker in source, marker
    # The one log line of the render was captured, in one form or another.
    seen = [e for e in events if e.get("event") == "studio.invoke.render"]
    assert seen or "studio.invoke.render" in out + err or any(
        "studio.invoke.render" in rec.getMessage() for rec in caplog.records)
    texts = [json.dumps(e, default=str, ensure_ascii=False) for e in events]
    texts += [rec.getMessage() + json.dumps(getattr(rec, "__dict__", {}), default=str)
              for rec in caplog.records]
    texts += [out, err]
    texts += [json.dumps(a, default=str, ensure_ascii=False) for a in rw.audits + rw.audits_in]
    blob = "\n".join(texts)
    for marker in markers:
        assert marker not in blob, (path, marker)
    for line in seen:
        assert set(line) <= {"event", "log_level", "app_id", "record_id", "file_id",
                             "size_bytes", "status", "duration_ms"}, line


# ── D13c-2: no log record and no audit row holds a value of a line ─────────
#
# The line object holds one field of each type (less ``file``, which gives no
# column), each with its marker, in two parts of at most 12 columns, so each
# marker prints in the table. The audit row holds ``line_rows`` and
# ``line_columns`` only.

_LINE_SPECS = [s for s in _SPECS if s[0].type != "file"]
_PARTS = (_LINE_SPECS[:12], _LINE_SPECS[12:])


def test_the_line_markers_cover_each_field_type_but_file() -> None:
    assert {spec.type for part in _PARTS for spec, _v, _m in part} == set(FIELD_TYPES) - {"file"}
    assert all(len(part) <= 12 for part in _PARTS)


@pytest.mark.parametrize("path", ["writes", "write_refused", "changed", "lines_changed"])
@pytest.mark.parametrize("part", [0, 1])
def test_no_log_and_no_audit_row_holds_a_value_of_a_line(rw, monkeypatch, caplog, capfd,  # noqa: F811
                                                         part, path) -> None:
    specs = _PARTS[part]
    fields = (FieldSpec(key="invoice", type="relation", to="invoice"),
              *(spec for spec, _v, _m in specs))
    _with_lines(rw, fields)
    lines = []
    for _n in range(2):
        data: dict[str, Any] = {"invoice": {"id": rw.rid}}
        for spec, value, _m in specs:
            data[spec.key] = {"id": rw.cid} if spec.type == "relation" else value
        lines.append(objects_store.Record(str(uuid.uuid4()), rw.objects["line"].id, data,
                                          ANA, ANA, NOW, NOW))
    moved = [dataclasses.replace(lines[0], updated_at=NOW.replace(year=2027)), lines[1]]
    reads = [lines, moved if path == "lines_changed" else lines]

    async def read_lines(db: Any, **_k: Any) -> Any:
        return reads.pop(0) if len(reads) > 1 else reads[0]

    async def titles(db: Any, object_id: str, ids: Any, **_k: Any) -> Any:
        return {i: ("MARKRELTITLE Ltd" if i == rw.cid else None) for i in ids}

    monkeypatch.setattr(objects_store, "read_lines", read_lines)
    monkeypatch.setattr(objects_store, "record_titles", titles)
    if path == "write_refused":
        rw.write_raises = objects_store.BatchError(0, objects_store.AccessDenied("refused"))
    elif path == "changed":
        def _changed(_at: Any) -> Any:
            raise objects_store.RecordChanged("changed")
        rw.lock = _changed
    markers = [m for _s, _v, marks in specs for m in marks]
    caplog.set_level(logging.DEBUG)
    with structlog.testing.capture_logs() as events:
        r = _render(rw)
    out, err = capfd.readouterr()
    assert r.status_code in (200, 409, 422), r.text
    # The table holds the markers (non-vacuity).
    table = json.dumps(rw.renders[0]["source"]["rows"], ensure_ascii=False)
    for spec, _v, marks in specs:
        assert not marks or any(m in table for m in marks), spec.key
    seen = [e for e in events if e.get("event") == "studio.invoke.render"]
    assert seen
    texts = [json.dumps(e, default=str, ensure_ascii=False) for e in events]
    texts += [rec.getMessage() + json.dumps(getattr(rec, "__dict__", {}), default=str)
              for rec in caplog.records]
    texts += [out, err]
    texts += [json.dumps(a, default=str, ensure_ascii=False) for a in rw.audits + rw.audits_in]
    blob = "\n".join(texts)
    for marker in markers:
        assert marker not in blob, (path, marker)
    for line in lines:
        assert line.id not in blob, path
    (row,) = rw.audits_in
    assert (row["detail"]["line_rows"], row["detail"]["line_columns"]) == (2, len(specs))
