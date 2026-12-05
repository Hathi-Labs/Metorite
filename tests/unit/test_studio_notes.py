"""D22b-1: a comment is a record of a declared notes object (no database).

Spec: ``project-docs/specs/ai_studio_rows/D22.md`` section D22b-1 (task 2366,
owner decision L and answer 744a80e5 on task 5064). Code:
``acb_common/studio_fields.py`` (``fill``, ``notes_problem``,
``notes_parent``), ``acb_common/studio_manifest.py`` (``_check_notes``,
``_check_notes_actions``), ``gateway/studio/objects_store.py``
(``_refuse_filled_keys``, ``_fill_notes``, ``_check_note_parents``) and
``gateway/package_host/viewer.py`` (``project_record``). The R8 half is
``test_studio_notes_r8.py``.

R7 mutation notes: drop ``_refuse_filled_keys`` from either branch of
``_apply_write``, or the ``fill`` entry of ``_FIELD_ATTRS``, or one rule of
``_check_notes``, and a test below fails.
"""

from __future__ import annotations

import copy
import inspect
import json
import re
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import studio_fields as sf
from acb_common.studio_access import Viewer
from acb_common.studio_manifest import Manifest, validate_manifest
from gateway.package_host import viewer as host_viewer
from gateway.studio import objects_store

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "apps/services/gateway/gateway/studio/objects_store.py"
TS = ROOT / "workbench/control_plane/src/lib/studio/draftProblems.ts"


def _note_fields() -> list[dict[str, Any]]:
    return [
        {"key": "on", "type": "relation", "to": "ticket", "hot": True, "required": True},
        {"key": "body", "type": "longText", "required": True},
        {"key": "author", "type": "person", "hot": True, "fill": "author"},
        {"key": "at", "type": "datetime", "hot": True, "fill": "created"},
    ]


def _manifest() -> dict[str, Any]:
    return {
        "studio": 1, "id": "helpdesk", "name": "Help desk", "purpose": "Track tickets.",
        "objects": [
            {"name": "ticket", "fields": [{"key": "title", "type": "text", "required": True}]},
            {"name": "comment", "notes_of": "ticket", "append_only": True,
             "fields": _note_fields()},
        ],
        "actions": [
            {"id": "list_tickets", "uses": "object:ticket.list"},
            {"id": "list_comments", "uses": "object:comment.list"},
            {"id": "post_comment", "uses": "object:comment.create"},
        ],
    }


def _errors(doc: dict[str, Any]) -> list[tuple[str, str]]:
    return [(e.path, e.message) for e in validate_manifest(doc)]


def _comment(doc: dict[str, Any]) -> dict[str, Any]:
    return doc["objects"][1]


# ── studio_fields: the part `fill` ─────────────────────────────────────────


@pytest.mark.parametrize(("kind", "fill"), [("person", "author"), ("datetime", "created")])
def test_fill_takes_one_value_for_each_of_two_types(kind, fill) -> None:
    spec = {"key": "x", "type": kind, "fill": fill}
    assert sf.validate_field_spec(spec) == []
    parsed = sf.parse_field_spec(spec)
    assert parsed.fill == fill
    assert parsed.stored_spec()["fill"] == fill
    assert sf.stored_field("x", kind, parsed.stored_spec(), False).fill == fill


@pytest.mark.parametrize(("kind", "fill"), [
    ("person", "created"), ("datetime", "author"), ("text", "author"), ("date", "created"),
    ("person", "editor"), ("person", True),
])
def test_fill_refuses_another_type_or_value(kind, fill) -> None:
    problems = sf.validate_field_spec({"key": "x", "type": kind, "fill": fill})
    assert [p.path for p in problems] == ["fill"]


@pytest.mark.parametrize("flag", ["required", "many"])
def test_a_filled_field_takes_no_required_and_no_many(flag) -> None:
    problems = sf.validate_field_spec({"key": "x", "type": "person", "fill": "author", flag: True})
    assert flag in [p.path for p in problems]


def test_a_stored_field_with_a_bad_fill_reads_as_no_fill() -> None:
    assert sf.stored_field("x", "person", {"fill": "editor"}, False).fill is None


def test_filled_fields_and_notes_parent() -> None:
    fields = [sf.parse_field_spec(f) for f in _note_fields()]
    assert [f.key for f in sf.filled_fields(fields)] == ["author", "at"]
    assert sf.notes_parent(fields) == "ticket"
    assert sf.notes_parent([sf.parse_field_spec({"key": "t", "type": "text"})]) is None
    # A filled object with no bare `on` relation has no parent: the store refuses each note.
    no_on = [f for f in fields if f.key != "on"]
    assert sf.notes_parent(no_on) is None


def test_notes_problem_takes_the_one_shape() -> None:
    fields = [sf.parse_field_spec(f) for f in _note_fields()]
    assert sf.notes_problem("ticket", fields) is None
    assert "`visit`" in str(sf.notes_problem("visit", fields))


@pytest.mark.parametrize(("key", "change"), [
    ("on", {"hot": False}), ("on", {"required": False}), ("on", {"type": "text", "to": None}),
    ("body", {"type": "text"}), ("body", {"required": False}),
    ("author", {"hot": False}), ("author", {"fill": None}),
    ("at", {"type": "date", "fill": None}), ("at", {"hot": False}),
])
def test_notes_problem_refuses_each_other_shape(key, change) -> None:
    raw = _note_fields()
    for f in raw:
        if f["key"] == key:
            f.update(change)
    fields = [sf.parse_field_spec({k: v for k, v in f.items() if v is not None}) for f in raw]
    assert f"`{key}`" in str(sf.notes_problem("ticket", fields))


def test_notes_problem_refuses_a_fifth_or_a_missing_field() -> None:
    fields = [sf.parse_field_spec(f) for f in _note_fields()]
    extra = [*fields, sf.parse_field_spec({"key": "mood", "type": "text"})]
    assert "exactly four" in str(sf.notes_problem("ticket", extra))
    assert "exactly four" in str(sf.notes_problem("ticket", fields[:3]))


# ── A2 ─────────────────────────────────────────────────────────────────────


def test_a2_takes_a_notes_object() -> None:
    assert _errors(_manifest()) == []


def test_the_schema_declares_notes_of_and_fill() -> None:
    schema = Manifest.model_json_schema()
    assert "notes_of" in schema["$defs"]["ObjectDef"]["properties"]
    assert "fill" in schema["$defs"]["FieldDef"]["properties"]


def _set_roles_and_access(doc: dict[str, Any], index: int) -> None:
    doc["roles"] = ["agent"]
    doc["objects"][index]["access"] = [{"role": "agent", "read": "all", "write": "all"}]


#: Each bad case: a change of the good manifest, by name.
_CHANGES: dict[str, Any] = {
    "no_parent": lambda d, c: c.update(notes_of="visit"),
    "self": lambda d, c: c.update(notes_of="comment"),
    "access_on_note": lambda d, c: _set_roles_and_access(d, 1),
    "access_on_parent": lambda d, c: _set_roles_and_access(d, 0),
    "not_append_only": lambda d, c: c.update(append_only=False),
    "rules": lambda d, c: c.update(rules=[{"name": "u", "kind": "unique", "keys": ["body"]}]),
    "fifth_field": lambda d, c: c["fields"].append({"key": "mood", "type": "text"}),
    "wrong_parent_on": lambda d, c: c["fields"][0].update(to="comment"),
    "fill_outside": lambda d, c: d["objects"][0]["fields"].append(
        {"key": "maker", "type": "person", "fill": "author"}),
    "update_action": lambda d, c: d["actions"].append(
        {"id": "edit", "uses": "object:comment.update"}),
    "delete_action": lambda d, c: d["actions"].append(
        {"id": "drop", "uses": "object:comment.delete"}),
    "author_required": lambda d, c: c["fields"][2].update(required=True),
    "author_many": lambda d, c: c["fields"][2].update(many=True),
    "fill_on_body": lambda d, c: c["fields"][1].update(fill="author"),
    "fill_on_on": lambda d, c: c["fields"][0].update(fill="created"),
    "fill_of_other_type": lambda d, c: c["fields"][3].update(fill="author"),
    "set_author": lambda d, c: d["actions"].append(
        {"id": "post_as", "uses": "object:comment.create", "set": {"author": "x@y.co"}}),
}


def _case(name: str) -> dict[str, Any]:
    doc = copy.deepcopy(_manifest())
    _CHANGES[name](doc, _comment(doc))
    return doc


@pytest.mark.parametrize(("name", "path"), [
    ("no_parent", "$.objects[1].notes_of"),
    ("self", "$.objects[1].notes_of"),
    ("access_on_note", "$.objects[1].notes_of"),
    ("access_on_parent", "$.objects[1].notes_of"),
    ("not_append_only", "$.objects[1].append_only"),
    ("rules", "$.objects[1].rules"),
    ("fifth_field", "$.objects[1].fields"),
    ("wrong_parent_on", "$.objects[1].fields"),
    ("fill_outside", "$.objects[0].fields[1].fill"),
    ("update_action", "$.actions[3].uses"),
    ("delete_action", "$.actions[3].uses"),
    ("set_author", "$.actions[3].set.author"),
    # Fix round 1 (F2): `draftProblems.test.ts` holds the same five cases and paths.
    ("author_required", "$.objects[1].fields[2].required"),
    ("author_many", "$.objects[1].fields[2].many"),
    ("fill_on_body", "$.objects[1].fields[1].fill"),
    ("fill_on_on", "$.objects[1].fields[0].fill"),
    ("fill_of_other_type", "$.objects[1].fields[3].fill"),
])
def test_a2_refuses_each_bad_notes_shape(name, path) -> None:
    errors = _errors(_case(name))
    assert path in [p for p, _ in errors], errors


def test_a2_keeps_each_refusal_short() -> None:
    for name in ("no_parent", "access_on_note", "not_append_only", "rules", "fifth_field",
                 "fill_outside", "update_action", "set_author"):
        for _, message in _errors(_case(name)):
            assert len(message.split()) <= 25, message


def test_the_ts_twin_holds_the_same_rules() -> None:
    """``draftProblems.ts`` is a quick check, and the server stays the gate. It
    names the same four fields and each rule of ``_check_notes``."""
    ts = TS.read_text(encoding="utf-8")
    table = ts[ts.index("const NOTES_FIELDS"):ts.index("function checkNotes(")]
    for needle in ('on: { type: "relation"', 'body: { type: "longText"',
                   'author: { type: "person"', 'at: { type: "datetime"'):
        assert needle in table, needle
    body = ts[ts.index("function checkNotes("):]
    for needle in ("append_only !== true", "o.access != null || parent.access != null",
                   'm[2] === "update" || m[2] === "delete"', "Only a notes object takes fill"):
        assert needle in body, needle
    assert "checkNotes(objects, list(manifest.actions), err);" in ts
    # Fix round 1 (F2): the twin of `_check_fill`.
    assert 'const FILL_KINDS: Record<string, string> = { person: "author", datetime: "created" };' in ts
    assert sf.FILL_KINDS == {"person": "author", "datetime": "created"}
    assert 'for (const flag of ["required", "many"])' in body


# ── the store ──────────────────────────────────────────────────────────────


def _held(**kw: Any) -> objects_store._Held:
    fields = [sf.parse_field_spec(f) for f in _note_fields()]
    base = dict(name="comment", fields=fields, rules=(), plan=None, scope=None)
    base.update(kw)
    return objects_store._Held(**base)


@pytest.mark.parametrize("key", ["author", "at"])
@pytest.mark.parametrize("value", ["ana@x.co", None, "2026-01-01T00:00:00Z"])
def test_the_store_refuses_a_sent_author_or_time(key, value) -> None:
    with pytest.raises(sf.FieldError) as caught:
        objects_store._refuse_filled_keys(_held(), {"on": {"id": "x"}, key: value})
    assert caught.value.field == key
    assert str(value) not in caught.value.message or value is None


def test_the_store_lets_a_body_with_no_filled_key_pass() -> None:
    objects_store._refuse_filled_keys(_held(), {"on": {"id": "x"}, "body": "hi"})


class _FakeDb:
    def __init__(self, when: datetime) -> None:
        self.when = when
        self.sql: list[str] = []

    async def execute(self, stmt: Any, *_: Any) -> Any:
        self.sql.append(str(stmt))
        return SimpleNamespace(scalar_one=lambda: self.when)


def test_the_store_fills_the_author_from_the_viewer_and_the_time_from_the_clock() -> None:
    import asyncio

    when = datetime(2026, 12, 5, 10, 30, 0, 123456, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    db = _FakeDb(when)
    batch = SimpleNamespace(viewer=Viewer("Ana@X.co"), now=None)

    async def go() -> list[Any]:
        first = await objects_store._fill_notes(db, batch, _held(), {"on": {"id": "r"}, "body": "a"})
        second = await objects_store._fill_notes(db, batch, _held(), {"on": {"id": "r"}, "body": "b"})
        return [first, second]

    first, second = asyncio.run(go())
    assert first["author"] == "ana@x.co"
    assert first["at"] == "2026-12-05T05:00:00.123456Z" == second["at"]
    # The clock is read once for each batch, and it is the database clock.
    assert db.sql == [objects_store._NOW_SQL] and objects_store._NOW_SQL == "SELECT now()"
    checked = sf.validate_record(_held().fields, first)
    assert checked["at"] == when.astimezone(UTC).replace(tzinfo=None).isoformat() + "Z"


def _source(fn: Any) -> str:
    return inspect.getsource(fn)


def test_each_branch_of_the_one_writer_refuses_a_filled_key() -> None:
    src = _source(objects_store._apply_write)
    create, rest = src.split('mark = _live_mark(batch, step)', 1)
    assert "_refuse_filled_keys(held, step.data)" in create
    assert "_refuse_filled_keys(held, changes)" in rest
    # The fill comes after the refusal and before the value check.
    assert create.index("_refuse_filled_keys") < create.index("_fill_notes") < create.index(
        "validate_record(plain, data)")


def test_the_one_writer_is_the_only_path_of_a_record_insert() -> None:
    """Each write path (door, chat, workflow, import, logic) reaches the store
    through ``_apply_batch``, so the fill and the refusal bind each one."""
    text = STORE.read_text(encoding="utf-8")
    assert len(re.findall(r"text\(_CREATE_RECORD_SQL\)", text)) == 1
    assert "text(_CREATE_RECORD_SQL)" in _source(objects_store._apply_write)


def test_the_parent_check_runs_after_the_writes() -> None:
    src = _source(objects_store._run_steps)
    assert src.index("_check_cross_relations") < src.index("_check_note_parents") < src.index(
        "_recompute_parents")


def test_a_sync_cannot_change_fill_on_a_published_field() -> None:
    assert "fill" in objects_store._FIELD_ATTRS


def test_the_parent_check_reads_with_the_bound_org() -> None:
    src = _source(objects_store._check_note_parents)
    assert "_OBJECT_BY_NAME_SQL" in src and "_LINE_PARENTS_SQL" in src
    for sql in (objects_store._OBJECT_BY_NAME_SQL, objects_store._LINE_PARENTS_SQL):
        assert objects_store._BOUND_ORG in sql and ":org" not in sql


# ── the install viewer ─────────────────────────────────────────────────────


def test_an_install_viewer_reads_the_author_and_no_other_address() -> None:
    app = host_viewer.version_app("00000000-0000-0000-0000-000000000001", 1, _manifest())
    assert app is not None
    rec = objects_store.Record(
        id="r1", object_id="o1",
        data={"on": {"id": "t1"}, "body": "hi", "author": "ana@x.co",
              "at": "2026-12-05T05:00:00Z", "stale": "x"},
        created_by="ana@x.co", updated_by="ana@x.co",
        created_at=datetime(2026, 12, 5, tzinfo=UTC), updated_at=datetime(2026, 12, 5, tzinfo=UTC))
    shown = app.project_record("comment", rec)
    assert shown.data == {"on": {"id": "t1"}, "body": "hi", "author": "ana@x.co",
                          "at": "2026-12-05T05:00:00Z"}
    assert (shown.created_by, shown.updated_by) == ("", "")
    assert json.dumps(shown.data).count("@") == 1


# ── the consent ────────────────────────────────────────────────────────────


def test_the_consent_reads_fill_and_keeps_each_other_field_text() -> None:
    """A filled field names its `fill` in the fields part, so a new `fill`
    widens. A field with no `fill` keeps the text of a consent stored before
    D22b-1. ``notes_of`` gives no reach of its own."""
    from acb_common import studio_consent as sc

    doc = _manifest()
    fields = sc.consent(doc)["shapes"]["fields"]
    assert '"fill":"author"' in fields["comment.author"]
    assert "fill" not in fields["comment.body"] and "fill" not in fields["ticket.title"]
    plain = copy.deepcopy(doc)
    del _comment(plain)["fields"][2]["fill"]
    assert sc.widens(plain, doc)
    assert sc.FIELD_PARTS["ObjectDef"]["notes_of"] == "none" and "ObjectDef.notes_of" in sc.NO_REACH



# ── fix round 1 (F1): a filled field never joins a stored object ──────────


def test_the_sync_refuses_a_filled_field_on_a_stored_object() -> None:
    src = _source(objects_store._plan_fields)
    assert "cur is None and spec.fill is not None" in src and "FILL_ADDED" in src
    assert "field.fill is not None" in _source(objects_store.add_field)
    assert objects_store.FILL_ADDED == "fill_added"
    from acb_skills import studio_tools as st

    assert "fill_added" in st._KIND_WORDS and "fill_added" in st._FIX_LINES
